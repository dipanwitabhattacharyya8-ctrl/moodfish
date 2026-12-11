"""Re-judge a run's "unplanned big mistakes" with a deeper Stockfish (H4 / E5 follow-up).

The report's judge searches to depth 12. If a move that looks like a 1.5-pawn mistake at depth 12 is fine at
depth 20, the "mistake" was the judge's, not the engine's. This looks at the ordinary moves (not planned blunders,
not tilted) that lost the blunder minimum or more and re-measures them.

    python tools\\rejudge_mistakes.py reports\\runs\\<run> [--depth 20] [--min-loss 150]
"""

from __future__ import annotations

import argparse
import json
import sys
from multiprocessing import Pool
from pathlib import Path

import chess
import chess.engine

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from moodfish.grader import find_stockfish  # noqa: E402

_engine = None


def _init():
    # R9: these engines are never closed here. The Pool's `with` block ends by terminating its workers, so no
    # clean-up code would run; Stockfish and the Maia sidecar both quit when their input closes with the worker.
    global _engine
    _engine = chess.engine.SimpleEngine.popen_uci(str(find_stockfish(None)))
    _engine.configure({"Threads": 1, "Hash": 64})


def _judge(args):
    fen, uci, depth, color_flag = args
    board = chess.Board(fen)
    limit = chess.engine.Limit(depth=depth)
    best = _engine.analyse(board, limit)
    one = _engine.analyse(board, limit, root_moves=[chess.Move.from_uci(uci)])
    cap = lambda s: max(-1000, min(1000, s.pov(board.turn).score(mate_score=100_000)))
    return max(0, cap(best["score"]) - cap(one["score"]))


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("run")
    ap.add_argument("--depth", type=int, default=20)
    ap.add_argument("--min-loss", type=int, default=150)
    ap.add_argument("--workers", type=int, default=8)
    args = ap.parse_args()
    rows = []
    with open(Path(args.run) / "moves.jsonl", encoding="utf-8") as f:
        for line in f:
            r = json.loads(line)
            if r.get("kind") in ("normal", "fallback") and r.get("loss", 0) >= args.min_loss and not r.get("tilt"):
                rows.append(r)
    with Pool(args.workers, initializer=_init) as pool:
        deep = pool.map(_judge, [(r["fen"], r["uci"], args.depth, None) for r in rows])
    n = len(rows)
    still = sum(1 for d in deep if d >= args.min_loss)
    half = sum(1 for d in deep if d >= args.min_loss / 2)
    print(f"{n} unplanned mistakes at the report's judge depth; re-judged at depth {args.depth}:")
    print(f"  still {args.min_loss}+ cp: {still} ({still / n:.0%}); still {args.min_loss // 2}+ cp: {half} ({half / n:.0%})")
    if n:
        print(f"  average loss: {sum(r['loss'] for r in rows) / n:.0f} cp at the judge's depth, {sum(deep) / n:.0f} cp at depth {args.depth}")


if __name__ == "__main__":
    main()
