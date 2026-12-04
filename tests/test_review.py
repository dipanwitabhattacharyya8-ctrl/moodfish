"""Game review (milestone 3.6, Addenda K and R): formulas, rules and safety, without a narrator model."""

from __future__ import annotations

import chess
import pytest

from conftest import requires_stockfish
from moodfish.review import narrator as nar
from moodfish.review.judge import game_accuracy, move_accuracy, win_percent
from moodfish.review.review import (ReviewError, band, build_review, classify, fmt_clock, pick_key_moments,
                                    ratings, read_game)


def test_win_percent_matches_lichess():
    assert win_percent(0) == pytest.approx(50.0)
    # Lichess: 2 / (1 + exp(-0.00368208 * cp)) - 1 on -1..+1, so +100 cp -> about 59.1%.
    assert win_percent(100) == pytest.approx(59.10, abs=0.01)
    assert win_percent(-100) == pytest.approx(40.90, abs=0.01)
    assert win_percent(5000) == win_percent(1000)  # clamped at +-1000 cp


def test_move_accuracy_matches_lichess():
    assert move_accuracy(60, 60) == 100
    assert move_accuracy(60, 70) == 100
    # 103.1668 * exp(-0.04354 * 10) - 3.1669 + 1 = 64.58
    assert move_accuracy(60, 50) == pytest.approx(64.58, abs=0.01)
    assert move_accuracy(100, 0) == 0


def test_game_accuracy_perfect_and_bad():
    flat = [55.0] * 41
    acc = game_accuracy(flat)
    assert acc["white"] == pytest.approx(100) and acc["black"] == pytest.approx(100)
    # White throws away 40 points on its first move; Black is perfect.
    wins = [55.0, 15.0] + [15.0] * 39
    acc = game_accuracy(wins)
    assert acc["white"] < 90 and acc["black"] == pytest.approx(100)


def test_classes_r1():
    assert classify(4.9) is None
    assert classify(5) == "inaccuracy"
    assert classify(10) == "mistake"
    assert classify(15) == "blunder"
    assert band(0.5)[0] == "most" and band(0.49)[0] == "some" and band(0.2)[0] == "some" and band(0.19)[0] == "few"


