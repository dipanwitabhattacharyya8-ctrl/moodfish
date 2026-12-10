"""Addendum S5's human baseline for resigning: the region players' own games (data/region_games.jsonl).

Maia never resigns, so resigning is compared with the region games instead. For each preset, games where both
players are rated within `--band` of the preset's aim:

- resign share: decisive games that did not end in checkmate (a resignation, or a loss on time: the records keep no
  termination, so the two can't be told apart; over the board, nearly all are resignations);
- hopeless moves: for a sample of decisive games, the loser's moves at the end of the game played while the judge
  (Stockfish, depth 12, as in the test report) had them at its floor of -10 pawns or mated (S5's "win% 2 or less");
- draw share, for context.

The ratings are each game's own (mostly FIDE, over the board), not Maia's (Lichess) scale: the figures carry the
named warning rating_scale_mismatch (J4).

    python tools/region_resign_baseline.py [--sample 300] [--seed 20261205]

Writes reports/human-tells-region-baseline.json.
"""

from __future__ import annotations

import argparse
import json
import random
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import chess
import chess.engine

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))

from moodfish.grader import find_stockfish  # noqa: E402
from moodfish.report.cli import lower_priority  # noqa: E402
from moodfish.report.runner import _cp, _popen  # noqa: E402
from moodfish.report.tells import HOPELESS_CP  # noqa: E402

AIMS = {"beginner": 1100, "default": 1700, "strong": 2300}
JUDGE_DEPTH = 12
MATE_CHECK_SAMPLE = 5000   # decisive games per band replayed to see whether they ended in mate


def scan(path: Path, band: int, sample: int, seed: int) -> dict:
    rng = random.Random(seed)
    out = {p: {"games": 0, "draws": 0, "decisive": 0, "pool": [], "seen": 0, "eval_pool": []} for p in AIMS}
    with open(path, encoding="utf-8") as f:
        for line in f:
            r = json.loads(line)
            we, be, res = r.get("we"), r.get("be"), r.get("res")
            if not we or not be or res not in ("1-0", "0-1", "1/2-1/2") or not r.get("moves"):
                continue
            for preset, aim in AIMS.items():
                if abs(we - aim) > band or abs(be - aim) > band:
                    continue
                o = out[preset]
                o["games"] += 1
                if res == "1/2-1/2":
                    o["draws"] += 1
                    continue
                o["decisive"] += 1
                o["seen"] += 1
                item = (r["id"], res, r["moves"], r.get("src"))
                if len(o["pool"]) < MATE_CHECK_SAMPLE:   # reservoir sample of the decisive games
                    o["pool"].append(item)
                else:
                    k = rng.randrange(o["seen"])
                    if k < MATE_CHECK_SAMPLE:
                        o["pool"][k] = item
    for o in out.values():
        o["eval_pool"] = o["pool"][:sample] if len(o["pool"]) <= sample else rng.sample(o["pool"], sample)
    return out


def replay(moves: str) -> chess.Board:
    b = chess.Board()
    for u in moves.split():
        b.push_uci(u)
    return b


def judge_chunk(items: list) -> list[dict]:
    """One worker's share, with its own judge, closed before it returns (an engine left open keeps the worker alive)."""
    global _JUDGE
    lower_priority("below_normal")
    _JUDGE = _popen(str(find_stockfish(None)))
    _JUDGE.configure({"Threads": 1, "Hash": 64})
    try:
        return [hopeless_tail(it) for it in items]
    finally:
        _JUDGE.quit()


def eval_hopeless_tail(judge, positions: list[chess.Board], loser: chess.Color, depth: int = JUDGE_DEPTH) -> int:
    """The loser's trailing moves played at the judge's floor, counted back from the last one."""
    tail = 0
    for pos in reversed(positions):
        if pos.legal_moves.count() == 1:
            cp = HOPELESS_CP if tail else None   # a forced move keeps the run going but never starts it
        else:
            cp = _cp(judge.analyse(pos, chess.engine.Limit(depth=depth))["score"], loser)
        if cp is None or cp > HOPELESS_CP:
            break
        tail += 1
    return tail


def hopeless_tail(item) -> dict:
    """The loser's trailing moves played at the judge's floor, counted back from the last one."""
    gid, res, moves, src = item
    board = replay(moves)
    loser = chess.BLACK if res == "1-0" else chess.WHITE
    mated = board.is_checkmate()
    positions = []
    b = chess.Board()
    for u in moves.split():
        if b.turn == loser:
            positions.append(b.copy(stack=False))
        b.push_uci(u)
    tail = eval_hopeless_tail(_JUDGE, positions, loser, JUDGE_DEPTH)
    return {"id": gid, "mated": mated, "tail": tail, "src": src}


_JUDGE = None


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--band", type=int, default=200, help="both players within this many points of the aim")
    ap.add_argument("--sample", type=int, default=300, help="decisive games per preset judged for hopeless moves")
    ap.add_argument("--seed", type=int, default=20261205)
    ap.add_argument("--workers", type=int, default=8)
    ap.add_argument("--out", default=str(REPO / "reports" / "human-tells-region-baseline.json"))
    args = ap.parse_args(argv)
    started = time.time()
    print("Scanning the region games ...", flush=True)
    bands = scan(REPO / "data" / "region_games.jsonl", args.band, args.sample, args.seed)
    result = {"meta": {"band": args.band, "sample": args.sample, "seed": args.seed, "judge_depth": JUDGE_DEPTH,
                       "warning": "rating_scale_mismatch",
                       "scale": "each game's own ratings (mostly FIDE, over the board); the aims are on Maia's (Lichess) scale",
                       "resign_note": "decisive games not ending in checkmate: resignations, plus losses on time (not recorded apart)"},
              "presets": {}}
    with ProcessPoolExecutor(max_workers=args.workers) as pool:
        for preset, o in bands.items():
            mated = sum(replay(m).is_checkmate() for _, _, m, _ in o["pool"])
            n_pool = len(o["pool"])
            items = o["eval_pool"]
            tails = [t for part in pool.map(judge_chunk, [items[k::args.workers] for k in range(args.workers)]) for t in part]
            resigned = [t["tail"] for t in tails if not t["mated"]]
            mates = [t["tail"] for t in tails if t["mated"]]
            mean = lambda xs: (sum(xs) / len(xs)) if xs else None
            result["presets"][preset] = {
                "aim": AIMS[preset], "games": o["games"], "draws": o["draws"], "decisive": o["decisive"],
                "draw_share": o["draws"] / o["games"] if o["games"] else None,
                "mate_checked": n_pool, "mated": mated,
                "resign_share": (n_pool - mated) / n_pool if n_pool else None,
                "judged": len(tails), "hopeless_moves_mean": mean([t["tail"] for t in tails]),
                "hopeless_moves_resigned_mean": mean(resigned), "hopeless_moves_mated_mean": mean(mates),
                "sources": dict(__import__("collections").Counter(t["src"] for t in tails)),
            }
            print(f"  {preset}: {o['games']} games in the band, {o['decisive']} decisive; "
                  f"{result['presets'][preset]['resign_share']}", flush=True)
    result["meta"]["duration_s"] = round(time.time() - started, 1)
    Path(args.out).write_text(json.dumps(result, indent=1), encoding="utf-8")
    print(json.dumps(result["presets"], indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
