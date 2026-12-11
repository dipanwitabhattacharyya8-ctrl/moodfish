"""Characterisation tests: they pin what the play modules do today (milestone-1-core-engine at b8f3acd), so any later
change to moves, dice, think times, sessions or UCI answers shows up as a failing test.

They assert today's behaviour, not the intended one. A deliberate change (a fix from docs/reviews, a new addendum)
should update the pinned values in the same commit, with the reason in the commit message. Known oddities from
docs/reviews/2026-12-11-duet-4.md that these pin are marked with their R number.

Everything runs on the code defaults (load_config(None)), never on config.toml or a preset, with fake graders and a
fake Maia, so no Stockfish, Maia, book or fitted data is needed. Floats are rounded to 6 places so the last bit of a
platform's libm doesn't matter.
"""

from __future__ import annotations

import copy
import io
import json
import random

import chess
import chess.engine
import pytest
from chess.engine import Cp, Mate

from conftest import FakeGrader
from moodfish.book import Book
from moodfish.config import load_config
from moodfish.decide import (Clock, Game, blunder_themes, current_elo, decide, misclick_moves, roll_blind_spot,
                             sample_distinct, temperature, veto_limit, win_pct)
from moodfish.grader import Grader
from moodfish.mood import Mood, _truncated_scale_factor
from moodfish.phase import detect_phase, non_pawn_material
from moodfish.repertoire import Repertoire, player_seed
from moodfish.seeding import game_streams, master_seed
from moodfish.session import SessionInfo, SessionManager, session_slip_multiplier
from moodfish.timeman import GoParams, parse_go, think_time
from moodfish.timing import (clock_class, complexity_level, complexity_value, load_fit, think_cap_ms, think_ms_for,
                             zeitnot_threshold_ms)
from moodfish.uci import UciEngine

MID = chess.Board("r1bq1rk1/pp2bppp/2n1pn2/3p4/3P4/2NBPN2/PP3PPP/R2QK2R w KQ - 0 15")
DEEP = {"e1g1": Cp(40), "a2a3": Cp(25), "h2h3": Cp(10), "d1e2": Cp(-30),
        "c3b5": Cp(-60), "d3h7": Cp(-250), "f3e5": Cp(-120), "c3d5": Cp(-400)}
GLANCE = {"d3h7": 120, "e1g1": 60, "c3d5": 70, "a2a3": 30, "h2h3": 10, "d1e2": 0}
MAIA = {"e1g1": 0.30, "a2a3": 0.20, "h2h3": 0.15, "d1e2": 0.10, "c3b5": 0.08, "f3e5": 0.07, "d3h7": 0.05}

# A small book: 1.e4 (5) / 1.d4 (3) / 1.c4 (1, below min_games on its own node) and replies.
START = chess.Board()


def _epd(*moves: str) -> str:
    b = chess.Board()
    for m in moves:
        b.push_uci(m)
    return b.epd()


BOOK_POSITIONS = {
    _epd(): {"games": 9, "moves": {"e2e4": 5, "d2d4": 3, "c2c4": 1}},
    _epd("e2e4"): {"games": 5, "moves": {"e7e5": 3, "c7c5": 2}},
    _epd("d2d4"): {"games": 3, "moves": {"d7d5": 2, "g8f6": 1}},
    _epd("c2c4"): {"games": 1, "moves": {"e7e5": 1}},
    _epd("e2e4", "e7e5"): {"games": 3, "moves": {"g1f3": 3}},
    _epd("e2e4", "c7c5"): {"games": 2, "moves": {"g1f3": 2}},
    _epd("d2d4", "d7d5"): {"games": 2, "moves": {"c2c4": 2, "xx": 1, "e2e5": 4}},   # bad and illegal moves are skipped
}


def r6(x):
    return None if x is None else round(float(x), 6)


@pytest.fixture
def dcfg():
    """Code defaults, no fitted timing file."""
    c = load_config(None)
    c["timing"]["file"] = ""
    return c


def streams_for(seed: int, game: int = 1):
    return game_streams(master_seed(seed)[0], game)


def fake_maia(table=MAIA, rest=0.001):
    def ask(board, self_elo, oppo_elo):
        return {m: table.get(m.uci(), rest) for m in board.legal_moves}
    return ask


# ----- phase.py -------------------------------------------------------------------------------------------------

def test_phase_and_material_today():
    fens = [chess.STARTING_FEN, MID.fen(), "7k/8/8/8/8/8/6q1/7K w - - 0 40",
            "r3k3/8/8/8/8/8/8/R3K2R w - - 0 5", "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 13"]
    got = [(non_pawn_material(chess.Board(f)), detect_phase(chess.Board(f))) for f in fens]
    assert got == [(24, "opening"), (23, "middlegame"), (4, "endgame"), (6, "endgame"), (24, "middlegame")]


# ----- timeman.py -----------------------------------------------------------------------------------------------

def test_parse_go_today():
    assert parse_go("wtime 60000 btime 50000 winc 1000 binc 2000 movestogo 20".split()) == GoParams(
        wtime=60000, btime=50000, winc=1000, binc=2000, movestogo=20)
    assert parse_go("searchmoves e2e4 d2d4 depth 7 infinite".split()) == GoParams(depth=7, infinite=True)
    assert parse_go("mate 3 nodes 500 movetime x ponder".split()) == GoParams(nodes=500, ponder=True)
    assert parse_go(["wtime"]) == GoParams()


