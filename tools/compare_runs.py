"""Compare pairs of test-report runs (results.json) side by side, as a Markdown page.

    python tools/compare_runs.py --title "..." --before-name "First Q runs" --after-name "Q revised" \
        --out reports/x.md default=RUN_A,RUN_B beginner=RUN_C,RUN_D ...

Each pair is preset=before_folder,after_folder (folders under reports/runs, or full paths).
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

RUNS = Path(__file__).resolve().parent.parent / "reports" / "runs"


def load(name: str) -> tuple[str, dict]:
    p = Path(name)
    if not p.is_dir():
        p = RUNS / name
    return p.name, json.loads((p / "results.json").read_text(encoding="utf-8"))


def strength(s: dict | None) -> str:
    if not s or s.get("est") is None:
        return "n/a"
    return f"{s['est']:.0f} ({s['lo']:.0f} to {s['hi']:.0f})"


def pct(x) -> str:
    return "n/a" if x is None else f"{x:.1%}"


def rows(r: dict) -> dict[str, str]:
    m = r["metrics"]
    rt = m.get("rt", {})
    z = rt.get("zeitnot", {})
    ph = m["phase_all"]
    v = r["verdict"]
    mates = m.get("mates", {})
    ratio = (z["blunder_rate"] / z["average_rate"]) if z.get("blunder_rate") is not None and z.get("average_rate") else None
    clock = rt.get("clock", {})
    end = (clock["mean_end_ms"] / clock["setting"]["initial_ms"]) if clock.get("mean_end_ms") and clock.get("setting") else None
    return {
        "Strength, Maia's scale": strength(m.get("strength_maia")),
        "Strength, Stockfish's scale": strength(m.get("strength")),
        "Per-game blunders": str(m["blunders_total"]),
        "Games with a per-game blunder (F3)": pct(1 - m["observed_clean"] / m["completed"]),
        "Time-trouble moves that blunder or slip, vs an average move (Q1 aims at 1.8x)":
            "n/a" if ratio is None else f"{ratio:.1f}x ({z['blunder_rate']:.1%} vs {z['average_rate']:.1%}, {z['moves']} moves)",
        "Slips played (rolls fired; slips after a carry-over)":
            f"{z.get('slips', 0)} ({z.get('slip_rolls_fired', 0)}; {z['slips_carried_over'] if 'slips_carried_over' in z else 'n/a'})",
        "Deliberate mate misses that let the opponent mate (F1)": str(mates.get("unsafe", "n/a")),
        "Deliberate mate misses (turned down by the deeper check)":
            f"{mates.get('deliberate', 'n/a')} ({mates['deep_rejected'] if 'deep_rejected' in mates else 'n/a'})",
        "Mate misses blocked (the mate was played)": str(sum((mates.get("blocked") or {}).values())),
        "Loss per move, opening / middlegame / endgame (cp)":
            " / ".join(f"{ph[p]['mean']:.0f}" for p in ("opening", "middlegame", "endgame")),
        "Ordinary big mistakes (150+ cp)": pct(m["unplanned"]["big_share"]),
        "Clock left at the end": pct(end),
        "Average game length (plies)": f"{m['plies_avg']:.0f}",
        "Run time (min)": f"{r['meta']['duration_s'] / 60:.1f}",
        "Verdict (pass / warn / fail / n.a.)": f"{v['pass']} / {v['warn']} / {v['fail']} / {v['na']}",
    }


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--title", required=True)
    ap.add_argument("--intro", default="")
    ap.add_argument("--before-name", default="Before")
    ap.add_argument("--after-name", default="After")
    ap.add_argument("--out", required=True)
    ap.add_argument("pairs", nargs="+")
    a = ap.parse_args()
    out = [f"# {a.title}", ""]
    if a.intro:
        out += [a.intro, ""]
    for pair in a.pairs:
        preset, runs = pair.split("=", 1)
        bname, before = load(runs.split(",")[0])
        aname, after = load(runs.split(",")[1])
        rb, ra = rows(before), rows(after)
        out += [f"### {preset}", "", f"Before: `{bname}`; after: `{aname}`", "",
                f"| Measure | {a.before_name} | {a.after_name} |", "|---|---|---|"]
        out += [f"| {k} | {rb[k]} | {ra[k]} |" for k in ra]
        out += ["", "Marks:", ""]
        prev = {c["id"]: c for c in before["checks"]}
        for c in after["checks"]:
            p = prev.get(c["id"])
            was = p["status"] if p else "new"
            changed = " **(changed)**" if was != c["status"] else ""
            out.append(f"- {c['title']}: {was} -> {c['status']}{changed}. {c['headline']}")
        out.append("")
    Path(a.out).write_text("\n".join(out), encoding="utf-8")
    print(f"wrote {a.out}")


if __name__ == "__main__":
    main()
