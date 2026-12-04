"""Addendum S5: write reports/human-tells.md from the presets' test-report runs and their human baselines.

    python tools/human_tells.py --run default=RUN --run beginner=RUN --run strong=RUN \
        --before default=RUN ... --maia default=RUN ... [--region reports/human-tells-region-baseline.json]

RUN is a folder under reports/runs (or a full path). --run is the run with Addendum S, --before the last run without
it, --maia the Maia-against-Maia baseline (tools/maia_baseline.py). The region file is tools/region_resign_baseline.py's.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))

from moodfish.report import tells  # noqa: E402

RUNS = REPO / "reports" / "runs"
ORDER = ("default", "beginner", "strong")


def load_run(name: str) -> tuple[str, dict, list[dict]]:
    p = Path(name)
    if not p.is_dir():
        p = RUNS / name
    results = json.loads((p / "results.json").read_text(encoding="utf-8"))
    moves = [json.loads(l) for l in (p / "moves.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]
    return p.name, results, moves


def pairs(items: list[str]) -> dict[str, str]:
    out = {}
    for it in items or []:
        k, _, v = it.partition("=")
        out[k] = v
    return out


def pct(x, digits=0) -> str:
    return "n/a" if x is None else f"{100 * x:.{digits}f}%"


def num(x, digits=1) -> str:
    return "n/a" if x is None else f"{x:.{digits}f}"


def lossless(results: dict, moves: list[dict], opp_kind=None) -> float | None:
    """The older runs' stand-in for top-1 agreement: own moves from move 10 with no loss by the judge."""
    keep = {g["index"] for g in results.get("games", []) if g.get("result") in ("win", "draw", "loss")
            and (opp_kind is None or g.get("opp_kind", "sf") == opp_kind)}
    xs = [m for m in moves if m.get("game") in keep and (m.get("number") or 0) >= tells.TOP1_FROM_MOVE
          and m.get("kind") != "only" and m.get("best_cp") is not None]
    return sum(1 for m in xs if (m.get("loss") or 0) == 0) / len(xs) if xs else None


def strength(results: dict) -> str:
    s = (results.get("metrics") or {}).get("strength_maia")
    return "n/a" if not s or s.get("est") is None else f"{s['est']:.0f}"