@pytest.mark.parametrize("args,turn,expected", [
    ("wtime 60000 btime 50000", chess.WHITE, 1.95),
    ("wtime 60000 btime 50000", chess.BLACK, 1.616667),
    ("wtime 60000 btime 50000 winc 2000 binc 2000", chess.WHITE, 3.45),
    ("wtime 60000 movestogo 2", chess.WHITE, 11.95),
    ("wtime 80 btime 80", chess.WHITE, 0.01),
    ("movetime 500", chess.WHITE, 0.45),
    ("movetime 20", chess.WHITE, 0.01),
    ("depth 5", chess.WHITE, None),
    ("wtime 60000 infinite", chess.WHITE, None),
])
def test_think_time_today(args, turn, expected):
    assert r6(think_time(parse_go(args.split()), turn)) == expected


# ----- timing.py ------------------------------------------------------------------------------------------------

def test_clock_class_and_complexity_today():
    assert [clock_class(s * 1000, i * 1000) for s, i in
            [(60, 0), (120, 1), (180, 0), (180, 2), (300, 0), (600, 0), (900, 10), (1800, 0)]] == \
        ["bullet", "bullet", "blitz", "blitz", "blitz", "rapid", "rapid", "classical"]
    probs = {"a": 0.5, "b": 0.3, "c": 0.2, "d": 0.0}
    assert r6(complexity_value(probs, "entropy")) == 1.029653
    assert r6(complexity_value(probs, "top")) == 0.5
    assert complexity_value({}, "entropy") == 0.0
    assert [complexity_level(v, [1.2, 1.9]) for v in (0.0, 1.2, 1.5, 1.9, 3.0)] == ["low", "mid", "mid", "high", "high"]


def test_load_fit_without_a_file_today(dcfg):
    fit = load_fit(dcfg, None)
    assert sorted(fit) == ["cells", "cuts", "measure", "source"]
    assert (fit["measure"], fit["cuts"], fit["source"]) == ("entropy", [1.2, 1.9], "config")


def test_load_fit_with_a_band_file_today(dcfg, tmp_path):
    data = {
        "measure": "top", "cuts": [0.4, 0.6], "future_increment_moves": 25,
        "cells": {"middlegame-mid": {"mu": -3.0, "sigma": 1.0, "n": 900}},
        "class_shift": {"blitz": {"mu_shift": -0.2, "sigma_scale": 0.9}, "rapid": 0.1},
        "cells_by_class": {"blitz": {"middlegame-mid": {"mu": -3.5, "sigma": 1.1, "n": 500},
                                     "endgame-low": {"mu": -4.0, "sigma": 1.0, "n": 50}}},
        "think_cap": {"blitz": {"p99_clock_share": 0.2}, "rapid": {"p999_start_share": 0.1}, "all": 0.3},
        "bands": {
            "1500": {"aim": 1500, "cuts": [0.3, 0.5], "long_think_probability": 0.02,
                     "class_sides": {"blitz": 400, "rapid": 100},
                     "class_shift": {"blitz": {"mu_shift": -0.4}, "rapid": {"mu_shift": 0.5}},
                     "think_cap": {"blitz": {"p999_start_share": 0.05}}},
            "2000": {"aim": 2000, "cuts": [0.9, 0.95]},
        },
    }
    (tmp_path / "tt.json").write_text(json.dumps(data), encoding="utf-8")
    dcfg["timing"]["file"] = "tt.json"
    fit = load_fit(dcfg, tmp_path)
    assert fit["band"] == "1500" and fit["band_aim"] == 1500   # code default base_elo 1600 + ramp: nearest aim
    assert (fit["measure"], fit["cuts"], fit["future_increment_moves"], fit["long_think_probability"]) == (
        "top", [0.3, 0.5], 25, 0.02)
    assert fit["class_shift"] == {"blitz": -0.4, "rapid": 0.1}            # rapid has under 300 sides: region kept
    assert fit["class_sigma_scale"] == {}                                  # blitz's band entry has no sigma_scale
    assert fit["cells_by_class"] == {"blitz": {"middlegame-mid": {"mu": -3.5, "sigma": 1.1, "n": 500}}}
    assert fit["think_cap"] == {"all": 0.3}                               # the band's start-share cap replaced blitz's
    assert fit["think_cap_start"] == {"rapid": 0.1, "blitz": 0.05}
    assert fit["class_sources"] == {"blitz": "lichess:1500", "rapid": "region", "all": "region"}
    assert fit["source"] == "tt.json"


def test_think_cap_and_zeitnot_threshold_today(dcfg):
    t = dcfg["timing"]
    fit = {"think_cap": {"blitz": 0.2, "all": 0.3}, "think_cap_start": {"rapid-sd": 0.05}}
    assert think_cap_ms(t, fit, 60_000, 180_000, "blitz", 2000) == 12_000
    assert think_cap_ms(t, fit, 60_000, 600_000, "rapid", 0) == 30_000
    assert think_cap_ms(t, {}, 10_000, None, None, 0) == 4000   # no start clock: 0.4 x the clock
    assert zeitnot_threshold_ms(dcfg["clock"], 180_000, 2000) == pytest.approx(26_000)


def test_think_ms_for_today(dcfg):
    fit = load_fit(dcfg, None)
    rng = random.Random(7)
    got = []
    for cell, clock_ms, inc_ms, zeitnot, allow_long in [
            ("book", 180_000, 2000, False, False), ("exit", 180_000, 2000, False, True),
            ("middlegame-mid", 600_000, 0, False, True), ("middlegame-high", 300_000, 0, True, True),
            ("endgame-low", 20_000, 1000, True, False), ("nope", 60_000, 0, False, True)] * 3:
        th = think_ms_for(dcfg, fit, cell, clock_ms, inc_ms, zeitnot, rng, allow_long,
                          clock_class(clock_ms, inc_ms), start_ms=clock_ms)
        got.append((th.ms, th.cell, th.long_think, th.zeitnot, r6(th.share)))
    assert got == PINNED_THINK


