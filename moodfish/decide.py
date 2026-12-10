"""Choosing the move to play (BUILD_BRIEF section 3, with the addenda; milestone 3.5 as Addendum J3 keeps it, with P).

Stockfish judges moves; Maia says how likely a human at the current level is to play each one.

- Openings come from the player's repertoire (A2): the memorised move, with an in-book error rate. Leaving it
  (the opponent deviates, or the memory runs out) is logged with the ply and the reason.
- Out of the repertoire, Maia draws a considered set of K moves (A5, I3, L1); the first is the move it intends, and
  Stockfish vetoes any that lose more than the limit: the rating's limit (I3) plus warm-up and fatigue, plus
  `novelty_penalty_cp` when the position is far from the repertoire lines (A5, A6) and `zeitnot_quality_penalty_cp`
  in time trouble (A3). I3's fallbacks stay (J2).
- Blunders (D4 from 3.5, H3): a losing move inside the set; otherwise Maia's most likely losing move, then a glance
  candidate, swapped in for the set's least likely move so the set keeps K moves. In time trouble a second roll, outside
  the per-game count, can make a slip found the same way (Q1, replacing A3's multiplier on the per-game dice); a slip
  roll that finds no move carries over to the next time-trouble move.
- A forced mate is found with `mate.find_mate_probability` (F1). A deliberate miss is never rated at -5 pawns or worse,
  and is checked again at the judge's depth so that it never lets the opponent mate (Q2).
- Think times (A4, P2-P4): a share of the time left, drawn from a log-normal per kind of move (book, the moves just
  after leaving the book, and phase x complexity), with A4's long think, which then plays the least likely move of
  the set that is inside the limit.
- Addendum S: resigning a hopeless game and leaning towards level moves in a balanced one (S1), a per-game blind
  spot that a fired blunder prefers to fit (S2), and the rare misclick: a neighbouring move by the same piece (S3).

Without Maia, a stand-in prior is used: a softmax over Stockfish's candidates whose temperature depends on the
current Elo.
"""

from __future__ import annotations

import math
import time
import random
from dataclasses import dataclass, field
from typing import Callable, Protocol

import chess
import chess.engine

from moodfish.book import Book
from moodfish.config import THEMES
from moodfish.mood import Mood
from moodfish.phase import detect_phase
from moodfish.repertoire import Repertoire, RepertoireState
from moodfish.timing import Think, clock_class, complexity_level, complexity_value, think_ms_for, zeitnot_threshold_ms

MATE_SCORE = 100_000
BLUNDER_CAP = 1000
MISS_FLOOR_CP = 500    # Q2: a deliberate mate miss is never a move rated at -5 pawns or worse
MIN_CHECK_S = 0.1      # T4: with less of the move's think time left than this, the deeper check isn't tried
ELO_MIN, ELO_MAX = 600, 2600

# (board, self_elo, opponent_elo) -> probability of every legal move, or None if unavailable
HumanModel = Callable[[chess.Board, int, int], "dict[chess.Move, float] | None"]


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
    def keeps_mate(self) -> bool:
        """The mover still forces mate after this move (or has just given it)."""
        return self.score.is_mate() and self.cp > 0

    @property
    def allows_mate(self) -> bool:
        """The opponent can force mate after this move."""
        return self.score.is_mate() and self.cp < 0


@dataclass
class Game:
    """State that lives for one game. `streams` are the A15 random streams: each decision
    kind draws from its own, so no stream shares entropy with another."""
    mood: Mood
    streams: dict[str, random.Random]
    last_expected: int | None = None  # capped eval we expected after our last move
    rep: RepertoireState = field(default_factory=RepertoireState)   # A2: in the repertoire, or out since when and why
    clock_start_ms: float | None = None   # the most our clock has shown this game: the starting clock, near enough
    slip_pending: bool = False   # Q1: a fired slip roll that found no move, carried over to the next time-trouble move
    blind_spot: str | None = None   # S2: this game's theme, or None for a game without one
    low_streak: int = 0             # S1: Moodfish's own moves in a row at or below the resign win%
    resign_roll: bool | None = None # S1: the game's one resign roll (None until the condition first holds)
    resigned: bool = False          # S1: `info string resign` was sent (once a game)
    misclicks: int = 0              # S3: misclicks played this game


@dataclass
class Clock:
    """What `go` said about our clock (A3): milliseconds left and the increment."""
    remaining_ms: float
    inc_ms: float = 0.0


@dataclass
class Decision:
    move: chess.Move
    kind: str  # only | book | mate | mate_miss | blunder | normal | fallback
    phase: str
    elo: float | None = None
    window: float | None = None
    candidate: Candidate | None = None
    details: dict = field(default_factory=dict)


def win_pct(cp: float) -> float:
    """Lichess's win% (0-100) for a centipawn score from the mover's point of view, capped at +-1000 as Lichess does."""
    cp = max(-BLUNDER_CAP, min(BLUNDER_CAP, cp))
    return 50 + 50 * (2 / (1 + math.exp(-0.00368208 * cp)) - 1)


def roll_blind_spot(cfg: dict, rng: random.Random) -> str | None:
    """S2: one theme for this game, with chance `blind_spot.game_chance`; None otherwise. Two draws, always, so the
    stream's later use is the same whatever the outcome."""
    bs = cfg["blind_spot"]
    themed = rng.random() < bs["game_chance"]
    theme = bs["themes"][int(rng.random() * len(bs["themes"])) % len(bs["themes"])]
    return theme if themed else None


