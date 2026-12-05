"""Addendum T: Lichess's classes with its mate rules (T1), trap lines not book (T2), the wider fact check (T3),
Q2's check inside the think time (T4) and the openings file tool (T5)."""

from __future__ import annotations

import io
import json
import random
import sys
import time
from pathlib import Path

import chess
import chess.pgn
from chess.engine import Cp, Mate

from conftest import FakeGrader, REPO
from moodfish.decide import candidates_from, deliberate_miss
from moodfish.review import narrator as nar
from moodfish.review.judge import win_percent
from moodfish.review.review import _book_set, class_win, classify_move, win_uncapped
from test_decide import MATING, MID, fake_maia, mate_cfg

sys.path.insert(0, str(REPO / "tools"))


# ----- T1 -----------------------------------------------------------------------------------------------

def test_throwing_a_mate_away_follows_lichess():
    # The mover had a forced mate; after the move the score is +12, +8 or +3 pawns.
    assert classify_move(None, 3, 1200, None) == "inaccuracy"
    assert classify_move(None, 3, 800, None) == "mistake"
    assert classify_move(None, 3, 300, None) == "blunder"
    assert classify_move(None, 3, None, -2) == "blunder"          # a mate for the opponent counts as 0 cp
    assert classify_move(None, 2, None, 5) is None                 # a slower mate isn't classed


def test_walking_into_a_mate_follows_lichess():
    assert classify_move(-1200, None, None, -4) == "inaccuracy"
    assert classify_move(-800, None, None, -4) == "mistake"
    assert classify_move(-300, None, None, -4) == "blunder"
    assert classify_move(None, -3, None, -2) is None               # already being mated


def test_a_lead_falling_from_30_to_7_pawns_uses_uncapped_scores():
    uncapped = win_uncapped(3000) - win_uncapped(700)
    capped = win_percent(3000) - win_percent(700)
    assert uncapped > capped                                      # the cap at +-10 pawns hid part of the drop
    assert capped < 5 < uncapped < 10                              # capped: not classed; uncapped: an inaccuracy
    assert classify_move(3000, None, 700, None) == "inaccuracy"
    assert classify_move(3000, None, 2500, None) is None


def test_moves_are_shown_by_the_win_their_class_uses():
    assert class_win(None, 4) == 100.0 and class_win(None, -4) == 0.0
    assert class_win(1500, None) > win_percent(1500)               # uncapped
    # A mate thrown away at +3: shown as 100% -> about 75%, so it ranks high among key moments.
    assert class_win(None, 2) - class_win(300, None) > 20


# ----- T2 -----------------------------------------------------------------------------------------------

def test_trap_lines_name_the_opening_but_are_not_book():
    game = chess.pgn.read_game(io.StringIO("1. e4 e5 2. Qh5 Nc6 3. Bc4 Nf6 4. Qxf7# 1-0"))
    names, b = {}, game.board()
    labels = ["King's Pawn", "Open Game", "Napoleon Attack", "Napoleon Attack: Nc6", "Scholar's Line", "Scholar's Line",
              "Scholar's Mate"]
    for node, label in zip(game.mainline(), labels):
        b.push(node.move)
        names[b.epd()] = ["C20", label]
    plies, eco, name = _book_set(game, None, names)
    assert plies == 6 and name == "Scholar's Mate"                 # named, but the mating move isn't book
    names[next(iter(names))] = ["B00", "Some Trap"]                # a trap line at the first move ends the book there
    plies, _, _ = _book_set(game, None, names)
    assert plies == 0


# ----- T3 -----------------------------------------------------------------------------------------------

def test_the_wider_fact_check():
    allowed = {"player", "move", "better", "class_phrase"}
    good = ["{player} played {move}, {class_phrase}; {better} was the move to find.",
            "No one would blame {player} for {move}, but {better} was better.",
            "No-one at this level finds {better} easily, so {move} is understandable.",
            "Someone in {player}'s shoes might play {move} too."]
    bad = ["{move} weakens the kingside.", "{player} attacks with {move}.", "{move} gives up material.",
           "{move} loses a tempo.", "{move} opens the file.", "{move} leaves the diagonal open.", "{move} ignores the threat.",
           "{move} fails to defend.", "{move} gives up the centre.", "{move} slows development.", "{move} hands over the initiative.",
           "{move} invites a trade.", "{move} matters in the endgame.", "{move} left the opening.", "{move} weakens a square.",
           "{move} on the queenside.", "{move} loses two moves."]
    for t in good:
        assert nar.fact_check(t, allowed) is None, t
    for t in bad:
        assert nar.fact_check(t, allowed) is not None, t
    for word in ("threat", "kingside", "initiative", "endgame", "opening"):
        assert word in nar.SYSTEM                                  # the model is told too


