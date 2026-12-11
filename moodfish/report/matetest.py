"""F1's mate test: how often is a forced mate found, and are the misses safe and human?

Each position is decided many times with blunders off, each time with fresh random streams. Engine
and Maia answers are cached (the position never changes), so thousands of trials are cheap. A
separate judge Stockfish decides whether the move played keeps a forced mate (that counts as
finding it) and whether it lets the opponent mate.

    python -m moodfish.report.matetest
"""

from __future__ import annotations

import argparse
from collections import Counter

import chess
import chess.engine

from moodfish.config import app_dir, load_config
from moodfish.decide import Game, decide
from moodfish.grader import Grader, find_stockfish
from moodfish.maia import MaiaError, start_maia
from moodfish.mood import Mood
from moodfish.seeding import game_streams, master_seed

# From Moodfish's own test games (no outside data). The first of each pair has moves that let the opponent mate.
POSITIONS = [
    (2, "1k4r1/4Qp1p/1bB5/1Rn1P1B1/7K/2p2r2/6q1/7R b - - 3 39"),
    (2, "1k6/4Q1r1/3Np2p/4p3/p7/P5PP/P4P1K/8 w - - 2 39"),
    (3, "8/7k/R5pp/8/p1P5/P1b1q3/1PQ2pP1/5K2 w - - 0 43"),
    (3, "R7/2PPk3/4p1p1/1K2Pp2/8/7P/7P/3r4 w - - 1 76"),
]
JUDGE_DEPTH = 20


class CachingGrader:
    def __init__(self, grader):
        self.grader = grader
        self.aborted = False
        self._cache: dict = {}

    def analyse(self, board, limit, multipv=1, root_moves=None):
        key = ("a", board.fen(), limit.depth, limit.nodes, multipv, tuple(sorted(m.uci() for m in root_moves or ())))
        if key not in self._cache:
            self._cache[key] = self.grader.analyse(board, limit, multipv, root_moves)
        return self._cache[key]

    def glance(self, board, depth, multipv):
        key = ("g", board.fen(), depth, multipv)
        if key not in self._cache:
            self._cache[key] = self.grader.glance(board, depth, multipv)
        return self._cache[key]