def blunder_themes(board: chess.Board, cand: "Candidate") -> list[str]:
    """S2: which blind-spot themes a losing move fits, judged mostly from the opponent's main reply (the search line).

    king_safety: the reply gives check, or the move is a shelter pawn (on the king's file or next to it, one or two ranks
                 in front of the king).
    loose_pieces: the reply captures a piece (not a pawn) that nothing of ours defends.
    forks: after the reply, the piece that moved attacks two or more of our pieces other than pawns (the king counts).
    pawn_greed: the move takes a pawn."""
    color, move = board.turn, cand.move
    fits = []
    after = board.copy(stack=False)
    after.push(move)
    reply = cand.pv[1] if len(cand.pv) > 1 and cand.pv[1] in after.legal_moves else None
    king = board.king(color)
    shelter = False
    if king is not None and board.piece_type_at(move.from_square) == chess.PAWN:
        ahead = (chess.square_rank(move.from_square) - chess.square_rank(king)) * (1 if color == chess.WHITE else -1)
        shelter = abs(chess.square_file(move.from_square) - chess.square_file(king)) <= 1 and 1 <= ahead <= 2
    if shelter or (reply is not None and after.gives_check(reply)):
        fits.append("king_safety")
    if reply is not None and after.is_capture(reply) and not after.is_en_passant(reply):
        victim = after.piece_at(reply.to_square)
        if (victim is not None and victim.color == color and victim.piece_type not in (chess.PAWN, chess.KING)
                and not after.attackers(color, reply.to_square)):
            fits.append("loose_pieces")
    if reply is not None:
        later = after.copy(stack=False)
        later.push(reply)
        hit = [s for s in later.attacks(reply.to_square)
               if (pc := later.piece_at(s)) is not None and pc.color == color and pc.piece_type != chess.PAWN]
        if len(hit) >= 2:
            fits.append("forks")
    if board.is_capture(move) and (board.is_en_passant(move) or board.piece_type_at(move.to_square) == chess.PAWN):
        fits.append("pawn_greed")
    return fits


def misclick_moves(board: chess.Board, move: chess.Move) -> list[chess.Move]:
    """S3: the legal neighbouring moves by the same piece: the other knight jumps (nearest to the intended square
    first), the squares next to the intended one on a slider's line, one pawn step instead of two. Kings, castling and
    other pawn moves have none."""
    piece = board.piece_at(move.from_square)
    if piece is None or board.is_castling(move):
        return []
    same = [m for m in board.legal_moves if m.from_square == move.from_square and m != move
            and m.promotion == move.promotion and not board.is_castling(m)]
    if piece.piece_type == chess.PAWN:
        if abs(chess.square_rank(move.to_square) - chess.square_rank(move.from_square)) != 2:
            return []
        step = move.from_square + (8 if piece.color == chess.WHITE else -8)
        return [m for m in same if m.to_square == step]
    if piece.piece_type == chess.KNIGHT:
        if not same:
            return []
        near = min(chess.square_distance(m.to_square, move.to_square) for m in same)
        return [m for m in same if chess.square_distance(m.to_square, move.to_square) == near]
    if piece.piece_type in (chess.BISHOP, chess.ROOK, chess.QUEEN):
        df = chess.square_file(move.to_square) - chess.square_file(move.from_square)
        dr = chess.square_rank(move.to_square) - chess.square_rank(move.from_square)
        n = max(abs(df), abs(dr))
        sf, sr = (df > 0) - (df < 0), (dr > 0) - (dr < 0)
        out = []
        for k in (n - 1, n + 1):
            f, r = chess.square_file(move.from_square) + sf * k, chess.square_rank(move.from_square) + sr * k
            if k >= 1 and 0 <= f < 8 and 0 <= r < 8:
                out += [m for m in same if m.to_square == chess.square(f, r)]
        return out
    return []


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


def mood_parts(cfg: dict, base_elo: float, phase: str, mood: Mood, elo: float) -> dict:
    """L3: the parts of the effective rating and of the limit actually applied to this move, for the log.
    rating_effective = base + ramp + session form + game noise - tilt, clamped to Maia's range (`rating_clamped`
    says by how much); limit_cp = the table's limit at that rating + warm-up + fatigue + tilt's optional extra."""
    t = mood.tilt_factor()
    raw = (base_elo + cfg["strength"]["ramp"][phase] + mood.form_elo - cfg["tilt"]["elo_penalty"] * t)
    table = veto_limit(cfg, phase, elo)
    extra = cfg["tilt"]["veto_extra_cp"] * t
    return {
        "rating_base": round(base_elo, 1), "rating_ramp": cfg["strength"]["ramp"][phase],
        "rating_session_form": round(mood.form_elo - mood.noise_elo, 1), "rating_game_noise": round(mood.noise_elo, 1),
        "rating_tilt": round(-cfg["tilt"]["elo_penalty"] * t, 1), "rating_clamped": round(elo - raw, 1),
        "rating_effective": round(elo, 1),
        "limit_table_cp": round(table, 1), "limit_warmup_cp": round(mood.warmup_cp, 1),
        "limit_fatigue_cp": round(mood.fatigue_cp, 1), "limit_tilt_cp": round(extra, 1),
        "limit_cp": round(table + mood.warmup_cp + mood.fatigue_cp + extra, 1),
    }


def veto_limit(cfg: dict, phase: str, elo: float) -> float:
    """I3: the most a move may lose (cp) at this rating. A table of anchor ratings per phase is
    interpolated linearly and held flat beyond its ends; a plain number is the same at every rating."""
    value = cfg["veto"]["max_loss_cp"][phase]
    if not isinstance(value, dict):
        return float(value)
    points = sorted((float(k), float(v)) for k, v in value.items())
    if elo <= points[0][0]:
        return points[0][1]
    for (r0, c0), (r1, c1) in zip(points, points[1:]):
        if elo <= r1:
            return c0 + (c1 - c0) * (elo - r0) / (r1 - r0)
    return points[-1][1]


