"""R55's measuring tool: from Moodfish's decision log (its LogFile), how often and by how much a move's real time
ran past its planned think time, by kind of move (book, normal, blunder, slip, mate_miss, fallback, ...).

    python tools/think_overrun.py moodfish.jsonl [more.jsonl ...] [--by kind] [--tolerance-ms 100] [--json out.json]

The log does not record the real time a move took, so it is read from the clock. Each timed move logs the clock
it started with (`clock_before_ms`) and the clock it planned to leave (`clock_remaining_ms` = before - think_ms +
increment). The clock at Moodfish's next move in the same game is what it really left, so

    overrun_ms = clock_remaining_ms(this move) - clock_before_ms(next own move)

Positive = the move took longer than planned. This includes the GUI's own lag (sending `go`, reading `bestmove`),
which `move_overhead_ms` normally covers, so a small spread around 0 is expected; --tolerance-ms sets what counts
as running past. The last move of each game, untimed moves, and moves whose next own move is missing from the log
are skipped. Run it on the PC with SimulateTime off (M7c); with SimulateTime on, nothing waits and the clock shows
only search time.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import chess


def quantile(xs: list[float], q: float) -> float:
    xs = sorted(xs)
    pos = q * (len(xs) - 1)
    lo = int(pos)
    hi = min(lo + 1, len(xs) - 1)
    return xs[lo] + (xs[hi] - xs[lo]) * (pos - lo)


def read_log(paths: list[Path]) -> list[dict]:
    """Move records (with a FEN and a move), in file order. Lines that are not JSON objects are skipped."""
    out = []
    for path in paths:
        with open(path, encoding="utf-8-sig") as f:
            for line in f:
                try:
                    rec = json.loads(line)
                except ValueError:
                    continue
                if isinstance(rec, dict) and "fen" in rec and "move" in rec:
                    rec["_file"] = str(path)
                    out.append(rec)
    return out


def _ply(fen: str) -> int | None:
    try:
        return chess.Board(fen).ply()
    except ValueError:
        return None


def _game_key(rec: dict) -> tuple:
    return rec.get("_file"), rec.get("session_index"), rec.get("game_in_session"), rec.get("game")


def overruns(records: list[dict]) -> list[dict]:
    """One row per measurable move: its group fields, planned think_ms and overrun_ms."""
    rows = []
    for rec, nxt in zip(records, records[1:]):
        if _game_key(rec) != _game_key(nxt):
            continue
        plan, left, after = rec.get("think_ms"), rec.get("clock_remaining_ms"), nxt.get("clock_before_ms")
        if plan is None or left is None or after is None:
            continue
        a, b = _ply(rec["fen"]), _ply(nxt["fen"])
        if a is None or b is None or b != a + 2:   # the next own move must follow this one directly
            continue
        rows.append({**{k: v for k, v in rec.items() if not k.startswith("_")},
                     "think_ms": plan, "overrun_ms": left - after})
    return rows


def summarise(rows: list[dict], by: str = "kind", tolerance_ms: float = 100.0) -> dict:
    groups: dict[str, list[dict]] = {}
    for r in rows:
        groups.setdefault(str(r.get(by)), []).append(r)
    groups = dict(sorted(groups.items(), key=lambda kv: (-len(kv[1]), kv[0])))

    def stats(rs: list[dict]) -> dict:
        over = [r["overrun_ms"] for r in rs]
        late = [o for o in over if o > tolerance_ms]
        ratio = [(r["think_ms"] + r["overrun_ms"]) / r["think_ms"] for r in rs if r["think_ms"] > 0]
        return {"moves": len(rs), "over": len(late), "over_share": round(len(late) / len(rs), 3),
                "median_ms": round(quantile(over, 0.5)), "p90_ms": round(quantile(over, 0.9)),
                "max_ms": round(max(over)), "mean_over_ms": round(sum(late) / len(late)) if late else 0,
                "p90_ratio": round(quantile(ratio, 0.9), 2) if ratio else None,
                "max_ratio": round(max(ratio), 2) if ratio else None}

    return {"by": by, "tolerance_ms": tolerance_ms, "moves": len(rows),
            "all": stats(rows) if rows else None, "groups": {k: stats(v) for k, v in groups.items()}}


def table(s: dict) -> str:
    if not s["moves"]:
        return "No measurable moves: the log needs timed games (clock_before_ms) with consecutive own moves."
    head = (f"Moves past their planned think time by more than {s['tolerance_ms']:.0f} ms, by {s['by']} "
            f"({s['moves']} timed moves)")
    lines = [head, "", f"{s['by']:<14} {'moves':>6} {'over':>5} {'share':>6} {'median':>7} {'p90':>7} {'max':>7} "
             f"{'mean over':>9} {'p90 x':>6} {'max x':>6}"]

    def line(name, g):
        return (f"{name:<14} {g['moves']:>6} {g['over']:>5} {100 * g['over_share']:>5.1f}% {g['median_ms']:>7} "
                f"{g['p90_ms']:>7} {g['max_ms']:>7} {g['mean_over_ms']:>9} {g['p90_ratio'] or '-':>6} "
                f"{g['max_ratio'] or '-':>6}")
    for name, g in s["groups"].items():
        lines.append(line(name, g))
    lines.append(line("all", s["all"]))
    lines += ["", "ms columns: real time minus planned think time (from the clock). x: real time as a multiple of the plan."]
    return "\n".join(lines)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.strip().splitlines()[0])
    ap.add_argument("logs", type=Path, nargs="+")
    ap.add_argument("--by", default="kind", help="log field to group by (default kind; e.g. think_cell, phase)")
    ap.add_argument("--tolerance-ms", type=float, default=100.0)
    ap.add_argument("--json", type=Path, default=None, help="also write the summary as JSON here")
    args = ap.parse_args(argv)
    try:
        records = read_log(args.logs)
    except (OSError, UnicodeDecodeError) as e:
        print(f"think_overrun: {e}", file=sys.stderr)
        return 2
    s = summarise(overruns(records), args.by, args.tolerance_ms)
    print(table(s))
    if args.json:
        args.json.write_text(json.dumps(s, indent=1), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
