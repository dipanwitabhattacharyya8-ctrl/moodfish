"""Choosing the move to play (BUILD_BRIEF section 3, "Move decision, every move").

Milestone 1 has no Maia. A stand-in "prior" takes its place: a softmax over
Stockfish's candidates whose temperature depends on the current Elo. Blunders
are "glance" blunders: a move a depth 1-2 search likes but the full search refutes.
"""

from __future__ import annotations

import math
import random
from dataclasses import dataclass, field
from typing import Protocol

import chess
import chess.engine

from moodfish.book import Book
from moodfish.mood import Mood
from moodfish.phase import detect_phase

MATE_SCORE = 100_000
BLUNDER_CAP = 1000
ELO_MIN, ELO_MAX = 600, 2600


class GraderLike(Protocol):
    aborted: bool

    def analyse(self, board: chess.Board, limit: chess.engine.Limit, multipv: int = 1,
                root_moves: list[chess.Move] | None = None) -> list[dict]: ...

    def glance(self, board: chess.Board, depth: int, multipv: int) -> list[dict]: ...


@dataclass
class Candidate:
    move: chess.Move
    score: chess.engine.Score  # from the side to move's point of view
    depth: int
    pv: list[chess.Move]

    @property
    def cp(self) -> int:
        """Mate-aware centipawns; shorter mates rank higher."""
        return self.score.score(mate_score=MATE_SCORE)

    @property
    def capped(self) -> int:
        """Capped at +-1000 so that missing a mate counts as an ordinary loss."""
        return max(-BLUNDER_CAP, min(BLUNDER_CAP, self.cp))

    @property
    def allows_mate(self) -> bool:
        m = self.score.mate()
        return m is not None and m < 0


@dataclass
class Game:
    """State that lives for one game. `streams` are the A15 random streams: each decision
    kind draws from its own, so no stream shares entropy with another."""
    mood: Mood
    streams: dict[str, random.Random]
    last_expected: int | None = None  # capped eval we expected after our last move


@dataclass
class Decision:
    move: chess.Move
    kind: str  # only | book | mate | blunder | normal | fallback
    phase: str
    elo: float | None = None
    window: float | None = None
    candidate: Candidate | None = None
    details: dict = field(default_factory=dict)


def candidates_from(infos: list[dict], turn: chess.Color) -> list[Candidate]:
    out, seen = [], set()
    for info in infos:
        pv = info.get("pv") or []
        if not pv or pv[0] in seen or "score" not in info:
            continue
        seen.add(pv[0])
        out.append(Candidate(pv[0], info["score"].pov(turn), info.get("depth", 0), list(pv)))
    out.sort(key=lambda c: c.cp, reverse=True)
    return out


def temperature(cfg: dict, elo: float) -> float:
    p = cfg["prior"]
    t = (elo - ELO_MIN) / (ELO_MAX - ELO_MIN)
    t = min(1.0, max(0.0, t))
    return max(1.0, p["temperature_at_600"] + t * (p["temperature_at_2600"] - p["temperature_at_600"]))


def style_weight(cfg: dict, board: chess.Board, move: chess.Move, phase: str) -> float:
    w = cfg["style"].get(phase, {})
    weight = 1.0
    if board.is_castling(move):
        weight *= w.get("castle", 1.0)
    elif board.is_capture(move):
        weight *= w.get("capture", 1.0)
    elif board.piece_type_at(move.from_square) == chess.PAWN:
        weight *= w.get("pawn_push", 1.0)
    if board.gives_check(move):
        weight *= w.get("check", 1.0)
    return weight


def current_elo(cfg: dict, base_elo: float, phase: str, mood: Mood) -> float:
    elo = (base_elo + cfg["strength"]["ramp"][phase] + mood.form_elo
           - cfg["tilt"]["elo_penalty"] * mood.tilt_factor())
    return min(ELO_MAX, max(ELO_MIN, elo))


def veto_window(cfg: dict, phase: str, mood: Mood) -> float:
    """Acceptance window in cp. Warm-up and fatigue (session model, D1) widen it; form and
    tilt do not (they move the rating instead, D4)."""
    return cfg["veto"]["max_loss_cp"][phase] + mood.warmup_cp + mood.fatigue_cp