# ----- mood.py and session.py -----------------------------------------------------------------------------------

def test_truncated_scale_factor_today():
    assert [r6(_truncated_scale_factor(p, b)) for p, b in
            [(0.0, 0.4), (1.0, 0.4), (0.3, 0.0), (0.3, 0.405465), (0.6, 0.405465), (0.9, 0.693147)]] == PINNED_SCALE


def test_mood_roll_today(dcfg):
    info = SessionInfo(2, 3, -40.0, 12.0, 0.0, False, False, False, "ab", 1.3)
    got = []
    for seed in range(1, 9):
        for i in (None, info):
            m = Mood.roll(dcfg, streams_for(seed), i)
            got.append((r6(m.form_elo), m.blunders_total, r6(m.blunder_prob), r6(m.slip_multiplier), m.warmup_cp,
                        m.fatigue_cp))
    assert got == PINNED_MOOD


def test_session_sequence_today(dcfg, tmp_path):
    times = iter([0, 60, 600, 2400, 2400 + 3 * 3600, 2400 + 3 * 3600 + 10])
    sm = SessionManager(tmp_path / "s.json", dcfg["session"], clock=lambda: next(times))
    master = master_seed(5)[0]
    got = []
    for _ in range(5):
        i = sm.start_game(master)
        got.append((i.session_index, i.game_in_session, r6(i.session_form_elo), r6(i.fatigue_cp), r6(i.warmup_cp),
                    i.warmup_active, i.after_break, i.new_session, r6(i.slip_multiplier)))
    sm.touch()
    assert json.loads((tmp_path / "s.json").read_text(encoding="utf-8"))["last_activity"] == 2400 + 3 * 3600 + 10
    assert got == PINNED_SESSION
    assert [r6(session_slip_multiplier(f, 100, 1.5)) for f in (-100, 0, 100)] == [1.38163, 0.921087, 0.614058]
    assert session_slip_multiplier(50, 0, 1.5) == 1.0


# ----- book.py and repertoire.py --------------------------------------------------------------------------------

def test_book_today():
    book = Book(copy.deepcopy(BOOK_POSITIONS), max_ply=30, min_games=3)
    assert sorted((m.uci(), c) for m, c in book.moves(START)) == [("c2c4", 1), ("d2d4", 3), ("e2e4", 5)]
    b = chess.Board(); b.push_uci("c2c4")
    assert book.moves(b) == []                                    # 1 game < min_games
    b = chess.Board(); b.push_uci("d2d4"); b.push_uci("d7d5")
    assert book.moves(b) == []                                    # 2 games < min_games
    assert [(m.uci(), c) for m, c in Book(BOOK_POSITIONS, min_games=1).moves(b)] == [("c2c4", 2)]   # bad, illegal dropped
    assert Book(BOOK_POSITIONS, max_ply=0).moves(START) == []
    rng = random.Random(3)
    assert [book.choose(START, rng).uci() for _ in range(12)] == PINNED_BOOK_CHOICES


def test_repertoire_today():
    book = Book(copy.deepcopy(BOOK_POSITIONS), max_ply=30, min_games=1)
    cfg = load_config(None)["repertoire"]
    got = {}
    for name in ("moodfish", "alice", "bob"):
        rep = Repertoire(book, dict(cfg, player=name, consistent=False))
        first = rep._white_first()
        b1 = chess.Board(); b1.push_uci("e2e4")
        b2 = b1.copy(); b2.push_uci("e7e5")
        got[name] = {
            "seed": player_seed(name).hex()[:8], "counts": (rep.systems(chess.WHITE), rep.systems(chess.BLACK)),
            "first": [m.uci() for m in first],
            "names": [rep.system_name(chess.WHITE, 0), rep.system_name(chess.BLACK, 1)],
            "pick_black": rep.pick(b1, chess.BLACK, 0).uci(),
            "pick_white": rep.pick(b2, chess.WHITE, 1).uci(),
            "depths": [rep.line_depth(b2, chess.WHITE, s) for s in (0, 1)],
            "structures": len(rep.structures(chess.WHITE, 0)),
            "novelty": [r6(rep.novelty(b, chess.WHITE, 0)) for b in (START, b2, MID)],
            "choose": [rep.choose_system(chess.WHITE, random.Random(i)) for i in range(4)],
        }
    assert got == PINNED_REPERTOIRE


def test_repertoire_line_depth_without_history_today():
    """R54: a board set from a FEN has no move history, so its line is named by the position itself."""
    book = Book(copy.deepcopy(BOOK_POSITIONS), min_games=1)
    rep = Repertoire(book, load_config(None)["repertoire"])
    b = chess.Board()
    depths = []
    for m in ("e2e4", "e7e5", "g1f3", "b8c6", "f1b5"):
        b.push_uci(m)
        depths.append(rep.line_depth(chess.Board(b.fen()), chess.WHITE, 0))
    assert depths == PINNED_FEN_DEPTHS


# ----- decide.py helpers ----------------------------------------------------------------------------------------

