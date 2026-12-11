"""Characterisation tests for moodfish/review: they pin what the review, patterns, judge, narrator and 'Why Moodfish
lost' modules do today (milestone-1-core-engine at 90411b6), so any later change to their output shows up here.

They assert today's behaviour, not the intended one. A deliberate change should update the pinned values in the same
commit, with the reason in the commit message. Oddities that these tests pin on purpose are marked "ODD".

Nothing here needs Stockfish, Maia, a book file or LM Studio: the searches are faked by patching the judge functions
the review imports, Maia and the book are tiny fakes, and the narrator talks to a fake OpenAI-compatible server on
127.0.0.1. Floats are rounded to 6 places so the last bit of a platform's libm doesn't matter.
"""

from __future__ import annotations

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import chess
import chess.pgn
import pytest

from moodfish.review import judge
from moodfish.review import narrator as nar
from moodfish.review import patterns as pat
from moodfish.review import review as rvm
from moodfish.review.judge import Eval, terminal_eval
from moodfish.review.whylost import build_why_lost, load_decision_log

M = chess.Move.from_uci


def r6(x):
    return None if x is None else round(x, 6)


# ---------------------------------------------------------------------------------------------------------------
# judge

def test_win_percent_and_move_accuracy_today():
    assert [r6(judge.win_percent(c)) for c in (-2000, -1000, -300, -50, 0, 50, 300, 1000, 2000)] == \
        [2.455256, 2.455256, 24.88745, 45.410356, 50.0, 54.589644, 75.11255, 97.544744, 97.544744]
    assert [r6(judge.move_accuracy(*p)) for p in [(50, 50), (50, 60), (60, 50), (80, 40), (100, 0), (52.3, 49.9)]] == \
        [100.0, 100.0, 64.579828, 15.909002, 0.0, 90.762583]


def test_game_accuracy_today():
    ww = [52.8, 52.8, 53.2, 51.8, 55.5, 50.9, 97.5, 100.0]
    assert {k: r6(v) for k, v in judge.game_accuracy(ww).items()} == {"white": 92.179363, "black": 25.70955}
    assert {k: r6(v) for k, v in judge.game_accuracy(ww, first_white=False).items()} == \
        {"white": 100.0, "black": 97.432338}
    assert judge.game_accuracy([50.0]) == {"white": None, "black": None}
    assert judge.game_accuracy([50.0, 60.0]) == {"white": 100.0, "black": None}
    long = [50 + ((i * 7) % 23) - 11 for i in range(41)]          # 40 moves: window size 4
    assert {k: r6(v) for k, v in judge.game_accuracy(long).items()} == {"white": 80.666605, "black": 80.919195}


def test_eval_scores_today():
    assert Eval(cp=35).score_cp() == 35.0 and Eval(cp=35).sort_key() == 35.0
    assert Eval(mate=3).score_cp() == 1000 and Eval(mate=3).sort_key() == 99997
    assert Eval(mate=-2).score_cp() == -1000 and Eval(mate=-2).sort_key() == -99998
    assert Eval(mate=0, terminal="checkmate").score_cp() == -1000     # mate 0 (being mated) counts as -1000
    assert Eval(cp=5, pv=[M("e2e4")], depth=9).as_json() == \
        {"cp": 5, "mate": None, "pv": ["e2e4"], "depth": 9, "terminal": None}


def test_terminal_eval_today():
    def t(fen):
        e = terminal_eval(chess.Board(fen))
        return None if e is None else (e.cp, e.mate, e.terminal)
    assert t("4k3/4Q3/4K3/8/8/8/8/8 b - - 0 1") == (None, 0, "checkmate")
    # ODD: stalemate is labelled "draw" (the Eval docstring also lists "stalemate", which nothing returns).
    assert t("7k/5Q2/6K1/8/8/8/8/8 b - - 0 1") == (0, None, "draw")
    assert t("4k3/8/8/8/8/8/8/4K3 w - - 0 1") == (0, None, "draw")             # insufficient material
    assert t("4k3/8/8/8/8/8/8/R3K3 w - - 100 80") == (0, None, "draw")
    # ODD: a position one move short of the fifty-move rule (halfmove 99) is already a draw: can_claim_fifty_moves
    # counts a claim the side to move could make with its next move, so the review never searches it.
    assert t("4k3/8/8/8/8/8/8/R3K3 w - - 99 80") == (0, None, "draw")
    assert t(chess.STARTING_FEN) is None
    b = chess.Board()
    for mv in ["g1f3", "g8f6", "f3g1", "f6g8"] * 2:
        b.push_uci(mv)
    assert terminal_eval(b).terminal == "draw"                                 # third repetition


def test_default_workers_off_windows_is_one_per_core(monkeypatch):
    monkeypatch.setattr(judge, "free_commit_mb", lambda: None)
    monkeypatch.setattr(judge.os, "cpu_count", lambda: 12)
    assert judge.default_workers() == 12 and judge.default_workers(64) == 12
    monkeypatch.setattr(judge.os, "cpu_count", lambda: None)
    assert judge.default_workers() == 2
    monkeypatch.setattr(judge, "free_commit_mb", lambda: 1000.0)               # Windows with little commit left
    monkeypatch.setattr(judge.os, "cpu_count", lambda: 12)
    assert judge.default_workers() == 2 and judge.default_workers(64) == 2
    monkeypatch.setattr(judge, "free_commit_mb", lambda: 4000.0)
    assert judge.default_workers() == 8 and judge.default_workers(64) == 7


class _FakeEngine:
    """Stands in for chess.engine.SimpleEngine in analyse_positions / analyse_moves."""

    def __init__(self, calls):
        self.calls = calls

    def configure(self, opts):
        self.calls.append(("configure", tuple(sorted(opts.items()))))

    def analyse(self, board, limit, multipv=None, root_moves=None, game=None):
        self.calls.append(("analyse", board.fen(), limit.depth, multipv, tuple(m.uci() for m in root_moves or ())))
        if multipv is None:
            mv = next(iter(board.legal_moves))
            return {"score": chess.engine.PovScore(chess.engine.Cp(len(board.move_stack) * 10), board.turn),
                    "pv": [mv], "depth": limit.depth}
        out = []
        for i, mv in enumerate(root_moves):
            score = chess.engine.Mate(2) if i == 0 else chess.engine.Cp(-i * 25)
            out.append({"score": chess.engine.PovScore(score, board.turn), "pv": [mv], "depth": limit.depth})
        return out

    def quit(self):
        self.calls.append(("quit",))


def test_analyse_positions_and_moves_with_a_fake_engine_today(monkeypatch):
    calls = []
    monkeypatch.setattr(judge, "_popen", lambda sf: _FakeEngine(calls))
    start = chess.Board()
    e4 = start.copy()
    e4.push_uci("e2e4")
    mated = chess.Board("4k3/4Q3/4K3/8/8/8/8/8 b - - 0 1")
    seen = []
    out = judge.analyse_positions("sf", [start, mated, e4], depth=7, workers=1, progress=lambda d, n: seen.append((d, n)))
    assert [(e.cp, e.mate, [m.uci() for m in e.pv], e.depth, e.terminal) for e in out] == \
        [(0, None, ["g1h3"], 7, None), (None, 0, [], 0, "checkmate"), (10, None, ["g8h6"], 7, None)]
    assert seen == [(1, 3), (2, 3)]              # ODD: progress counts searches against all boards, terminal ones too
    assert calls[0] == ("configure", (("Hash", 32), ("Threads", 1))) and calls[-1] == ("quit",)
    assert [c[0] for c in calls].count("analyse") == 2

    calls.clear()
    res = judge.analyse_moves("sf", [(start, [M("e2e4"), M("d2d4")]), (e4, [])], depth=5, workers=3, hash_mb=64)
    assert [{m.uci(): (e.cp, e.mate) for m, e in r.items()} for r in res] == \
        [{"e2e4": (None, 2), "d2d4": (-25, None)}, {}]
    assert calls == [("configure", (("Hash", 64), ("Threads", 1))),
                     ("analyse", chess.STARTING_FEN, 5, 2, ("e2e4", "d2d4")), ("quit",)]


