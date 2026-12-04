"""Milestone 3.5 (Addendum J3 with P): repertoire (A2), novelty (A6), clock and think time (A3, A4), the candidate
set with its widenings (A5), the A9 labels, and real waiting in timed games (P4)."""

from __future__ import annotations

import collections
import math
import random
import time

import chess
import pytest
from chess.engine import Cp, Mate

from conftest import FakeGrader, make_game
from moodfish.book import Book
from moodfish.decide import Clock, decide
from moodfish.repertoire import Repertoire, RepertoireState
from moodfish.timing import complexity_level, complexity_value, load_fit, think_ms_for, zeitnot_threshold_ms
from test_decide import DEEP, GLANCE, MID, fake_maia


def tree_book() -> Book:
    """A small book: two first moves for White, two replies each, then one more move for each side."""
    pos = {}

    def add(moves, counts):
        b = chess.Board()
        for u in moves:
            b.push_uci(u)
        pos[b.epd()] = {"games": sum(counts.values()), "moves": counts}

    add([], {"e2e4": 60, "d2d4": 40, "c2c4": 10})
    add(["e2e4"], {"e7e5": 30, "c7c5": 30})
    add(["d2d4"], {"d7d5": 20, "g8f6": 20})
    add(["c2c4"], {"e7e5": 10})
    for first, reply, w, bl in (("e2e4", "e7e5", "g1f3", "b8c6"), ("e2e4", "c7c5", "g1f3", "d7d6"),
                                ("d2d4", "d7d5", "c2c4", "e7e6"), ("d2d4", "g8f6", "c2c4", "e7e6"), ("c2c4", "e7e5", "b1c3", "g8f6")):
        add([first, reply], {w: 10})
        add([first, reply, w], {bl: 10})
    return Book(pos, max_ply=30, min_games=3)


def rep_cfg(cfg, **kw):
    return dict(cfg, repertoire=dict(cfg["repertoire"], **kw))


# ----- A2: the repertoire ------------------------------------------------------------

def test_the_same_player_always_has_the_same_repertoire(cfg):
    a = Repertoire(tree_book(), rep_cfg(cfg, white_systems=[3, 3])["repertoire"])
    b = Repertoire(tree_book(), rep_cfg(cfg, white_systems=[3, 3])["repertoire"])
    assert a._white_first() == b._white_first()
    assert len(set(a._white_first())) == 3                       # White's systems start with different moves
    board = chess.Board()
    board.push_uci("e2e4")
    assert a.pick(board, chess.BLACK, 0) == b.pick(board, chess.BLACK, 0)
    other = Repertoire(tree_book(), rep_cfg(cfg, player="someone else", white_systems=[3, 3])["repertoire"])
    assert set(other._white_first()) == set(a._white_first())   # same moves, likely a different order


def test_consistent_players_always_use_their_first_system(cfg):
    r = Repertoire(tree_book(), rep_cfg(cfg, white_systems=[3, 3], consistent=True)["repertoire"])
    rng = random.Random(1)
    assert {r.choose_system(chess.WHITE, rng) for _ in range(50)} == {0}
    varied = Repertoire(tree_book(), rep_cfg(cfg, white_systems=[3, 3], consistent=False)["repertoire"])
    assert {varied.choose_system(chess.WHITE, rng) for _ in range(200)} == {0, 1, 2}


def test_line_depth_is_fixed_per_line_and_inside_the_range(cfg):
    r = Repertoire(tree_book(), rep_cfg(cfg, depth_range=[6, 15])["repertoire"])
    b = chess.Board()
    for u in ("e2e4", "e7e5", "g1f3", "b8c6"):
        b.push_uci(u)
    d = r.line_depth(b, chess.WHITE, 0)
    assert 6 <= d <= 15 and d == r.line_depth(b.copy(), chess.WHITE, 0)