def test_decide_helpers_today(dcfg):
    assert [r6(win_pct(cp)) for cp in (-2000, -300, 0, 150, 1000)] == [2.455256, 24.88745, 50.0, 63.467183, 97.544744]
    assert [r6(temperature(dcfg, e)) for e in (400, 600, 1600, 2600, 3000)] == PINNED_TEMPS
    assert [r6(veto_limit(dcfg, ph, 1500)) for ph in ("opening", "middlegame", "endgame")] == [80.0, 100.0, 40.0]
    table = dict(dcfg, veto=dict(dcfg["veto"], max_loss_cp={"middlegame": {"1000": 300, "2000": 100, "2500": 50}}))
    assert [r6(veto_limit(table, "middlegame", e)) for e in (800, 1000, 1500, 2250, 2600)] == [300.0, 300.0, 200.0, 75.0, 50.0]
    mood = Mood(form_elo=-50, blunders_total=0, blunders_left=0, tilt_length=4, tilt_left=2)
    assert [r6(current_elo(dcfg, 1600, ph, mood)) for ph in ("opening", "middlegame", "endgame")] == PINNED_ELOS
    assert [roll_blind_spot(dcfg, random.Random(s)) for s in range(8)] == PINNED_BLIND


def test_misclick_moves_and_blunder_themes_today():
    b = chess.Board("4k3/8/8/8/8/2N5/8/R3K2R w KQ - 0 20")
    assert sorted(m.uci() for m in misclick_moves(b, chess.Move.from_uci("c3d5"))) == ["c3e4"]
    assert sorted(m.uci() for m in misclick_moves(b, chess.Move.from_uci("a1a5"))) == ["a1a4", "a1a6"]
    assert misclick_moves(b, chess.Move.from_uci("e1g1")) == []
    assert misclick_moves(chess.Board(), chess.Move.from_uci("e2e3")) == []
    assert [m.uci() for m in misclick_moves(chess.Board(), chess.Move.from_uci("e2e4"))] == ["e2e3"]
    from moodfish.decide import Candidate
    fork = chess.Board("4k3/8/8/2q1r3/8/3N4/8/4K3 b - - 0 30")
    # ...Qc4 and the reply Nxe5 (takes the loose rook, then hits the queen and king).
    c = Candidate(chess.Move.from_uci("c5c4"), Cp(-300), 10, [chess.Move.from_uci("c5c4"), chess.Move.from_uci("d3e5")])
    assert blunder_themes(fork, c) == PINNED_THEMES_1
    greedy = chess.Board("4k3/8/8/3p4/4P3/8/8/4K3 w - - 0 30")
    c2 = Candidate(chess.Move.from_uci("e4d5"), Cp(-200), 10, [chess.Move.from_uci("e4d5")])
    assert blunder_themes(greedy, c2) == ["pawn_greed"]
    assert [m.uci() for m in sample_distinct({chess.Move.from_uci(u): w for u, w in [("e2e4", 3), ("d2d4", 2), ("g1f3", 1)]},
                                             2, random.Random(4))] == PINNED_SAMPLE


# ----- decide() -------------------------------------------------------------------------------------------------

def _row(d):
    keys = ("consult", "selection", "selection_fallback", "blunder_fired", "blunder_reason", "blunder_source",
            "candidate_set", "think_cell", "think_ms", "long_think_fired", "misclick", "misclick_intended", "misclick_reason",
            "mate_find_roll",
            "mate_miss_source", "resign", "draw_seek", "prior")
    found = []
    for k in keys:
        v = d.details.get(k)
        if v is not None:
            found.append(f"{k}={' '.join(v) if isinstance(v, list) else v}")
    return " ".join([d.move.uci(), d.kind, d.phase, f"elo={r6(d.elo)}", f"window={r6(d.window)}"] + found)


def test_decide_with_maia_today(dcfg):
    got = []
    for seed in range(1, 13):
        g = Game(Mood(form_elo=0.0, blunders_total=0, blunders_left=0), streams_for(seed))
        got.append(_row(decide(MID.copy(), g, dcfg, FakeGrader(DEEP, GLANCE), maia=fake_maia())))
    assert got == PINNED_DECIDE_MAIA


def test_decide_stand_in_with_clock_today(dcfg):
    fit = load_fit(dcfg, None)
    got = []
    for seed in range(1, 9):
        g = Game(Mood(form_elo=0.0, blunders_total=0, blunders_left=0), streams_for(seed))
        d = decide(MID.copy(), g, dcfg, FakeGrader(DEEP, GLANCE), clock=Clock(180_000, 2000), fit=fit, think_time=5.0)
        got.append(_row(d))
    assert got == PINNED_DECIDE_STAND_IN


def test_decide_blunders_mates_and_misclicks_today(dcfg):
    c = copy.deepcopy(dcfg)
    c["blunders"].update(chance_per_move=1.0, first_move=1)
    got = []
    for seed in range(1, 7):
        g = Game(Mood(form_elo=0.0, blunders_total=1, blunders_left=1), streams_for(seed))
        d = decide(MID.copy(), g, c, FakeGrader(DEEP, GLANCE), maia=fake_maia())
        got.append(_row(d) + f" left={g.mood.blunders_left} tilt={g.mood.tilt_left}")
    mate_board = chess.Board("6k1/5ppp/8/8/8/8/5PPP/R5K1 w - - 0 30")
    mate_deep = {"a1a8": Mate(1), "a1a7": Cp(500), "g1f1": Cp(450), "h2h3": Cp(480), "f2f3": Cp(470)}
    m = copy.deepcopy(dcfg)
    m["mate"]["find_mate_probability"] = 0.5
    m["mate"]["miss_check_depth"] = 0
    for seed in range(1, 7):
        g = Game(Mood(form_elo=0.0, blunders_total=0, blunders_left=0), streams_for(seed))
        got.append(_row(decide(mate_board.copy(), g, m, FakeGrader(mate_deep), maia=fake_maia({"a1a7": 0.5}))))
    k = copy.deepcopy(dcfg)
    k["misclick"].update(chance_per_move=1.0, min_ply=0)
    for seed in range(1, 9):
        g = Game(Mood(form_elo=0.0, blunders_total=0, blunders_left=0), streams_for(seed))
        got.append(_row(decide(MID.copy(), g, k, _AnyPositionGrader(), maia=fake_maia())) + f" misclicks={g.misclicks}")
    assert got == PINNED_DECIDE_SPECIAL