def test_analyse_positions_reraises_an_engine_error(monkeypatch):
    def boom(sf):
        raise FileNotFoundError("no stockfish")
    monkeypatch.setattr(judge, "_popen", boom)
    with pytest.raises(FileNotFoundError):
        judge.analyse_positions("sf", [chess.Board()], workers=1)


# ---------------------------------------------------------------------------------------------------------------
# review: helpers

def test_classifiers_today():
    assert [rvm.classify(d) for d in (4.99, 5.0, 9.99, 10.0, 14.99, 15.0)] == \
        [None, "inaccuracy", "inaccuracy", "mistake", "mistake", "blunder"]
    assert [r6(rvm.win_uncapped(c)) for c in (-30000, -1500, 0, 1500, 30000)] == \
        [0.0, 0.397749, 50.0, 99.602251, 100.0]
    assert rvm.class_win(None, 3) == 100.0 and rvm.class_win(500, -1) == 0.0 and rvm.class_win(None, None) == 50.0
    cm = rvm.classify_move
    assert [cm(0, None, cp, None) for cp in (-50, -60, -110, -160, -170)] == \
        [None, "inaccuracy", "inaccuracy", "mistake", "blunder"]
    assert cm(None, None, None, None) is None
    # Walking into mate (Lichess's MateCreated), by the score before.
    assert [cm(cp, None, None, -4) for cp in (-1000, -800, -100)] == ["inaccuracy", "mistake", "blunder"]
    # Throwing a mate away (MateLost), by the score after; a mate against counts as 0 cp.
    assert [cm(None, 3, cp, None) for cp in (1000, 800, 100)] == ["inaccuracy", "mistake", "blunder"]
    assert cm(None, 3, None, -2) == "blunder"
    assert cm(None, 2, None, 5) is None and cm(None, -3, None, -1) is None   # a slower mate; already being mated
    assert cm(None, None, None, 2) is None                                   # a mate for the mover appearing
    assert [rvm.band(f) for f in (0.5, 0.49, 0.2, 0.19, 0.0, -0.1)] == \
        [rvm.BANDS[0][1:], rvm.BANDS[1][1:], rvm.BANDS[1][1:], rvm.BANDS[2][1:], rvm.BANDS[2][1:], rvm.BANDS[2][1:]]


@pytest.mark.parametrize("pgn, message", [
    ("", "No game found in the PGN."),
    ('[Result "*"]\n\n1. e4 *\n', "Only finished games can be reviewed: this game's result is '*' (unfinished)."),
    ('[Result "1-0"]\n[Variant "Atomic"]\n\n1. e4 1-0\n', "Only standard chess can be reviewed (this game is Atomic)."),
    ('[Result "1-0"]\n\n1-0\n', "The game has no moves."),
    ('[Result "1-0"]\n\n1. e4 e5 2. Ke3 1-0\n', "The PGN has errors: illegal san: 'Ke3' in "
                                                 "rnbqkbnr/pppp1ppp/8/4p3/4P3/8/PPPP1PPP/RNBQKBNR w KQkq - 0 2"),
])
def test_read_game_refusals_today(pgn, message):
    with pytest.raises(rvm.ReviewError) as e:
        rvm.read_game(pgn)
    assert str(e.value) == message


def test_ratings_today():
    def rt(**h):
        return {c: (p["rating"], p["maia_rating"], p["source"], p["pgn_elo"], p["is_moodfish"])
                for c, p in rvm.ratings(chess.pgn.Headers(**h)).items()}
    assert rt(White="Moodfish (Beginner: about 1000)", Black="Ann", BlackElo="1234") == {
        "white": (1000, 1000, "Moodfish's level (about 1000, from its name)", None, True),
        "black": (1000, 1000, "default: the level of the Moodfish this player faced", "1234", False)}
    assert rt(White="Ann", Black="Bob", WhiteElo="-") == {
        "white": (1500, 1500, "default: 1500 (no Moodfish in this game)", None, False),
        "black": (1500, 1500, "default: 1500 (no Moodfish in this game)", None, False)}
    # A Moodfish without a level in its name is flagged as Moodfish but rated like anyone else.
    assert rt(White="moodfish", Black="Moodfish (Master: about 2900)") == {
        "white": (2900, 2600, "default: the level of the Moodfish this player faced", None, True),
        "black": (2900, 2600, "Moodfish's level (about 2900, from its name)", None, True)}
    h = chess.pgn.Headers(White="Ann", Black="Moodfish (about 400)")
    out = rvm.ratings(h, opponent_setting=2200)
    assert (out["white"]["rating"], out["white"]["source"]) == (2200, "the review's opponent-rating setting")
    assert (out["black"]["rating"], out["black"]["maia_rating"]) == (400, 600)


def test_clock_facts_and_formatting_today():
    game = rvm.read_game('[Result "1-0"]\n[TimeControl "60+1"]\n\n1. e4 { [%clk 0:01:00] } e5 { [%clk 0:00:55.5] } '
                         '2. Nf3 { [%clk 0:00:58] } Nc6 3. Bb5 { [%clk 0:01:05] } 1-0\n')
    assert rvm._clock_facts(list(game.mainline()), game.headers) == [
        {"left_s": 60.0, "spent_s": 1.0}, {"left_s": 55.5, "spent_s": 5.5}, {"left_s": 58.0, "spent_s": 3.0},
        {"left_s": None, "spent_s": None}, {"left_s": 65.0, "spent_s": 0.0}]
    game.headers["TimeControl"] = "40/7200:3600"           # no start or increment: the first move has no time spent
    assert rvm._clock_facts(list(game.mainline()), game.headers)[:3] == [
        {"left_s": 60.0, "spent_s": None}, {"left_s": 55.5, "spent_s": None}, {"left_s": 58.0, "spent_s": 2.0}]
    assert [rvm.fmt_clock(s) for s in (None, -3, 0.04, 9.94, 9.96, 10, 59.5, 61, 3599.4, 3600, 7322)] == \
        [None, "0.0 s", "0.0 s", "9.9 s", "10.0 s", "0:10", "1:00", "1:01", "59:59", "1:00:00", "2:02:02"]


