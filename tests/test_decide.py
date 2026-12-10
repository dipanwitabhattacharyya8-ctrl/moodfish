"""Move decision logic against a fake Stockfish with canned scores."""

from __future__ import annotations

import collections

import chess
import chess.engine
import pytest
from chess.engine import Cp, Mate

from conftest import FakeGrader, make_game
from moodfish.book import Book
from moodfish.decide import current_elo, decide, temperature, veto_limit, veto_window

# A quiet middlegame-ish position (move 15, full material) where many moves are legal.
MID = chess.Board("r1bq1rk1/pp2bppp/2n1pn2/3p4/3P4/2NBPN2/PP3PPP/R2QK2R w KQ - 0 15")

DEEP = {  # full-depth evals (White's view)
    "e1g1": Cp(40), "a2a3": Cp(25), "h2h3": Cp(10), "d1e2": Cp(-30),
    "c3b5": Cp(-60), "d3h7": Cp(-250),  # Bxh7+ looks good at a glance but loses
    "f3e5": Cp(-120), "c3d5": Cp(-400),
}
GLANCE = {"d3h7": 120, "e1g1": 60, "c3d5": 70, "a2a3": 30, "h2h3": 10, "d1e2": 0}


def test_only_move_is_played_without_search(cfg):
    board = chess.Board("7k/8/8/8/8/8/6q1/7K w - - 0 40")  # Kxg2 is forced
    g = FakeGrader({})
    d = decide(board, make_game(cfg), cfg, g)
    assert d.kind == "only" and d.move.uci() == "h1g2" and g.calls == []


def test_book_move_comes_from_book(cfg):
    board = chess.Board()
    book = Book({board.epd(): {"games": 5, "moves": {"b1c3": 5}}})
    g = FakeGrader({})
    d = decide(board, make_game(cfg), cfg, g, book)
    assert d.kind == "book" and d.move.uci() == "b1c3" and g.calls == []


def test_fastest_mate_is_played(cfg):
    deep = dict(DEEP, d3h7=Mate(5), d1e2=Mate(2))
    d = decide(MID.copy(), make_game(cfg), cfg, FakeGrader(deep))
    assert d.kind == "mate" and d.move.uci() == "d1e2"


def test_normal_moves_stay_inside_the_veto_window(cfg):
    counts = collections.Counter()
    for seed in range(400):
        d = decide(MID.copy(), make_game(cfg, seed), cfg, FakeGrader(DEEP))
        assert d.kind == "normal"
        counts[d.move.uci()] += 1
    window = cfg["veto"]["max_loss_cp"]["middlegame"]
    assert all(40 - DEEP[m].score() <= window for m in counts)
    # Every move within 100 cp of the best gets played sometimes; f3e5 (-160) never.
    assert set(counts) == {"e1g1", "a2a3", "h2h3", "d1e2", "c3b5"}
    assert counts["e1g1"] > counts["d1e2"]


def test_best_move_weight_damps_the_top_move(cfg):
    def share(weight):
        c = dict(cfg, veto=dict(cfg["veto"], best_move_weight=weight))
        hits = sum(decide(MID.copy(), make_game(c, s), c, FakeGrader(DEEP)).move.uci() == "e1g1"
                   for s in range(300))
        return hits / 300
    assert share(0.3) < share(1.0)


def test_style_weight_changes_preferences(cfg):
    style = {p: dict(v) for p, v in cfg["style"].items()}
    style["middlegame"]["castle"] = 0.01
    c = dict(cfg, style=style)
    castles = sum(decide(MID.copy(), make_game(c, s), c, FakeGrader(DEEP)).move.uci() == "e1g1"
                  for s in range(200))
    assert castles < 10


def test_endgame_is_stronger_and_tighter(cfg):
    m = make_game(cfg).mood
    assert current_elo(cfg, 1600, "endgame", m) > current_elo(cfg, 1600, "middlegame", m)
    assert veto_window(cfg, "endgame", m) < veto_window(cfg, "middlegame", m)
    assert temperature(cfg, 2100) < temperature(cfg, 1600)


def test_glance_blunder_is_played_and_starts_tilt(cfg):
    c = dict(cfg, blunders=dict(cfg["blunders"], chance_per_move=1.0))
    game = make_game(c, blunders=1)
    g = FakeGrader(DEEP, GLANCE, multipv_only={"e1g1", "a2a3", "h2h3", "d1e2"})
    d = decide(MID.copy(), game, c, g)
    assert d.kind == "blunder" and d.move.uci() == "d3h7"
    assert 150 <= d.details["loss_cp"] <= 500
    assert game.mood.blunders_left == 0 and game.mood.tilting
    # Bxh7 was outside the MultiPV, so it was scored with root_moves.
    assert any("d3h7" in call[2] for call in g.calls)
    # Tilt lowers the Elo and widens the window on the next moves.
    assert current_elo(c, 1600, "middlegame", game.mood) < current_elo(c, 1600, "middlegame", make_game(c).mood)
    # With the blunder budget spent, the next move is normal.
    d2 = decide(MID.copy(), game, c, FakeGrader(DEEP, GLANCE))
    assert d2.kind == "normal"


