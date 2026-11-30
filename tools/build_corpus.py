"""Milestone 3: build the corpus, the blended book, the style weights and the corpus report.

    python tools\\build_corpus.py unpack      # one time: Lumbra's 7z -> a 12.3 GB PGN next to it
    python tools\\build_corpus.py extract     # games of region players + a baseline sample  -> data\\region_games.jsonl ...
    python tools\\build_corpus.py book        # data\\blend_book.json
    python tools\\build_corpus.py style       # data\\style.toml
    python tools\\build_corpus.py report      # data\\corpus_report.md
    python tools\\build_corpus.py all         # extract, book, style, report (unpack first if needed)

Everything is written to data\\ and git-ignored (Addendum G). Options: --downloads (default
X:\\moodfish-downloads next to the repo's drive), --workers, --only lumbra,twic,... and --limit N (games per
task, for a quick trial). The hand-made lists data\\players_west_bengal.csv, players_historical.csv and
players_exceptions.csv, and extra PGN files in data\\hand_games\\, are read automatically.
"""

from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))

from moodfish.corpus import blend, extract, report, style  # noqa: E402


def default_downloads() -> Path:
    return Path(REPO.anchor) / "moodfish-downloads"


def unpack(downloads: Path) -> Path:
    import py7zr
    from py7zr.io import Py7zIO, WriterFactory

    archive = downloads / "data" / "lumbra" / "LumbrasGigabase_OTB_Complete.7z"
    target = archive.with_suffix(".pgn")
    if target.exists():
        print(f"already unpacked: {target} ({target.stat().st_size / 1e9:.1f} GB)")
        return target
    if not archive.exists():
        raise SystemExit(f"{archive} not found (the one manual download in tools/DOWNLOADS.md)")

    class FileWriter(Py7zIO):
        def __init__(self, path: Path):
            self.f = open(path, "wb")
            self.n = 0

        def write(self, s):
            self.n += len(s)
            return self.f.write(s)

        def read(self, size=None):
            return b""

        def seek(self, offset, whence=0):
            return self.f.seek(offset, whence)

        def flush(self):
            self.f.flush()

        def size(self):
            return self.n

        def close(self):
            self.f.close()

    class Factory(WriterFactory):
        def create(self, filename):
            return FileWriter(target.with_suffix(".pgn.partial"))

    started = time.time()
    print(f"unpacking {archive.name} (2.6 GB to about 12.3 GB) ...", flush=True)
    with py7zr.SevenZipFile(archive) as z:
        z.extract(factory=Factory())
    target.with_suffix(".pgn.partial").replace(target)
    print(f"done in {time.time() - started:.0f} s: {target}")
    return target


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Build the milestone 3 data files.")
    ap.add_argument("stage", choices=["unpack", "extract", "book", "style", "report", "all"])
    ap.add_argument("--downloads", type=Path, default=default_downloads())
    ap.add_argument("--data", type=Path, default=REPO / "data")
    ap.add_argument("--workers", type=int, default=12)
    ap.add_argument("--only", default="", help="comma list of sources: lumbra,twic,lichess,pgnmentor,hand")
    ap.add_argument("--limit", type=int, default=None, help="games read per task (quick trial)")
    ap.add_argument("--max-ply", type=int, default=blend.MAX_PLY)
    ap.add_argument("--min-games", type=int, default=blend.MIN_GAMES)
    ap.add_argument("--smoothing", type=float, default=blend.SMOOTHING)
    args = ap.parse_args(argv)
    only = {s for s in args.only.split(",") if s} or None
    args.data.mkdir(exist_ok=True)

    if args.stage == "unpack":
        unpack(args.downloads)
        return 0
    if args.stage in ("extract", "all"):
        extract.extract(args.downloads, args.data, args.workers, args.limit, only)
    if args.stage in ("book", "all"):
        blend.build_book(args.data, args.workers, args.max_ply, args.min_games, args.smoothing)
    if args.stage in ("style", "all"):
        style.build_style(args.data, args.workers)
    if args.stage in ("report", "all"):
        report.build_report(args.data)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