def veto_window(cfg: dict, phase: str, mood: Mood, elo: float | None = None) -> float:
    """Acceptance window in cp: the rating's limit (I3; form and tilt act through the rating), plus
    warm-up and fatigue (session model, D1), plus tilt's optional extra (H1; 0 unless tilt stays invisible)."""
    rating = elo if elo is not None else cfg["maia"]["base_elo"]
    return (veto_limit(cfg, phase, rating) + mood.warmup_cp + mood.fatigue_cp
            + cfg["tilt"]["veto_extra_cp"] * mood.tilt_factor())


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
    maia: HumanModel | None = None,
    repertoire: Repertoire | None = None,
    clock: Clock | None = None,
    fit: dict | None = None,
) -> Decision:
    """Milestone 3.5's move decision (A10 with the addenda after it). `repertoire` (A2) replaces the plain book when
    given; `clock` (what `go` said about our clock) and `fit` (the think-time model) turn on think times (A4), the
    clock labels and time trouble (A3). Without them the decision is as before 3.5."""
    ctx = _Ctx(board, game, cfg, clock, fit)
    d = _decide(board, game, cfg, grader, book, base_elo, think_time, go_depth, go_nodes, maia, repertoire, ctx)
    ctx.finish(d)
    d.details.setdefault("blind_spot", game.blind_spot)
    _misclick(board, game, cfg, grader, d, think_time, go_depth)
    return d


def _misclick(board, game, cfg, grader, d: Decision, think_time, go_depth) -> None:
    """S3: with a small chance per move (x3 on a quick move), the hand slips to a legal neighbouring move by the same
    piece. Not before `min_ply`, at most `max_per_game` a game, only on book, normal and fallback moves (never on a
    forced move, a mate, a mate miss, a blunder or a slip), and never onto a move that lets the opponent mate.
    A fired roll with no such neighbour is logged and doesn't count."""
    mc = cfg["misclick"]
    eligible = (d.kind in ("book", "normal", "fallback") and board.ply() >= mc["min_ply"]
                and game.misclicks < mc["max_per_game"] and mc["chance_per_move"] > 0)
    if not eligible:
        d.details["misclick_roll"] = None
        return
    think = d.details.get("think_ms")
    chance = mc["chance_per_move"] * (mc["fast_multiplier"] if think is not None and think < mc["fast_think_ms"] else 1.0)
    rng = game.streams["misclick"]
    fired = rng.random() < chance
    d.details["misclick_roll"] = fired
    if not fired:
        return
    options = sorted(misclick_moves(board, d.move), key=lambda m: m.uci())
    rng.shuffle(options)
    if not options:
        d.details["misclick_reason"] = "no_neighbour"
        return
    phase_depth = cfg["phases"]["depth"][d.phase]
    depth = min(go_depth, phase_depth) if go_depth else phase_depth
    limit = min(0.2, 0.2 * think_time) if think_time else None
    scored = score_moves(board, options, grader, depth, limit)
    safe = [m for m in options if m in scored and not scored[m].allows_mate]
    if not safe:
        d.details["misclick_reason"] = "unsafe" if scored else "not_scored"
        return
    chosen = scored[safe[0]]
    intended, intended_kind = d.move, d.kind
    game.misclicks += 1
    game.last_expected = chosen.capped
    d.details.update(misclick=True, misclick_intended=intended.uci(), misclick_intended_kind=intended_kind)
    if d.candidate is not None:
        d.details["misclick_loss_cp"] = d.candidate.capped - chosen.capped
    d.move, d.kind, d.candidate = chosen.move, "misclick", chosen


class _Ctx:
    """Per-move timing and repertoire facts, and the A9 labels that go with them."""

    def __init__(self, board, game, cfg, clock, fit):
        self.started = time.perf_counter()   # T4: when the move's thinking began
        self.cfg, self.game, self.clock, self.fit = cfg, game, clock, fit
        self.timing = clock is not None and fit is not None
        self.zeitnot = False
        if self.timing:
            game.clock_start_ms = max(game.clock_start_ms or 0.0, float(clock.remaining_ms))
            self.zeitnot = clock.remaining_ms < zeitnot_threshold_ms(cfg["clock"], game.clock_start_ms, clock.inc_ms)
        self.think: Think | None = None
        self.labels = {"in_repertoire": False, "repertoire_system": None, "book_exit_ply": None, "book_exit_reason": None,
                       "novelty_score": None, "candidate_set_size": cfg["selection"]["candidate_set_size"],
                       "candidate_set": None, "candidate_set_source": None, "complexity": None, "complexity_level": None,
                       "think_cell": None, "think_ms": None, "clock_before_ms": None, "clock_remaining_ms": None,
                       "zeitnot_active": self.zeitnot if self.timing else None, "long_think_fired": False if self.timing else None}

    def plan_think(self, cell: str, allow_long: bool) -> None:
        if not self.timing or self.think is not None:
            return
        self.think = think_ms_for(self.cfg, self.fit, cell, self.clock.remaining_ms, self.clock.inc_ms, self.zeitnot,
                                  self.game.streams["timing"], allow_long,
                                  clock_class(self.game.clock_start_ms, self.clock.inc_ms),
                                  start_ms=self.game.clock_start_ms)

    def finish(self, d: Decision) -> None:
        if self.timing:
            self.plan_think("book" if d.kind in ("book", "only") else "middlegame-mid", False)
            t = self.think
            self.labels.update(think_cell=t.cell, think_ms=t.ms, long_think_fired=t.long_think,
                               clock_before_ms=int(self.clock.remaining_ms),
                               clock_remaining_ms=int(self.clock.remaining_ms - t.ms + self.clock.inc_ms))
        for k, v in self.labels.items():
            d.details.setdefault(k, v)


