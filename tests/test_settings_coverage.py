"""Settings that had code but no test naming them (docs/reviews/2026-12-11-addenda-trace.md, section 2).

Each test shows the setting changes behaviour the way BUILD_BRIEF.md says. Tests only: no code changes."""

from __future__ import annotations

import statistics

import chess
import pytest
from chess.engine import Cp

from conftest import REPO, FakeGrader, make_game
from moodfish.decide import Clock, decide
from moodfish.mood import Mood
from moodfish.repertoire import Repertoire
from moodfish.report import runner
from moodfish.report.cli import build_sessions
from moodfish.seeding import game_streams, master_seed
from moodfish.session import SessionManager
from moodfish.timing import load_fit
from test_decide import DEEP, GLANCE, MID, fake_maia
from test_human import no_misclick, outcome_cfg
from test_rt import rep_cfg, tree_book, zeitnot_game


# ----- A4: the out-of-book think cell lasts `exit_moves` own moves -------------------
def exit_cells(cfg, exit_moves: int, calls: int = 6) -> list[str]:
    c = rep_cfg(cfg, in_book_error_rate=0.0, depth_range=[2, 2])
    c["timing"] = dict(c["timing"], exit_moves=exit_moves, long_think_probability=0.0)
    rep = Repertoire(tree_book(), c["repertoire"])
    b = chess.Board()
    b.push_uci("h2h4")                     # the opponent leaves the book: Black's repertoire ends ("deviation")
    game = make_game(c)
    cells = []
    for _ in range(calls):                 # Black's next own moves, all after leaving the book
        d = decide(b.copy(), game, c, FakeGrader({"a7a6": Cp(0), "h7h5": Cp(-5)}), repertoire=rep,
                   clock=Clock(300_000, 0), fit=load_fit(c, None))
        cells.append(d.details["think_cell"])
    return cells


def test_exit_moves_sets_how_many_own_moves_use_the_exit_think_cell(cfg):
    assert exit_cells(cfg, 3) == ["exit"] * 3 + ["opening-mid"] * 3
    assert exit_cells(cfg, 1) == ["exit"] + ["opening-mid"] * 5
    assert "exit" not in exit_cells(cfg, 0)


# ----- A16 / D1: per-game noise around the session form ----------------------------
def test_per_game_noise_elo_is_the_spread_of_each_games_form(cfg):
    master = master_seed(11)[0]

    def forms(noise):
        c = dict(cfg, session=dict(cfg["session"], per_game_noise_elo=noise))
        return [Mood.roll(c, game_streams(master, i)).form_elo for i in range(1, 3001)]

    assert set(forms(0)) == {0.0}
    for noise in (20, 80):
        f = forms(noise)
        assert statistics.mean(f) == pytest.approx(0.0, abs=noise * 0.06)
        assert statistics.pstdev(f) == pytest.approx(noise, rel=0.06)


# ----- A16 / D1: a gap of `session_gap_break_minutes` or more is a break ------------
class FakeClock:
    def __init__(self):
        self.now = 1_000_000.0

    def __call__(self):
        return self.now


@pytest.mark.parametrize("gap,break_min,is_break", [(4, 5, False), (5, 5, True), (6, 5, True), (6, 10, False), (10, 10, True)])
def test_session_gap_break_minutes_decides_what_counts_as_a_break(cfg, tmp_path, gap, break_min, is_break):
    c = dict(cfg["session"], session_gap_break_minutes=break_min)
    clock = FakeClock()
    path = tmp_path / "session.json"
    master = master_seed(5)[0]
    for _ in range(3):
        first = SessionManager(path, c, clock).start_game(master)
        clock.now += 60
    before = first.fatigue_cp
    clock.now += (gap - 1) * 60            # `gap` minutes since the last activity in all
    info = SessionManager(path, c, clock).start_game(master)
    assert info.session_index == 1 and not info.new_session
    assert info.after_break is is_break
    tired = before + c["fatigue_rate_cp_per_game"]
    assert info.fatigue_cp == pytest.approx(tired * (1 - c["recovery_after_break"]) if is_break else tired)


def test_the_report_plan_waits_between_the_break_and_new_session_gaps(cfg):
    class A:
        games, movetime, opp_movetime, judge_depth, max_plies = 12, 0.1, 0.1, 8, 100
    s = dict(cfg["session"], session_gap_break_minutes=10, session_gap_new_minutes=30)
    sessions = build_sessions(A, REPO / "reports" / "x", REPO / "config.toml", [1600], 5, s)
    assert {sess["break_gap_minutes"] for sess in sessions} == {20.0}


