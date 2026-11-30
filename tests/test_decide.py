"""Move decision logic against a fake Stockfish with canned scores."""

from __future__ import annotations

import collections

import chess
import chess.engine
from chess.engine import Cp, Mate

from conftest import FakeGrader, make_game
from moodfish.book import Book
from moodfish.decide import current_elo, decide, temperature, veto_window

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

def test_tilt_lowers_the_rating_but_does_not_widen_the_window(cfg):
    calm, tilted = make_game(cfg).mood, make_game(cfg).mood
    tilted.tilt_length = tilted.tilt_left = 4
    assert current_elo(cfg, 1600, "middlegame", tilted) == current_elo(cfg, 1600, "middlegame", calm) - 250
    assert veto_window(cfg, "middlegame", tilted) == veto_window(cfg, "middlegame", calm)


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
    assert only.details == {"consult": False, "consult_reason": "only legal move"}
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