def test_decide_repertoire_today(dcfg):
    book = Book(copy.deepcopy(BOOK_POSITIONS), max_ply=30, min_games=1)
    rep = Repertoire(book, dict(dcfg["repertoire"], consistent=False))
    got = []
    for seed in range(1, 5):
        g = Game(Mood(form_elo=0.0, blunders_total=0, blunders_left=0), streams_for(seed))
        b = chess.Board()
        line = []
        deep = {m.uci(): Cp(10) for m in b.legal_moves}
        for _ in range(4):
            deep = {m.uci(): Cp(10 - i) for i, m in enumerate(sorted(b.legal_moves, key=lambda x: x.uci()))}
            d = decide(b, g, dcfg, FakeGrader(deep), repertoire=rep, maia=fake_maia({}, rest=0.05))
            line.append((d.move.uci(), d.kind, d.details.get("in_repertoire"), d.details.get("book_exit_reason")))
            b.push(d.move)
        got.append(line)
    assert got == PINNED_DECIDE_REPERTOIRE


# ----- grader.py ------------------------------------------------------------------------------------------------

class _FakeAnalysis:
    def __init__(self, infos):
        self.multipv = infos
        self.stopped = False

    def wait(self):
        return None

    def stop(self):
        self.stopped = True


class _FakeEngine:
    def __init__(self, answers):
        self.answers = answers
        self.limits = []

    def analysis(self, board, limit, multipv=1, root_moves=None, game=None):
        self.limits.append(limit.depth)
        return _FakeAnalysis(self.answers.pop(0) if self.answers else [])


def _bare_grader(engine):
    import threading
    g = Grader.__new__(Grader)
    g.engine, g.glancer, g._game = engine, None, None
    g._lock, g._current, g._aborted = threading.Lock(), None, threading.Event()
    return g


def test_grader_analyse_today():
    pv = [chess.Move.from_uci("e2e4")]
    info = {"pv": pv, "score": chess.engine.PovScore(Cp(20), chess.WHITE), "depth": 12}
    eng = _FakeEngine([[], [info]])
    g = _bare_grader(eng)
    out = g.analyse(chess.Board(), chess.engine.Limit(depth=12))
    assert eng.limits == [12, 1] and out[0]["depth"] == 12       # nothing reported: retried once at depth 1
    eng = _FakeEngine([[{"pv": [], "score": info["score"]}, {"pv": pv}]])
    assert _bare_grader(eng).analyse(chess.Board(), chess.engine.Limit(depth=1)) == []   # no retry at depth 1
    eng = _FakeEngine([[info]])
    g = _bare_grader(eng)
    g.abort()
    g.analyse(chess.Board(), chess.engine.Limit(depth=20))
    assert eng.limits == [1] and g.aborted                        # after abort every search is depth 1
    g.reset_abort()
    assert not g.aborted


# ----- uci.py ---------------------------------------------------------------------------------------------------

def _deep_for(board):
    return {m.uci(): Cp(30 - 5 * i) for i, m in enumerate(sorted(board.legal_moves, key=lambda x: x.uci()))}


class _AnyPositionGrader(FakeGrader):
    def __init__(self):
        super().__init__({})

    def analyse(self, board, limit, multipv=1, root_moves=None, _glance=False):
        self.deep = _deep_for(board)
        self.glance_table = {k: v.score() for k, v in self.deep.items()}
        return super().analyse(board, limit, multipv, root_moves, _glance)


def test_uci_transcript_today(tmp_path):
    out = io.StringIO()
    e = UciEngine(out=out, grader_factory=lambda c: _AnyPositionGrader(), maia_factory=lambda c: None)
    cfgfile = tmp_path / "c.toml"
    cfgfile.write_text("[book]\nenabled = false\n[maia]\nenabled = false\n[timing]\nfile = ''\n", encoding="utf-8")
    script = ["uci", f"setoption name ConfigFile value {cfgfile}", "setoption name Seed value 42",
              f"setoption name SessionFile value {tmp_path / 'session.json'}", "setoption name SimulateTime value true",
              "setoption name Nope value 1", "isready", "ucinewgame", "position startpos moves e2e4",
              "go wtime 60000 btime 60000 winc 1000 binc 1000", "position startpos moves e2e4 e7e5 g1f3",
              "go wtime 59000 btime 60000 winc 1000 binc 1000", "position startpos moves e2e4 e7e5 zzzz",
              "frobnicate"]
    moves = []
    for line in script:
        e.handle(line + "\n")
        if line.startswith("go"):
            e._thread.join(10)
            moves.append([x for x in out.getvalue().splitlines() if x.startswith("bestmove")][-1])
    lines = [x for x in out.getvalue().splitlines() if not x.startswith("info depth")]
    assert lines == PINNED_UCI_LINES
    assert moves == PINNED_UCI_MOVES
    assert e.board.move_stack[-1].uci() == "g1f3"                  # R51: a bad position keeps the previous board
    e.shutdown()