def section(preset: str, run, before, maia, region: dict | None) -> list[str]:
    rname, rres, rmoves = run
    f_all = tells.from_report(rres, rmoves)
    f_maia = tells.from_report(rres, rmoves, opp_kind="maia")
    b_all = tells.from_report(before[1], before[2]) if before else None
    for f in (f_all, f_maia, b_all):   # an older run has no judge's first choice: only the lossless row compares it
        if f and f["top1_how"] != "judge's first choice":
            f["top1_agreement"] = None
    m = maia[1]["baseline"] if maia else None
    reg = (region or {}).get("presets", {}).get(preset)
    aim = maia[1]["meta"]["aim"] if maia else None
    lines = [f"## {preset.capitalize()} (aim {aim or 'n/a'} on Maia's scale)", ""]
    lines.append(f"- Moodfish with Addendum S: `{rname}` ({f_all['games']} finished games; strength {strength(rres)} on Maia's scale)."
                 f" Against Maia opponents only: {f_maia['games']} games.")
    if before:
        lines.append(f"- Before S: `{before[0]}` ({b_all['games']} games; strength {strength(before[1])} on Maia's scale).")
    if maia:
        mm = maia[1]["meta"]
        lines.append(f"- Maia against Maia: `{maia[0]}`, Maia {mm['aim']} against Maia {', '.join(map(str, mm['maia_levels']))} "
                     f"({m['games']} games, the same opponents as the report's Maia games).")
    if reg:
        lines.append(f"- Region games: both players within {region['meta']['band']} of {reg['aim']} on their own ratings "
                     f"({reg['games']} games; {reg['mate_checked']} decisive ones checked for mate, {reg['judged']} judged). "
                     "Warning `rating_scale_mismatch`: those ratings are mostly FIDE, not Maia's scale.")
    lines += ["", "| Figure | Moodfish, all games | Moodfish vs Maia | Before S, all games | Human baseline |",
              "|---|---|---|---|---|"]

    def row(name, key, fmt, base, base_note=""):
        bv = fmt(b_all[key]) if b_all else "n/a"
        lines.append(f"| {name} | {fmt(f_all[key])} | {fmt(f_maia[key])} | {bv} | {base}{base_note} |")

    resign_base = f"{pct(reg['resign_share'])} (region games)" if reg else "n/a"
    row("Lost games resigned", "resign_share", pct, resign_base)
    row("Hopeless moves at the end of a lost game (win% 2 or less), mean", "hopeless_moves_mean", num,
        f"{num(reg['hopeless_moves_mean'])} (region games)" if reg else "n/a")
    row("...in resigned games", "hopeless_moves_resigned_mean", num,
        f"{num(reg['hopeless_moves_resigned_mean'])} (region, not mated)" if reg else "n/a")
    row("...in games lost by mate", "hopeless_moves_mated_mean", num,
        f"{num(reg['hopeless_moves_mated_mean'])} (region, mated)" if reg else "n/a")
    row("Draws", "draw_share", pct, f"{pct(m['draw_share'])} (Maia)" if m else "n/a",
        f"; region {pct(reg['draw_share'])}" if reg else "")
    row("Draws by repetition", "repetition_share", lambda x: pct(x, 1), f"{pct(m['repetition_share'], 1)} (Maia)" if m else "n/a")
    row("Misclicks per 1000 moves", "misclicks_per_1000", num, "none measured (Maia never misclicks; S3's setting is 1.5, x3 when quick)")
    row("Blind-spot fit in themed games", "themed_fit_share", pct, "n/a")
    row("Blind-spot fit by chance in unthemed games", "unthemed_chance_fit_share", pct, "n/a")
    row("Stockfish top-1 agreement (judge's first choice, from move 10)", "top1_agreement", pct,
        f"{pct(m['top1_agreement'])} (Maia)" if m else "n/a")
    # The older run has no judge's first choice; the lossless share is comparable across all runs.
    lb = lossless(before[1], before[2]) if before else None
    lm = None
    if maia:
        games = maia[1]["games"]
        lm = lossless({"games": games}, maia[2])
    lines.append(f"| Lossless moves (top-1 stand-in for older runs, from move 10) | {pct(lossless(rres, rmoves))} | "
                 f"{pct(lossless(rres, rmoves, 'maia'))} | {pct(lb)} | {pct(lm)} (Maia) |")
    row("Eval curve: mean win% change between own moves (lower is smoother)", "curve_mean_step", num,
        f"{num(m['curve_mean_step'])} (Maia)" if m else "n/a")
    row("Eval curve: steps that swing more than 20 points", "curve_swing_share", lambda x: pct(x, 1),
        f"{pct(m['curve_swing_share'], 1)} (Maia)" if m else "n/a")
    lines += ["", f"Counts: {f_all['resigned']} resignations in {f_all['losses']} losses; {f_all['misclicks']} misclicks in "
              f"{f_all['own_moves']} moves (at most {f_all['misclicks_max_per_game']} in a game); {f_all['themed_games']} themed and "
              f"{f_all['unthemed_games']} unthemed games, with {f_all['themed_blunders']} and {f_all['unthemed_blunders']} blunders "
              f"and slips; the judge gave Moodfish at most {num(f_all['resign_judge_win_pct_max'])}% to win where it resigned.", ""]
    return lines


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--run", action="append", required=True)
    ap.add_argument("--before", action="append")
    ap.add_argument("--maia", action="append")
    ap.add_argument("--region", default=str(REPO / "reports" / "human-tells-region-baseline.json"))
    ap.add_argument("--out", default=str(REPO / "reports" / "human-tells.md"))
    args = ap.parse_args(argv)
    runs, befores, maias = pairs(args.run), pairs(args.before), pairs(args.maia)
    region = json.loads(Path(args.region).read_text(encoding="utf-8")) if Path(args.region).exists() else None
    lines = ["# Human tells (Addendum S5)", "",
             "Rating scales: the presets' aims, Moodfish's strength and the Maia baseline use Maia's (Lichess) scale. The "
             "region games use their own ratings, mostly FIDE over the board: `rating_scale_mismatch` for the resign figures.", "",
             "How each figure is measured (moodfish/report/tells.py): the judge is Stockfish at depth 12, re-judged at depth 20 "
             "for moves that lose 100 cp or more, as in the test report. Win% is Lichess's formula, which caps the score at "
             "+-10 pawns, so \"win% 2 or less\" is read as the floor: 10 pawns or more down, or mated. Resigned games in the "
             "region games are those decisive games that didn't end in mate (losses on time are not recorded apart). "
             "Agreement and the eval curve count the measured side's own moves; agreement from move 10 on.", ""]
    for preset in ORDER:
        if preset not in runs:
            continue
        run = load_run(runs[preset])
        before = load_run(befores[preset]) if preset in befores else None
        maia = load_run(maias[preset]) if preset in maias else None
        lines += section(preset, run, before, maia, region)
    Path(args.out).write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"Wrote {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