def _decide(board, game, cfg, grader, book, base_elo, think_time, go_depth, go_nodes, maia, repertoire, ctx) -> Decision:
    legal = list(board.legal_moves)
    if not legal:
        raise ValueError("no legal moves")
    ph = cfg["phases"]
    phase = detect_phase(board, ph["endgame_material"], ph["opening_last_move"])
    mood, streams = game.mood, game.streams
    if base_elo is None:
        base_elo = cfg["maia"]["base_elo"]
    st = game.rep
    color = board.turn

    # 1. Only one legal move.
    if len(legal) == 1:
        mood.advance_tilt()
        game.last_expected = None
        return Decision(legal[0], "only", phase,
                        details={"consult": False, "consult_reason": "only legal move"})

    # 2. Repertoire (A2), or the plain book when there is no repertoire.
    memorised = None
    rep_on = repertoire is not None and cfg["repertoire"]["enabled"]
    if rep_on:
        if st.system is None:
            st.system = repertoire.choose_system(color, streams["book"])
        ctx.labels["repertoire_system"] = repertoire.system_name(color, st.system)
        if st.active:
            if st.slipped:
                st.leave(board.ply(), "memory_slip")
            else:
                move = repertoire.pick(board, color, st.system)
                if move is None:
                    st.leave(board.ply(), "deviation")
                elif board.ply() >= repertoire.line_depth(board, color, st.system):
                    st.leave(board.ply(), "memory_end")
                else:
                    memorised = move
        if memorised is not None:
            ctx.labels.update(in_repertoire=True, novelty_score=0.0)
            # A2's imperfect memory, from each side's second move on (nobody forgets their first move).
            slip = board.ply() >= 2 and streams["book"].random() < cfg["repertoire"]["in_book_error_rate"]
            if not slip:
                mood.advance_tilt()
                game.last_expected = None
                return Decision(memorised, "book", phase, details={"consult": False, "consult_reason": "in repertoire"})
            ctx.labels["in_book_error"] = True   # A2: imperfect memory; the move comes from the steps below
    elif book is not None and cfg["book"]["enabled"]:
        move = book.choose(board, streams["book"])
        if move is not None:
            mood.advance_tilt()
            game.last_expected = None
            return Decision(move, "book", phase, details={"consult": False, "consult_reason": "in book"})
        st.leave(board.ply(), "out_of_book")
    else:
        st.leave(board.ply(), "no_book")
    if not st.active:
        st.own_moves_since_exit += 1
    ctx.labels.update(book_exit_ply=st.exit_ply, book_exit_reason=st.exit_reason)
    novelty = 0.0
    if rep_on and memorised is None:
        novelty = repertoire.novelty(board, color, st.system)
        ctx.labels["novelty_score"] = round(novelty, 3)

    # 3. Complexity (P2) and the think time (A4), before searching, so the search never takes longer than the thought.
    if ctx.timing:
        cell = "book"
        if memorised is None:
            t = cfg["timing"]
            ref = maia(board, t["complexity_elo"], t["complexity_elo"]) if maia is not None else None
            level = "mid"
            if ref:
                value = complexity_value(ref, ctx.fit["measure"])
                level = complexity_level(value, ctx.fit["cuts"])
                ctx.labels.update(complexity=round(value, 4), complexity_level=level)
            exiting = st.exit_reason not in (None, "no_book") and st.own_moves_since_exit <= t["exit_moves"]
            cell = "exit" if exiting else f"{phase}-{level}"
        ctx.plan_think(cell, allow_long=memorised is None)
        budget = max(0.05, 0.8 * ctx.think.ms / 1000)
        think_time = min(think_time, budget) if think_time else budget

    # Search: Stockfish's top candidates. `go depth N` from the GUI caps our phase depth; it never deepens it.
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

    # S1: resigning. Moodfish's own win% at or below the line for `resign_moves` of its moves in a row (a forced mate
    # against counts as 0%), from `resign_min_ply`, with no forced mate for either side on the board: one roll a game.
    oc = cfg["outcome"]
    own_wp = win_pct(best.capped) if not best.keeps_mate else 100.0
    game.low_streak = game.low_streak + 1 if own_wp <= oc["resign_win_pct"] else 0
    resign = False
    if (oc["resign_enabled"] and not game.resigned and game.low_streak >= oc["resign_moves"]
            and board.ply() >= oc["resign_min_ply"] and not best.score.is_mate()):
        if game.resign_roll is None:
            game.resign_roll = streams["resign"].random() < oc["resign_chance"]
        resign = game.resign_roll
        game.resigned = resign

    # 4. Current level (after the possible tilt above), the limit, and the consult decision (D5).
    elo = current_elo(cfg, base_elo, phase, mood)
    sel = cfg["selection"]
    novelty_cp = sel["novelty_penalty_cp"] if novelty > sel["novelty_threshold"] else 0.0   # A5
    zeitnot_cp = cfg["clock"]["zeitnot_quality_penalty_cp"] if ctx.zeitnot else 0.0       # A3
    window = veto_window(cfg, phase, mood, elo) + novelty_cp + zeitnot_cp
    rate = cfg["consult"]["consult_rate"]
    consult_roll = streams["consult"].random()
    consult = consult_roll < rate
    reason = (f"consult_rate {rate:g}: always" if rate >= 1.0 else
              f"consult_rate {rate:g}: roll {consult_roll:.2f} {'<' if consult else '>='} {rate:g}")
    parts = mood_parts(cfg, base_elo, phase, mood, elo)
    parts.update(limit_novelty_cp=novelty_cp, limit_zeitnot_cp=zeitnot_cp, limit_cp=round(parts["limit_cp"] + novelty_cp + zeitnot_cp, 1))
    details = {**parts,
               "form_elo": round(mood.form_elo), "tilt": round(mood.tilt_factor(), 2),
               "warmup_cp": round(mood.warmup_cp, 1), "fatigue_cp": round(mood.fatigue_cp, 1),
               "blunders_left": mood.blunders_left, "consult": consult, "consult_reason": reason,
               "candidates": [(c.move.uci(), c.cp) for c in cands],
               "own_win_pct": round(own_wp, 1), "low_streak": game.low_streak, "resign_roll": game.resign_roll}
    if resign:
        details["resign"] = True

    # How a human at this level would choose.
    probs = None
    if maia is not None:
        opponent = cfg["maia"]["opponent_elo"] or base_elo
        probs = maia(board, round(elo), round(min(ELO_MAX, max(ELO_MIN, opponent))))
    details["prior"] = "maia" if probs else "stand_in"
    if probs:
        top = max(probs, key=probs.get)
        details["maia_top"] = [top.uci(), round(probs[top], 4)]
    temp = temperature(cfg, elo)

    # A5: the considered set, drawn before anything else uses it (I3/L1: Maia's odds x style weights).
    k = sel["candidate_set_size"]
    # S1's draw-seeking: in a balanced position with no forced win, the moves Stockfish's search rates within
    # `draw_level_cp` of level weigh `draw_weight` times more (only moves the main search scored are known).
    level: set[chess.Move] = set()
    lo, hi = oc["draw_win_pct"]
    if oc["draw_weight"] != 1.0 and lo <= own_wp <= hi and not best.keeps_mate:
        level = {c.move for c in cands if not c.score.is_mate() and abs(c.cp) <= oc["draw_level_cp"]}
        details["draw_seek"] = len(level)

    power = cfg["maia"].get("sample_power", 1.0)

    def weight(m: chess.Move) -> float:
        p = probs.get(m, 0.0)
        if power != 1.0 and p > 0.0:
            p = p ** power
        w = (p + 1e-6) * style_weight(cfg, board, m, phase)
        if m in level:
            w *= oc["draw_weight"]
        return w * cfg["veto"]["best_move_weight"] if m == best.move else w

    sampled = sample_distinct({m: weight(m) for m in probs}, k, streams["maia"]) if probs else []
    if sampled:
        ctx.labels.update(candidate_set=[m.uci() for m in sampled], candidate_set_source="maia")

    # 5. Blunder roll (D4: before the mate probe). If the roll fires and no move fits, there is
    # no blunder this move: the game's count is not used up and nothing is made up later.
    # F2: every roll is logged, and why a fired roll produced nothing.
    # Q1: in time trouble a second roll, outside the per-game count, can make a slip (kind "slip").
    b = cfg["blunders"]
    eligible = mood.blunders_left > 0 and board.fullmove_number >= b["first_move"]
    fired = eligible and streams["blunder"].random() < b["chance_per_move"] * b["phase_weight"][phase]
    details.update(blunder_roll=eligible, blunder_fired=fired, blunder_reason=None)
    # A fired slip roll that finds no move carries over to the next time-trouble move (no new roll meanwhile).
    slip_roll = ctx.zeitnot and not fired
    slip_carried = slip_roll and game.slip_pending
    slip_fired = slip_roll and (slip_carried or streams["slip"].random() < cfg["clock"]["zeitnot_slip_chance"])
    if ctx.timing:
        details.update(slip_roll=slip_roll, slip_fired=slip_fired, slip_carried=slip_carried, slip_reason=None)
    for kind, rolled in (("blunder", fired), ("slip", slip_fired)):
        if not rolled:
            continue
        search = find_blunder(board, cands, cfg, grader, think_time, depth, probs, sampled, theme=game.blind_spot)
        found = search.found
        if found is not None:
            if kind == "blunder":
                mood.blunders_left -= 1
            else:
                game.slip_pending = False
            mood.start_tilt(cfg, streams["tilt"])
            game.last_expected = found.capped
            details["loss_cp"] = details["own_loss_cp"] = best.capped - found.capped
            details["blunder_source"] = search.source
            details["blunder_themes"] = blunder_themes(board, found)   # S2: every theme it fits, for the report's chance rate
            details["blunder_fit"] = (game.blind_spot in details["blunder_themes"]) if game.blind_spot else None
            if sampled:   # D4: the blunder is in the set; a swap replaces the set's least likely move, so the size stays K
                if found.move not in sampled:
                    low = min(sampled, key=lambda m: (weight(m), m.uci()))
                    sampled = [found.move if m == low else m for m in sampled]
                    ctx.labels.update(candidate_set=[m.uci() for m in sampled],
                                      candidate_set_source=f"{search.source}_swap")
            # What the report needs to say why it looked fine: the shallow scores vs the deep ones.
            details.update(best_cp=best.capped, played_cp=found.capped,
                           glance_cp=search.glance_cp, glance_best_cp=search.glance_best_cp)
            if probs:
                details["maia_p"] = round(probs.get(found.move, 0.0), 4)
            return Decision(found.move, kind, phase, elo, window, found, details)
        if kind == "slip":
            details["slip_reason"] = search.reason
            game.slip_pending = True
            continue
        details.update(blunder_reason=search.reason, blunder_deferred=True)
        if search.maia_reason:
            details["blunder_maia_reason"] = search.maia_reason
        if search.note:
            details["blunder_note"] = search.note

    # 7. Forced mate (F1): usually play the fastest one, sometimes miss it like a human.
    if best.keeps_mate:
        found_it = streams["mate"].random() < cfg["mate"]["find_mate_probability"]
        details.update(mate_in=best.score.mate(), mate_find_roll=found_it)
        if not found_it:
            miss, source, blocked, rejected = deliberate_miss(board, cands, cfg, grader, probs, think_time, depth,
                                                              streams["mate"], temp, started=ctx.started,
                                                              move_s=ctx.think.ms / 1000 if ctx.think else None)
            details["mate_miss_deep_rejected"] = rejected
            if miss is not None:
                mood.advance_tilt()
                game.last_expected = miss.capped
                details.update(mate_miss_override=True, mate_miss_source=source,
                               loss_cp=best.capped - miss.capped, own_loss_cp=best.capped - miss.capped)
                if probs:
                    details["maia_p"] = round(probs.get(miss.move, 0.0), 4)
                return Decision(miss.move, "mate_miss", phase, elo, window, miss, details)
            details.update(mate_miss_blocked=blocked, mate_miss_source=source)
        mood.advance_tilt()
        game.last_expected = best.capped
        details["own_loss_cp"] = 0
        return Decision(best.move, "mate", phase, elo, window, best, details)

    # 8. Normal move.
    if probs:
        chosen, kind = maia_proposes(board, cands, best, probs, cfg, grader, consult, window,
                                     depth, think_time, details, sampled, weight,
                                     long_think=bool(ctx.think and ctx.think.long_think))
        if memorised is not None and chosen.move != memorised:
            st.slipped = True
        mood.advance_tilt()
        game.last_expected = chosen.capped
        details["own_loss_cp"] = best.capped - chosen.capped
        details["maia_p"] = round(probs.get(chosen.move, 0.0), 4)
        return Decision(chosen.move, kind, phase, elo, window, chosen, details)

    # Without Maia (the stand-in): Stockfish's candidates inside the window, weighted by the stand-in prior.
    pool, weights = [], []
    for i, c in enumerate(cands):
        if consult and best.cp - c.cp > window:  # not consulting = not checking the engine's verdict
            continue
        w = math.exp(-(best.capped - c.capped) / temp)
        w *= style_weight(cfg, board, c.move, phase)
        if c.move in level:
            w *= oc["draw_weight"]
        if i == 0:
            w *= cfg["veto"]["best_move_weight"]
        if w > 0:
            pool.append(c)
            weights.append(w)
    if pool:
        chosen, kind = streams["rejection"].choices(pool, weights=weights)[0], "normal"
    else:
        chosen, kind = best, "fallback"
        details["selection_fallback"] = "stockfish_best"  # D5: the stand-in has no candidate set
    if memorised is not None and chosen.move != memorised:
        st.slipped = True
    mood.advance_tilt()
    game.last_expected = chosen.capped
    details["own_loss_cp"] = best.capped - chosen.capped  # the engine's own estimate (H4), at its search depth
    details["temperature"] = round(temp, 1)
    return Decision(chosen.move, kind, phase, elo, window, chosen, details)