def test_blunder_never_allows_forced_mate(cfg):
    c = dict(cfg, blunders=dict(cfg["blunders"], chance_per_move=1.0))
    deep = dict(DEEP, d3h7=Mate(-3), c3d5=Cp(-150))
    game = make_game(c, blunders=1)
    d = decide(MID.copy(), game, c, FakeGrader(deep, GLANCE))
    assert d.move.uci() == "c3d5" and d.kind == "blunder"


def test_blunder_is_deferred_when_nothing_fits(cfg):
    c = dict(cfg, blunders=dict(cfg["blunders"], chance_per_move=1.0))
    deep = dict(DEEP, d3h7=Cp(-900), c3d5=Cp(-1500))  # losses too big
    game = make_game(c, blunders=1)
    d = decide(MID.copy(), game, c, FakeGrader(deep, GLANCE))
    assert d.kind == "normal" and d.details.get("blunder_deferred")
    assert game.mood.blunders_left == 1


def test_missing_a_mate_can_be_the_blunder(cfg):
    c = dict(cfg, blunders=dict(cfg["blunders"], chance_per_move=1.0))
    deep = dict(DEEP, e1g1=Mate(4), d3h7=Cp(700))  # capped: 1000 - 700 = 300 cp loss
    d = decide(MID.copy(), make_game(c, blunders=1), c, FakeGrader(deep, GLANCE))
    assert d.kind == "blunder" and d.move.uci() == "d3h7"


def test_no_blunders_before_first_move_or_in_clean_games(cfg):
    c = dict(cfg, blunders=dict(cfg["blunders"], chance_per_move=1.0))
    early = MID.copy()
    early.fullmove_number = 5
    assert decide(early, make_game(c, blunders=2), c, FakeGrader(DEEP, GLANCE)).kind != "blunder"
    assert decide(MID.copy(), make_game(c, blunders=0), c, FakeGrader(DEEP, GLANCE)).kind != "blunder"


def test_eval_drop_tilt(cfg):
    c = dict(cfg, tilt=dict(cfg["tilt"], on_eval_drop=True))
    game = make_game(c)
    game.last_expected = 300  # we expected +3, Stockfish now says +0.4
    decide(MID.copy(), game, c, FakeGrader(DEEP))
    assert game.mood.tilting
    calm = make_game(c)
    calm.last_expected = 100
    decide(MID.copy(), calm, c, FakeGrader(DEEP))
    assert not calm.mood.tilting


def test_seeded_decisions_are_reproducible(cfg):
    a = [decide(MID.copy(), make_game(cfg, s), cfg, FakeGrader(DEEP)).move for s in range(30)]
    b = [decide(MID.copy(), make_game(cfg, s), cfg, FakeGrader(DEEP)).move for s in range(30)]
    assert a == b


# ----- Addendum D4 and D5 ----------------------------------------------------

def test_tilt_lowers_the_rating_and_widens_the_window_only_when_asked(cfg):
    calm, tilted = make_game(cfg).mood, make_game(cfg).mood
    tilted.tilt_length = tilted.tilt_left = 4
    assert current_elo(cfg, 1600, "middlegame", tilted) == current_elo(cfg, 1600, "middlegame", calm) - 250
    rating_only = dict(cfg, tilt=dict(cfg["tilt"], veto_extra_cp=0))
    assert veto_window(rating_only, "middlegame", tilted) == veto_window(rating_only, "middlegame", calm)
    # H1: with the widening on, the extra window fades out linearly with the penalty.
    widening = dict(cfg, tilt=dict(cfg["tilt"], veto_extra_cp=60))
    base = veto_window(widening, "middlegame", calm)
    assert veto_window(widening, "middlegame", tilted) == base + 60
    tilted.tilt_left = 2
    assert veto_window(widening, "middlegame", tilted) == base + 30
    tilted.tilt_left = 0
    assert veto_window(widening, "middlegame", tilted) == base


def test_warmup_and_fatigue_widen_the_window_but_not_the_rating(cfg):
    fresh, tired = make_game(cfg).mood, make_game(cfg).mood
    tired.warmup_cp, tired.fatigue_cp = 30, 16
    assert veto_window(cfg, "endgame", tired) == veto_window(cfg, "endgame", fresh) + 46
    assert current_elo(cfg, 1600, "endgame", tired) == current_elo(cfg, 1600, "endgame", fresh)