def test_uci_continuation_rules_today():
    cont = UciEngine._continues
    b = chess.Board()
    assert cont(None, b, ("startpos", ()), b)
    assert cont(("startpos", ("e2e4",)), b, ("startpos", ("e2e4", "e7e5")), b)
    assert cont(("startpos", ("e2e4", "e7e5")), b, ("startpos", ("e2e4",)), b)           # takeback
    assert not cont(("startpos", ("e2e4",)), b, ("startpos", ()), b)                     # back to start: new game
    assert not cont(("startpos", ("e2e4", "e7e5")), b, ("startpos", ("e2e4", "c7c5")), b)
    after = chess.Board(); after.push_uci("e2e4"); after.push_uci("e7e5")
    far = after.copy(); far.push_uci("g1f3"); far.push_uci("b8c6"); far.push_uci("f1c4")
    assert cont(("x", ()), chess.Board(), ("y", ()), after)                              # two plies: same game
    assert not cont(("x", ()), chess.Board(), ("y", ()), far)                            # five plies: new game


# Pinned values. Generated from the code at b8f3acd; see the module docstring before changing any of them.
PINNED_BLIND = [None, 'pawn_greed', None, 'forks', 'king_safety', None, None, 'king_safety']
PINNED_BOOK_CHOICES = ['d2d4', 'e2e4', 'd2d4', 'e2e4', 'e2e4', 'c2c4', 'c2c4', 'e2e4', 'd2d4', 'd2d4', 'e2e4', 'e2e4']
PINNED_DECIDE_MAIA = ['a2a3 normal middlegame elo=1700.0 window=100.0 consult=True selection=intended blunder_fired=False '
 'candidate_set=a2a3 e1g1 h2h3 draw_seek=3 prior=maia',
 'a2a3 normal middlegame elo=1700.0 window=100.0 consult=True selection=intended blunder_fired=False '
 'candidate_set=a2a3 e1g1 f3e5 draw_seek=3 prior=maia',
 'h2h3 normal middlegame elo=1700.0 window=100.0 consult=True selection=backup blunder_fired=False '
 'candidate_set=f3e5 d1e2 h2h3 draw_seek=3 prior=maia',
 'h2h3 normal middlegame elo=1700.0 window=100.0 consult=True selection=intended blunder_fired=False '
 'candidate_set=h2h3 c3b5 e1g1 draw_seek=3 prior=maia',
 'h2h3 normal middlegame elo=1700.0 window=100.0 consult=True selection=intended blunder_fired=False '
 'candidate_set=h2h3 a2a3 e1g1 draw_seek=3 prior=maia',
 'e1g1 normal middlegame elo=1700.0 window=100.0 consult=True selection=intended blunder_fired=False '
 'candidate_set=e1g1 f3e5 h2h3 draw_seek=3 prior=maia',
 'c3b5 normal middlegame elo=1700.0 window=100.0 consult=True selection=intended blunder_fired=False '
 'candidate_set=c3b5 e1g1 c3a4 draw_seek=3 prior=maia',
 'e1g1 normal middlegame elo=1700.0 window=100.0 consult=True selection=intended blunder_fired=False '
 'candidate_set=e1g1 a2a3 h2h3 draw_seek=3 prior=maia',
 'c3b5 normal middlegame elo=1700.0 window=100.0 consult=True selection=intended blunder_fired=False '
 'candidate_set=c3b5 e1g1 a2a3 draw_seek=3 prior=maia',
 'e1g1 normal middlegame elo=1700.0 window=100.0 consult=True selection=intended blunder_fired=False '
 'candidate_set=e1g1 h2h3 f3h4 draw_seek=3 prior=maia',
 'e1g1 normal middlegame elo=1700.0 window=100.0 consult=True selection=intended blunder_fired=False '
 'candidate_set=e1g1 a2a3 h2h3 draw_seek=3 prior=maia',
 'a2a3 normal middlegame elo=1700.0 window=100.0 consult=True selection=intended blunder_fired=False '
 'candidate_set=a2a3 c3b5 h2h3 draw_seek=3 prior=maia']
PINNED_DECIDE_REPERTOIRE = [[('e2e4', 'book', True, None),
  ('c7c5', 'book', True, None),
  ('g1f3', 'book', True, None),
  ('b7b5', 'normal', False, 'deviation')],
 [('c2c4', 'book', True, None),
  ('e7e5', 'book', True, None),
  ('a2a4', 'normal', False, 'deviation'),
  ('f7f5', 'normal', False, 'deviation')],
 [('c2c4', 'book', True, None),
  ('e7e5', 'book', True, None),
  ('g1f3', 'normal', False, 'deviation'),
  ('e5e4', 'normal', False, 'deviation')],
 [('e2e4', 'book', True, None),
  ('c7c5', 'book', True, None),
  ('g1f3', 'book', True, None),
  ('g8f6', 'normal', False, 'deviation')]]