def sample_distinct(weights: dict, k: int, rng: random.Random) -> list[chess.Move]:
    """k distinct moves drawn without replacement, each draw proportional to its weight. The first move
    drawn is the one the player intends to play (L1)."""
    moves = sorted(weights, key=lambda m: m.uci())
    w = [max(weights[m], 0.0) for m in moves]
    out = []
    while moves and len(out) < k and sum(w) > 0:
        i = rng.choices(range(len(moves)), weights=w)[0]
        out.append(moves.pop(i))
        w.pop(i)
    return out


def maia_proposes(board, cands, best, probs, cfg, grader, consult, window, depth, think_time, details, sampled,
                  weight, long_think=False):
    """L1 with A5: Maia proposes, and the move it intends is played.

    `sampled` is the considered set: K distinct moves drawn from Maia at the effective rating (the seeded `maia`
    stream), each draw by Maia's probability x style weight (x `best_move_weight` for Stockfish's top move). The
    first draw is the intended move; Stockfish scores all K. If the intended move is inside the limit, play it. If
    not, play the likelier of the other drawn moves that is inside. A long think (A4) plays the least likely move
    of the set that is inside the limit instead (a mediocre move, never outside the set or the limit). If none is
    inside, go down Maia's list for its most likely move inside the limit; if there is none, play Stockfish's best
    move (I3's fallbacks, which J2 keeps). Returns (candidate, kind) and logs which move was played and any fallback."""
    scored = {c.move: c for c in cands}
    score_time = 0.3 * think_time if think_time else None
    scored.update(score_moves(board, [m for m in sampled if m not in scored], grader, depth, score_time))
    details["candidate_set"] = [m.uci() for m in sampled]  # the first is the move Maia intended

    def inside(c: Candidate) -> bool:
        return (not consult) or best.cp - c.cp <= window  # not consulting = not checking the engine's verdict

    ok = [m for m in sampled if m in scored and inside(scored[m])]
    if long_think and ok:
        details["selection"] = "long_think"
        return scored[min(ok, key=lambda m: (weight(m), m.uci()))], "normal"
    if sampled and sampled[0] in ok:
        details["selection"] = "intended"
        return scored[sampled[0]], "normal"
    backups = [m for m in sampled[1:] if m in ok]
    if backups:
        details["selection"] = "backup"
        return scored[max(backups, key=lambda m: (weight(m), m.uci()))], "normal"

    # Nothing drawn is inside the limit: Maia's next most likely moves, in order.
    rest = sorted((m for m in probs if m not in sampled), key=lambda m: (-probs[m], m.uci()))
    for i in range(0, min(len(rest), 24), 6):
        batch = rest[i:i + 6]
        scored.update(score_moves(board, [m for m in batch if m not in scored], grader, depth, score_time))
        for m in batch:
            if m in scored and inside(scored[m]):
                details["selection_fallback"] = "maia_list"
                return scored[m], "fallback"
    details["selection_fallback"] = "stockfish_best"
    return best, "fallback"