def test_deferred_blunder_keeps_the_count_and_does_not_catch_up(cfg):
    c = dict(cfg, blunders=dict(cfg["blunders"], chance_per_move=1.0))
    nothing_fits = dict(DEEP, d3h7=Cp(-900), c3d5=Cp(-1500))
    game = make_game(c, blunders=1)
    d = decide(MID.copy(), game, c, FakeGrader(nothing_fits, GLANCE))
    assert d.details["blunder_deferred"] and game.mood.blunders_left == 1 and not game.mood.tilting
    # The next move rolls at the normal chance: with chance 0 nothing happens despite the "debt".
    never = dict(c, blunders=dict(c["blunders"], chance_per_move=0.0))
    assert decide(MID.copy(), game, never, FakeGrader(DEEP, GLANCE)).kind != "blunder"
    assert game.mood.blunders_left == 1


def test_consult_is_logged_with_a_reason_on_every_move(cfg):
    d = decide(MID.copy(), make_game(cfg), cfg, FakeGrader(DEEP))
    assert d.details["consult"] is True and d.details["consult_reason"] == "consult_rate 1: always"
    board = chess.Board("7k/8/8/8/8/8/6q1/7K w - - 0 40")
    only = decide(board, make_game(cfg), cfg, FakeGrader({}))
    assert {k: only.details[k] for k in ("consult", "consult_reason")} == {"consult": False, "consult_reason": "only legal move"}
    book = Book({chess.Board().epd(): {"games": 5, "moves": {"b1c3": 5}}})
    in_book = decide(chess.Board(), make_game(cfg), cfg, FakeGrader({}), book)
    assert in_book.details["consult_reason"] == "in book"


def test_not_consulting_skips_the_veto(cfg):
    c = dict(cfg, consult={"consult_rate": 0.0}, prior=dict(cfg["prior"], temperature_at_600=2000.0, temperature_at_2600=2000.0))
    played = {decide(MID.copy(), make_game(c, s), c, FakeGrader(DEEP)).move.uci() for s in range(200)}
    assert "f3e5" in played  # 160 cp worse than the best: only possible without the veto
    d = decide(MID.copy(), make_game(c), c, FakeGrader(DEEP))
    assert d.details["consult"] is False and ">=" in d.details["consult_reason"]


def test_selection_fallback_is_stockfish_best_and_logged(cfg):
    style = {p: {"capture": 0.0, "check": 0.0, "castle": 0.0, "pawn_push": 0.0} for p in cfg["style"]}
    c = dict(cfg, style=style)
    only_special = {"e1g1": Cp(40), "a2a3": Cp(25)}  # castle and pawn push, both weighted to zero
    d = decide(MID.copy(), make_game(c), c, FakeGrader(only_special))
    assert d.kind == "fallback" and d.move.uci() == "e1g1"
    assert d.details["selection_fallback"] == "stockfish_best"


# ----- Maia (milestone 2), F1 mate find roll, F2 blunder logging -------------

def fake_maia(table, rest=0.001, calls=None):
    """Probabilities from `table` (UCI -> p); every other legal move gets `rest`."""
    def ask(board, self_elo, oppo_elo):
        if calls is not None:
            calls.append((self_elo, oppo_elo))
        return {m: table.get(m.uci(), rest) for m in board.legal_moves}
    return ask


def test_maia_weights_normal_moves_but_never_beats_the_veto(cfg):
    maia = fake_maia({"a2a3": 0.9, "f3e5": 5.0})   # f3e5 is 160 cp worse: outside the window
    played = collections.Counter(decide(MID.copy(), make_game(cfg, s), cfg, FakeGrader(DEEP), maia=maia).move.uci()
                                 for s in range(200))
    assert played["a2a3"] > 190 and "f3e5" not in played
    d = decide(MID.copy(), make_game(cfg), cfg, FakeGrader(DEEP), maia=maia)
    assert d.details["prior"] == "maia" and d.details["maia_top"] == ["f3e5", 5.0]
    assert d.details["candidate_set"] and "temperature" not in d.details


def test_without_maia_the_stand_in_is_used_and_logged(cfg):
    d = decide(MID.copy(), make_game(cfg), cfg, FakeGrader(DEEP), maia=lambda *a: None)
    assert d.details["prior"] == "stand_in" and "temperature" in d.details


def test_maia_is_asked_at_the_current_elo(cfg):
    calls = []
    game = make_game(cfg, form=40.0)
    decide(MID.copy(), game, cfg, FakeGrader(DEEP), base_elo=1500, maia=fake_maia({}, calls=calls))
    assert calls == [(1500 + 100 + 40, 1500)]      # ramp + form for itself; opponent = base
    c = dict(cfg, maia=dict(cfg["maia"], opponent_elo=2000))
    calls.clear()
    tilted = make_game(c)
    tilted.mood.tilt_length = tilted.mood.tilt_left = 3
    decide(MID.copy(), tilted, c, FakeGrader(DEEP), base_elo=1500, maia=fake_maia({}, calls=calls))
    assert calls == [(1600 - 250, 2000)]           # tilt lowers the rating Maia plays at


def blunder_cfg(cfg):
    return dict(cfg, blunders=dict(cfg["blunders"], chance_per_move=1.0))