def test_in_the_repertoire_the_memorised_move_is_played_and_labelled(cfg):
    c = rep_cfg(cfg, in_book_error_rate=0.0, depth_range=[10, 10])
    rep = Repertoire(tree_book(), c["repertoire"])
    game = make_game(c)
    d = decide(chess.Board(), game, c, FakeGrader({}), repertoire=rep)
    assert d.kind == "book" and d.move == rep._white_first()[0]
    assert d.details["in_repertoire"] is True and d.details["repertoire_system"].startswith("white-1")
    assert d.details["novelty_score"] == 0.0 and d.details["book_exit_reason"] is None


def test_leaving_the_repertoire_logs_the_ply_and_the_reason(cfg):
    c = rep_cfg(cfg, in_book_error_rate=0.0, depth_range=[2, 2])
    rep = Repertoire(tree_book(), c["repertoire"])
    # Deviation: the opponent's move is not in the book.
    b = chess.Board()
    b.push_uci("h2h4")
    game = make_game(c)
    d = decide(b, game, c, FakeGrader({"a7a6": Cp(0), "h7h5": Cp(-5)}), repertoire=rep)
    assert d.kind != "book" and d.details["book_exit_reason"] == "deviation" and d.details["book_exit_ply"] == 1
    # Memory end: in the book, but past the line's memory depth (2 plies).
    b = chess.Board()
    for u in ("e2e4", "e7e5"):
        b.push_uci(u)
    game = make_game(c)
    d = decide(b, game, c, FakeGrader({"g1f3": Cp(30), "a2a3": Cp(0)}), repertoire=rep)
    assert d.details["book_exit_reason"] == "memory_end" and d.details["in_repertoire"] is False
    assert d.details["novelty_score"] is not None


def test_a_memory_slip_is_still_in_the_repertoire_then_leaves_it(cfg):
    c = rep_cfg(cfg, in_book_error_rate=1.0, depth_range=[10, 10])
    rep = Repertoire(tree_book(), c["repertoire"])
    b = chess.Board()
    b.push_uci("e2e4")
    b.push(rep.pick(b, chess.BLACK, 0))       # Black's first move is never forgotten
    b.push(next(m for m, _ in tree_book().moves(b)))
    book_move = rep.pick(b, chess.BLACK, 0)
    game = make_game(c)
    deep = {book_move.uci(): Cp(0), "a7a6": Cp(-40), "h7h6": Cp(-45)}
    d = decide(b, game, c, FakeGrader(deep), repertoire=rep, maia=fake_maia({"a7a6": 0.9}, rest=0.0001))
    assert d.details["in_repertoire"] is True and d.details.get("in_book_error") is True and d.kind != "book"
    assert d.move != book_move and game.rep.slipped
    b.push(d.move)
    b.push_uci("a2a3")
    d2 = decide(b, game, c, FakeGrader({"h7h6": Cp(0), "g7g6": Cp(-5)}), repertoire=rep)
    assert d2.details["book_exit_reason"] == "memory_slip" and d2.details["in_repertoire"] is False


def test_nobody_forgets_their_first_move(cfg):
    c = rep_cfg(cfg, in_book_error_rate=1.0)
    rep = Repertoire(tree_book(), c["repertoire"])
    d = decide(chess.Board(), make_game(c), c, FakeGrader({}), repertoire=rep)
    assert d.kind == "book"


# ----- A6: novelty -------------------------------------------------------------------

def test_novelty_is_zero_on_the_lines_and_grows_with_pawn_changes(cfg):
    rep = Repertoire(tree_book(), rep_cfg(cfg, depth_range=[8, 8])["repertoire"])
    first = rep._white_first()[0]
    on = chess.Board()
    on.push(first)
    assert rep.novelty(on, chess.WHITE, 0) == 0.0
    off = chess.Board()
    for u in ("a2a4", "h7h5", "h2h4", "a7a5"):
        off.push_uci(u)
    assert rep.novelty(off, chess.WHITE, 0) > rep.novelty(on, chess.WHITE, 0)
    assert 0.0 <= rep.novelty(off, chess.WHITE, 0) <= 1.0