@dataclass
class BlunderSearch:
    found: Candidate | None = None
    reason: str | None = None  # F2: no_move_in_range | allows_mate | other
    note: str | None = None
    source: str | None = None  # H3: maia | glance
    maia_reason: str | None = None  # why Maia gave nothing, when the glance search was tried next
    glance_cp: int | None = None
    glance_best_cp: int | None = None
    fit: bool | None = None         # S2: the move fits the game's blind spot (None: no blind spot)


def score_moves(board: chess.Board, moves: list[chess.Move], grader: GraderLike, depth: int,
                time_limit: float | None) -> dict[chess.Move, Candidate]:
    """Full-depth scores for specific moves."""
    if not moves:
        return {}
    scored = candidates_from(
        grader.analyse(board, chess.engine.Limit(depth=depth, time=time_limit),
                       multipv=len(moves), root_moves=moves), board.turn)
    return {c.move: c for c in scored}


def find_blunder(
    board: chess.Board,
    cands: list[Candidate],
    cfg: dict,
    grader: GraderLike,
    think_time: float | None,
    depth: int,
    probs: dict | None = None,
    sampled: list[chess.Move] | None = None,
    theme: str | None = None,
) -> BlunderSearch:
    """D4 from 3.5: a losing move inside the considered set first; then H3: Maia's most likely losing move, then the
    glance candidates. The caller swaps a move from outside the set in for the set's least likely move.

    S2: with a blind spot, a losing move that fits the theme is preferred: one in the considered set, then one of
    Maia's likely moves, before the usual pick; the glance stage (used only when Maia has nothing) prefers one too.
    Whether a move is found at all doesn't change, so neither does the number of blunders."""
    in_set = None
    if probs and sampled:
        in_set = find_maia_blunder(board, cands, cfg, grader, think_time, depth, probs, only=sampled, theme=theme)
        if in_set.found is not None and (theme is None or in_set.fit):
            return in_set
    maia_result = find_maia_blunder(board, cands, cfg, grader, think_time, depth, probs, theme=theme) if probs else None
    if theme and maia_result is not None and maia_result.found is not None and maia_result.fit:
        return maia_result
    if in_set is not None and in_set.found is not None:
        return in_set
    if maia_result is not None and maia_result.found is not None:
        return maia_result
    result = find_glance_blunder(board, cands, cfg, grader, think_time, depth, probs, theme=theme)
    if maia_result is not None:
        result.maia_reason = maia_result.reason
        if result.found is None and result.reason == "no_move_in_range" and maia_result.reason == "allows_mate":
            result.reason = "allows_mate"
    return result