@pytest.mark.parametrize("favourite", ["d3h7", "c3d5"])
def test_blunder_is_the_in_range_move_maia_rates_most_likely(cfg, favourite):
    deep = dict(DEEP, c3d5=Cp(-400))               # both d3h7 and c3d5 are in the blunder range
    d = decide(MID.copy(), make_game(cfg, blunders=1), blunder_cfg(cfg), FakeGrader(deep, GLANCE),
               maia=fake_maia({favourite: 0.5}))
    assert d.kind == "blunder" and d.move.uci() == favourite
    assert d.details["blunder_fired"] and d.details["blunder_reason"] is None


def test_every_blunder_roll_is_logged_with_a_reason(cfg):
    c = blunder_cfg(cfg)
    none_fits = dict(DEEP, d3h7=Cp(-900), c3d5=Cp(-1500))
    d = decide(MID.copy(), make_game(c, blunders=1), c, FakeGrader(none_fits, GLANCE))
    assert (d.details["blunder_roll"], d.details["blunder_fired"], d.details["blunder_reason"]) == (True, True, "no_move_in_range")
    # Every in-range candidate lets the opponent mate: nothing is played.
    base = {m: Cp(-700) for m in ("e1g1", "a2a3", "h2h3", "d1e2")}
    mates_us = dict(base, c3d5=Mate(-2), d3h7=Mate(-4))
    d = decide(MID.copy(), make_game(c, blunders=1), c, FakeGrader(mates_us, {"d3h7": 50, "c3d5": 40}))
    assert d.kind != "blunder" and d.details["blunder_reason"] == "allows_mate"
    d = decide(MID.copy(), make_game(c, blunders=1), c, FakeGrader(DEEP, {}))
    assert d.details["blunder_reason"] == "other" and d.details["blunder_note"]
    never = dict(c, blunders=dict(c["blunders"], chance_per_move=0.0))
    d = decide(MID.copy(), make_game(never, blunders=1), never, FakeGrader(DEEP, GLANCE))
    assert (d.details["blunder_roll"], d.details["blunder_fired"]) == (True, False)
    d = decide(MID.copy(), make_game(c, blunders=0), c, FakeGrader(DEEP, GLANCE))
    assert (d.details["blunder_roll"], d.details["blunder_fired"]) == (False, False)


# A position where e1g1 and a2a3 force mate; c3d5 and f3e5 would let the opponent mate.
MATING = {"e1g1": Mate(2), "a2a3": Mate(3), "h2h3": Cp(300), "d1e2": Cp(-250), "c3b5": Cp(100),
          "d3h7": Cp(-600), "f3e5": Mate(-1), "c3d5": Mate(-3)}


def mate_cfg(cfg, p, k=3):
    return dict(cfg, mate=dict(cfg["mate"], find_mate_probability=p), selection=dict(cfg["selection"], candidate_set_size=k))


def test_a_found_mate_is_the_fastest_one(cfg):
    c = mate_cfg(cfg, 1.0)
    d = decide(MID.copy(), make_game(c), c, FakeGrader(MATING), maia=fake_maia({"d1e2": 0.9}))
    assert d.kind == "mate" and d.move.uci() == "e1g1"
    assert d.details["mate_find_roll"] is True and d.details["mate_in"] == 2


def test_find_roll_follows_the_configured_probability(cfg):
    c = mate_cfg(cfg, 0.7)
    kinds = collections.Counter(decide(MID.copy(), make_game(c, s), c, FakeGrader(MATING), maia=fake_maia({"h2h3": 0.5})).kind
                                for s in range(2000))
    assert abs(kinds["mate"] / 2000 - 0.7) < 0.04 and kinds["mate_miss"] + kinds["mate"] == 2000


def test_a_miss_comes_from_maias_top_non_mating_moves_and_is_safe(cfg):
    c = mate_cfg(cfg, 0.0, k=3)
    # Maia's order: mating e1g1, then d1e2 (-250), f3e5 (lets them mate), d3h7 (-600), h2h3, ...
    maia = fake_maia({"e1g1": 0.5, "d1e2": 0.2, "f3e5": 0.15, "d3h7": 0.1, "h2h3": 0.01})
    moves = collections.Counter()
    for s in range(300):
        d = decide(MID.copy(), make_game(c, s), c, FakeGrader(MATING), maia=maia)
        assert d.kind == "mate_miss" and d.details["mate_miss_override"] is True
        assert d.details["mate_miss_source"] == "maia_top"
        moves[d.move.uci()] += 1
    # Top 3 non-mating = d1e2, f3e5, d3h7; f3e5 lets them mate and d3h7 (-6 pawns) is below Q2's floor of -5 pawns.
    # The cp window is bypassed (a loss far beyond it).
    assert set(moves) == {"d1e2"}
    # With d3h7 above the floor, both safe moves are played, the likelier one more often.
    c4 = dict(MATING, d3h7=Cp(-450))
    moves = collections.Counter(decide(MID.copy(), make_game(c, s), c, FakeGrader(c4), maia=maia).move.uci()
                                for s in range(300))
    assert set(moves) == {"d1e2", "d3h7"} and moves["d1e2"] > moves["d3h7"]