def test_key_moments_r7():
    def mv(ply, drop, cls="blunder", colour="white"):
        return {"ply": ply, "number": ply // 2 + 1, "colour": colour, "drop": drop, "class": cls}
    moves = [mv(0, 30, "book"), mv(2, 20), mv(4, 25), mv(8, 18), mv(14, 6, "inaccuracy"), mv(20, 12, "mistake"),
             mv(26, 11, "mistake"), mv(32, 10, "mistake"), mv(40, 9, "inaccuracy"), mv(3, 50, colour="black")]
    key = pick_key_moments(moves, "white")
    assert 0 not in key                     # never book
    assert 4 in key and 2 not in key        # 2 is only one move from 4 (needs 3 apart)
    assert len(key) == 5
    nums = sorted(m["number"] for m in moves if m["ply"] in key)
    assert all(b - a >= 3 for a, b in zip(nums, nums[1:]))
    assert pick_key_moments(moves, "black") == [3]


def test_unfinished_game_refused_r8():
    with pytest.raises(ReviewError, match="unfinished"):
        read_game('[Result "*"]\n\n1. e4 e5 *')
    with pytest.raises(ReviewError):
        read_game('[Result "1-0"]\n\n1-0')  # no moves


def test_ratings_r4():
    h = read_game('[White "Visitor"]\n[Black "Moodfish (Beginner: about 1000)"]\n[WhiteElo "1850"]\n[Result "1-0"]\n\n1. e4 1-0').headers
    r = ratings(h)
    assert r["black"]["rating"] == 1000 and "Moodfish's level" in r["black"]["source"]
    assert r["white"]["rating"] == 1000 and "faced" in r["white"]["source"]
    assert r["white"]["pgn_elo"] == "1850"  # shown, never converted
    assert ratings(h, 1300)["white"]["rating"] == 1300
    h2 = read_game('[White "Ann"]\n[Black "Bob"]\n[Result "0-1"]\n\n1. e4 0-1').headers
    assert ratings(h2)["white"]["rating"] == 1500 and "1500" in ratings(h2)["black"]["source"]


def test_clock_format():
    assert fmt_clock(0.4) == "0.4 s"
    assert fmt_clock(75) == "1:15"
    assert fmt_clock(3725) == "1:02:05"


def test_fact_check_r9():
    allowed = {"player", "move", "class_phrase", "better", "before", "after", "drop"}
    assert nar.fact_check("{player} played {move}, {class_phrase}. {better} was better.", allowed) is None
    bad = ["{player} played Nf3, {class_phrase}.", "{move} loses the e4 square.", "{move} dropped 20 points.",
           "{move} hangs the queen.", "{move} was a blunder.", "{move} let White in.", "{move} walks into mate.",
           "{move} and {surprise}.", "Nothing to see here.", "{move} lost two points.", "{move} allowed a fork."]
    for t in bad:
        assert nar.fact_check(t, allowed) is not None, t


def test_fill_and_slots():
    m = {"class": "mistake", "pattern": {"name": "hanging", "piece": "knight", "square": "g4", "reply": "Qxg4",
                                         "undefended": True},
         "find": {"band": "few", "pct": 12},
         "clock_text": "0:41 left on the clock, played in under a second.",
         "facts": {"player": "Visitor", "move_label": "13... Qf6", "san": "Qf6", "win_before": 20, "win_after": 4,
                   "drop": 16, "best": "Nxe5", "best_line": "13... Nxe5 14. dxe5", "after_line": "14. Qxg4"}}
    s = nar.slots_for(m)
    out = nar.fill("{player} played {move}, {class_phrase}. {pattern_sentence} {find_sentence} {clock}", s)
    assert out == ("Visitor played 13... Qf6, a mistake. It leaves the knight on g4 hanging, so Qxg4 takes it. "
                   "Few players at this level find a good move here. 0:41 left on the clock, played in under a second.")
    assert nar.fill("found {find_pct}% of the time", s) == "Found 12% of the time"


class FakeNarrator(nar.Narrator):
    def __init__(self, replies):
        super().__init__({"url": "http://127.0.0.1:9/", "model": "fake"})
        self.replies = list(replies)

    def _chat(self, messages):
        return self.replies.pop(0)


def test_narrator_switches_off_over_5_percent(tmp_path):
    n = FakeNarrator([])
    n.stats = {"attempts": 99, "failures": 9, "errors": 0}
    assert n.switched_off() is None          # advisory below about 100 narrations
    n.stats = {"attempts": 100, "failures": 6, "errors": 0}
    assert "switched off" in n.switched_off()
    n.stats = {"attempts": 100, "failures": 5, "errors": 0}
    assert n.switched_off() is None


PGN_ESCAPE = """[Event "<script>alert(1)</script>"]
[White "Moodfish (Default: about 1700) <b>"]
[Black "O'Brien & \\"Co\\" <img src=x onerror=alert(1)>"]
[Result "0-1"]
[TimeControl "60+0"]

1. f3 { [%clk 0:00:59] } e5 { [%clk 0:00:58] } 2. g4 { [%clk 0:00:58.6] } Qh4# { [%clk 0:00:57] } 0-1
"""


@requires_stockfish
def test_review_end_to_end_escape_and_mate():
    from conftest import stockfish_path
    from moodfish.review.page import render
    rv = build_review(PGN_ESCAPE, str(stockfish_path()), openings={}, depth=12, workers=2)
    html = render(rv)
    assert "<script>alert(1)</script>" not in html and "<img src=x" not in html   # R12
    assert "&lt;img src=x" in html and "O&#x27;Brien &amp;" in html
    g4 = rv["moves"][2]
    assert g4["san"] == "g4" and g4["class"] == "blunder"
    assert g4["pattern"]["name"] == "into_mate"
    assert rv["key_moments"]["white"] == [2]
    assert g4["clock_left_s"] == pytest.approx(58.6)
    assert "under a second" in g4["plain"]                                      # R10: 59 -> 58.6
    assert rv["players"]["white"]["rating"] == 1700 and rv["players"]["black"]["rating"] == 1700
    assert rv["summary"]["black"]["accuracy"] > rv["summary"]["white"]["accuracy"]
    assert rv["moves"][3]["win_after"] == 100.0  # the mating move