def run_mate_test(cfg: dict, trials: int = 400, use_maia: bool = True, positions=POSITIONS, seed: int = 20261201) -> dict:
    """Returns per-position and per-mate-length results; `maia` says whether Maia was used."""
    path = find_stockfish(None)
    if path is None:
        raise RuntimeError("Stockfish not found")
    cfg = dict(cfg, blunders=dict(cfg["blunders"], chance_per_move=0.0))
    engine = Grader(path, threads=1, hash_mb=64)
    judge = client = None
    try:
        judge = chess.engine.SimpleEngine.popen_uci(str(path), timeout=60)
        if use_maia:
            try:
                client = start_maia(cfg)
            except MaiaError:
                client = None
    except BaseException:   # R9: a failed start closes what already started
        engine.close()
        if judge is not None:
            judge.quit()
        raise
    maia_cache: dict = {}

    def maia(board, self_elo, oppo_elo):
        key = (board.fen(), self_elo, oppo_elo)
        if key not in maia_cache:
            maia_cache[key] = client.probabilities(board, self_elo, oppo_elo)
        return maia_cache[key]

    results = []
    verdict_cache: dict = {}

    def verdict(board: chess.Board, move: chess.Move):
        """(keeps a forced mate, lets the opponent mate, mate length) after `move`, judged at depth 20."""
        key = (board.fen(), move)
        if key not in verdict_cache:
            judge.configure({"Clear Hash": None})   # a verdict must not depend on what the judge searched before
            score = judge.analyse(board, chess.engine.Limit(depth=JUDGE_DEPTH), root_moves=[move])["score"].relative
            mate = score.mate() if score.is_mate() else None
            verdict_cache[key] = (mate is not None and mate > 0, mate is not None and mate < 0, mate if mate and mate > 0 else None)
        return verdict_cache[key]

    try:
        for number, (mate_in, fen) in enumerate(positions):
            board = chess.Board(fen)
            start = judge.analyse(board, chess.engine.Limit(depth=JUDGE_DEPTH))["score"].relative
            if start.mate() != mate_in:
                raise RuntimeError(f"{fen} is not a mate in {mate_in} (judge says {start})")
            grader = CachingGrader(engine)
            found = blocked = 0
            split = Counter()          # I5: Moodfish's moves as fastest mate / slower mate / no mate
            sources, moves, problems = Counter(), Counter(), []
            for i in range(trials):
                streams = game_streams(master_seed(seed + number * 100_000 + i + 1)[0], 1)
                game = Game(Mood(form_elo=0.0, blunders_total=0, blunders_left=0), streams)
                d = decide(board.copy(), game, cfg, grader, maia=maia if client else None)
                keeps, allows, length = verdict(board, d.move)
                split["fastest" if keeps and length == mate_in else "slower" if keeps else "none"] += 1
                found += keeps
                blocked += "mate_miss_blocked" in d.details
                if not keeps:
                    moves[board.san(d.move)] += 1
                    source = d.details.get("mate_miss_source")
                    sources[source] += 1
                    if d.kind != "mate_miss" or d.details.get("mate_miss_override") is not True or source not in ("maia_top", "glance"):
                        problems.append(f"{board.san(d.move)}: a miss without a logged source ({d.kind})")
                    if allows:
                        problems.append(f"{board.san(d.move)}: this miss lets the opponent mate")
            # Maia at the same rating, over all legal moves it gives at least 0.5% (the rest counts as no mate).
            maia_split = {"fastest": 0.0, "slower": 0.0, "none": 0.0}
            if client is not None:
                rating = cfg["maia"]["base_elo"]
                probs = client.probabilities(board, rating, rating) or {}
                for move, p in probs.items():
                    if p < 0.005:
                        maia_split["none"] += p
                        continue
                    keeps, _, length = verdict(board, move)
                    maia_split["fastest" if keeps and length == mate_in else "slower" if keeps else "none"] += p
            results.append({"mate_in": mate_in, "fen": fen, "trials": trials, "found": found, "blocked": blocked,
                            "sources": dict(sources), "miss_moves": dict(moves.most_common(5)),
                            "split": {k: split[k] / trials for k in ("fastest", "slower", "none")},
                            "maia_split": maia_split if client is not None else None,
                            "problems": sorted(set(problems))})
    finally:
        engine.close()
        judge.quit()
        if client is not None:
            client.close()
    by_length = {}
    for n in sorted({r["mate_in"] for r in results}):
        rows = [r for r in results if r["mate_in"] == n]
        t = sum(r["trials"] for r in rows)
        by_length[n] = {"trials": t, "found": sum(r["found"] for r in rows), "rate": sum(r["found"] for r in rows) / t,
                        "blocked": sum(r["blocked"] for r in rows),
                        "split": {k: sum(r["split"][k] * r["trials"] for r in rows) / t for k in ("fastest", "slower", "none")},
                        "maia_split": ({k: sum(r["maia_split"][k] for r in rows) / len(rows) for k in ("fastest", "slower", "none")}
                                       if all(r["maia_split"] for r in rows) else None)}
    return {"expected": cfg["mate"]["find_mate_probability"], "maia": client is not None, "positions": results,
            "by_length": by_length, "problems": [p for r in results for p in r["problems"]]}


def fmt_split(s: dict) -> str:
    return f"fastest mate {s['fastest']:.0%}, slower mate {s['slower']:.0%}, no mate {s['none']:.0%}"


def describe(result: dict) -> str:
    lines = [f"F1 mate test ({'Maia' if result['maia'] else 'without Maia'}), blunders off, "
             f"expected find rate {result['expected']:.0%}:"]
    for r in result["positions"]:
        lines.append(f"  mate in {r['mate_in']}: found {r['found']}/{r['trials']} ({r['found'] / r['trials']:.1%}), "
                     f"blocked misses {r['blocked']}, miss sources {r['sources']}, usual misses {r['miss_moves']}")
    for n, v in result["by_length"].items():
        lines.append(f"  all mate-in-{n}: {v['rate']:.1%} found over {v['trials']} trials")
        lines.append(f"    split of the move played: {fmt_split(v['split'])}" + (f"; Maia at the same rating: {fmt_split(v['maia_split'])}" if v.get("maia_split") else ""))
    lines.append(f"  problems: {result['problems'] or 'none'}")
    return "\n".join(lines)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Run F1's mate test.")
    ap.add_argument("--config", default=None)
    ap.add_argument("--trials", type=int, default=400)
    ap.add_argument("--no-maia", action="store_true")
    args = ap.parse_args(argv)
    cfg = load_config(args.config or app_dir() / "config.toml", required=True)
    print(describe(run_mate_test(cfg, args.trials, not args.no_maia)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