def test_a_blocked_miss_plays_the_mate(cfg):
    c = mate_cfg(cfg, 0.0, k=2)
    maia = fake_maia({"f3e5": 0.5, "c3d5": 0.4})   # both non-mating candidates let the opponent mate
    d = decide(MID.copy(), make_game(c), c, FakeGrader(MATING), maia=maia)
    assert d.kind == "mate" and d.move.uci() == "e1g1" and d.details["mate_miss_blocked"] == "all_unsafe"
    only_mates = {m.uci(): Mate(2) for m in MID.legal_moves}
    d = decide(MID.copy(), make_game(c), c, FakeGrader(only_mates), maia=maia)
    assert d.kind == "mate" and d.details["mate_miss_blocked"] == "candidate_set_exhausted"


def test_without_maia_a_miss_comes_from_glance_candidates(cfg):
    c = mate_cfg(cfg, 0.0)
    glance = {"e1g1": 900, "h2h3": 250, "c3b5": 200, "d1e2": -300, "f3e5": 190}
    seen = set()
    for s in range(200):
        d = decide(MID.copy(), make_game(c, s), c, FakeGrader(MATING, glance))
        assert d.kind == "mate_miss" and d.details["mate_miss_source"] == "glance"
        seen.add(d.move.uci())
    assert seen == {"h2h3", "c3b5"}                # looks fine at a glance, no mate either way


def test_a_blunder_comes_before_the_mate_roll(cfg):
    c = dict(mate_cfg(cfg, 1.0), blunders=dict(cfg["blunders"], chance_per_move=1.0))
    deep = dict(MATING, d3h7=Cp(700))              # missing the mate for +7: a 300 cp "blunder"
    d = decide(MID.copy(), make_game(c, blunders=1), c, FakeGrader(deep, {"d3h7": 100}))
    assert d.kind == "blunder" and d.move.uci() == "d3h7" and "mate_find_roll" not in d.details


# ----- Addendum H: Maia-first blunders (H3), own loss (H4), miss pool (H2) ---------

def test_h3_blunder_comes_from_maia_first_and_the_source_is_logged(cfg):
    # f3e5 (-120, a 160 cp loss) is in the band and Maia likes it, but no glance search mentions it.
    d = decide(MID.copy(), make_game(cfg, blunders=1), blunder_cfg(cfg), FakeGrader(DEEP, GLANCE),
               maia=fake_maia({"f3e5": 0.3, "d3h7": 0.1}))
    assert d.kind == "blunder" and d.move.uci() == "f3e5"
    assert d.details["blunder_source"] == "maia" and d.details["maia_p"] == 0.3


def test_h3_a_move_below_maia_min_prob_is_not_a_maia_blunder(cfg):
    c = blunder_cfg(cfg)
    # One considered move (a2a3, a sound move), so the set itself holds no blunder and H3's wider search runs.
    c = dict(c, blunders=dict(c["blunders"], maia_min_prob=0.02), selection=dict(c["selection"], candidate_set_size=1))
    maia = fake_maia({"f3e5": 0.019, "a2a3": 0.97}, rest=0.0001)
    d = decide(MID.copy(), make_game(c, blunders=1), c, FakeGrader(DEEP, GLANCE), maia=maia)
    # Nothing qualifies, so the glance candidates are used (Maia then picks among them).
    assert d.kind == "blunder" and d.details["blunder_source"] == "glance" and d.move.uci() == "d3h7"
    assert d.details["candidate_set"] == ["d3h7"] and d.details["candidate_set_source"] == "glance_swap"
    lower = dict(c, blunders=dict(c["blunders"], maia_min_prob=0.01))
    d = decide(MID.copy(), make_game(lower, blunders=1), lower, FakeGrader(DEEP, GLANCE), maia=maia)
    assert d.details["blunder_source"] == "maia" and d.move.uci() == "f3e5"
    assert d.details["candidate_set"] == ["f3e5"] and d.details["candidate_set_source"] == "maia_swap"


def test_d4_a_losing_move_inside_the_set_comes_first(cfg):
    # f3e5 is in the set and in the blunder band; c3d5 is likelier for Maia overall but not drawn into a set of 1.
    c = dict(blunder_cfg(cfg), selection=dict(cfg["selection"], candidate_set_size=1))
    d = decide(MID.copy(), make_game(c, blunders=1), c, FakeGrader(dict(DEEP, c3d5=Cp(-200)), GLANCE),
               maia=fake_maia({"f3e5": 0.9, "c3d5": 0.05}, rest=0.0001))
    assert d.kind == "blunder" and d.move.uci() == "f3e5" and d.details["candidate_set_source"] == "maia"
    assert d.move.uci() in d.details["candidate_set"] and len(d.details["candidate_set"]) == 1