PINNED_DECIDE_SPECIAL = ['f3e5 blunder middlegame elo=1700.0 window=100.0 consult=True blunder_fired=True blunder_source=maia '
 'candidate_set=a2a3 e1g1 f3e5 draw_seek=3 prior=maia left=0 tilt=5',
 'f3e5 blunder middlegame elo=1700.0 window=100.0 consult=True blunder_fired=True blunder_source=maia '
 'candidate_set=a2a3 e1g1 f3e5 draw_seek=3 prior=maia left=0 tilt=6',
 'f3e5 blunder middlegame elo=1700.0 window=100.0 consult=True blunder_fired=True blunder_source=maia '
 'candidate_set=f3e5 d1e2 h2h3 draw_seek=3 prior=maia left=0 tilt=6',
 'f3e5 blunder middlegame elo=1700.0 window=100.0 consult=True blunder_fired=True blunder_source=maia '
 'candidate_set=h2h3 f3e5 e1g1 draw_seek=3 prior=maia left=0 tilt=3',
 'f3e5 blunder middlegame elo=1700.0 window=100.0 consult=True blunder_fired=True blunder_source=maia '
 'candidate_set=f3e5 a2a3 e1g1 draw_seek=3 prior=maia left=0 tilt=4',
 'f3e5 blunder middlegame elo=1700.0 window=100.0 consult=True blunder_fired=True blunder_source=maia '
 'candidate_set=e1g1 f3e5 h2h3 draw_seek=3 prior=maia left=0 tilt=6',
 'a1a7 mate_miss endgame elo=2100.0 window=40.0 consult=True blunder_fired=False candidate_set=a1a7 a1e1 h2h4 '
 'mate_find_roll=False mate_miss_source=maia_top prior=maia',
 'a1a8 mate endgame elo=2100.0 window=40.0 consult=True blunder_fired=False candidate_set=a1a7 f2f4 a1e1 '
 'mate_find_roll=True prior=maia',
 'a1a7 mate_miss endgame elo=2100.0 window=40.0 consult=True blunder_fired=False candidate_set=a1a7 a1b1 h2h4 '
 'mate_find_roll=False mate_miss_source=maia_top prior=maia',
 'a1a8 mate endgame elo=2100.0 window=40.0 consult=True blunder_fired=False candidate_set=a1a7 a1a8 f2f3 '
 'mate_find_roll=True prior=maia',
 'a1a8 mate endgame elo=2100.0 window=40.0 consult=True blunder_fired=False candidate_set=a1b1 a1a7 g1h1 '
 'mate_find_roll=True prior=maia',
 'a1a8 mate endgame elo=2100.0 window=40.0 consult=True blunder_fired=False candidate_set=a1a7 g1f1 h2h3 '
 'mate_find_roll=True prior=maia',
 'a2a3 normal middlegame elo=1700.0 window=100.0 consult=True selection=intended blunder_fired=False '
 'candidate_set=a2a3 e1g1 h2h3 misclick_reason=no_neighbour draw_seek=6 prior=maia misclicks=0',
 'a2a3 normal middlegame elo=1700.0 window=100.0 consult=True selection=intended blunder_fired=False '
 'candidate_set=a2a3 e1g1 d3h7 misclick_reason=no_neighbour draw_seek=6 prior=maia misclicks=0',
 'b2b3 misclick middlegame elo=1700.0 window=100.0 consult=True selection=backup blunder_fired=False '
 'candidate_set=e1g1 b2b4 h2h3 misclick=True misclick_intended=b2b4 draw_seek=6 prior=maia misclicks=1',
 'c3a4 misclick middlegame elo=1700.0 window=100.0 consult=True selection=backup blunder_fired=False '
 'candidate_set=f3h4 c3b5 e1g1 misclick=True misclick_intended=c3b5 draw_seek=6 prior=maia misclicks=1',
 'a2a3 normal middlegame elo=1700.0 window=100.0 consult=True selection=backup blunder_fired=False '
 'candidate_set=h2h3 a2a3 e1g1 misclick_reason=no_neighbour draw_seek=6 prior=maia misclicks=0',
 'a2a3 fallback middlegame elo=1700.0 window=100.0 consult=True selection_fallback=maia_list blunder_fired=False '
 'candidate_set=e1g1 f3e5 h2h3 misclick_reason=no_neighbour draw_seek=6 prior=maia misclicks=0',
 'c3a4 misclick middlegame elo=1700.0 window=100.0 consult=True selection=intended blunder_fired=False '
 'candidate_set=c3b5 e1g1 a2a3 misclick=True misclick_intended=c3b5 draw_seek=6 prior=maia misclicks=1',
 'a2a3 normal middlegame elo=1700.0 window=100.0 consult=True selection=backup blunder_fired=False '
 'candidate_set=e1g1 a2a3 h2h3 misclick_reason=no_neighbour draw_seek=6 prior=maia misclicks=0']
PINNED_DECIDE_STAND_IN = ['d1e2 normal middlegame elo=1700.0 window=100.0 consult=True blunder_fired=False think_cell=middlegame-mid '
 'think_ms=2909 long_think_fired=False draw_seek=3 prior=stand_in',
 'd1e2 normal middlegame elo=1700.0 window=100.0 consult=True blunder_fired=False think_cell=middlegame-mid '
 'think_ms=3687 long_think_fired=False draw_seek=3 prior=stand_in',
 'e1g1 normal middlegame elo=1700.0 window=100.0 consult=True blunder_fired=False think_cell=middlegame-mid '
 'think_ms=15235 long_think_fired=False draw_seek=3 prior=stand_in',
 'h2h3 normal middlegame elo=1700.0 window=100.0 consult=True blunder_fired=False think_cell=middlegame-mid '
 'think_ms=68550 long_think_fired=True draw_seek=3 prior=stand_in',
 'a2a3 normal middlegame elo=1700.0 window=100.0 consult=True blunder_fired=False think_cell=middlegame-mid '
 'think_ms=72000 long_think_fired=True draw_seek=3 prior=stand_in',
 'd1e2 normal middlegame elo=1700.0 window=100.0 consult=True blunder_fired=False think_cell=middlegame-mid '
 'think_ms=40216 long_think_fired=False draw_seek=3 prior=stand_in',
 'e1g1 normal middlegame elo=1700.0 window=100.0 consult=True blunder_fired=False think_cell=middlegame-mid '
 'think_ms=4227 long_think_fired=False draw_seek=3 prior=stand_in',
 'e1g1 normal middlegame elo=1700.0 window=100.0 consult=True blunder_fired=False think_cell=middlegame-mid '
 'think_ms=3031 long_think_fired=False draw_seek=3 prior=stand_in']