def find_maia_blunder(
    board: chess.Board,
    cands: list[Candidate],
    cfg: dict,
    grader: GraderLike,
    think_time: float | None,
    depth: int,
    probs: dict,
    only: list[chess.Move] | None = None,
    theme: str | None = None,
) -> BlunderSearch:
    """The move a human at this level is most likely to play among those that lose between
    min_loss_cp and max_loss_cp, counting only moves Maia gives at least `maia_min_prob` (or, with `only`,
    only those moves: the considered set). Never one that allows a forced mate."""
    b = cfg["blunders"]
    likely = list(only) if only is not None else [m for m, p in probs.items() if p >= b["maia_min_prob"]]
    deep = {c.move: c for c in cands}
    score_time = 0.2 * think_time if think_time else None
    deep.update(score_moves(board, [m for m in likely if m not in deep], grader, depth, score_time))
    best_capped = max(c.capped for c in deep.values())
    in_range = [m for m in likely if m in deep
                and b["min_loss_cp"] <= best_capped - deep[m].capped <= b["max_loss_cp"]]
    if not in_range:
        return BlunderSearch(reason="no_move_in_range")
    safe = [m for m in in_range if not deep[m].allows_mate]
    if not safe:
        return BlunderSearch(reason="allows_mate")
    fitting = [m for m in safe if theme in blunder_themes(board, deep[m])] if theme else []
    chosen = max(fitting or safe, key=lambda m: (probs.get(m, 0.0), m.uci()))
    return BlunderSearch(found=deep[chosen], source="maia", fit=bool(fitting) if theme else None)


def find_glance_blunder(
    board: chess.Board,
    cands: list[Candidate],
    cfg: dict,
    grader: GraderLike,
    think_time: float | None,
    depth: int,
    probs: dict | None = None,
    theme: str | None = None,
) -> BlunderSearch:
    """A move a shallow search rates highly but the full search refutes, losing between
    min_loss_cp and max_loss_cp, and never one that allows a forced mate. Among those, the
    one a human is most likely to play (without Maia: the best-looking one)."""
    b = cfg["blunders"]
    legal_count = board.legal_moves.count()
    glance = candidates_from(
        grader.glance(board, b["glance_depth"], min(b["glance_candidates"], legal_count)), board.turn)
    if not glance:
        return BlunderSearch(reason="other", note="the glance search returned nothing")
    glance_best = glance[0].capped
    looks_fine = [g for g in glance if glance_best - g.capped <= b["glance_max_loss_cp"]]

    deep = {c.move: c for c in cands}
    score_time = 0.2 * think_time if think_time else None
    deep.update(score_moves(board, [g.move for g in looks_fine if g.move not in deep], grader, depth, score_time))

    best_capped = max(c.capped for c in deep.values())
    in_range = [(g, deep[g.move]) for g in looks_fine
                if g.move in deep and b["min_loss_cp"] <= best_capped - deep[g.move].capped <= b["max_loss_cp"]]
    if not in_range:
        return BlunderSearch(reason="no_move_in_range")
    safe = [(g, d) for g, d in in_range if not d.allows_mate]
    if not safe:
        return BlunderSearch(reason="allows_mate")
    fitting = [(g, d) for g, d in safe if theme in blunder_themes(board, d)] if theme else []
    pool = fitting or safe
    # pool[] is ordered best-looking first; max() keeps that order for ties.
    g, d = max(pool, key=lambda pair: probs.get(pair[0].move, 0.0)) if probs else pool[0]
    return BlunderSearch(found=d, glance_cp=g.capped, glance_best_cp=glance_best, source="glance",
                         fit=bool(fitting) if theme else None)