def test_h3_a_maia_blunder_never_allows_mate_and_falls_back_with_a_reason(cfg):
    c = blunder_cfg(cfg)
    deep = dict(DEEP, f3e5=Mate(-2))
    d = decide(MID.copy(), make_game(c, blunders=1), c, FakeGrader(deep, GLANCE), maia=fake_maia({"f3e5": 0.9, "c3d5": 0.1}))
    assert d.kind == "blunder" and d.move.uci() == "c3d5" and d.details["blunder_source"] == "maia"
    none_fits = {m: Cp(-700) for m in ("e1g1", "a2a3", "h2h3", "d1e2")}
    none_fits.update(f3e5=Mate(-2), c3d5=Mate(-3), d3h7=Mate(-4))
    d = decide(MID.copy(), make_game(c, blunders=1), c, FakeGrader(none_fits, GLANCE), maia=fake_maia({"f3e5": 0.9}))
    assert d.kind != "blunder" and d.details["blunder_reason"] == "allows_mate"
    assert d.details["blunder_maia_reason"] == "allows_mate"


def test_h3_without_maia_the_glance_source_is_used(cfg):
    d = decide(MID.copy(), make_game(cfg, blunders=1), blunder_cfg(cfg), FakeGrader(DEEP, GLANCE))
    assert d.kind == "blunder" and d.details["blunder_source"] == "glance"


def test_h4_every_search_decision_logs_the_engines_own_loss(cfg):
    d = decide(MID.copy(), make_game(cfg, 3), cfg, FakeGrader(DEEP))
    assert d.details["own_loss_cp"] == 40 - DEEP[d.move.uci()].score()
    d = decide(MID.copy(), make_game(cfg, blunders=1), blunder_cfg(cfg), FakeGrader(DEEP, GLANCE))
    assert d.details["own_loss_cp"] == d.details["loss_cp"] > 150
    d = decide(MID.copy(), make_game(mate_cfg(cfg, 1.0)), mate_cfg(cfg, 1.0), FakeGrader(MATING))
    assert d.details["own_loss_cp"] == 0


def test_h2_a_mate_miss_is_drawn_from_maias_whole_distribution(cfg):
    c = mate_cfg(cfg, 0.0, k=2)
    # Stockfish's own top moves are only the two that mate; the rest are known only via root_moves.
    grader = FakeGrader(MATING, multipv_only={"e1g1", "a2a3"})
    maia = fake_maia({"e1g1": 0.5, "a2a3": 0.2, "d1e2": 0.15, "h2h3": 0.1})
    seen = collections.Counter()
    for s in range(100):
        d = decide(MID.copy(), make_game(c, s), c, grader, maia=maia)
        assert d.kind == "mate_miss" and d.details["mate_miss_source"] == "maia_top"
        seen[d.move.uci()] += 1
    assert set(seen) == {"d1e2", "h2h3"}


# ----- I3: Maia proposes, the rating's limit vetoes ---------------------------------

def test_i3_limit_is_interpolated_between_anchor_ratings_and_flat_beyond(cfg):
    c = dict(cfg, veto=dict(cfg["veto"], max_loss_cp={"opening": 80, "middlegame": {"1100": 300, "1700": 150, "2300": 60}, "endgame": {"1500": 90}}))
    assert veto_limit(c, "middlegame", 1100) == 300 and veto_limit(c, "middlegame", 900) == 300
    assert veto_limit(c, "middlegame", 1400) == pytest.approx(225) and veto_limit(c, "middlegame", 1700) == 150
    assert veto_limit(c, "middlegame", 2000) == pytest.approx(105) and veto_limit(c, "middlegame", 2600) == 60
    assert veto_limit(c, "opening", 1234) == 80 and veto_limit(c, "endgame", 2000) == 90      # a plain number, a single anchor
    m = make_game(c).mood
    m.fatigue_cp = 10
    assert veto_window(c, "middlegame", m, 1700) == 160                                         # fatigue still adds its cp


def test_i3_the_move_comes_from_a_maia_sample_inside_the_limit(cfg):
    maia = fake_maia({"e1g1": 0.3, "a2a3": 0.2, "f3e5": 0.2, "d3h7": 0.1})     # f3e5 (160 cp) and d3h7 (290) are outside 100 cp
    seen = collections.Counter()
    for s in range(300):
        d = decide(MID.copy(), make_game(cfg, s), cfg, FakeGrader(DEEP), maia=maia)
        assert len(d.details["candidate_set"]) == cfg["selection"]["candidate_set_size"]
        assert 40 - DEEP[d.move.uci()].score() <= 100                        # whatever is played is inside the limit
        if d.kind == "normal":
            assert d.move.uci() in d.details["candidate_set"]
        else:                                                                # the sample held only costly moves
            assert d.details["selection_fallback"] in ("maia_list", "stockfish_best")
        seen[d.move.uci()] += 1
    assert seen["e1g1"] > 0 and seen["a2a3"] > 0 and "f3e5" not in seen and "d3h7" not in seen


