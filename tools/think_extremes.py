"""Addendum U1's check: each report run's longest and 99th-percentile think, and its long thinks as a share of the
clock left, so runs with and without the think-time cap can be compared.

    python tools/think_extremes.py <run folder> [<run folder> ...] [--md out.md]
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path


def quantile(xs: list[float], q: float) -> float:
    xs = sorted(xs)
    pos = q * (len(xs) - 1)
    lo = int(pos)
    hi = min(lo + 1, len(xs) - 1)
    return xs[lo] + (xs[hi] - xs[lo]) * (pos - lo)


def extremes(run: Path) -> dict:
    thinks, shares, longest = [], [], None
    with open(run / "moves.jsonl", encoding="utf-8") as f:
        for line in f:
            r = json.loads(line)
            ms, before = r.get("think_ms"), r.get("clock_before_ms")
            if ms is None or not before:
                continue
            thinks.append(ms / 1000)
            shares.append(ms / before)
            if longest is None or ms > longest["think_ms"]:
                longest = {"think_ms": ms, "clock_before_ms": before, "game": r["game"], "ply": r["ply"],
                           "cell": r.get("think_cell"), "long_think": r.get("long_think_fired")}
    return {"run": run.name, "moves": len(thinks), "longest_s": round(max(thinks), 1),
            "longest_share": round(longest["think_ms"] / longest["clock_before_ms"], 3), "longest": longest,
            "p99_s": round(quantile(thinks, 0.99), 1), "p999_s": round(quantile(thinks, 0.999), 1),
            "mean_s": round(sum(thinks) / len(thinks), 2), "max_share": round(max(shares), 3),
            "p99_share": round(quantile(shares, 0.99), 3), "over_60s": sum(t > 60 for t in thinks),
            "over_90s": sum(t > 90 for t in thinks)}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("runs", nargs="+", type=Path)
    ap.add_argument("--md", type=Path)
    args = ap.parse_args()
    rows = [extremes(r) for r in args.runs]
    print(json.dumps(rows, indent=1))
    if args.md:
        lines = ["| Run | Moves | Mean (s) | 99th pct (s) | 99.9th pct (s) | Longest (s) | Longest, share of clock left |"
                 " Thinks over 60 s / 90 s |", "|---|---|---|---|---|---|---|---|"]
        for r in rows:
            lines.append(f"| `{r['run']}` | {r['moves']} | {r['mean_s']} | {r['p99_s']} | {r['p999_s']} | {r['longest_s']} | "
                         f"{100 * r['longest_share']:.0f}% | {r['over_60s']} / {r['over_90s']} |")
        args.md.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
