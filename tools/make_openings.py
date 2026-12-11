"""Addendum T5: make data/openings.json, the opening-name list the game review uses (R1, R12, T2).

The file maps a position (EPD: board, side to move, castling, en passant) to [ECO code, opening name]. Two sources,
both Lichess's chess-openings list (CC0, https://github.com/lichess-org/chess-openings):

    python tools/make_openings.py                       # copy the app's list (X:\\Moodfish\\play\\assets\\openings.json)
    python tools/make_openings.py --app PATH            # the same, from another copy of the app
    python tools/make_openings.py --tsv a.tsv b.tsv ... # build from Lichess's a.tsv ... e.tsv (columns eco, name, pgn)

From the TSV files each line's moves are played out and its final position gets its ECO and name; when two lines
reach the same position, the later line wins (the order of the files, as Lichess lists them). Every position is
checked to be reachable and legal either way. Writes data/openings.json (or --out) and prints how many positions,
and how many trap and mate lines (T2: they name the opening but aren't book).
"""

from __future__ import annotations

import argparse
import csv
import io
import json
import re
import sys
from pathlib import Path

import chess
import chess.pgn

REPO = Path(__file__).resolve().parent.parent
APP_LIST = Path(r"X:\Moodfish\play\assets\openings.json")
TRAP_RE = re.compile(r"Trap|Mate")


def from_tsv(paths: list[Path]) -> dict[str, list[str]]:
    out: dict[str, list[str]] = {}
    for path in paths:
        with open(path, encoding="utf-8", newline="") as f:
            for row in csv.DictReader(f, delimiter="\t"):
                game = chess.pgn.read_game(io.StringIO(row["pgn"]))
                if game is None or game.errors:
                    raise ValueError(f"{path.name}: can't read the moves of {row['name']!r}")
                board = game.end().board()
                out[board.epd()] = [row["eco"], row["name"]]
    return out


def from_app(path: Path) -> dict[str, list[str]]:
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError(f"{path}: expected a map of positions to [ECO, name]")
    return {k: [str(v[0]), str(v[1])] for k, v in data.items()}


def check(data: dict[str, list[str]]) -> None:
    for epd, (eco, name) in data.items():
        try:
            board = chess.Board(epd + " 0 1")
        except ValueError:
            raise ValueError(f"not a position: {epd!r} ({name})") from None
        if not board.is_valid():
            raise ValueError(f"not a legal position: {epd!r} ({name})")
        if not re.fullmatch(r"[A-E]\d\d", eco):
            raise ValueError(f"not an ECO code: {eco!r} ({name})")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--app", default=str(APP_LIST), help="the app's openings.json (the default source)")
    ap.add_argument("--tsv", nargs="+", help="Lichess's chess-openings TSV files, in order (a.tsv ... e.tsv)")
    ap.add_argument("--out", default=str(REPO / "data" / "openings.json"))
    args = ap.parse_args(argv)
    data = from_tsv([Path(p) for p in args.tsv]) if args.tsv else from_app(Path(args.app))
    check(data)
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    traps = sorted({v[1] for v in data.values() if TRAP_RE.search(v[1])})
    print(f"Wrote {out}: {len(data)} positions, {len(traps)} trap and mate lines (T2: named, not book).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