def test_i3_a_higher_limit_lets_the_riskier_moves_through(cfg):
    maia = fake_maia({"f3e5": 0.5, "d3h7": 0.3, "e1g1": 0.1})
    wide = dict(cfg, veto=dict(cfg["veto"], max_loss_cp={"opening": 400, "middlegame": 400, "endgame": 400}))
    played = collections.Counter(decide(MID.copy(), make_game(wide, s), wide, FakeGrader(DEEP), maia=maia).move.uci() for s in range(200))
    assert played["f3e5"] > 0 and played["d3h7"] > 0
    assert "f3e5" not in collections.Counter(decide(MID.copy(), make_game(cfg, s), cfg, FakeGrader(DEEP), maia=maia).move.uci() for s in range(200))


def test_i3_best_move_weight_still_damps_stockfishs_top_move(cfg):
    maia = fake_maia({"e1g1": 0.5, "a2a3": 0.5})

    def top_share(weight):
        c = dict(cfg, veto=dict(cfg["veto"], best_move_weight=weight))
        return sum(decide(MID.copy(), make_game(c, s), c, FakeGrader(DEEP), maia=maia).move.uci() == "e1g1" for s in range(300)) / 300
    assert top_share(0.2) < top_share(1.0) - 0.15


def test_i3_nothing_sampled_inside_the_limit_goes_down_maias_list_then_to_stockfish(cfg):
    # Maia's three sampled moves are all too costly; its next likeliest move inside the limit is a2a3.
    maia = fake_maia({"f3e5": 0.4, "d3h7": 0.3, "c3d5": 0.2, "a2a3": 0.01})
    d = decide(MID.copy(), make_game(cfg), cfg, FakeGrader(DEEP), maia=maia)
    assert d.kind == "fallback" and d.move.uci() == "a2a3" and d.details["selection_fallback"] == "maia_list"
    assert set(d.details["candidate_set"]) == {"f3e5", "d3h7", "c3d5"}
    # Nothing in Maia's list is inside the limit either: Stockfish's best move.
    costly = {m: Cp(-300) for m in ("a2a3", "h2h3", "d1e2", "c3b5", "f3e5", "d3h7", "c3d5")}
    costly["e1g1"] = Cp(40)
    d = decide(MID.copy(), make_game(cfg), cfg, FakeGrader(costly), maia=fake_maia({"f3e5": 0.4, "d3h7": 0.3, "c3d5": 0.2}))
    assert d.kind == "fallback" and d.move.uci() == "e1g1" and d.details["selection_fallback"] == "stockfish_best"


def test_i3_the_sample_uses_the_seeded_maia_stream(cfg):
    maia = fake_maia({m.uci(): 1.0 for m in MID.legal_moves})
    a = [decide(MID.copy(), make_game(cfg, s), cfg, FakeGrader(DEEP), maia=maia).details["candidate_set"] for s in range(20)]
    b = [decide(MID.copy(), make_game(cfg, s), cfg, FakeGrader(DEEP), maia=maia).details["candidate_set"] for s in range(20)]
    assert a == b and len({tuple(x) for x in a}) > 5


# ----- L1: the played move follows Maia's own odds ---------------------------------

def test_l1_the_first_move_drawn_is_the_one_played_when_it_is_inside_the_limit(cfg):
    # All three likely moves are inside the 100 cp limit (e1g1 40, a2a3 25, h2h3 10): the play must follow Maia's odds
    # (0.5 / 0.3 / 0.2), not favour its top move by choosing among the three again.
    maia = fake_maia({"e1g1": 0.5, "a2a3": 0.3, "h2h3": 0.2}, rest=0.0)
    counts = collections.Counter()
    n = 900
    for s in range(n):
        d = decide(MID.copy(), make_game(cfg, s), cfg, FakeGrader(DEEP), maia=maia)
        assert d.kind == "normal" and d.details["selection"] == "intended"
        assert d.move.uci() == d.details["candidate_set"][0]
        counts[d.move.uci()] += 1
    assert abs(counts["e1g1"] / n - 0.5) < 0.06 and abs(counts["a2a3"] / n - 0.3) < 0.06 and abs(counts["h2h3"] / n - 0.2) < 0.06


def test_l1_a_costly_first_draw_is_replaced_by_the_likelier_backup(cfg):
    # f3e5 (160 cp) is outside the limit. When it is drawn first, the likelier of the other two inside the limit is played.
    maia = fake_maia({"f3e5": 0.6, "e1g1": 0.25, "a2a3": 0.1, "h2h3": 0.05}, rest=0.0)
    saw_backup = 0
    for s in range(300):
        d = decide(MID.copy(), make_game(cfg, s), cfg, FakeGrader(DEEP), maia=maia)
        chosen_set = d.details["candidate_set"]
        assert d.move.uci() != "f3e5" and d.kind == "normal"
        if chosen_set[0] == "f3e5":
            saw_backup += 1
            assert d.details["selection"] == "backup"
            others = [m for m in chosen_set[1:] if m in ("e1g1", "a2a3", "h2h3")]
            assert d.move.uci() == max(others, key=lambda m: {"e1g1": 0.25, "a2a3": 0.1, "h2h3": 0.05}[m])
        else:
            assert d.details["selection"] == "intended" and d.move.uci() == chosen_set[0]
    assert saw_backup > 50