# ----- T4 -----------------------------------------------------------------------------------------------

class TimedGrader(FakeGrader):
    def __init__(self, *a, **k):
        super().__init__(*a, **k)
        self.limits = []

    def analyse(self, board, limit, multipv=1, root_moves=None, _glance=False):
        self.limits.append((limit.depth, limit.time))
        return super().analyse(board, limit, multipv, root_moves, _glance)


def _miss(cfg, grader, think_time, started):
    cands = candidates_from(grader.analyse(MID, chess.engine.Limit(depth=14), multipv=6), MID.turn)
    probs = fake_maia({"e1g1": 0.5, "d1e2": 0.3, "h2h3": 0.1})(MID, 1600, 1600)
    return deliberate_miss(MID, cands, cfg, grader, probs, think_time, 14, random.Random(1), 50.0, started=started)


def test_the_deeper_check_uses_only_what_is_left_of_the_think_time(cfg):
    c = mate_cfg(cfg, 0.0, k=2)
    deep = dict(MATING, d1e2=Cp(-200), h2h3=Cp(100))
    g = TimedGrader(deep)
    _miss(c, g, 0.6, time.perf_counter() - 0.3)
    check = [t for d, t in g.limits if d == 20]
    assert check and check[0] <= 0.3 + 1e-6                        # about 0.3 s left of 0.6 s, under the 1 s cap
    g = TimedGrader(deep)
    _miss(c, g, 5.0, time.perf_counter())
    assert [t for d, t in g.limits if d == 20][0] <= 1.0           # never more than about a second


def test_with_under_a_tenth_of_a_second_left_the_mate_is_played(cfg):
    c = mate_cfg(cfg, 0.0, k=2)
    g = TimedGrader(dict(MATING, d1e2=Cp(-200), h2h3=Cp(100)))
    miss, _, blocked, _ = _miss(c, g, 0.5, time.perf_counter() - 0.45)
    assert miss is None and blocked == "deep_check_timeout"
    assert not any(d == 20 for d, _ in g.limits)                   # no check was even started


# ----- T5 -----------------------------------------------------------------------------------------------

def test_the_openings_tool_builds_from_lichess_tsv_files(tmp_path):
    import make_openings
    tsv = tmp_path / "a.tsv"
    tsv.write_text("eco\tname\tpgn\nC20\tKing's Pawn Game\t1. e4 e5\nC20\tBarnes Defense\t1. e4 f6\n"
                   "C20\tKing's Pawn Game: again\t1. e4 e5\n", encoding="utf-8")
    out = tmp_path / "openings.json"
    assert make_openings.main(["--tsv", str(tsv), "--out", str(out)]) == 0
    data = json.loads(out.read_text(encoding="utf-8"))
    b = chess.Board()
    b.push_uci("e2e4")
    b.push_uci("e7e5")
    assert data[b.epd()] == ["C20", "King's Pawn Game: again"] and len(data) == 2
    app = tmp_path / "app.json"
    app.write_text(json.dumps(data), encoding="utf-8")
    out2 = tmp_path / "copy.json"
    assert make_openings.main(["--app", str(app), "--out", str(out2)]) == 0
    assert json.loads(out2.read_text(encoding="utf-8")) == data


def test_the_check_budget_is_the_moves_think_time_on_the_clock(cfg):
    # A short search cap (0.25 s, as in the test report) but a 3 s think on the clock: the check still gets its time.
    c = mate_cfg(cfg, 0.0, k=2)
    g = TimedGrader(dict(MATING, d1e2=Cp(-200), h2h3=Cp(100)))
    cands = candidates_from(g.analyse(MID, chess.engine.Limit(depth=14), multipv=6), MID.turn)
    probs = fake_maia({"e1g1": 0.5, "d1e2": 0.3, "h2h3": 0.1})(MID, 1600, 1600)
    miss, _, blocked, _ = deliberate_miss(MID, cands, c, g, probs, 0.25, 14, random.Random(1), 50.0,
                                          started=time.perf_counter() - 0.24, move_s=3.0)
    assert blocked is None and miss is not None
    assert 0.9 < [t for d, t in g.limits if d == 20][0] <= 1.0
