"""Measure blunder execution offline (F2 step 1): of the positions where a blunder roll could fire,
how often does `find_blunder` (H3: Maia first, glance candidates as the fallback) actually find a move?

It takes positions from a saved run's `moves.jsonl` (move number >= first_move, not book or forced),
analyses each once at the phase depth, then tries each variant of the glance settings on the same
positions. Nothing here plays a game, so it never skews a timed run: do not start it while a report
is running.

    python tools\\tune_blunders.py reports\\runs\\<run> --positions 400 --config config.toml \\
        --variant glance_depth=2,glance_candidates=10,glance_max_loss_cp=80 \\
        --variant glance_depth=3,glance_candidates=14,glance_max_loss_cp=120

Each --variant is a comma list of [blunders] keys to override (maia_min_prob, min_loss_cp, max_loss_cp,
glance_depth, glance_candidates, glance_max_loss_cp). The first variant should be the current setting.
Output: per variant the execution rate (found / positions), by phase, how often the source was Maia or the
glance fallback, the reason codes, and the loss of the moves found. Needs the Maia sidecar (tools/setup_maia.py).
"""

from __future__ import annotations

import argparse
import json
import random
import sys
from collections import Counter
from multiprocessing import Pool
from pathlib import Path

import chess
import chess.engine

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from moodfish import decide  # noqa: E402
from moodfish.config import load_config  # noqa: E402
from moodfish.grader import Grader, find_stockfish  # noqa: E402
from moodfish.maia import start_maia  # noqa: E402
from moodfish.phase import detect_phase  # noqa: E402

_state: dict = {}


def _init(config_path: str, variants: list[dict]) -> None:
    # R9: these engines are never closed here. The Pool's `with` block ends by terminating its workers, so no
    # clean-up code would run; Stockfish and the Maia sidecar both quit when their input closes with the worker.
    cfg = load_config(Path(config_path))
    sf = find_stockfish(Path(cfg["engine"]["stockfish_path"]) if cfg["engine"]["stockfish_path"] else None)
    _state["cfg"] = cfg
    _state["variants"] = variants
    _state["grader"] = Grader(sf, 1, 64)
    _state["maia"] = start_maia(cfg) if cfg["maia"]["enabled"] else None


def _one(fen: str) -> dict:
    cfg, grader = _state["cfg"], _state["grader"]
    board = chess.Board(fen)
    ph = cfg["phases"]
    phase = detect_phase(board, ph["endgame_material"], ph["opening_last_move"])
    depth = ph["depth"][phase]
    grader.new_game()
    legal = board.legal_moves.count()
    cands = decide.candidates_from(
        grader.analyse(board, chess.engine.Limit(depth=depth), multipv=min(cfg["veto"]["candidates"], legal)),
        board.turn)
    base = cfg["maia"]["base_elo"]
    elo = min(2600, max(600, base + cfg["strength"]["ramp"][phase]))
    probs = _state["maia"].probabilities(board, round(elo), base) if _state["maia"] else None
    out = {"phase": phase, "results": []}
    for override in _state["variants"]:
        vcfg = dict(cfg)
        vcfg["blunders"] = {**cfg["blunders"], **override}
        res = decide.find_blunder(board, cands, vcfg, grader, None, depth, probs)
        loss = (cands[0].capped - res.found.capped) if res.found else None
        out["results"].append({"found": res.found is not None, "reason": res.reason, "loss": loss,
                               "source": res.source})
    return out


def _parse_variant(text: str) -> dict:
    out = {}
    for part in text.split(","):
        if not part.strip():
            continue
        key, value = part.split("=")
        out[key.strip()] = float(value) if "." in value else int(value)
    return out


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("run", help="a run folder with moves.jsonl")
    ap.add_argument("--positions", type=int, default=400)
    ap.add_argument("--config", default="config.toml")
    ap.add_argument("--variant", action="append", default=[], help="[blunders] overrides, e.g. glance_depth=3")
    ap.add_argument("--workers", type=int, default=8)
    ap.add_argument("--seed", type=int, default=1)
    args = ap.parse_args()

    cfg = load_config(Path(args.config))
    first_move = cfg["blunders"]["first_move"]
    rows = []
    with open(Path(args.run) / "moves.jsonl", encoding="utf-8") as f:
        for line in f:
            r = json.loads(line)
            if r.get("kind") in ("book", "only") or r.get("number", 0) < first_move:
                continue
            rows.append(r["fen"])
    rng = random.Random(args.seed)
    fens = rng.sample(rows, min(args.positions, len(rows)))
    variants = [_parse_variant(v) for v in args.variant] or [{}]

    with Pool(args.workers, initializer=_init, initargs=(args.config, variants)) as pool:
        results = pool.map(_one, fens, chunksize=4)

    weights = cfg["blunders"]["phase_weight"]
    for i, v in enumerate(variants):
        print(f"\nvariant {i}: {v or 'current config'}")
        by_phase: dict[str, list[dict]] = {}
        for r in results:
            by_phase.setdefault(r["phase"], []).append(r["results"][i])
        total_w = found_w = 0.0
        for phase in ("opening", "middlegame", "endgame"):
            rs = by_phase.get(phase, [])
            if not rs:
                continue
            found = sum(1 for x in rs if x["found"])
            reasons = Counter(x["reason"] for x in rs if not x["found"])
            sources = Counter(x["source"] for x in rs if x["found"])
            print(f"  {phase:10s} n={len(rs):4d} executed {found / len(rs):5.1%}  from {dict(sources)}  not found: {dict(reasons)}")
            total_w += weights[phase] * len(rs)
            found_w += weights[phase] * found
        if total_w:
            print(f"  weighted by blunder phase weight: {found_w / total_w:5.1%}")
        losses = [x["loss"] for r in results for x in [r["results"][i]] if x["loss"] is not None]
        if losses:
            losses.sort()
            print(f"  loss of the move found: median {losses[len(losses) // 2]} cp, "
                  f"10-90% {losses[len(losses) // 10]}-{losses[len(losses) * 9 // 10]} cp")


if __name__ == "__main__":
    main()