def deliberate_miss(
    board: chess.Board,
    cands: list[Candidate],
    cfg: dict,
    grader: GraderLike,
    probs: dict | None,
    think_time: float | None,
    depth: int,
    rng: random.Random,
    temp: float,
    started: float | None = None,
    move_s: float | None = None,
) -> tuple[Candidate | None, str, str | None, list[str]]:
    """F1: miss a forced mate the way a human would. Returns (move, source, blocked reason, the moves the deeper check
    turned down).

    The move comes from moves a human would consider (Maia's top K non-mating moves, or the
    glance candidates without Maia). The loss window is bypassed for this move only, but a move
    that lets the opponent mate is never chosen: a miss must not become a blunder into mate.

    Q2: nor one Moodfish's own search rates at -5 pawns or worse. The chosen move is searched again at
    `mate.miss_check_depth` (the report judge's deep depth); if that shows the opponent mating or -5 pawns or worse,
    it is dropped and another is chosen, and with none left the mate is played. The move keeps its first score.
    """
    score_time = 0.5 * think_time if think_time else None
    scored = {c.move: c for c in cands}
    considered: list[tuple[Candidate, float]] = []
    if probs:
        source = "maia_top"
        wanted = cfg["selection"]["candidate_set_size"]
        order = sorted(board.legal_moves, key=lambda m: (-probs.get(m, 0.0), m.uci()))
        step = wanted + 2
        for i in range(0, len(order), step):
            batch = order[i:i + step]
            scored.update(score_moves(board, [m for m in batch if m not in scored], grader, depth, score_time))
            for m in batch:
                c = scored.get(m)
                if c is not None and not c.keeps_mate and len(considered) < wanted:
                    considered.append((c, probs.get(m, 0.0) + 1e-9))
            if len(considered) >= wanted:
                break
    else:
        source = "glance"
        b = cfg["blunders"]
        glance = candidates_from(
            grader.glance(board, b["glance_depth"], min(b["glance_candidates"], board.legal_moves.count())), board.turn)
        # Drop moves that force mate (known only at full depth), then keep those that look fine
        # at a glance next to the best of the rest: a mate would dwarf all others.
        moves = [g.move for g in glance]
        scored.update(score_moves(board, [m for m in moves if m not in scored], grader, depth, score_time))
        quiet = [g for g in glance if g.move in scored and not scored[g.move].keeps_mate]
        others = [scored[g.move] for g in quiet if quiet[0].capped - g.capped <= b["glance_max_loss_cp"]]
        if others:
            top = max(c.capped for c in others)
            considered = [(c, math.exp(-(top - c.capped) / temp) + 1e-9) for c in others]
    if not considered:
        return None, source, "candidate_set_exhausted", []
    # Q2: never a move that lets the opponent mate, nor one Moodfish's own search rates at -5 pawns or worse.
    safe = [(c, w) for c, w in considered if not c.allows_mate and c.cp > -MISS_FLOOR_CP]
    if not safe:
        return None, source, "all_unsafe", []
    check_depth = cfg["mate"]["miss_check_depth"]
    rejected: list[str] = []
    while safe:
        chosen = rng.choices([c for c, _ in safe], weights=[w for _, w in safe])[0]
        if not check_depth or depth >= check_depth:
            return chosen, source, None, rejected
        # The deeper check (Q2), like the report's judge. T4: it fits in what's left of the move's think time: each
        # check gets about a second or the time left, whichever is less, counting the time already spent on the move
        # (searches and any earlier check). With under MIN_CHECK_S left, the mate is played. A check that doesn't
        # finish in time is not confirmed, and the mate is played: a miss is never unchecked.
        # The move's think time is the one its clock pays (A4's, `move_s`); without a clock, the search time from `go`.
        limit = cfg["mate"]["miss_check_time_s"]
        budget = move_s or think_time
        if budget:
            spent = time.perf_counter() - started if started is not None else 0.0
            limit = min(limit, budget - spent)
            if limit < MIN_CHECK_S:
                return None, source, "deep_check_timeout", rejected
        check_started = time.perf_counter()
        deep = score_moves(board, [chosen.move], grader, check_depth, limit).get(chosen.move)
        if deep is None or deep.depth < check_depth or time.perf_counter() - check_started >= 0.98 * limit:
            return None, source, "deep_check_timeout", rejected
        # Kept only if the deeper search confirms it: no mate for the opponent and above the floor. A slower mate that
        # only the deeper search sees is fine (the report's mate_kept).
        if not deep.allows_mate and deep.cp > -MISS_FLOOR_CP:
            return chosen, source, None, rejected
        rejected.append(chosen.move.uci())
        safe = [(c, w) for c, w in safe if c.move != chosen.move]
    return None, source, "deep_check_unsafe", rejected