def test_l1_best_move_weight_defaults_to_no_damping(cfg):
    assert cfg["veto"]["best_move_weight"] == 1.0


# ----- L3: the rating and the limit are logged with their parts on every move ------------------

def test_l3_every_move_logs_the_rating_and_limit_parts(cfg):
    c = dict(cfg, tilt=dict(cfg["tilt"], veto_extra_cp=20))
    game = make_game(c, form=70.0)
    game.mood.noise_elo = 15.0          # form_elo 70 = session form 55 + this game's own wobble 15
    game.mood.warmup_cp, game.mood.fatigue_cp = 12.0, 8.0
    game.mood.tilt_length = game.mood.tilt_left = 4
    d = decide(MID.copy(), game, c, FakeGrader(DEEP), base_elo=1600, maia=fake_maia({"e1g1": 0.5, "a2a3": 0.5}))
    x = d.details
    assert x["rating_base"] == 1600 and x["rating_ramp"] == c["strength"]["ramp"]["middlegame"]
    assert x["rating_session_form"] == 55.0 and x["rating_game_noise"] == 15.0
    assert x["rating_tilt"] == -c["tilt"]["elo_penalty"] * 1.0                       # first move after the trigger: factor 1
    parts = x["rating_base"] + x["rating_ramp"] + x["rating_session_form"] + x["rating_game_noise"] + x["rating_tilt"]
    assert x["rating_effective"] == pytest.approx(parts) and x["rating_clamped"] == 0
    assert x["limit_table_cp"] == 100 and x["limit_warmup_cp"] == 12 and x["limit_fatigue_cp"] == 8 and x["limit_tilt_cp"] == 20
    assert x["limit_cp"] == 140 and d.window == 140


def test_l3_session_form_moves_the_logged_rating_and_the_limit(cfg):
    tables = {"opening": {"700": 800, "1100": 600, "1700": 280, "2300": 120},
              "middlegame": {"700": 900, "1100": 700, "1700": 320, "2300": 140},
              "endgame": {"700": 700, "1100": 500, "1700": 200, "2300": 80}}
    c = dict(cfg, veto=dict(cfg["veto"], max_loss_cp=tables))
    maia = fake_maia({"e1g1": 0.5, "a2a3": 0.5})
    good = decide(MID.copy(), make_game(c, form=100.0), c, FakeGrader(DEEP), base_elo=1500, maia=maia).details
    bad = decide(MID.copy(), make_game(c, form=-100.0), c, FakeGrader(DEEP), base_elo=1500, maia=maia).details
    assert good["rating_effective"] - bad["rating_effective"] == 200
    assert good["limit_cp"] < bad["limit_cp"]                                            # better form = a tighter limit


# ----- L2: the limit tables of the shipped config ------------------------------------

def test_l2_every_phase_table_has_a_low_anchor_and_gets_tighter_with_rating():
    from conftest import REPO
    from moodfish.config import load_config
    real = load_config(REPO / "config.toml", required=True)
    for phase in ("opening", "middlegame", "endgame"):
        table = real["veto"]["max_loss_cp"][phase]
        ratings = sorted(int(k) for k in table)
        assert ratings[0] <= 700 and ratings[-1] >= 2300
        limits = [table[str(r)] if str(r) in table else table[r] for r in ratings]
        assert limits == sorted(limits, reverse=True)           # a stronger player is allowed fewer centipawns of loss
        assert veto_limit(real, phase, 600) >= veto_limit(real, phase, 1100) >= veto_limit(real, phase, 2300)


def test_z6_sample_power_sharpens_maia_sampling(cfg):
    maia = fake_maia({"e1g1": 0.65, "a2a3": 0.35}, rest=0.0)
    c1 = dict(cfg, maia=dict(cfg["maia"], sample_power=1.0),
              selection=dict(cfg["selection"], candidate_set_size=1))
    c2 = dict(cfg, maia=dict(cfg["maia"], sample_power=2.0),
              selection=dict(cfg["selection"], candidate_set_size=1))
    # Baseline default cfg (without explicit sample_power override vs explicit 1.0) draws identically.
    assert decide(MID.copy(), make_game(cfg, 7), cfg, FakeGrader(DEEP), maia=maia).move == \
        decide(MID.copy(), make_game(c1, 7), c1, FakeGrader(DEEP), maia=maia).move
    n = 300
    top1 = sum(decide(MID.copy(), make_game(c1, s), c1, FakeGrader(DEEP), maia=maia).move.uci() == "e1g1" for s in range(n))
    top2 = sum(decide(MID.copy(), make_game(c2, s), c2, FakeGrader(DEEP), maia=maia).move.uci() == "e1g1" for s in range(n))
    assert top2 / n > top1 / n + 0.08