def decide(
    board: chess.Board,
    game: Game,
    cfg: dict,
    grader: GraderLike,
    book: Book | None = None,
    base_elo: float | None = None,
    think_time: float | None = None,
    go_depth: int | None = None,
    go_nodes: int | None = None,
) -> Decision:
    legal = list(board.legal_moves)
    if not legal:
        raise ValueError("no legal moves")
    ph = cfg["phases"]
    phase = detect_phase(board, ph["endgame_material"], ph["opening_last_move"])
    mood, streams = game.mood, game.streams
    if base_elo is None:
        base_elo = cfg["maia"]["base_elo"]

    # 1. Only one legal move.
    if len(legal) == 1:
        mood.advance_tilt()
        game.last_expected = None
        return Decision(legal[0], "only", phase,
                        details={"consult": False, "consult_reason": "only legal move"})

    # 2. Book.
    if book is not None and cfg["book"]["enabled"]:
        move = book.choose(board, streams["book"])
        if move is not None:
            mood.advance_tilt()
            game.last_expected = None
            return Decision(move, "book", phase, details={"consult": False, "consult_reason": "in book"})

    # 5. Ask Stockfish for its top candidates.
    # `go depth N` from the GUI caps our phase depth; it never deepens it.
    depth = min(go_depth, ph["depth"][phase]) if go_depth else ph["depth"][phase]
    main_time = 0.75 * think_time if think_time else None
    limit = chess.engine.Limit(depth=depth, time=main_time, nodes=go_nodes)
    cands = candidates_from(
        grader.analyse(board, limit, multipv=min(cfg["veto"]["candidates"], len(legal))), board.turn)
    if not cands:
        game.last_expected = None
        return Decision(streams["rejection"].choice(legal), "fallback", phase,
                        details={"consult": False, "consult_reason": "no engine result",
                                 "selection_fallback": "random_legal"})
    best = cands[0]

    # Optional: tilt when the opponent's move made our position suddenly worse.
    t = cfg["tilt"]
    if (t["on_eval_drop"] and not mood.tilting and game.last_expected is not None
            and game.last_expected - best.capped >= t["eval_drop_cp"]):
        mood.start_tilt(cfg, streams["tilt"])

    # 4. Current level (after the possible tilt above), and the consult decision (D5).
    elo = current_elo(cfg, base_elo, phase, mood)
    window = veto_window(cfg, phase, mood)
    rate = cfg["consult"]["consult_rate"]
    consult_roll = streams["consult"].random()
    consult = consult_roll < rate
    reason = (f"consult_rate {rate:g}: always" if rate >= 1.0 else
              f"consult_rate {rate:g}: roll {consult_roll:.2f} {'<' if consult else '>='} {rate:g}")
    details = {"form_elo": round(mood.form_elo), "tilt": round(mood.tilt_factor(), 2),
               "warmup_cp": round(mood.warmup_cp, 1), "fatigue_cp": round(mood.fatigue_cp, 1),
               "blunders_left": mood.blunders_left, "consult": consult, "consult_reason": reason,
               "candidates": [(c.move.uci(), c.cp) for c in cands]}

    # 5. Blunder roll (D4: before the mate probe). If the roll fires and no move fits, there is
    # no blunder this move: the game's count is not used up and nothing is made up later.
    b = cfg["blunders"]
    if (mood.blunders_left > 0 and board.fullmove_number >= b["first_move"]
            and streams["blunder"].random() < b["chance_per_move"] * b["phase_weight"][phase]):
        found = find_glance_blunder(board, cands, cfg, grader, think_time, depth)
        if found is not None:
            found, glance_cp, glance_best_cp = found
            mood.blunders_left -= 1
            mood.start_tilt(cfg, streams["tilt"])
            game.last_expected = found.capped
            details["loss_cp"] = best.capped - found.capped
            # What the report needs to say why it looked fine: the shallow scores vs the deep ones.
            details.update(best_cp=best.capped, played_cp=found.capped,
                           glance_cp=glance_cp, glance_best_cp=glance_best_cp)
            return Decision(found.move, "blunder", phase, elo, window, found, details)
        details["blunder_deferred"] = True

    # 7. Forced mate: play the fastest one.
    if best.score.mate() is not None and best.score.mate() > 0:
        mood.advance_tilt()
        game.last_expected = best.capped
        return Decision(best.move, "mate", phase, elo, window, best, details)

    # 8. Normal move: prior x veto x style x best-move damping, then sample.
    temp = temperature(cfg, elo)
    pool, weights = [], []
    for i, c in enumerate(cands):
        if consult and best.cp - c.cp > window:  # not consulting = not checking the engine's verdict
            continue
        w = math.exp(-(best.capped - c.capped) / temp)
        w *= style_weight(cfg, board, c.move, phase)
        if i == 0:
            w *= cfg["veto"]["best_move_weight"]
        if w > 0:
            pool.append(c)
            weights.append(w)
    if pool:
        chosen, kind = streams["rejection"].choices(pool, weights=weights)[0], "normal"
    else:
        chosen, kind = best, "fallback"
        details["selection_fallback"] = "stockfish_best"  # D5: until A5 candidate sets exist (3.5)
    mood.advance_tilt()
    game.last_expected = chosen.capped
    details["temperature"] = round(temp, 1)
    return Decision(chosen.move, kind, phase, elo, window, chosen, details)


def find_glance_blunder(
    board: chess.Board,
    cands: list[Candidate],
    cfg: dict,
    grader: GraderLike,
    think_time: float | None,
    depth: int,
) -> tuple[Candidate, int, int] | None:
    """A move a shallow search rates highly but the full search refutes, losing
    between min_loss_cp and max_loss_cp, and never one that allows a forced mate.

    Returns (deep-scored move, its shallow score, the best shallow score)."""
    b = cfg["blunders"]
    legal_count = board.legal_moves.count()
    glance = candidates_from(
        grader.glance(board, b["glance_depth"], min(b["glance_candidates"], legal_count)), board.turn)
    if not glance:
        return None
    glance_best = glance[0].capped
    looks_fine = [g for g in glance if glance_best - g.capped <= b["glance_max_loss_cp"]]

    deep = {c.move: c for c in cands}
    need = [g.move for g in looks_fine if g.move not in deep]
    if need:
        score_time = 0.2 * think_time if think_time else None
        scored = candidates_from(
            grader.analyse(board, chess.engine.Limit(depth=depth, time=score_time),
                           multipv=len(need), root_moves=need), board.turn)
        deep.update({c.move: c for c in scored})

    best_capped = max(c.capped for c in deep.values())
    for g in looks_fine:  # best-looking first
        d = deep.get(g.move)
        if d is None or d.allows_mate:
            continue
        if b["min_loss_cp"] <= best_capped - d.capped <= b["max_loss_cp"]:
            return d, g.capped, glance_best
    return None
