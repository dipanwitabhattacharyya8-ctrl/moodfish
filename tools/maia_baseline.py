"""Addendum S5's human baseline for the move figures: Maia at a preset's aim against Maia at the report's Maia ratings.

Maia plays both sides (its own probabilities, sampled with seeded dice), and the aim side's moves are judged exactly
as the test report judges Moodfish's (depth 12, re-judged at depth 20 when they lose 100 cp or more). Maia never
resigns, so games end by mate, a draw rule, or the move limit (judged as the report does).

    python tools/maia_baseline.py --preset default --games 200 --seed 20261205

Writes reports/runs/<stamp>-maia-baseline-<preset>/ with results.json (game summaries and the S5 figures) and
moves.jsonl, in the same shape as a test-report run, so tools/human_tells.py reads both the same way.
"""

from __future__ import annotations

import argparse
import json
import random
import sys
import time
from concurrent.futures import ProcessPoolExecutor, as_completed
from datetime import datetime
from pathlib import Path

import chess
import chess.engine

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))

from moodfish.config import load_config  # noqa: E402
from moodfish.grader import find_stockfish  # noqa: E402
from moodfish.maia import start_maia  # noqa: E402
from moodfish.report import tells  # noqa: E402
from moodfish.report.cli import lower_priority  # noqa: E402
from moodfish.report.runner import _cp, _popen, judge_move  # noqa: E402

# Each preset's aim on Maia's scale (L2) and the Maia opponents its 10+0 report plays.
PRESETS = {
    "default": (1700, [1100, 1500, 1900]),
    "beginner": (1100, [700, 1100, 1500]),
    "strong": (2300, [1900, 2300, 2500]),
}
JUDGE_DEPTH = 12
MAX_PLIES = 240


def play_chunk(specs: list[dict]) -> list[dict]:
    """One worker: its own Maia sidecar and judge, playing its games in order."""
    cfg = load_config(REPO / "config.toml", required=True)
    maia = start_maia(dict(cfg, maia=dict(cfg["maia"], enabled=True)))
    judge = _popen(str(find_stockfish(None)))
    judge.configure({"Threads": 1, "Hash": 64})
    out = []
    try:
        for spec in specs:
            out.append(play_one(spec, maia, judge))
    finally:
        maia.close()
        judge.quit()
    return out


def play_one(spec: dict, maia, judge) -> dict:
    started = time.perf_counter()
    rng = random.Random(f"maia-baseline:{spec['seed']}:{spec['index']}")
    aim_color = chess.WHITE if spec["color"] == "white" else chess.BLACK
    board = chess.Board()
    moves = []
    while not board.is_game_over(claim_draw=True) and board.ply() < MAX_PLIES:
        mine = board.turn == aim_color
        me, other = (spec["aim"], spec["opp_elo"]) if mine else (spec["opp_elo"], spec["aim"])
        probs = maia.probabilities(board, me, other)
        legal = sorted(probs, key=lambda m: m.uci())
        move = rng.choices(legal, weights=[probs[m] for m in legal])[0]
        if mine:
            fen, ply, number = board.fen(), board.ply(), board.fullmove_number
            if board.legal_moves.count() == 1:
                moves.append({"ply": ply, "number": number, "uci": move.uci(), "kind": "only", "best_cp": None,
                              "played_cp": None, "loss": 0, "judge_best": None})
            else:
                best_cp, played_cp, best, _, rejudged = judge_move(judge, board, move, aim_color, JUDGE_DEPTH)
                moves.append({"ply": ply, "number": number, "uci": move.uci(), "kind": "normal", "best_cp": best_cp,
                              "played_cp": played_cp, "loss": max(0, best_cp - played_cp), "rejudged": rejudged,
                              "judge_best": best["pv"][0].uci() if best.get("pv") else None, "fen": fen})
        board.push(move)
    outcome = board.outcome(claim_draw=True)
    if outcome is not None:
        termination = outcome.termination.name.lower().replace("_", " ")
        result = "draw" if outcome.winner is None else "win" if outcome.winner == aim_color else "loss"
    else:
        info = judge.analyse(board, chess.engine.Limit(depth=JUDGE_DEPTH))
        cp = _cp(info["score"], aim_color)
        termination = "move limit (judged)"
        result = "win" if cp >= 300 else "loss" if cp <= -300 else "draw"
    return {"index": spec["index"], "color": spec["color"], "opp_kind": "maia", "opp_elo": spec["opp_elo"],
            "aim": spec["aim"], "result": result, "termination": termination, "plies": board.ply(),
            "duration_s": round(time.perf_counter() - started, 1), "moves": moves}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--preset", choices=sorted(PRESETS), required=True)
    ap.add_argument("--games", type=int, default=200)
    ap.add_argument("--seed", type=int, default=20261205)
    ap.add_argument("--workers", type=int, default=8)
    ap.add_argument("--out", default=str(REPO / "reports" / "runs"))
    args = ap.parse_args(argv)

    aim, opps = PRESETS[args.preset]
    specs = [{"index": i + 1, "aim": aim, "opp_elo": opps[i % len(opps)],
              "color": "white" if (i // len(opps)) % 2 == 0 else "black", "seed": args.seed} for i in range(args.games)]
    chunks = [specs[k::args.workers] for k in range(args.workers) if specs[k::args.workers]]
    out_dir = Path(args.out) / f"{datetime.now():%Y%m%d-%H%M%S}-maia-baseline-{args.preset}"
    out_dir.mkdir(parents=True, exist_ok=True)
    started = time.time()
    print(f"Maia {aim} against Maia {opps}: {args.games} games, {len(chunks)} workers ...", flush=True)
    games = []
    with ProcessPoolExecutor(max_workers=len(chunks), initializer=lower_priority, initargs=("below_normal",)) as pool:
        for fut in as_completed([pool.submit(play_chunk, c) for c in chunks]):
            for g in fut.result():
                games.append(g)
            print(f"  {len(games)}/{args.games} games", flush=True)
    games.sort(key=lambda g: g["index"])
    by_game = {g["index"]: [dict(m, game=g["index"]) for m in g["moves"]] for g in games}
    figures = tells.compute(games, by_game)
    meta = {"preset": args.preset, "aim": aim, "maia_levels": opps, "games": args.games, "seed": args.seed,
            "judge_depth": JUDGE_DEPTH, "max_plies": MAX_PLIES, "duration_s": round(time.time() - started, 1),
            "scale": "Maia (Lichess) ratings on both sides", "started": datetime.fromtimestamp(started).isoformat(timespec="seconds")}
    results = {"meta": meta, "baseline": figures,
               "games": [{k: v for k, v in g.items() if k != "moves"} for g in games]}
    (out_dir / "results.json").write_text(json.dumps(results, indent=1), encoding="utf-8")
    with open(out_dir / "moves.jsonl", "w", encoding="utf-8") as f:
        for g in games:
            for m in g["moves"]:
                f.write(json.dumps({"game": g["index"], **m}) + "\n")
    w = sum(g["result"] == "win" for g in games)
    d = sum(g["result"] == "draw" for g in games)
    print(f"Done in {meta['duration_s']:.0f} s: Maia {aim} scored {w} wins, {d} draws of {len(games)}; "
          f"top-1 {figures['top1_agreement']:.1%}, draws {figures['draw_share']:.1%}. {out_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
