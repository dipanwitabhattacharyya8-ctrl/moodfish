"""Write an engine-only copy of the blended opening book: every position keeps `games` and `moves`, the per-region
`regions` counts (read only by the corpus report) are dropped. Same Book format, so the engine reads it unchanged.

    python tools/slim_book.py data/blend_book.json [data/blend_book.engine.json]

Faster start for Next Move (design note 2026-12-11-design-a11-book, option 1). This tool only writes a new file;
it changes no shipped data and no config. M7c measures the real book and decides whether to use it.
"""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path

ENGINE_KEYS = ("games", "moves")   # all that moodfish.book.Book reads from a position


def slim(book: dict, source: str = "") -> dict:
    """The engine-only book: header fields kept, each position cut to `games` and `moves`."""
    if book.get("format") != 1:
        raise ValueError(f"unsupported book format {book.get('format')!r}")
    out = {k: v for k, v in book.items() if k != "positions"}
    out["engine_only"] = True
    if source:
        out["slimmed_from"] = source
    out["positions"] = {epd: {k: node[k] for k in ENGINE_KEYS if k in node} for epd, node in book["positions"].items()}
    return out


def default_output(src: Path) -> Path:
    return src.with_name(src.stem + ".engine" + src.suffix)


def main(argv=None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    if not argv or len(argv) > 2 or argv[0] in ("-h", "--help"):
        print(__doc__.strip(), file=sys.stderr)
        return 2
    src = Path(argv[0])
    dst = Path(argv[1]) if len(argv) == 2 else default_output(src)
    if dst.resolve() == src.resolve():
        print("slim_book: the output would overwrite the full book; give another path", file=sys.stderr)
        return 2
    t = time.perf_counter()
    try:
        with open(src, encoding="utf-8") as f:
            book = json.load(f)
        out = slim(book, source=src.name)
    except (OSError, ValueError) as e:
        print(f"slim_book: {src}: {e}", file=sys.stderr)
        return 2
    tmp = dst.with_name(dst.name + ".tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(out, f, separators=(",", ":"))
    tmp.replace(dst)
    a, b = src.stat().st_size, dst.stat().st_size
    print(f"{dst}: {len(out['positions']):,} positions, {b / 1e6:.1f} MB ({100 * b / a:.0f}% of {a / 1e6:.1f} MB), "
          f"{time.perf_counter() - t:.1f} s")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
