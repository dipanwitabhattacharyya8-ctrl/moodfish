"""I2: does Maia's rating knob do anything? Fixed positions, Maia at several ratings.

For each rating it reports how far its move distribution is from the next rating's (total variation distance,
how often the most likely move changes) and the Stockfish loss of Maia's top 5 moves weighted by probability
(judged at depth 12). If neighbouring ratings barely differ, rating cannot be the main lever for strength.

    python tools\\maia_rating_probe.py reports\\runs\\<run> [more runs] --positions 1000 --out reports\\i2-maia-rating-probe.md
"""

from __future__ import annotations

import argparse
import json
import random
import sys
from multiprocessing import Pool
from pathlib import Path

import chess
import chess.engine

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from moodfish.config import load_config  # noqa: E402
from moodfish.grader import find_stockfish  # noqa: E402
from moodfish.maia import start_maia  # noqa: E402

RATINGS = [1100, 1500, 1600, 1700, 1800, 1900, 2300]
TOP = 5
DEPTH = 12
_state: dict = {}


def _init(ratings: list) -> None:
    # R9: these engines are never closed here. The Pool's `with` block ends by terminating its workers, so no
    # clean-up code would run; Stockfish and the Maia sidecar both quit when their input closes with the worker.
    _state["ratings"] = list(ratings)
    cfg = load_config(Path(__file__).resolve().parent.parent / "config.toml")
    _state["maia"] = start_maia(cfg)
    _state["sf"] = chess.engine.SimpleEngine.popen_uci(str(find_stockfish(None)))
    _state["sf"].configure({"Threads": 1, "Hash": 64})


def _one(fen: str) -> dict:
    board = chess.Board(fen)
    ratings = _state["ratings"]
    probs = {r: _state["maia"].probabilities(board, r, r) for r in ratings}
    top = {r: sorted(p, key=lambda m: -p[m])[:TOP] for r, p in probs.items()}
    wanted = sorted({m for moves in top.values() for m in moves}, key=lambda m: m.uci())
    best_info = _state["sf"].analyse(board, chess.engine.Limit(depth=DEPTH))
    cap = lambda s: max(-1000, min(1000, s.pov(board.turn).score(mate_score=100_000)))
    best = cap(best_info["score"])
    infos = _state["sf"].analyse(board, chess.engine.Limit(depth=DEPTH), multipv=len(wanted), root_moves=wanted)
    loss = {i["pv"][0]: max(0, best - cap(i["score"])) for i in infos if i.get("pv")}
    legal = list(board.legal_moves)
    out = {"legal": len(legal), "ratings": {}}
    for r in ratings:
        p = probs[r]
        mass = sum(p[m] for m in top[r])
        out["ratings"][r] = {
            "top": top[r][0].uci(),
            "probs": {m.uci(): p[m] for m in legal},
            "exp_loss": sum(p[m] * loss.get(m, 0) for m in top[r]) / mass if mass else 0.0,
            "big": sum(p[m] for m in top[r] if loss.get(m, 0) >= 100) / mass if mass else 0.0,
            "huge": sum(p[m] for m in top[r] if loss.get(m, 0) >= 150) / mass if mass else 0.0,
            "top_p": p[top[r][0]],
        }
    return out


def tv(a: dict, b: dict) -> float:
    return 0.5 * sum(abs(a.get(k, 0.0) - b.get(k, 0.0)) for k in set(a) | set(b))


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("runs", nargs="+")
    ap.add_argument("--positions", type=int, default=1000)
    ap.add_argument("--workers", type=int, default=8)
    ap.add_argument("--seed", type=int, default=7)
    ap.add_argument("--out", default="")
    ap.add_argument("--ratings", default="", help="comma separated ratings to probe (L2 adds 700 and 900 below I2's list)")
    args = ap.parse_args()
    if args.ratings:
        RATINGS[:] = sorted(int(x) for x in args.ratings.split(","))

    fens = []
    for run in args.runs:
        with open(Path(run) / "moves.jsonl", encoding="utf-8") as f:
            for line in f:
                r = json.loads(line)
                if r.get("kind") not in ("book", "only") and r.get("fen"):
                    fens.append(r["fen"])
    fens = sorted(set(fens))
    random.Random(args.seed).shuffle(fens)
    fens = fens[:args.positions]
    with Pool(args.workers, initializer=_init, initargs=(RATINGS,)) as pool:
        results = pool.map(_one, fens, chunksize=5)

    n = len(results)
    lines = [f"# I2: Maia's rating knob ({n} fixed positions from earlier runs, Maia asked as both players at the same rating)", "",
             f"Stockfish loss is judged at depth {DEPTH} on Maia's top {TOP} moves, weighted by probability (cp, capped at 1000).", "",
             "## How far apart neighbouring ratings are", "",
             "| From | To | Total variation distance (mean) | Top move changes | ", "|---|---|---:|---:|"]
    pairs = list(zip(RATINGS, RATINGS[1:]))
    pairs += [p for p in [(RATINGS[0], RATINGS[-1]), (1100, 2300), (1500, 1900)] if p not in pairs and p[0] in RATINGS and p[1] in RATINGS]
    stats = {}
    for a, b in pairs:
        d = sum(tv(r["ratings"][a]["probs"], r["ratings"][b]["probs"]) for r in results) / n
        c = sum(1 for r in results if r["ratings"][a]["top"] != r["ratings"][b]["top"]) / n
        stats[(a, b)] = (d, c)
        lines.append(f"| {a} | {b} | {d:.3f} | {c:.1%} |")
    lines += ["", "## What each rating plays (Maia's top 5, probability-weighted)", "",
              "| Rating | Expected loss of Maia's move (cp) | Probability mass on 100+ cp moves | on 150+ cp moves | Probability of its top move |", "|---:|---:|---:|---:|---:|"]
    summary = {}
    for r in RATINGS:
        el = sum(x["ratings"][r]["exp_loss"] for x in results) / n
        big = sum(x["ratings"][r]["big"] for x in results) / n
        huge = sum(x["ratings"][r]["huge"] for x in results) / n
        tp = sum(x["ratings"][r]["top_p"] for x in results) / n
        summary[r] = (el, big, huge, tp)
        lines.append(f"| {r} | {el:.1f} | {big:.1%} | {huge:.1%} | {tp:.1%} |")
    lo, hi = RATINGS[0], RATINGS[-1]
    spread = summary[hi][0] - summary[lo][0]
    step = max(abs(summary[b][0] - summary[a][0]) for a, b in zip(RATINGS, RATINGS[1:]))
    lines += ["", f"Between {lo} and {hi} the expected loss moves by {spread:+.1f} cp; the biggest step between neighbouring ratings is {step:.1f} cp."]
    mid = [(a, b) for a, b in zip(RATINGS, RATINGS[1:]) if b - a == 100]
    if mid:
        lines.append(f"Neighbouring ratings 100 apart are on average {sum(stats[p][0] for p in mid) / len(mid):.3f} apart in total variation distance.")
    text = "\n".join(lines) + "\n"
    print(text)
    if args.out:
        Path(args.out).write_text(text, encoding="utf-8")
    Path(args.out or "i2.md").with_suffix(".json").write_text(json.dumps(
        {"positions": n, "distance": {f"{a}-{b}": v for (a, b), v in stats.items()}, "by_rating": summary}, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