PINNED_ELOS = [1425.0, 1525.0, 1925.0]
PINNED_FEN_DEPTHS = [6, 10, 7, 13, 6]
PINNED_MOOD = [(7.872615, 0, 0.5, 1.0, 0.0, 0.0),
 (-32.127385, 0, 0.657031, 1.3, 0.0, 12.0),
 (36.40252, 0, 0.5, 1.0, 0.0, 0.0),
 (-3.59748, 0, 0.657031, 1.3, 0.0, 12.0),
 (6.387995, 0, 0.5, 1.0, 0.0, 0.0),
 (-33.612005, 0, 0.657031, 1.3, 0.0, 12.0),
 (26.455943, 1, 0.5, 1.0, 0.0, 0.0),
 (-13.544057, 1, 0.657031, 1.3, 0.0, 12.0),
 (17.964582, 0, 0.5, 1.0, 0.0, 0.0),
 (-22.035418, 0, 0.657031, 1.3, 0.0, 12.0),
 (-1.058283, 1, 0.5, 1.0, 0.0, 0.0),
 (-41.058283, 1, 0.657031, 1.3, 0.0, 12.0),
 (-3.116913, 1, 0.5, 1.0, 0.0, 0.0),
 (-43.116913, 1, 0.657031, 1.3, 0.0, 12.0),
 (32.019935, 0, 0.5, 1.0, 0.0, 0.0),
 (-7.980065, 0, 0.657031, 1.3, 0.0, 12.0)]
PINNED_REPERTOIRE = {'moodfish': {'seed': '53b86c9a',
              'counts': (2, 2),
              'first': ['c2c4', 'e2e4'],
              'names': ['white-1 1.c4', 'black-2'],
              'pick_black': 'c7c5',
              'pick_white': 'g1f3',
              'depths': [10, 13],
              'structures': 3,
              'novelty': [0.0, 0.5, 1.0],
              'choose': [1, 0, 0, 0]},
 'alice': {'seed': '7610811c',
           'counts': (2, 2),
           'first': ['e2e4', 'c2c4'],
           'names': ['white-1 1.e4', 'black-2'],
           'pick_black': 'e7e5',
           'pick_white': 'g1f3',
           'depths': [13, 11],
           'structures': 4,
           'novelty': [0.0, 0.0, 1.0],
           'choose': [1, 0, 0, 0]},
 'bob': {'seed': 'e2c6d7be',
         'counts': (2, 2),
         'first': ['e2e4', 'd2d4'],
         'names': ['white-1 1.e4', 'black-2'],
         'pick_black': 'e7e5',
         'pick_white': 'g1f3',
         'depths': [12, 13],
         'structures': 4,
         'novelty': [0.0, 0.0, 1.0],
         'choose': [1, 0, 0, 0]}}
PINNED_SAMPLE = ['d2d4', 'e2e4']
PINNED_SCALE = [0.0, 1.0, 1.0, 1.000297, 1.030225, 1.990528]
PINNED_SESSION = [(1, 1, 101.315831, 0.0, 30.0, True, False, True, 0.61079),
 (1, 2, 101.315831, 8.0, 0.0, False, False, False, 0.61079),
 (1, 3, 101.315831, 8.0, 0.0, False, True, False, 0.61079),
 (1, 4, 101.315831, 8.0, 0.0, False, True, False, 0.61079),
 (2, 1, 212.567714, 0.0, 30.0, True, False, True, 0.389034)]
PINNED_TEMPS = [200.0, 200.0, 112.5, 25.0, 25.0]
PINNED_THEMES_1 = ['loose_pieces']
PINNED_THINK = [(696, 'book', False, False, 0.003164),
 (14989, 'exit', False, False, 0.068134),
 (5977, 'middlegame-mid', False, False, 0.009962),
 (13744, 'middlegame-high', False, True, 0.045813),
 (758, 'endgame-low', False, True, 0.018942),
 (15691, 'nope', True, False, 0.261521),
 (1374, 'book', False, False, 0.006246),
 (23469, 'exit', False, False, 0.106679),
 (41861, 'middlegame-mid', False, False, 0.069768),
 (18197, 'middlegame-high', False, True, 0.060658),
 (597, 'endgame-low', False, True, 0.014914),
 (10061, 'nope', False, False, 0.167684),
 (589, 'book', False, False, 0.002676),
 (11707, 'exit', False, False, 0.053212),
 (18864, 'middlegame-mid', False, False, 0.03144),
 (14156, 'middlegame-high', False, True, 0.047188),
 (606, 'endgame-low', False, True, 0.015161),
 (848, 'nope', False, False, 0.01413)]
PINNED_UCI_LINES = ['id name Moodfish 0.1.0',
 'id author Moodfish contributors',
 'option name ConfigFile type string default <empty>',
 'option name BaseElo type spin default 0 min 0 max 2600',   # R52
 'option name Seed type spin default 0 min 0 max 2147483647',
 'option name Debug type check default false',
 'option name LogFile type string default <empty>',
 'option name SessionFile type string default <empty>',
 'option name SimulateTime type check default false',
 'option name Player type string default <empty>',
 'uciok',
 'info string unknown option: Nope',
 'readyok',
 'bestmove b8c6',
 'bestmove b7b5',
 "info string error: invalid uci: 'zzzz'",
 'info string unknown command: frobnicate']
PINNED_UCI_MOVES = ['bestmove b8c6', 'bestmove b7b5']