# ----- A16 (report generator): `break_probability` is the chance of a break before a game -
def test_break_probability_is_the_share_of_games_with_a_break_before_them(cfg):
    class A:
        games, movetime, opp_movetime, judge_depth, max_plies = 2000, 0.1, 0.1, 8, 100

    def share(p):
        s = dict(cfg["session"], break_probability=p)
        sessions = build_sessions(A, REPO / "reports" / "x", REPO / "config.toml", [1600], 5, s)
        later = [g for sess in sessions for g in sess["games"][1:]]        # never before a session's first game
        assert not any(sess["games"][0]["break_before"] for sess in sessions)
        return sum(g["break_before"] for g in later) / len(later)

    assert share(0.0) == 0.0
    assert share(1.0) == 1.0
    assert share(0.15) == pytest.approx(0.15, abs=0.03)
    assert share(0.5) == pytest.approx(0.5, abs=0.04)


# ----- I5: a move losing 100 cp or more is judged again at RECHECK_DEPTH --------------
class DepthJudge:
    """A judge whose verdict on a7a6 depends on the depth: a quick look says it loses 300 cp, a search of
    `sees_at` or deeper says it only loses 20."""

    def __init__(self, sees_at: int):
        self.sees_at = sees_at
        self.depths: list[int] = []

    def analyse(self, board, limit, root_moves=None):
        self.depths.append(limit.depth)
        deep = limit.depth >= self.sees_at
        if root_moves:                         # the played move
            return {"score": chess.engine.PovScore(Cp(-20 if deep else -300), chess.BLACK)}
        return {"score": chess.engine.PovScore(Cp(0), chess.BLACK), "pv": [chess.Move.from_uci("e7e5")]}


def test_recheck_depth_is_the_depth_of_the_second_judgement(monkeypatch):
    board = chess.Board()
    board.push_uci("e2e4")
    move = chess.Move.from_uci("a7a6")
    assert runner.RECHECK_DEPTH == 20                                   # I5: depth 20
    j = DepthJudge(sees_at=20)
    best, played, _, quick, rejudged = runner.judge_move(j, board, move, chess.BLACK, 12)
    assert rejudged and quick == 300 and best - played == 20            # the depth-20 figures are returned
    assert j.depths == [12, 12, 20, 20]
    monkeypatch.setattr(runner, "RECHECK_DEPTH", 16)                     # a shallower recheck can't see it
    j = DepthJudge(sees_at=20)
    best, played, _, quick, rejudged = runner.judge_move(j, board, move, chess.BLACK, 12)
    assert rejudged and best - played == 300 and j.depths == [12, 12, 16, 16]


# ----- S1: draw-seeking only favours moves within `draw_level_cp` of level ------------
def test_draw_level_cp_sets_which_moves_count_as_level(cfg):
    deep = {"a2a3": Cp(20), "h2h3": Cp(-50)}
    maia = fake_maia({"a2a3": 0.45, "h2h3": 0.45}, rest=0.0)
    base = dict(no_misclick(cfg), selection=dict(cfg["selection"], candidate_set_size=1))

    def run(level_cp):
        c = outcome_cfg(base, draw_weight=3.0, draw_level_cp=level_cp)
        d = decide(MID.copy(), make_game(c), c, FakeGrader(deep), maia=maia)
        hits = sum(decide(MID.copy(), make_game(c, s), c, FakeGrader(deep), maia=maia).move.uci() == "h2h3"
                   for s in range(300)) / 300
        return d.details.get("draw_seek"), hits

    narrow, wide, none = run(30), run(60), run(10)
    assert narrow[0] == 1 and wide[0] == 2 and none[0] == 0
    # With only a2a3 level, h2h3 is chosen less often than when both count as level.
    assert wide[1] > narrow[1] + 0.15
    assert none[1] == pytest.approx(wide[1], abs=0.1)                    # nothing favoured = everything equal


# ----- Q1 (replacing A3's direct use): `zeitnot_blunder_multiplier` is a target -------
def test_zeitnot_blunder_multiplier_is_a_target_and_does_not_change_play(cfg):
    """Q1: time-trouble moves should blunder about this many times as often as an average move, reached through
    `zeitnot_slip_chance`. The multiplier itself never changes a move."""
    def moves(mult, slip):
        c = dict(cfg, clock=dict(cfg["clock"], zeitnot_blunder_multiplier=mult, zeitnot_slip_chance=slip))
        out = []
        for s in range(40):
            d = decide(MID.copy(), zeitnot_game(c, s), c, FakeGrader(DEEP, GLANCE), clock=Clock(30_000, 0),
                       fit=load_fit(c, None))
            assert d.details["zeitnot_active"] is True
            out.append((d.move.uci(), d.kind))
        return out

    assert moves(1.0, 0.08) == moves(5.0, 0.08)
    assert sum(k == "slip" for _, k in moves(1.8, 1.0)) > sum(k == "slip" for _, k in moves(1.8, 0.0))