def test_lines_key_moments_and_names_today():
    b = chess.Board()
    b.push_uci("e2e4")
    assert rvm._san_line(b, [M("e7e5"), M("g1f3"), M("e1e3"), M("b8c6")]) == ["e5", "Nf3"]   # stops at illegal
    assert rvm._numbered(b, ["e5", "Nf3", "Nc6", "Bb5"]) == "1... e5 2. Nf3 Nc6 3. Bb5"
    assert rvm._numbered(chess.Board(), ["e4", "e5", "Nf3"]) == "1. e4 e5 2. Nf3"
    moves = [{"ply": p, "number": p // 2 + 1, "colour": "white" if p % 2 == 0 else "black", "class": c, "drop": d}
             for p, c, d in [(0, "book", 0), (2, "blunder", 30), (4, "mistake", 12), (6, "blunder", 30),
                             (8, "inaccuracy", 6), (10, "mistake", 11), (12, "inaccuracy", 5), (14, None, 3),
                             (16, "blunder", 20), (18, "mistake", 10), (20, "inaccuracy", 7), (22, "blunder", 25),
                             (1, "blunder", 40)]]
    assert rvm.pick_key_moments(moves, "white") == [2, 10, 16, 22]
    assert rvm.pick_key_moments(moves, "white", gap=1) == [2, 4, 6, 16, 22]
    assert rvm.pick_key_moments(moves, "black") == [1]
    assert [rvm.short_name(n) for n in ("Moodfish (Beginner: about 1000)", "(only brackets)", "Ann")] == \
        ["Moodfish", "(only brackets)", "Ann"]


def _moment(cls="mistake", pattern=None, find=None, clock_text=None, best="Nxe5", after_line="14. Qxg4"):
    return {"class": cls, "pattern": pattern, "find": find, "clock_text": clock_text,
            "facts": {"player": "Ann", "move_label": "13... Qf6", "san": "Qf6", "win_before": 20, "win_after": 4,
                      "drop": 16, "best": best, "best_line": "13... Nxe5 14. dxe5" if best else "",
                      "after_line": after_line}}


PLAYER = {"maia_rating": 1100}
PATTERNS = {
    "into_mate": {"name": "into_mate", "mate_in": 2},
    "missed_mate": {"name": "missed_mate", "mate_in": 3, "best": "Qh7+"},
    "hanging": {"name": "hanging", "piece": "knight", "square": "g4", "reply": "Qxg4", "undefended": False},
    "free_piece": {"name": "free_piece", "piece": "rook", "square": "a8", "best": "Bxa8"},
    "fork_against": {"name": "fork_against", "move": "Nc7+", "targets": ["rook", "king"]},
    "fork_missed": {"name": "fork_missed", "move": "Nc7+", "targets": ["rook", "king"]},
    "pin_against": {"name": "pin_against", "move": "Bb5", "targets": ["knight", "king"]},
    "skewer_missed": {"name": "skewer_missed", "move": "Rh5+", "targets": ["king", "rook"]},
}


def test_plain_sentences_today():
    head = "13... Qf6 was a mistake: Ann's winning chances went from 20% to 4%."
    tail = " Better was Nxe5 (13... Nxe5 14. dxe5)."
    assert rvm.plain_sentence(_moment(), PLAYER) == head + " Stockfish's line after it: 14. Qxg4." + tail
    assert rvm.plain_sentence(_moment("inaccuracy", best=None, after_line=""), PLAYER) == \
        "13... Qf6 was an inaccuracy: Ann's winning chances went from 20% to 4%."
    expect = {
        "into_mate": " It walks into a forced mate in 2: 14. Qxg4." + tail,
        "missed_mate": " It missed a forced mate in 3, starting with Qh7+.",
        "hanging": " It left the knight on g4 hanging, where a cheaper piece can take it: Qxg4 takes it." + tail,
        "free_piece": " It missed a free rook on a8: Bxa8 wins it.",
        "fork_against": " It allows a fork: Nc7+ attacks the rook and the king." + tail,
        "fork_missed": " Nc7+ would have forked the rook and the king." + tail,
        "pin_against": " It allows Bb5, which pins the knight and the king." + tail,
        "skewer_missed": " Rh5+ would have skewered the king and the rook." + tail,
    }
    for name, p in PATTERNS.items():
        assert rvm.plain_sentence(_moment(pattern=p), PLAYER) == head + expect[name], name
    m = _moment(find={"band_text": "Few players at this level find a good move here", "pct": 12},
                clock_text="0:41 left on the clock.")
    assert rvm.plain_sentence(m, PLAYER).endswith(
        tail + " Few players at this level find a good move here: Maia at 1100 plays a good move 12% of the time."
        " 0:41 left on the clock.")


def test_book_set_today():
    class FakeBook:
        def moves(self, board):
            return [(M("e2e4"), 5), (M("d2d4"), 3)] if board.fen() == chess.STARTING_FEN else []
    game = rvm.read_game('[Result "1-0"]\n\n1. e4 e5 2. Bc4 Nc6 3. Qh5 Nf6 4. Qxf7# 1-0\n')
    b, epd = game.board(), []
    for node in game.mainline():
        b.push(node.move)
        epd.append(b.epd())
    openings = {epd[1]: ["C20", "King's Pawn Game"], epd[2]: ["C23", "Bishop's Opening"],
                epd[4]: ["C23", "Wayward Queen Trap"]}
    assert rvm._book_set(game, FakeBook(), openings) == (3, "C23", "Wayward Queen Trap")
    assert rvm._book_set(game, None, openings) == (0, "C23", "Wayward Queen Trap")
    openings[epd[0]] = ["B00", "King's Pawn"]
    assert rvm._book_set(game, None, openings) == (3, "C23", "Wayward Queen Trap")
    openings[epd[0]] = ["B00", "Mate Trap"]                   # trap and mate names are never book
    assert rvm._book_set(game, None, openings)[0] == 0


# ---------------------------------------------------------------------------------------------------------------
# review: build_review with faked searches

def _faked(monkeypatch, evals, move_scores=None):
    def positions(sf, boards, depth=20, workers=None, progress=None):
        return [terminal_eval(b) or evals[i] for i, b in enumerate(boards)]

    def moves(sf, jobs, depth=20, workers=4, hash_mb=16):
        return [{mv: move_scores.get(mv.uci(), Eval(cp=-300)) for mv in mvs} for _, mvs in jobs]
    monkeypatch.setattr(rvm, "analyse_positions", positions)
    monkeypatch.setattr(rvm, "analyse_moves", moves)


class _FakeMaia:
    TABLE = {"g8f6": 0.5, "g7g6": 0.25, "d8e7": 0.15, "d8f6": 0.06, "a7a6": 0.04}

    def probabilities(self, board, mine, theirs):
        return {mv: self.TABLE[mv.uci()] for mv in board.legal_moves if mv.uci() in self.TABLE}


class _FakeBook:
    def moves(self, board):
        return [(M("e2e4"), 5), (M("d2d4"), 3)] if board.fen() == chess.STARTING_FEN else []


PGN_SCHOLAR = """[Event "Casual"]
[White "Moodfish (Beginner: about 1000)"]
[Black "Visitor"]
[WhiteElo "?"]
[BlackElo "1234"]
[Result "1-0"]
[TimeControl "300+2"]
[Termination "Normal"]

1. e4 { [%clk 0:05:01] } e5 { [%clk 0:04:58] } 2. Bc4 { [%clk 0:04:55] } Nc6 { [%clk 0:04:40] }
3. Qh5 { [%clk 0:04:50] } Nf6 { [%clk 0:04:41.5] } 4. Qxf7# { [%clk 0:04:49] } 1-0
"""


def _rows(rv):
    return [(m["san"], m["class"], m["book"], m["win_before"], m["win_after"], m["drop"], m["best"],
             m["best_line"], m["after_line"], m["clock_left_s"], m["clock_spent_s"], [p["name"] for p in m["patterns"]])
            for m in rv["moves"]]


def test_build_review_scholars_mate_today(monkeypatch):
    evals = [Eval(cp=30, pv=[M("e2e4"), M("e7e5")], depth=12), Eval(cp=-30, pv=[M("e7e5")], depth=12),
             Eval(cp=35, pv=[M("g1f3"), M("b8c6")], depth=12), Eval(cp=-20, pv=[M("b8c6")], depth=12),
             Eval(cp=60, pv=[M("g1f3"), M("g8f6")], depth=12),
             Eval(cp=-10, pv=[M("g7g6"), M("h5f3"), M("g8f6")], depth=12), Eval(mate=1, pv=[M("h5f7")], depth=12)]
    scores = {"g7g6": Eval(cp=-10), "g8f6": Eval(mate=-1), "d8e7": Eval(cp=-15), "d8f6": Eval(cp=-40)}
    _faked(monkeypatch, evals, scores)
    b = chess.Board()
    epd = []
    for san in ("e4", "e5", "Bc4", "Nc6", "Qh5"):
        b.push_san(san)
        epd.append(b.epd())
    openings = {epd[0]: ["B00", "King's Pawn"], epd[1]: ["C20", "King's Pawn Game"],
                epd[2]: ["C23", "Bishop's Opening"], epd[4]: ["C23", "Wayward Queen Trap"]}
    rv = rvm.build_review(PGN_SCHOLAR, "sf", maia=_FakeMaia(), book=_FakeBook(), openings=openings, depth=12,
                          workers=1, source="test.pgn")
    assert _rows(rv) == [
        ("e4", "book", True, 52.8, 52.8, 0.0, "e4", ["e4", "e5"], ["e5"], 301.0, 1.0, []),
        ("e5", "book", True, 47.2, 46.8, 0.5, "e5", ["e5"], ["Nf3", "Nc6"], 298.0, 4.0, []),
        ("Bc4", "book", True, 53.2, 51.8, 1.4, "Nf3", ["Nf3", "Nc6"], ["Nc6"], 295.0, 8.0, []),
        ("Nc6", None, False, 48.2, 44.5, 3.7, "Nc6", ["Nc6"], ["Nf3", "Nf6"], 280.0, 20.0, []),
        ("Qh5", None, False, 55.5, 50.9, 4.6, "Nf3", ["Nf3", "Nf6"], ["g6", "Qf3", "Nf6"], 290.0, 7.0, []),
        ("Nf6", "blunder", False, 49.1, 0.0, 49.1, "g6", ["g6", "Qf3", "Nf6"], ["Qxf7#"], 281.5, 0.5, ["into_mate"]),
        ("Qxf7#", None, False, 100.0, 100.0, 0.0, "Qxf7#", ["Qxf7#"], [], 289.0, 3.0, []),
    ]
    # ODD: the class and the shown win% use uncapped scores (Nf6 drops to 0%), while the accuracy graph keeps
    # Lichess's capped one, so White's win% after Nf6 reads 97.5, not 100.
    assert rv["white_wins"] == [52.8, 52.8, 53.2, 51.8, 55.5, 50.9, 97.5, 100.0]
    assert rv["summary"] == {
        "white": {"accuracy": 92.2, "moves": 4, "book": 2, "blunder": 0, "mistake": 0, "inaccuracy": 0},
        "black": {"accuracy": 25.7, "moves": 3, "book": 1, "blunder": 1, "mistake": 0, "inaccuracy": 0}}
    assert rv["book_plies"] == 3
    # ODD: the opening is named after the last named position reached, even a trap line after the book ended.
    assert rv["opening"] == {"eco": "C23", "name": "Wayward Queen Trap"}
    assert rv["key_moments"] == {"white": [], "black": [5]}
    assert rv["findability_bands"] == {"white": {"most": 0, "some": 0, "few": 0, "unknown": 0},
                                       "black": {"most": 0, "some": 1, "few": 0, "unknown": 0}}
    assert rv["patterns_fired"] == {"into_mate": 1}
    assert (rv["has_clock"], rv["depth"], rv["findability_depth"], rv["source"], rv["narrator"]) == \
        (True, 12, 12, "test.pgn", None)
    assert (rv["result"], rv["termination"], rv["format"]) == ("1-0", "Normal", 1)
    assert rv["players"]["black"] == {"name": "Visitor", "rating": 1000, "maia_rating": 1000,
                                      "source": "default: the level of the Moodfish this player faced",
                                      "scale": "Maia's (Lichess) scale", "pgn_elo": "1234", "is_moodfish": False}
    assert set(rv["timing"]) == {"search_s", "maia_s", "findability_search_s", "total_s"}
    nf6 = rv["moves"][5]
    assert nf6["find"] == {"findability": 0.46, "pct": 46, "band": "some",
                           "band_text": "Some players at this level find a good move here", "judged_mass": 0.96,
                           "judged_moves": 4, "good_moves": ["g6", "Qe7", "Qf6"], "played_prob": 0.5}
    assert nf6["facts"] == {"player": "Visitor", "move_label": "3... Nf6", "san": "Nf6", "class": "blunder",
                            "win_before": 49, "win_after": 0, "drop": 49, "best": "g6",
                            "best_line": "3... g6 4. Qf3 Nf6", "after_line": "4. Qxf7#"}
    assert nf6["clock_text"] == "4:42 left on the clock, played in under a second."
    assert nf6["plain"] == ("3... Nf6 was a blunder: Visitor's winning chances went from 49% to 0%. It walks into a "
                            "forced mate in 1: 4. Qxf7#. Better was g6 (3... g6 4. Qf3 Nf6). Some players at this level "
                            "find a good move here: Maia at 1000 plays a good move 46% of the time. 4:42 left on the "
                            "clock, played in under a second.")
    assert nf6["pattern"] == {"name": "into_mate", "mate_in": 1, "line": ["Qxf7#"], "played": "Nf6"}
    assert nf6["narration"] is None
    assert nf6["eval_after"] == {"cp": None, "mate": 1, "pv": ["h5f7"], "depth": 12, "terminal": None}
    assert rv["moves"][6]["eval_after"] == {"cp": None, "mate": 0, "pv": [], "depth": 0, "terminal": "checkmate"}
    assert json.loads(json.dumps(rv)) == rv                     # R11: the review is plain JSON


PGN_ENDGAME = """[White "Alice"]
[Black "Bob"]
[Result "1-0"]
[SetUp "1"]
[FEN "4k3/8/8/3n4/8/8/3Q4/4K3 b - - 0 40"]
[Opening "Endgame"]
[ECO "E99"]
[TimeControl "-"]

40... Nf4 41. Qxf4 Kd7 42. Qf7+ Kd6 1-0
"""


def test_build_review_from_a_position_without_maia_today(monkeypatch):
    evals = [Eval(cp=-50, pv=[M("d5b6"), M("d2d4")], depth=10),
             Eval(cp=900, pv=[M("d2f4"), M("e8d7"), M("f4f7")], depth=10), Eval(cp=-950, pv=[M("e8d7")], depth=10),
             Eval(mate=8, pv=[M("f4f5"), M("d7d6")], depth=10), Eval(cp=-1200, pv=[M("d7d6"), M("f7e8")], depth=10),
             Eval(mate=6, pv=[M("f7e8")], depth=10)]
    _faked(monkeypatch, evals)
    rv = rvm.build_review(PGN_ENDGAME, "sf", depth=10, workers=1, opponent_rating=1800)
    assert _rows(rv) == [
        ("Nf4", "blunder", False, 45.4, 3.5, 41.9, "Nb6", ["Nb6", "Qd4"], ["Qxf4", "Kd7", "Qf7+"], None, None,
         ["hanging"]),
        ("Qxf4", None, False, 96.5, 97.1, 0.0, "Qxf4", ["Qxf4", "Kd7", "Qf7+"], ["Kd7"], None, None, []),
        # Kd7 walks into a mate (Lichess's MateCreated would call it a mistake), but it is Stockfish's own first
        # choice, so it is never classed.
        ("Kd7", None, False, 2.9, 0.0, 2.9, "Kd7", ["Kd7"], ["Qf5+", "Kd6"], None, None, []),
        # ODD: an inaccuracy (throwing a mate in 8 away) with a drop of only 1.2 points ...
        ("Qf7+", "inaccuracy", False, 100.0, 98.8, 1.2, "Qf5+", ["Qf5+", "Kd6"], ["Kd6", "Qe8"], None, None,
         ["missed_mate"]),
        ("Kd6", None, False, 1.2, 0.0, 1.2, "Kd6", ["Kd6", "Qe8"], ["Qe8"], None, None, []),
    ]
    # ... and White's accuracy stays 100.0 beside that inaccuracy, because accuracy uses the capped win%.
    assert rv["summary"] == {
        "white": {"accuracy": 100.0, "moves": 2, "book": 0, "blunder": 0, "mistake": 0, "inaccuracy": 1},
        "black": {"accuracy": 27.3, "moves": 3, "book": 0, "blunder": 1, "mistake": 0, "inaccuracy": 0}}
    assert rv["white_wins"] == [54.6, 96.5, 97.1, 97.5, 97.5, 97.5]
    assert rv["opening"] == {"eco": "E99", "name": "Endgame"} and rv["book_plies"] == 0
    assert rv["key_moments"] == {"white": [3], "black": [0]}
    assert rv["findability_bands"]["white"] == {"most": 0, "some": 0, "few": 0, "unknown": 1}
    assert rv["patterns_fired"] == {"hanging": 1, "missed_mate": 1}
    assert rv["has_clock"] is False and rv["moves"][0]["clock_text"] is None
    assert {c: (p["rating"], p["source"]) for c, p in rv["players"].items()} == {
        "white": (1800, "the review's opponent-rating setting"), "black": (1800, "the review's opponent-rating setting")}
    assert rv["moves"][0]["plain"] == (
        "40... Nf4 was a blunder: Bob's winning chances went from 45% to 4%. It left the knight on f4 hanging, with "
        "nothing defending it: Qxf4 takes it. Better was Nb6 (40... Nb6 41. Qd4).")
    assert rv["moves"][3]["plain"] == (
        "42. Qf7+ was an inaccuracy: Alice's winning chances went from 100% to 99%. It missed a forced mate in 8, "
        "starting with Qf5+.")
    assert "find" not in rv["moves"][0]


# ---------------------------------------------------------------------------------------------------------------
# patterns

def B(fen):
    return chess.Board(fen)


def test_pattern_primitives_today():
    assert pat.fork_targets(B("r3k3/8/8/3N4/8/8/8/4K3 w - - 0 1"), M("d5c7")) == [chess.A8, chess.E8]
    assert pat.fork_targets(B("r3k3/8/8/3N4/8/8/8/4K3 w - - 0 1"), M("d5b6")) == []
    assert pat.line_tactic(B("4k3/8/2n5/8/8/8/8/4KB2 w - - 0 1"), M("f1b5")) == ("pin", chess.C6, chess.E8)
    assert pat.line_tactic(B("8/8/8/1r2k3/8/8/8/4K2R w - - 0 1"), M("h1h5")) == ("skewer", chess.E5, chess.B5)
    assert pat.line_tactic(B("r3k3/8/8/3N4/8/8/8/4K3 w - - 0 1"), M("d5c7")) is None   # not a slider
    assert pat.balance(B("r3k3/p7/8/3N4/8/8/8/4K3 b - - 0 1"), chess.WHITE) == -3
    assert pat.net(B("4k3/8/8/3n4/8/8/8/3RK3 w - - 0 1"), [M("d1d5")], chess.WHITE) == 3
    assert pat.net(B("4k3/8/8/3n4/8/8/8/3RK3 w - - 0 1"), [], chess.WHITE) == 0
    assert [pat.family(n) for n in pat.PRIORITY] == ["into_mate", "missed_mate", "fork", "pin_skewer", "pin_skewer",
                                                     "hanging", "fork", "pin_skewer", "pin_skewer", "free_piece"]


@pytest.mark.parametrize("fen, played, after_line, best_line, before_mate, after_mate, expected", [
    ("r3k3/p7/8/3N4/8/8/8/4K3 b - - 0 1", "a7a6", ["d5c7", "e8d7", "c7a8"], ["a8d8"], None, None,
     [{"name": "fork_against", "kind": "fork", "move": "Nc7+", "square": "c7", "piece": "knight",
       "targets": ["rook", "king"], "target_squares": ["a8", "e8"], "line": ["Nc7+", "Kd7", "Nxa8"], "played": "a6"}]),
    ("4k3/8/8/3n4/8/8/8/3RK3 w - - 0 1", "e1e2", ["e8d7"], ["d1d5", "e8e7"], None, None,
     [{"name": "free_piece", "piece": "knight", "square": "d5", "best": "Rxd5", "undefended": True,
       "line": ["Rxd5", "Ke7"], "played": "Ke2"}]),
    ("8/8/8/1r2k3/8/8/8/4K2R w - - 0 1", "e1e2", ["b5b2", "e2e3"], ["h1h5", "e5d4", "h5b5"], None, None,
     [{"name": "skewer_missed", "kind": "skewer", "move": "Rh5+", "square": "h5", "piece": "rook",
       "targets": ["king", "rook"], "target_squares": ["e5", "b5"], "best": "Rh5+", "line": ["Rh5+", "Kd4", "Rxb5"],
       "played": "Ke2"}]),
    ("4k3/8/2n5/8/8/8/8/4KB2 w - - 0 1", "e1e2", ["c6d4", "e2d3"], ["f1b5", "e8f8", "b5c6"], None, None,
     [{"name": "pin_missed", "kind": "pin", "move": "Bb5", "square": "b5", "piece": "bishop",
       "targets": ["knight", "king"], "target_squares": ["c6", "e8"], "best": "Bb5", "line": ["Bb5", "Kf8", "Bxc6"],
       "played": "Ke2"}]),
    ("6k1/5ppp/8/8/8/8/8/R5K1 w - - 0 1", "a1a2", ["g8f8"], ["a1a8"], 1, None,
     [{"name": "missed_mate", "mate_in": 1, "best": "Ra8#", "line": ["Ra8#"], "played": "Ra2"}]),
    ("6k1/5ppp/8/8/8/8/8/R5K1 w - - 0 1", "a1a8", [], ["a1a8"], 1, None, []),     # the move mates: nothing to say
    ("4k3/8/8/3n4/8/8/3Q4/4K3 b - - 0 40", "d5f4", ["d2f4", "e8d7", "f4f7"], ["d5b6", "d2d4"], None, None,
     [{"name": "hanging", "piece": "knight", "square": "f4", "reply": "Qxf4", "undefended": True,
       "line": ["Qxf4", "Kd7", "Qf7+"], "played": "Nf4"}]),
])
def test_detect_today(fen, played, after_line, best_line, before_mate, after_mate, expected):
    assert pat.detect(B(fen), M(played), [M(u) for u in after_line], [M(u) for u in best_line],
                      before_mate, after_mate) == expected


# ---------------------------------------------------------------------------------------------------------------
# narrator: pure functions

ALLOWED = {"player", "move", "class_phrase", "better"}


@pytest.mark.parametrize("template, reason", [
    ("", "empty"),
    ("x" * 701, "too long"),
    ("{player} played {foo}.", "placeholder not given: foo"),
    ("Nothing here.", "no placeholders"),
    ("{player} played {move", "broken placeholder"),
    ("{player} played Nf3.", "move outside the placeholders: 'Nf3'"),
    ("{player} moved to e4 {move}.", "move outside the placeholders: 'e4'"),
    ("{player} lost 3 {move}.", "number outside the placeholders: '3'"),
    ("{player} lost two {move}.", "number word outside the placeholders: 'two'"),
    ("{player} lost a knight {move}.", "piece outside the placeholders: 'knight'"),
    ("{player} as White {move}.", "colour outside the placeholders: 'White'"),
    ("{player} {move} was a blunder.", "class outside the placeholders: 'blunder'"),
    ("{player} {move} left a threat.", "claim outside the placeholders: 'threat'"),
    ("{player} {move} hangs.", "pattern outside the placeholders: 'hangs'"),
    ("{player} played {move}, {class_phrase}. {better} was better.", None),
    ("No one saw {move} coming, this one was {class_phrase}.", None),     # "one" is not a number word
])
def test_fact_check_today(template, reason):
    assert nar.fact_check(template, ALLOWED) == reason


def test_banned_check_and_structured_parsing_today():
    assert nar.banned_check("{player} blundered with {move}") == "banned word: 'blundered'"
    assert nar.banned_check("{class_phrase} inaccuracy") == "banned word: 'inaccuracy'"
    assert nar.banned_check("{player} played fine") is None
    assert nar.parse_structured('```json\n{"placeholders": [], "text": "hi"}\n```') == ("hi", None)
    assert nar.parse_structured("[]") == (None, "not structured")
    assert nar.parse_structured('{"text": 1, "placeholders": []}') == (None, "not structured")
    assert nar.parse_structured("nope") == (None, "not structured")
    assert nar.response_format({"move", "player"}) == {"type": "json_schema", "json_schema": {
        "name": "narration", "strict": True, "schema": {
            "type": "object", "additionalProperties": False, "required": ["placeholders", "text"],
            "properties": {"placeholders": {"type": "array", "items": {"type": "string", "enum": ["move", "player"]}},
                           "text": {"type": "string"}}}}}


def _full_moment():
    return {"class": "inaccuracy", "pattern": {"name": "fork_against", "move": "Nc7+", "targets": ["rook", "king"]},
            "find": {"band": "most", "pct": 71}, "clock_text": "0:41 left on the clock.",
            "facts": {"player": "Visitor", "move_label": "13... Qf6", "san": "Qf6", "win_before": 20, "win_after": 14,
                      "drop": 6, "best": "Nxe5", "best_line": "13... Nxe5 14. dxe5", "after_line": "14. Nc7+ Kd7"}}


def _bare_moment():
    return {"class": "blunder", "pattern": None, "find": None, "clock_text": None,
            "facts": {"player": "P", "move_label": "1. f3", "san": "f3", "win_before": 50, "win_after": 10,
                      "drop": 40, "best": "f3", "best_line": "1. f3 e5", "after_line": ""}}


def test_slots_and_descriptions_today():
    assert nar.slots_for(_full_moment()) == {
        "player": "Visitor", "move": "13... Qf6", "class_phrase": "an inaccuracy", "before": "20%", "after": "14%",
        "drop": "6", "better": "Nxe5", "better_line": "13... Nxe5 14. dxe5", "reply_line": "14. Nc7+ Kd7",
        "pattern_sentence": "It allows the fork Nc7+, hitting the rook and the king.",
        "find_sentence": "Most players at this level find a good move here.", "find_pct": "71%",
        "clock": "0:41 left on the clock."}
    # The best move was the move played: no {better}, and its line goes too.
    assert nar.slots_for(_bare_moment()) == {"player": "P", "move": "1. f3", "class_phrase": "a blunder",
                                             "before": "50%", "after": "10%", "drop": "40"}
    m = _full_moment()
    assert nar._describe(m, nar.slots_for(m)).splitlines()[2] == \
        "{class_phrase} = how bad it was, with its article (here: a small slip)"
    assert len(nar._describe(m, nar.slots_for(m)).splitlines()) == 11
    p = {"mate_in": 3, "best": "Qh7", "piece": "knight", "square": "g4", "reply": "Qxg4", "move": "Nc7",
         "targets": ["rook", "king"]}
    assert {k: f(p) for k, f in nar.PATTERN_PHRASE.items()} == {
        "into_mate": "walks into a forced mate in 3",
        "missed_mate": "misses a forced mate in 3 that starts with Qh7",
        "hanging": "leaves the knight on g4 hanging, so Qxg4 takes it",
        "free_piece": "misses a free knight on g4, which Qh7 would have won",
        "fork_against": "allows the fork Nc7, hitting the rook and the king",
        "fork_missed": "misses the fork Nc7 against the rook and the king",
        "pin_against": "allows Nc7, pinning the rook to the king",
        "pin_missed": "misses Nc7, which pins the rook to the king",
        "skewer_against": "allows Nc7, a skewer of the rook and the king",
        "skewer_missed": "misses Nc7, a skewer of the rook and the king"}


def test_fill_today():
    s = {"player": "bob", "move": "8... Qxc6", "find_pct": "12%"}
    assert nar.fill("{player} played {move} , found {find_pct}%.", s) == "Bob played 8... Qxc6, found 12%."
    assert nar.fill("{move}...", s) == "8... Qxc6..."
    assert nar.fill("", s) == ""
    assert nar.fill("{x}.", {"x": "It takes it."}) == "It takes it."
    # ODD: the doubled full stop is only collapsed after a letter or ")", so a sentence slot that ends in a digit
    # or a square (a mate pattern) keeps both stops when the model adds its own.
    assert nar.fill("{x}.", {"x": "It walks into a forced mate in 3."}) == "It walks into a forced mate in 3.."
    assert nar.fill("{x}.", {"x": "It misses a forced mate in 2 that starts with Qh7."}) == \
        "It misses a forced mate in 2 that starts with Qh7.."


@pytest.mark.parametrize("reason, what", [
    ("placeholder not given: foo", "you used the placeholder {foo}, which you were not given for this moment"),
    ("move outside the placeholders: 'Nf3'", "you wrote 'Nf3' yourself (a move word). Chess facts and claims may "
                                              "only come from the placeholders, so leave it out or use a placeholder "
                                              "instead"),
    ("banned word: 'blunder'", "you wrote the banned word 'blunder' yourself. Use {class_phrase} to say how bad the "
                               "move was"),
    ("empty", "your answer was empty"),
    ("too long", "your answer was too long (keep it to three sentences)"),
    ("no placeholders", "you used no placeholders"),
    ("broken placeholder", "a placeholder was broken (each one is a name in curly braces, copied exactly)"),
    ("something else", "something else"),
])
def test_retry_prompt_today(reason, what):
    assert nar.retry_prompt(reason, {"player": "", "move": ""}) == (
        f"That failed the fact check: {what}. Write it again. Use only these placeholders: {{player}}, {{move}}. "
        "Reply with the explanation only.")


def test_retry_prompt_structured_today():
    assert nar.retry_prompt("not structured", {"move": ""}, structured=True) == (
        'That failed the fact check: your answer was not the JSON asked for, with "placeholders" and "text". Write it '
        "again. Use only these placeholders: {move}. Reply with the JSON only.")


def test_messages_today():
    n = nar.Narrator({"url": "u", "model": "m"})
    m = _full_moment()
    msgs = n.messages_for(m, nar.slots_for(m))
    assert [x["role"] for x in msgs] == ["system", "user", "assistant", "user", "assistant", "user", "assistant", "user"]
    assert msgs[0]["content"] == nar.SYSTEM and msgs[2]["content"] == nar.EXAMPLES[0][1]
    assert msgs[-1]["content"].endswith(
        "\n\nPlaceholders you may use: {player}, {move}, {class_phrase}, {before}, {after}, {drop}, {better}, "
        "{better_line}, {reply_line}, {pattern_sentence}, {find_sentence}, {find_pct}, {clock}")
    n.structured = True
    b = _bare_moment()
    msgs = n.messages_for(b, nar.slots_for(b))
    assert msgs[0]["content"] == nar.SYSTEM + "\n\n" + nar.STRUCTURED_NOTE
    assert json.loads(msgs[2]["content"])["placeholders"] == ["player", "move", "class_phrase", "before", "after",
                                                              "pattern_sentence", "better", "find_sentence"]
    assert msgs[-1]["content"] == (
        "The facts of this moment, with the placeholder for each:\n{player} = the player's name\n{move} = the move "
        "played\n{class_phrase} = how bad it was, with its article (here: a very costly error)\n{before} and {after} = "
        "the player's winning chances before and after the move\n{drop} = how many points of winning chances were lost"
        "\n\nPlaceholders you may use: {player}, {move}, {class_phrase}, {before}, {after}, {drop}\nNot available for "
        "this moment, never use: {better}, {better_line}, {reply_line}, {pattern_sentence}, {find_sentence}, "
        "{find_pct}, {clock}")


# ---------------------------------------------------------------------------------------------------------------
# narrator: against a fake LM Studio

class _FakeServer:
    """Answers each POST with the next scripted reply (a string is the message content; an int is that HTTP
    status); keeps every request body."""

    def __init__(self, replies):
        self.replies, self.requests = list(replies), []
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                outer.requests.append(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
                reply = outer.replies.pop(0)
                if isinstance(reply, int):
                    data, status = b'{"error": "nope"}', reply
                else:
                    data, status = json.dumps({"choices": [{"message": {"content": reply}}]}).encode(), 200
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def log_message(self, *a):
                pass

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}/v1/chat/completions"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def close(self):
        self.server.shutdown()
        self.server.server_close()


@pytest.fixture
def server():
    made = []

    def make(replies):
        s = _FakeServer(replies)
        made.append(s)
        return s
    yield make
    for s in made:
        s.close()


def _narrator(srv, stats_path=None, **cfg):
    return nar.Narrator({"url": srv.url, "model": "fake-model", "timeout_s": 5, **cfg}, stats_path)


def test_narrate_moment_outcomes_today(server):
    srv = server(["<think>hmm</think> {player} played {move}, {class_phrase}.",
                  "{player} played Nf3.", "{player} chose {move}, {class_phrase}.",
                  "{player} played Nf3.", "Still 3 wrong {move}.",
                  "{player} played Nf3.", 500,
                  500])
    n = _narrator(srv)
    m = _full_moment()
    assert n.narrate_moment(m) == ("Visitor played 13... Qf6, an inaccuracy.",
                                   "{player} played {move}, {class_phrase}.", None)
    assert (m["narrator_first_fail"], m["narrator_first_template"]) == (None, None)
    assert n.narrate_moment(m) == ("Visitor chose 13... Qf6, an inaccuracy.", "{player} chose {move}, {class_phrase}.",
                                   None)
    assert m["narrator_first_fail"] == "move outside the placeholders: 'Nf3'"
    assert n.narrate_moment(m) == (None, "Still 3 wrong {move}.", "number outside the placeholders: '3'")
    assert n.narrate_moment(m) == (None, None, "no answer to the retry (HTTPError)")
    assert n.narrate_moment(m) == (None, None, "no answer from the narrator (HTTPError)")
    assert n.stats == {"rule": "U3", "attempts": 3, "failures": 1, "first_try_failures": 3, "retries_passed": 1,
                       "errors": 2}
    assert n.failures_log == [{"move": "13... Qf6", "template": "Still 3 wrong {move}.",
                               "reason": "number outside the placeholders: '3'",
                               "first_reason": "move outside the placeholders: 'Nf3'"}]
    body = srv.requests[0]
    assert {k: body[k] for k in body if k != "messages"} == {
        "model": "fake-model", "temperature": 0.4, "max_tokens": 400, "stream": False, "reasoning_effort": "none",
        "chat_template_kwargs": {"enable_thinking": False}}
    retry = srv.requests[2]["messages"]
    assert retry[-2] == {"role": "assistant", "content": "{player} played Nf3."}
    assert retry[-1]["content"].startswith("That failed the fact check: you wrote 'Nf3' yourself (a move word).")


def test_narrate_review_and_stats_file_today(server, tmp_path):
    stats = tmp_path / "narrator" / "stats.json"
    srv = server(["{player} played {move}, {class_phrase}.", "Bad 3.", "Bad 4."])
    n = _narrator(srv, stats)
    moves = [dict(_bare_moment(), ply=0), dict(_full_moment(), ply=1)]
    rv = {"key_moments": {"white": [0], "black": [1]}, "moves": moves}
    n.narrate_review(rv)
    assert rv["narrator"] == {"used": True, "model": "fake-model", "narrated": 1, "failed_check": 1, "errors": 0,
                              "running_fail_rate": 0.5, "running_attempts": 2, "advisory": True, "reason": None}
    assert moves[0]["narration"] == "P played 1. f3, a blunder." and moves[0]["narrator_fail"] is None
    assert (moves[1]["narrator_template"], moves[1]["narrator_fail"]) == ("Bad 4.", "no placeholders")
    assert "narration" not in moves[1]       # ODD: a failed moment gets no "narration" key at all (not None)
    assert json.loads(stats.read_text(encoding="utf-8")) == {"rule": "U3", "attempts": 2, "failures": 1,
                                                             "first_try_failures": 1, "retries_passed": 0, "errors": 0}
    # The counts carry over; at 100+ narrations a 6% failure rate switches the narrator off before any call.
    stats.write_text(json.dumps({"rule": "U3", "attempts": 100, "failures": 6, "errors": 0}), encoding="utf-8")
    n2 = _narrator(srv, stats)
    rv2 = {"key_moments": {"white": [0], "black": []}, "moves": [dict(_bare_moment(), ply=0)]}
    n2.narrate_review(rv2)
    assert rv2["narrator"] == {"used": False, "model": "fake-model", "reason": "the narrator is switched off: 6 of 100 "
                               "narrations failed the fact check (6.0%, limit 5%)"}
    # Counts kept under an older rule start again and are kept for the record.
    stats.write_text(json.dumps({"attempts": 300, "failures": 90}), encoding="utf-8")
    n3 = _narrator(srv, stats)
    assert n3.stats == {"rule": "U3", "attempts": 0, "failures": 0, "first_try_failures": 0, "retries_passed": 0,
                        "errors": 0, "before_U3": {"attempts": 300, "failures": 90}}
    assert n3.switched_off() is None and n3.fail_rate() is None


def test_narrate_review_with_no_server_today(server):
    srv = server([])
    srv.close()                                    # nothing listening: every call fails
    n = _narrator(srv, timeout_s=1)
    rv = {"key_moments": {"white": [0], "black": []}, "moves": [dict(_bare_moment(), ply=0)]}
    n.narrate_review(rv)
    assert rv["narrator"] == {"used": False, "model": "fake-model", "narrated": 0, "failed_check": 0, "errors": 1,
                              "running_fail_rate": None, "running_attempts": 0, "advisory": True,
                              "reason": "no answer from the narrator"}
    assert rv["moves"][0]["narrator_fail"] == "no answer from the narrator (URLError)"


def test_structured_narration_today(server):
    srv = server([json.dumps({"placeholders": ["player"], "text": "{player} blundered {move}."}),
                  json.dumps({"placeholders": ["player", "move", "class_phrase"],
                              "text": "{player} played {move}, {class_phrase}."})])
    n = _narrator(srv, structured=True)
    m = _bare_moment()
    assert n.narrate_moment(m) == ("P played 1. f3, a blunder.", "{player} played {move}, {class_phrase}.", None)
    assert m["narrator_first_fail"] == "banned word: 'blundered'"
    assert srv.requests[0]["response_format"] == nar.response_format(nar.slots_for(m))
    assert srv.requests[1]["messages"][-1]["content"].endswith("Reply with the JSON only.")


# ---------------------------------------------------------------------------------------------------------------
# whylost

SANS = ["e4", "e5", "Nf3", "Nc6", "Bc4", "Bc5", "c3", "Nf6", "d4", "exd4", "cxd4", "Bb4+", "Bd2", "Bxd2+", "Nbxd2",
        "d5", "exd5", "Nxd5"]
CLASSES = {5: "inaccuracy", 7: "mistake", 9: "blunder", 11: "inaccuracy", 13: "mistake", 15: "blunder",
           17: "inaccuracy"}


def _review(result="1-0"):
    b, moves = chess.Board(), []
    for ply, san in enumerate(SANS):
        mv = b.parse_san(san)
        moves.append({"ply": ply, "number": b.fullmove_number, "colour": "white" if b.turn else "black", "san": san,
                      "uci": mv.uci(), "fen": b.fen(), "class": "book" if ply < 4 else CLASSES.get(ply),
                      "win_before": 50.4 - ply, "win_after": 40.6 - ply})
        b.push(mv)
    return {"moves": moves, "result": result, "key_moments": {"white": [], "black": [9, 15]}}


def _rec(rv, ply, game=7, **extra):
    m = rv["moves"][ply]
    return {"game": game, "session_index": 2, "game_in_session": game, "fen": m["fen"], "move": m["uci"], **extra}


def _items(section):
    return [(it["ply"], it["move"], it["class"], it["reasons"], it["text"], it["key_moment"]) for it in section["items"]]


def test_why_lost_every_kind_today():
    rv = _review()
    log = [{"event": "game", "game": 7, "budget": 1, "blind_spot": "forks"},
           _rec(rv, 1), _rec(rv, 3, book_exit_reason="deviation", book_exit_ply=4), _rec(rv, 5, kind="slip"),
           _rec(rv, 7, kind="normal", zeitnot_active=True), _rec(rv, 9, kind="blunder", blunder_fit=True),
           _rec(rv, 11, kind="misclick", misclick_intended="c5a3"), _rec(rv, 13, kind="mate_miss", mate_in=-3),
           _rec(rv, 15, kind="normal", tilt=0.4), _rec(rv, 17, kind="normal", tilt=0.2),
           {"event": "game", "game": 8, "budget": 0}, _rec(rv, 1, game=8), _rec(rv, 3, game=8)]
    s = build_why_lost(rv, log)
    assert {k: v for k, v in s.items() if k != "items"} == {
        "found": True, "colour": "black", "outcome": "lost", "title": "Why Moodfish lost", "game": 7,
        "blind_spot": "forks", "budget": 1, "blunders_used": 1,
        "notes": ["Its dice allowed 1 planned mistake this game; it used 1.", "This game it had a blind spot for forks."]}
    assert _items(s) == [
        (5, "3... Bc5", "inaccuracy", ["time_trouble"],
         "3... Bc5: it was short of time and slipped; its winning chances went from 45% to 36%.", False),
        # ODD: the book exit is logged at 2... Nc6 with book_exit_ply 4, so it is reported at the first own move
        # from ply 4, after the slip on the same move.
        (5, "3... Bc5", "inaccuracy", ["book_exit"],
         "3... Bc5: it left its opening book here, because the opponent left its prepared line.", False),
        (7, "4... Nf6", "mistake", ["time_trouble"],
         "4... Nf6: a mistake in time trouble; its winning chances went from 43% to 34%.", False),
        (9, "5... exd4", "blunder", ["dice", "blind_spot"],
         "5... exd4: its mistake dice came up, so it chose a losing move on purpose; its winning chances went from "
         "41% to 32%. The move fits this game's blind spot (forks).", True),
        (11, "6... Bb4+", "inaccuracy", ["misclick"],
         "6... Bb4+: a misclick. It meant Ba3 but played the piece to the square next to it; its winning chances went "
         "from 39% to 30%.", False),
        (13, "7... Bxd2+", "mistake", ["dice"],
         "7... Bxd2+: it missed a forced mate in 3, the way people sometimes do (its mate-finding roll failed).", False),
        (15, "8... d5", "blunder", ["tilt"],
         "8... d5: a blunder while still rattled by an earlier mistake (tilted), so it played below its level; its "
         "winning chances went from 35% to 26%.", True),
        (17, "9... Nxd5", "inaccuracy", ["tilt"],
         "9... Nxd5: an inaccuracy while still rattled by an earlier mistake (tilted), so it played below its level; "
         "its winning chances went from 33% to 24%.", False),
    ]


def test_why_lost_fallbacks_today():
    rv = _review("0-1")
    s = build_why_lost(rv, [_rec(rv, 3, book_exit_reason="weird_thing", book_exit_ply=None),
                            _rec(rv, 5, kind="normal", tilt=1), _rec(rv, 7, kind="normal", tilt=1),
                            _rec(rv, 11, kind="misclick", misclick_intended="b4a5"),
                            _rec(rv, 2, kind="slip")])
    assert (s["outcome"], s["title"], s["budget"], s["blind_spot"], s["blunders_used"]) == \
        ("won", "Moodfish's human moments", None, None, 0)
    assert s["notes"] == ["5 of its moves are not in the log."]
    assert _items(s) == [
        (3, "2... Nc6", "book", ["book_exit"], "2... Nc6: it left its opening book here, because weird thing.", False),
        (5, "3... Bc5", "inaccuracy", ["tilt"],
         "3... Bc5: an inaccuracy while still rattled by an earlier mistake (tilted), so it played below its level; "
         "its winning chances went from 45% to 36%.", False),
        (7, "4... Nf6", "mistake", ["tilt"],
         "4... Nf6: a mistake while still rattled by an earlier mistake (tilted), so it played below its level; its "
         "winning chances went from 43% to 34%.", False),
        # ODD: an intended move that isn't legal in the position is shown as raw UCI.
        (11, "6... Bb4+", "inaccuracy", ["misclick"],
         "6... Bb4+: a misclick. It meant b4a5 but played the piece to the square next to it; its winning chances "
         "went from 39% to 30%.", False),
    ]
    assert build_why_lost(rv, [{"fen": "x", "move": "e2e4"}]) == \
        {"found": False, "note": "The decision log has no moves from this game."}
    assert build_why_lost({**rv, "result": "1/2-1/2"}, [_rec(rv, 5, kind="slip")])["outcome"] == "drew"
    assert build_why_lost({**rv, "result": None}, [_rec(rv, 5, kind="slip")])["outcome"] == "unknown"


def test_load_decision_log_today(tmp_path):
    p = tmp_path / "log.jsonl"
    p.write_text('﻿{"a": 1}\n\n[1, 2]\nnot json\n  {"b": 2}  \n"text"\n', encoding="utf-8")
    assert load_decision_log(p) == [{"a": 1}, {"b": 2}]
