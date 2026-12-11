"""moodfish-review: a finished game's PGN in, a one-page HTML review and its JSON out (milestone 3.6).

    moodfish-review game.pgn [--out folder] [--config config-blended.toml] [--opponent-rating 1500] [--log moodfish.jsonl]
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path

from moodfish.book import Book
from moodfish.config import ConfigError, load_config, resolve_path
from moodfish.grader import find_stockfish
from moodfish.review.review import ReviewError, build_review, load_openings
from moodfish.review.whylost import LogError


class Reviewer:
    """Holds what reviews share (book, opening list, Maia, narrator), so a batch loads them once."""

    def __init__(self, cfg: dict, use_maia: bool = True, narrator: bool | None = None, log=print):
        t0 = time.perf_counter()
        self.cfg = cfg
        r = cfg["review"]
        sf = find_stockfish(resolve_path(cfg, cfg["engine"]["stockfish_path"]) if cfg["engine"]["stockfish_path"] else None)
        if sf is None:
            raise ReviewError("Stockfish was not found (engines\\, PATH or a winget install).")
        self.stockfish = str(sf)
        self.log = log
        book_path = resolve_path(cfg, r["book_path"])
        self.book = None
        if book_path and book_path.exists():
            b = cfg["book"]
            self.book = Book.load(book_path, max_ply=b.get("max_ply", 30), min_games=b.get("min_games", 3))
        else:
            log(f"note: no blended book at {book_path}; only the opening-name list marks book moves")
        self.openings = load_openings(resolve_path(cfg, r["openings_path"]))
        if not self.openings:
            log(f"note: no opening-name list at {r['openings_path']}")
        self.maia = None
        if use_maia:
            from moodfish.maia import MaiaError, start_maia
            try:
                self.maia = start_maia(cfg)
            except MaiaError as e:
                log(f"note: Maia unavailable ({e}); findability is left out")
        self.narrator = None
        want = r["narrator"]["enabled"] if narrator is None else narrator
        if want:
            from moodfish.review.narrator import Narrator
            stats = r["narrator"].get("stats_file") or ""
            stats_path = Path(stats) if stats else Path(os.environ.get("APPDATA", Path.home())) / "moodfish" / "narrator_stats.json"
            try:
                self.narrator = Narrator(r["narrator"], stats_path=stats_path)
            except BaseException:   # R48: Maia is already running; stop it before giving up
                self.close()
                raise
        self.init_s = time.perf_counter() - t0   # U2: loading the book, opening list, Maia and narrator
        self._first = True

    def review(self, pgn_text: str, source: str = "", opponent_rating: int | None = None,
               log_path: Path | None = None) -> dict:
        r = self.cfg["review"]
        records = None
        if log_path is not None:   # read before the long search, so a bad path fails at once
            from moodfish.review.whylost import load_decision_log
            records = load_decision_log(log_path)
        rv = build_review(pgn_text, self.stockfish, maia=self.maia, book=self.book, openings=self.openings,
                          depth=r["depth"], workers=r["workers"] or None,
                          opponent_rating=r["opponent_rating"] if opponent_rating is None else opponent_rating,
                          find_mass=r["findability_mass"], find_max=r["findability_max_moves"],
                          find_depth=r.get("findability_depth", r["depth"]), find_hash_mb=r.get("findability_hash_mb", 64),
                          source=source)
        # U2: the one-off loading time goes with the first review of this process (0 after it).
        rv["timing"]["init_s"] = round(self.init_s, 1) if self._first else 0.0
        self._first = False
        if self.narrator is not None:
            self.narrator.narrate_review(rv)
        else:
            rv["narrator"] = {"used": False, "reason": "the narrator is off"}
        if records is not None:   # optional: 'Why Moodfish lost' from Moodfish's own decision log (LogFile)
            from moodfish.review.whylost import build_why_lost
            rv["why_lost"] = build_why_lost(rv, records)
        return rv

    def close(self):
        if self.maia is not None:
            self.maia.close()


def write_review(rv: dict, out_dir: Path, stem: str) -> tuple[Path, Path]:
    from moodfish.review.page import render
    out_dir.mkdir(parents=True, exist_ok=True)
    html_path = out_dir / f"{stem}.html"
    json_path = out_dir / f"{stem}.json"
    html_path.write_text(render(rv), encoding="utf-8")
    json_path.write_text(json.dumps(rv, indent=1, ensure_ascii=False), encoding="utf-8")  # R11
    return html_path, json_path


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="moodfish-review", description="Review a finished game (PGN) with Stockfish and Maia.")
    ap.add_argument("pgn", type=Path)
    ap.add_argument("--out", type=Path, default=None, help="folder for the HTML and JSON (default: next to the PGN)")
    ap.add_argument("--config", type=Path, default=None)
    ap.add_argument("--opponent-rating", type=int, default=None, help="R4: the non-Moodfish side's rating on Maia's scale")
    ap.add_argument("--no-maia", action="store_true", help="leave findability out")
    ap.add_argument("--narrator", choices=["on", "off"], default=None)
    ap.add_argument("--log", type=Path, default=None,
                    help="Moodfish's decision log (its LogFile) for this game: adds the 'Why Moodfish lost' section")
    args = ap.parse_args(argv)
    try:   # R48: a bad or missing config, or a PGN that cannot be read, is a message, not a traceback
        cfg = load_config(args.config, required=args.config is not None)
        text = args.pgn.read_text(encoding="utf-8-sig")
    except ConfigError as e:
        print(f"moodfish-review: {e}", file=sys.stderr)
        return 2
    except (OSError, UnicodeDecodeError) as e:
        print(f"moodfish-review: cannot read {args.pgn}: {e}", file=sys.stderr)
        return 2
    try:
        reviewer = Reviewer(cfg, use_maia=not args.no_maia,
                            narrator=None if args.narrator is None else args.narrator == "on",
                            log=lambda s: print(s, file=sys.stderr))
        try:
            rv = reviewer.review(text, source=str(args.pgn), opponent_rating=args.opponent_rating, log_path=args.log)
        finally:
            reviewer.close()
    except (ReviewError, LogError) as e:
        print(f"moodfish-review: {e}", file=sys.stderr)
        return 2
    html_path, json_path = write_review(rv, args.out or args.pgn.parent, args.pgn.stem + "-review")
    t = rv["timing"]
    print(f"{html_path}\n{json_path}\n({t['init_s'] + t['total_s']:.0f} s: loading {t['init_s']:.1f}, main search "
          f"{t['search_s']:.1f}, Maia {t['maia_s']:.1f}, findability searches {t['findability_search_s']:.1f})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
