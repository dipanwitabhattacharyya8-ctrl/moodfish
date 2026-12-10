"""Addendum S5 with W3-W4: write reports/human-tells.md from the presets' test-report runs and their human baselines.

    python tools/human_tells.py --run default=RUN --run beginner=RUN --run strong=RUN \
        [--before default=RUN ...] [--maia default=RUN ...] [--lichess reports/human-baseline.json] [--region reports/human-tells-region-baseline.json]

RUN is a folder under reports/runs (or a full path). --run is the run (or pooled run), --before an earlier run,
--maia the Maia-against-Maia baseline (tools/maia_baseline.py), --lichess the Lichess baseline (tools/lichess_baseline.py),
and --region tools/region_resign_baseline.py's file.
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
    moves_path = p / "moves.jsonl"
    moves = [json.loads(l) for l in moves_path.read_text(encoding="utf-8").splitlines() if l.strip()] if moves_path.exists() else []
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


def _tells_from_run(rres: dict, rmoves: list[dict], opp_kind: str | None = None) -> dict:
    if opp_kind is None and not rmoves and (rres.get("metrics") or {}).get("tells"):
        return rres["metrics"]["tells"]
    return tells.from_report(rres, rmoves, opp_kind=opp_kind)


def section(preset: str, run, before, maia, region: dict | None, lichess: dict | None = None) -> list[str]:
    rname, rres, rmoves = run
    f_all = _tells_from_run(rres, rmoves)
    f_maia = _tells_from_run(rres, rmoves, opp_kind="maia")
    b_all = _tells_from_run(before[1], before[2]) if before else None
    for f in (f_all, f_maia, b_all):   # an older run has no judge's first choice: only the lossless row compares it
        if f and f["top1_how"] != "judge's first choice":
            f["top1_agreement"] = None
    m = maia[1]["baseline"] if maia else None
    reg = (region or {}).get("presets", {}).get(preset)
    lich = (lichess or {}).get("presets", {}).get(preset)
    aim = (lich or {}).get("aim") or (maia[1]["meta"]["aim"] if maia else None) or (reg or {}).get("aim")
    lines = [f"## {preset.capitalize()} (aim {aim or 'n/a'} on Maia's scale)", ""]
    lines.append(f"- Moodfish: `{rname}` ({f_all['games']} finished games; strength {strength(rres)} on Maia's scale)."
                 f" Against Maia opponents only: {f_maia['games']} games.")
    if before:
        lines.append(f"- Before S: `{before[0]}` ({b_all['games']} games; strength {strength(before[1])} on Maia's scale).")
    if lich:
        jl = lich.get("judged_losses") or {}
        jz = lich.get("judged_zeitnot") or {}
        lines.append(f"- Lichess ({lich.get('tc', '10+0')}): {lich['sides']:,} game sides within ±100 of {lich['aim']} "
                     f"(opponent ±200); {jl.get('sample_n', 0)} lost games and {jz.get('sides_judged', 0)} sides judged.")
    if maia:
        mm = maia[1]["meta"]
        lines.append(f"- Maia against Maia: `{maia[0]}`, Maia {mm['aim']} against Maia {', '.join(map(str, mm['maia_levels']))} "
                     f"({m['games']} games, the same opponents as the report's Maia games).")
    if reg:
        lines.append(f"- Region games: both players within {region['meta']['band']} of {reg['aim']} on their own ratings "
                     f"({reg['games']} games; {reg['mate_checked']} decisive ones checked for mate, {reg['judged']} judged). "
                     "Warning `rating_scale_mismatch`: those ratings are mostly FIDE, not Maia's scale.")

    lines += ["", "| Figure | Moodfish, all games | Moodfish vs Maia | Before S, all games | Lichess (10+0) | Maia baseline | Region games |",
              "|---|---|---|---|---|---|---|"]

    def row(name, all_v, maia_v, bef_v, lich_v, maia_b, reg_v):
        lines.append(f"| {name} | {all_v} | {maia_v} | {bef_v} | {lich_v} | {maia_b} | {reg_v} |")

    def rrow(name, key, fmt, lich_v="n/a", maia_b="n/a", reg_v="n/a"):
        bv = fmt(b_all.get(key)) if b_all else "n/a"
        row(name, fmt(f_all.get(key)), fmt(f_maia.get(key)), bv, lich_v, maia_b, reg_v)

    jl = (lich or {}).get("judged_losses") or {}
    jz = (lich or {}).get("judged_zeitnot") or {}
    rt = (rres.get("metrics") or {}).get("rt") or {}
    clk = rt.get("clock") or {}
    zt_j = (rt.get("zeitnot") or {}).get("judged_150") or {}
    lt10 = rt.get("think_over_10pct") or {}

    rrow("Lost games resigned (non-time losses, W4)", "resign_share_not_time", lambda x: pct(x, 1),
         pct(lich["resign_share_not_time"], 1) if lich else "n/a",
         "n/a (never resigns)",
         f"{pct(reg['resign_share'], 1)} (incl. time)" if reg else "n/a")
    rrow("Lost games resigned (all losses)", "resign_share", lambda x: pct(x, 1),
         pct(lich["resign_share_all_losses"], 1) if lich else "n/a",
         "n/a",
         pct(reg["resign_share"], 1) if reg else "n/a")
    rrow("Premature resigns (judge >= 10% win, W4)", "resign_10pct_share", lambda x: pct(x, 1),
         pct(jl.get("resign_10pct_share"), 1) if jl else "n/a")
    rrow("Losses on time (of losses)", "time_loss_share", lambda x: pct(x, 1),
         pct(lich["time_loss_share_of_losses"], 1) if lich else "n/a")
    rrow("Hopeless moves at the end of a lost game (win% 2 or less), mean", "hopeless_moves_mean", lambda x: num(x, 2),
         num(jl.get("hopeless_moves_mean"), 2) if jl else "n/a", "n/a",
         num(reg["hopeless_moves_mean"], 2) if reg else "n/a")
    rrow("...in resigned games", "hopeless_moves_resigned_mean", lambda x: num(x, 2),
         num(jl.get("hopeless_moves_resigned_mean"), 2) if jl else "n/a", "n/a",
         num(reg["hopeless_moves_resigned_mean"], 2) if reg else "n/a")
    rrow("...in games lost by mate", "hopeless_moves_mated_mean", lambda x: num(x, 2),
         num(jl.get("hopeless_moves_mated_mean"), 2) if jl else "n/a", "n/a",
         num(reg["hopeless_moves_mated_mean"], 2) if reg else "n/a")
    rrow("Draws (as played)", "draw_share", lambda x: pct(x, 1),
         pct(lich["draw_share"], 1) if lich else "n/a",
         pct(m["draw_share"], 1) if m else "n/a",
         pct(reg["draw_share"], 1) if reg else "n/a")
    row("Draws vs Maia with S1 opponent resigning (W4)", "n/a", pct(f_maia.get("maia_draw_share_adj"), 1), "n/a",
        pct(lich["draw_share"], 1) if lich else "n/a", pct(m["draw_share"], 1) if m else "n/a", "n/a")
    lich_rep = (lich["draws_by_kind"]["repetition"] / lich["sides"]) if lich and lich["sides"] else None
    rrow("Draws by repetition", "repetition_share", lambda x: pct(x, 1),
         pct(lich_rep, 1) if lich else "n/a",
         pct(m["repetition_share"], 1) if m else "n/a", "n/a")
    rrow("Misclicks per 1000 moves", "misclicks_per_1000", num, "n/a", "none (never misclicks)", "n/a")
    rrow("Blind-spot fit in themed games", "themed_fit_share", pct)
    rrow("Blind-spot fit by chance in unthemed games", "unthemed_chance_fit_share", pct)
    rrow("Stockfish top-1 agreement (judge's first choice, from move 10)", "top1_agreement", pct,
         "n/a", pct(m["top1_agreement"]) if m else "n/a", "n/a")

    lb = lossless(before[1], before[2]) if before and before[2] else None
    lm = lossless({"games": maia[1]["games"]}, maia[2]) if maia and maia[2] else None
    row("Lossless moves (top-1 stand-in for older runs, from move 10)",
        pct(lossless(rres, rmoves)) if rmoves else "n/a",
        pct(lossless(rres, rmoves, "maia")) if rmoves else "n/a",
        pct(lb), "n/a", pct(lm), "n/a")
    rrow("Eval curve: mean win% change between own moves (lower is smoother)", "curve_mean_step", num,
         "n/a", num(m["curve_mean_step"]) if m else "n/a", "n/a")
    rrow("Eval curve: steps that swing more than 20 points", "curve_swing_share", lambda x: pct(x, 1),
         "n/a", pct(m["curve_swing_share"], 1) if m else "n/a", "n/a")

    # W4 judged time-trouble 150+ cp rate, clock left, and thinks > 10%
    def _zt_str(j150):
        if not j150 or j150.get("ratio") is None:
            return "n/a"
        return f"{j150['ratio']:.2f}x ({pct(j150['zeitnot']['big_150_rate'], 1)} vs {pct(j150['other']['big_150_rate'], 1)})"

    row("Time trouble 150+ cp loss rate (zeitnot vs other, W4)", _zt_str(zt_j), "n/a", "n/a",
        _zt_str(jz), "n/a", "n/a")
    clk_raw = pct(clk.get("fraction"), 1)
    clk_rew = pct(clk.get("reweighted_fraction"), 1)
    clk_str = f"{clk_rew} (raw {clk_raw})" if clk.get("reweighted_fraction") is not None else clk_raw
    row("Clock left at the end (length-reweighted / raw, W4)", clk_str, "n/a", "n/a",
        pct(((lich or {}).get("clock_left") or {}).get("overall", {}).get("mean"), 1), "n/a", "n/a")
    lt_raw = pct(lt10.get("share"), 1)
    lt_rew = pct(lt10.get("reweighted_share"), 1)
    lt_str = f"{lt_rew} (raw {lt_raw})" if lt10.get("reweighted_share") is not None else lt_raw
    row("Game sides with a think over 10% of start (length-reweighted / raw, X2-X3)", lt_str, "n/a", "n/a",
        pct(((lich or {}).get("thinks") or {}).get("side_over_10pct_share"), 1), "n/a", "n/a")

    lines += ["", f"Counts: {f_all['resigned']} resignations in {f_all['losses']} losses ({f_all.get('time_losses', 0)} on time); "
              f"{f_all['misclicks']} misclicks in {f_all['own_moves']} moves (at most {f_all['misclicks_max_per_game']} in a game); "
              f"{f_all['themed_games']} themed and {f_all['unthemed_games']} unthemed games, with {f_all['themed_blunders']} and "
              f"{f_all['unthemed_blunders']} blunders and slips; premature resignations (>=10% win): "
              f"{f_all.get('resign_10pct_count', 0)}/{f_all.get('resign_evals', 0)} (max {num(f_all['resign_judge_win_pct_max'])}%).", ""]
    return lines


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--run", action="append", required=True)
    ap.add_argument("--before", action="append")
    ap.add_argument("--maia", action="append")
    ap.add_argument("--lichess", default=str(REPO / "reports" / "human-baseline.json"))
    ap.add_argument("--region", default=str(REPO / "reports" / "human-tells-region-baseline.json"))
    ap.add_argument("--out", default=str(REPO / "reports" / "human-tells.md"))
    args = ap.parse_args(argv)
    runs, befores, maias = pairs(args.run), pairs(args.before), pairs(args.maia)
    lichess = json.loads(Path(args.lichess).read_text(encoding="utf-8")) if Path(args.lichess).exists() else None
    region = json.loads(Path(args.region).read_text(encoding="utf-8")) if Path(args.region).exists() else None
    lines = ["# Human tells (Addendum S5, W3-W4)", "",
             "Rating scales: the presets' aims, Moodfish's strength, the Lichess baseline and the Maia baseline all use Lichess/Maia's scale. "
             "Region games use their own ratings, mostly FIDE over the board: `rating_scale_mismatch`.", "",
             "How each figure is measured (moodfish/report/tells.py): the judge is Stockfish at depth 12, re-judged at depth 20 "
             "for moves that lose 100 cp or more, as in the test report. Win% is Lichess's formula, which caps the score at "
             "+-10 pawns, so \"win% 2 or less\" is read as the floor: 10 pawns or more down, or mated. Per W4, resign share is "
             "over lost games not lost on time, and draws against Maia are shown both as played and with the opponent resigning by S1's rule (0.85 per triggered game).", ""]
    for preset in ORDER:
        if preset not in runs:
            continue
        run = load_run(runs[preset])
        before = load_run(befores[preset]) if preset in befores else None
        maia = load_run(maias[preset]) if preset in maias else None
        lines += section(preset, run, before, maia, region, lichess)
    Path(args.out).write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"Wrote {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