# ----- A3, A4, P2-P4: think time and the clock ---------------------------------------

def test_complexity_measures_and_levels():
    flat = {chess.Move.from_uci(u): 0.25 for u in ("e2e4", "d2d4", "c2c4", "g1f3")}
    sharp = {chess.Move.from_uci("e2e4"): 0.97, chess.Move.from_uci("d2d4"): 0.03}
    assert complexity_value(flat, "entropy") > complexity_value(sharp, "entropy")
    assert complexity_value(flat, "top") == pytest.approx(0.75)
    assert [complexity_level(v, [1.0, 2.0]) for v in (0.5, 1.5, 2.5)] == ["low", "mid", "high"]


def test_think_times_are_log_normal_shares_of_the_time_left(cfg):
    fit = load_fit(cfg, None)
    rng = random.Random(3)
    ms = [think_ms_for(cfg, fit, "middlegame-mid", 600_000, 0, False, rng, False).ms for _ in range(4000)]
    median = sorted(ms)[len(ms) // 2]
    expected = 600_000 * math.exp(cfg["timing"]["cells"]["middlegame-mid"]["mu"])
    assert median == pytest.approx(expected, rel=0.12)
    half = [think_ms_for(cfg, fit, "middlegame-mid", 300_000, 0, False, random.Random(3), False).ms for _ in range(4000)]
    assert sorted(half)[len(half) // 2] == pytest.approx(median / 2, rel=0.15)   # scaled to the clock
    # An increment counts as time still to come.
    inc = [think_ms_for(cfg, fit, "middlegame-mid", 300_000, 10_000, False, random.Random(3), False).ms for _ in range(4000)]
    assert sorted(inc)[len(inc) // 2] > sorted(half)[len(half) // 2]


def test_time_trouble_caps_the_think_and_shrinks_the_jitter(cfg):
    fit = load_fit(cfg, None)
    rng = random.Random(5)
    ts = [think_ms_for(cfg, fit, "middlegame-high", 20_000, 0, True, rng, True) for _ in range(500)]
    assert all(t.ms <= 0.15 * 20_000 + 1 for t in ts) and not any(t.long_think for t in ts)
    assert zeitnot_threshold_ms(cfg["clock"], 600_000, 0) == pytest.approx(60_000)


def test_a_long_think_comes_from_the_top_decile(cfg):
    fit = load_fit(cfg, None)
    c = dict(cfg, timing=dict(cfg["timing"], long_think_probability=1.0))
    plain = sorted(think_ms_for(cfg, fit, "middlegame-mid", 600_000, 0, False, random.Random(i), False).ms for i in range(2000))
    p90 = plain[int(0.9 * len(plain))]
    longs = [think_ms_for(c, fit, "middlegame-mid", 600_000, 0, False, random.Random(i), True) for i in range(300)]
    assert all(t.long_think for t in longs)
    assert sum(t.ms >= 0.95 * p90 for t in longs) / len(longs) > 0.95


def test_clock_labels_and_the_think_budget(cfg):
    game = make_game(cfg)
    d = decide(MID.copy(), game, cfg, FakeGrader(DEEP), maia=fake_maia({"a2a3": 0.5}), clock=Clock(300_000, 2_000),
               fit=load_fit(cfg, None))
    det = d.details
    assert det["think_ms"] > 0 and det["clock_before_ms"] == 300_000
    assert det["clock_remaining_ms"] == 300_000 - det["think_ms"] + 2_000
    assert det["zeitnot_active"] is False and det["complexity_level"] in ("low", "mid", "high")
    assert det["think_cell"] == f"middlegame-{det['complexity_level']}"


def test_time_trouble_widens_the_limit_and_caps_the_think(cfg):
    game = make_game(cfg)
    game.clock_start_ms = 600_000
    d = decide(MID.copy(), game, cfg, FakeGrader(DEEP), maia=fake_maia({"a2a3": 0.5}), clock=Clock(30_000, 0),
               fit=load_fit(cfg, None))
    assert d.details["zeitnot_active"] is True
    assert d.details["limit_zeitnot_cp"] == cfg["clock"]["zeitnot_quality_penalty_cp"]
    assert d.details["think_ms"] <= 0.15 * 30_000 + 1


def zeitnot_game(c, seed, blunders=0):
    g = make_game(c, seed, blunders=blunders)
    g.clock_start_ms = 600_000
    return g


def test_q1_time_trouble_slips_are_outside_the_per_game_count(cfg):
    c = dict(cfg, clock=dict(cfg["clock"], zeitnot_slip_chance=1.0))
    g = zeitnot_game(c, 1, blunders=0)          # a clean game: no per-game blunder left
    d = decide(MID.copy(), g, c, FakeGrader(DEEP, GLANCE), clock=Clock(30_000, 0), fit=load_fit(c, None))
    assert d.kind == "slip" and d.details["slip_fired"] and 150 <= d.details["loss_cp"] <= 500
    assert g.mood.blunders_left == 0 and g.mood.blunders_total == 0 and g.mood.tilting
    # Out of time trouble there is no slip roll at all, and the per-game dice no longer change in time trouble.
    calm = decide(MID.copy(), make_game(c, 1), c, FakeGrader(DEEP, GLANCE), clock=Clock(500_000, 0), fit=load_fit(c, None))
    assert calm.kind != "slip" and calm.details["slip_roll"] is False
    never = dict(cfg, clock=dict(cfg["clock"], zeitnot_slip_chance=0.0))
    d = decide(MID.copy(), zeitnot_game(never, 1), never, FakeGrader(DEEP, GLANCE), clock=Clock(30_000, 0), fit=load_fit(never, None))
    assert d.details["slip_roll"] is True and d.details["slip_fired"] is False and d.kind != "slip"


def test_q1_a_slip_that_finds_no_move_is_logged_and_play_goes_on(cfg):
    c = dict(cfg, clock=dict(cfg["clock"], zeitnot_slip_chance=1.0))
    none_fits = dict(DEEP, d3h7=Cp(-900), c3d5=Cp(-1500), f3e5=Cp(-1500))
    d = decide(MID.copy(), zeitnot_game(c, 1), c, FakeGrader(none_fits, GLANCE), clock=Clock(30_000, 0), fit=load_fit(c, None))
    assert d.kind == "normal" or d.kind == "fallback"
    assert d.details["slip_fired"] and d.details["slip_reason"] == "no_move_in_range"


def test_q1_the_slip_stream_leaves_the_other_streams_unchanged(cfg):
    from moodfish.seeding import game_streams, master_seed
    s = game_streams(master_seed(5)[0], 1)
    assert "slip" in s and s["blunder"].random() == game_streams(master_seed(5)[0], 1)["blunder"].random()


def test_q1_a_slip_that_finds_no_move_carries_over_to_the_next_time_trouble_move(cfg):
    c = dict(cfg, clock=dict(cfg["clock"], zeitnot_slip_chance=1.0))
    none_fits = dict(DEEP, d3h7=Cp(-900), c3d5=Cp(-1500), f3e5=Cp(-1500))
    g = zeitnot_game(c, 1)
    d = decide(MID.copy(), g, c, FakeGrader(none_fits, GLANCE), clock=Clock(30_000, 0), fit=load_fit(c, None))
    assert d.details["slip_fired"] and not d.details["slip_carried"] and d.kind != "slip" and g.slip_pending
    # A move out of time trouble leaves it pending (no slip roll there).
    never = dict(cfg, clock=dict(cfg["clock"], zeitnot_slip_chance=0.0))
    calm = decide(MID.copy(), g, never, FakeGrader(DEEP, GLANCE), clock=Clock(500_000, 0), fit=load_fit(never, None))
    assert calm.details["slip_roll"] is False and calm.kind != "slip" and g.slip_pending
    # The next time-trouble move slips even with a slip chance of 0: the roll carried over, and is then used up.
    d = decide(MID.copy(), g, never, FakeGrader(DEEP, GLANCE), clock=Clock(29_000, 0), fit=load_fit(never, None))
    assert d.kind == "slip" and d.details["slip_carried"] and d.details["slip_fired"] and not g.slip_pending
    assert g.mood.blunders_total == 0
    d = decide(MID.copy(), g, never, FakeGrader(DEEP, GLANCE), clock=Clock(28_000, 0), fit=load_fit(never, None))
    assert d.kind != "slip" and not d.details["slip_fired"] and not d.details["slip_carried"]


def test_q1_a_carried_slip_draws_no_new_roll(cfg):
    from moodfish.seeding import game_streams, master_seed
    c = dict(cfg, clock=dict(cfg["clock"], zeitnot_slip_chance=0.5))
    none_fits = dict(DEEP, d3h7=Cp(-900), c3d5=Cp(-1500), f3e5=Cp(-1500))
    g = zeitnot_game(c, 3)
    g.slip_pending = True
    before = g.streams["slip"].getstate()
    d = decide(MID.copy(), g, c, FakeGrader(none_fits, GLANCE), clock=Clock(30_000, 0), fit=load_fit(c, None))
    assert d.details["slip_carried"] and d.details["slip_reason"] == "no_move_in_range" and g.slip_pending
    assert g.streams["slip"].getstate() == before


def test_q2_a_mate_miss_is_never_rated_at_minus_five_pawns_or_worse(cfg):
    from test_decide import MATING, mate_cfg
    c = mate_cfg(cfg, 0.0, k=2)
    # Maia's two likeliest non-mating moves: one loses 6 pawns by Moodfish's own search (no proven mate), one is fine.
    deep = dict(MATING, d1e2=Cp(-600), h2h3=Cp(300))
    for s in range(40):
        d = decide(MID.copy(), make_game(c, s), c, FakeGrader(deep), maia=fake_maia({"e1g1": 0.5, "d1e2": 0.3, "h2h3": 0.1}))
        assert d.move.uci() != "d1e2"
        if d.kind == "mate_miss":
            assert d.move.uci() == "h2h3"
    deep = dict(MATING, d1e2=Cp(-1200), h2h3=Cp(300))
    for s in range(40):
        d = decide(MID.copy(), make_game(c, s), c, FakeGrader(deep), maia=fake_maia({"e1g1": 0.5, "d1e2": 0.3, "h2h3": 0.1}))
        assert d.move.uci() != "d1e2"
        if d.kind == "mate_miss":
            assert d.move.uci() == "h2h3"
    only_bad = dict(MATING, d1e2=Cp(-1200), h2h3=Cp(-500))
    d = decide(MID.copy(), make_game(c, 0), c, FakeGrader(only_bad), maia=fake_maia({"e1g1": 0.5, "d1e2": 0.3, "h2h3": 0.1}))
    assert d.kind == "mate" and d.details["mate_miss_blocked"] == "all_unsafe"


def test_q2_the_chosen_miss_is_checked_deeper_and_never_lets_the_opponent_mate(cfg):
    from test_decide import MATING, mate_cfg
    c = mate_cfg(cfg, 0.0, k=2)
    maia = fake_maia({"e1g1": 0.5, "d1e2": 0.3, "h2h3": 0.1})
    # At Moodfish's own depth both look fine; the judge's depth sees that d1e2 lets the opponent mate.
    deep = dict(MATING, d1e2=Cp(-200), h2h3=Cp(100))
    seen = collections.Counter()
    for s in range(60):
        g = FakeGrader(deep, deeper={"d1e2": Mate(-4)})
        d = decide(MID.copy(), make_game(c, s), c, g, maia=maia)
        assert d.kind == "mate_miss" and d.move.uci() == "h2h3"
        assert any(depth == 20 and roots == (d.move.uci(),) for depth, _, roots in g.calls)
        seen[tuple(d.details["mate_miss_deep_rejected"])] += 1
    assert seen[("d1e2",)] > 0 and seen[()] > 0     # d1e2 was drawn first sometimes, and turned down
    # The deeper check also enforces the -5 pawn floor; with every miss turned down the mate is played.
    g = FakeGrader(deep, deeper={"d1e2": Mate(-4), "h2h3": Cp(-700)})
    d = decide(MID.copy(), make_game(c, 0), c, g, maia=maia)
    assert d.kind == "mate" and d.move.uci() == "e1g1" and d.details["mate_miss_blocked"] == "deep_check_unsafe"
    assert sorted(d.details["mate_miss_deep_rejected"]) == ["d1e2", "h2h3"]
    # A slower mate that only the deeper search sees is still a fine miss (the report's mate_kept).
    g = FakeGrader(deep, deeper={"d1e2": Mate(6), "h2h3": Mate(7)})
    d = decide(MID.copy(), make_game(c, 0), c, g, maia=maia)
    assert d.kind == "mate_miss" and d.details["mate_miss_deep_rejected"] == []
    # With the check off (depth 0) no deeper search is made.
    off = dict(c, mate=dict(c["mate"], miss_check_depth=0))
    g = FakeGrader(deep, deeper={"d1e2": Mate(-4), "h2h3": Mate(-4)})
    d = decide(MID.copy(), make_game(off, 0), off, g, maia=maia)
    assert d.kind == "mate_miss" and all(depth != 20 for depth, _, _ in g.calls)


def test_a_long_think_plays_the_least_likely_move_of_the_set_inside_the_limit(cfg):
    c = dict(cfg, timing=dict(cfg["timing"], long_think_probability=1.0))
    seen = collections.Counter()
    for s in range(30):
        d = decide(MID.copy(), make_game(c, s), c, FakeGrader(DEEP), clock=Clock(600_000, 0), fit=load_fit(c, None),
                   maia=fake_maia({"e1g1": 0.5, "a2a3": 0.3, "h2h3": 0.15}, rest=0.0001))
        assert d.details["long_think_fired"] is True and d.move.uci() in d.details["candidate_set"]
        if d.details.get("selection") == "long_think":
            inside = [u for u in d.details["candidate_set"] if u in DEEP and 40 - DEEP[u].score() <= d.window]
            probs = {"e1g1": 0.5, "a2a3": 0.3, "h2h3": 0.15}
            assert d.move.uci() == min(inside, key=lambda u: probs.get(u, 0.0001))
            seen[d.move.uci()] += 1
    assert seen


def test_far_from_the_repertoire_the_limit_widens(cfg):
    c = rep_cfg(cfg, novelty_scale=1)   # any pawn change counts as fully novel
    rep = Repertoire(tree_book(), c["repertoire"])
    d = decide(MID.copy(), make_game(c), c, FakeGrader(DEEP), repertoire=rep, maia=fake_maia({"a2a3": 0.5}))
    assert d.details["novelty_score"] == 1.0
    assert d.details["limit_novelty_cp"] == cfg["selection"]["novelty_penalty_cp"]


def test_every_set_move_is_inside_the_set(cfg):
    for s in range(30):
        d = decide(MID.copy(), make_game(cfg, s), cfg, FakeGrader(DEEP), maia=fake_maia({"e1g1": 0.4, "a2a3": 0.3}))
        if d.kind == "normal":
            assert d.move.uci() in d.details["candidate_set"]
            assert len(d.details["candidate_set"]) <= cfg["selection"]["candidate_set_size"]


# ----- P4: real timed games wait; the test report does not -----------------------------

def _uci_engine(tmp_path, simulate):
    from test_uci import AnyPositionGrader, engine
    cfgfile = tmp_path / "c.toml"
    # A think time of about 0.6 s on a 60 s clock at every kind of move.
    cells = "\n".join(f'[timing.cells.{k}]\nmu = -4.6\nsigma = 0.0001' for k in
                      ["book", "exit"] + [f'"{p}-{lv}"' for p in ("opening", "middlegame", "endgame") for lv in ("low", "mid", "high")])
    cfgfile.write_text("[book]\nenabled = false\n" + cells + "\n", encoding="utf-8")
    e, out, _ = engine(AnyPositionGrader(), ConfigFile=str(cfgfile), SessionFile=str(tmp_path / "s.json"),
                       SimulateTime=str(simulate).lower())
    return e, out


@pytest.mark.parametrize("simulate", [False, True])
def test_a_timed_game_takes_its_think_time_unless_simulated(tmp_path, simulate):
    e, out = _uci_engine(tmp_path, simulate)
    e.handle("position startpos moves e2e4")
    t = time.time()
    e.handle("go wtime 60000 btime 60000 movetime 200" if simulate else "go wtime 60000 btime 60000")
    out.wait_for("bestmove", timeout=10)
    took = time.time() - t
    if simulate:
        assert took < 0.5
    else:
        assert 0.45 <= took <= 3.0


def test_stop_sends_the_move_at_once_while_waiting(tmp_path):
    e, out = _uci_engine(tmp_path, False)
    cfgfile = tmp_path / "c.toml"
    cfgfile.write_text(cfgfile.read_text().replace("mu = -4.6", "mu = -1.0"), encoding="utf-8")   # about 22 s
    e.handle("isready")
    e.handle("position startpos moves e2e4")
    e.handle("go wtime 60000 btime 60000")
    time.sleep(0.3)
    t = time.time()
    e.handle("stop")
    out.wait_for("bestmove", timeout=2)
    assert time.time() - t < 0.5


def test_the_clocks_own_class_is_used_and_sudden_death_first(cfg):
    from moodfish.timing import clock_class
    fit = load_fit(cfg, None)
    fit["cells_by_class"] = {"rapid": {"middlegame-mid": {"mu": -3.0, "sigma": 0.0001, "n": 999}},
                             "rapid-sd": {"middlegame-mid": {"mu": -5.0, "sigma": 0.0001, "n": 999}}}
    assert clock_class(600_000, 0) == "rapid" and clock_class(180_000, 2_000) == "blitz" and clock_class(5_400_000, 30_000) == "classical"
    sd = think_ms_for(cfg, fit, "middlegame-mid", 600_000, 0, False, random.Random(1), False, "rapid")
    inc = think_ms_for(cfg, fit, "middlegame-mid", 600_000, 5_000, False, random.Random(1), False, "rapid")
    fit["cells"] = dict(fit["cells"], **{"endgame-low": {"mu": -4.0, "sigma": 0.0001}})
    other = think_ms_for(cfg, fit, "endgame-low", 600_000, 0, False, random.Random(1), False, "rapid")
    assert sd.ms == pytest.approx(600_000 * math.exp(-5.0), rel=0.01)
    assert inc.ms == pytest.approx((600_000 + 20 * 5_000) * math.exp(-3.0), rel=0.01)
    assert other.share == pytest.approx(math.exp(-4.0), rel=0.01)   # no class cell: the overall one


def test_repertoire_structures_are_built_once_even_when_warmed_in_the_background(cfg):
    rep = Repertoire(tree_book(), rep_cfg(cfg, depth_range=[8, 8])["repertoire"])
    rep.warm().join(5)
    first = rep.structures(chess.WHITE, 0)
    assert first and rep.structures(chess.WHITE, 0) is first and rep.structures(chess.BLACK, 0)


def test_a_relative_fit_file_needs_a_base_folder(cfg, tmp_path, monkeypatch):
    (tmp_path / "data").mkdir()
    (tmp_path / "data" / "t.json").write_text('{"measure": "top", "cuts": [0.1, 0.2], "cells": {}}', encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    c = dict(cfg, timing=dict(cfg["timing"], file="data/t.json"))
    assert load_fit(c, None)["source"] == "config"           # not read from the current folder
    assert load_fit(c, tmp_path)["source"] == "t.json"
