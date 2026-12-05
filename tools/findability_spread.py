"""R6's report: how the review key moments spread across the three findability bands (most / some / few players
at this level find a good move), from a folder of review JSON files (e.g. a review_samples.py run).

    python tools/findability_spread.py <review folder> [<review folder> ...] [--md out.md]
"""

from __future__ import annotations

import argparse
import json
from collections import Counter
from pathlib import Path

BANDS = ("most", "some", "few", "unknown")


def spread(folder: Path) -> dict:
    total, by_colour, by_class, n_reviews = Counter(), {}, {}, 0
    files = sorted(p for p in folder.rglob("*.json") if p.name not in ("summary.json", "narrator_stats.json"))
    for p in files:
        rv = json.loads(p.read_text(encoding="utf-8"))
        if "key_moments" not in rv:
            continue
        n_reviews += 1
        for colour, plies in rv["key_moments"].items():
            for ply in plies:
                m = rv["moves"][ply]
                b = m["find"]["band"] if m.get("find") else "unknown"
                total[b] += 1
                by_colour.setdefault(colour, Counter())[b] += 1
                by_class.setdefault(m.get("class") or "none", Counter())[b] += 1
    n = sum(total.values())
    return {"folder": str(folder), "reviews": n_reviews, "key_moments": n,
            "bands": {b: total[b] for b in BANDS},
            "share": {b: round(total[b] / n, 3) if n else None for b in BANDS},
            "by_class": {c: {b: v[b] for b in BANDS} for c, v in sorted(by_class.items())}}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("folders", nargs="+", type=Path)
    ap.add_argument("--md", type=Path)
    args = ap.parse_args()
    rows = [spread(f) for f in args.folders]
    print(json.dumps(rows, indent=1))
    if args.md:
        lines = ["| Reviews | Key moments | Most find a good move (50%+) | Some do (20-50%) | Few do (under 20%) | No figure |",
                 "|---|---|---|---|---|---|"]
        for r in rows:
            cells = " | ".join(f"{r['bands'][b]} ({100 * r['share'][b]:.0f}%)" for b in BANDS)
            lines.append(f"| `{Path(r['folder']).name}` ({r['reviews']}) | {r['key_moments']} | {cells} |")
        args.md.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
