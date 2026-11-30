"""Phase detection, config loading, mood dice, book and time management."""

from __future__ import annotations

import random

import chess
import pytest

from conftest import REPO
from moodfish.book import Book
from moodfish.config import DEFAULTS, ConfigError, load_config, resolve_path
from moodfish.mood import Mood
from moodfish.phase import detect_phase, non_pawn_material
from moodfish.timeman import parse_go, think_time

# ----- phases -------------------------------------------------------------


def test_start_position_is_opening_with_24_units():
    board = chess.Board()
    assert non_pawn_material(board) == 24
    assert detect_phase(board) == "opening"


def test_middlegame_after_move_12():
    board = chess.Board()
    board.fullmove_number = 13
    assert detect_phase(board) == "middlegame"


def test_endgame_threshold_is_inclusive():
    # Two rooks each = 8 units: endgame. Add a knight = 9: not.
    assert detect_phase(chess.Board("r3k2r/8/8/8/8/8/8/R3K2R w - - 0 30")) == "endgame"
    assert detect_phase(chess.Board("r3k2r/8/8/8/8/8/8/RN2K2R w - - 0 30")) == "middlegame"


def test_endgame_beats_opening_move_count():
    assert detect_phase(chess.Board("4k3/8/8/8/8/8/8/4K2R w - - 0 5")) == "endgame"

# ----- config -------------------------------------------------------------


def test_repo_config_and_presets_load():
    base = load_config(REPO / "config.toml", required=True)
    assert base["maia"]["base_elo"] == 1600
    beginner = load_config(REPO / "config-beginner.toml", required=True)
    strong = load_config(REPO / "config-strong.toml", required=True)
    assert beginner["maia"]["base_elo"] < base["maia"]["base_elo"] < strong["maia"]["base_elo"]
    # Presets override only what differs.
    assert strong["phases"]["depth"] == base["phases"]["depth"]
    assert strong["blunders"]["min_loss_cp"] == base["blunders"]["min_loss_cp"]


def test_missing_default_config_falls_back_to_defaults(tmp_path):
    cfg = load_config(tmp_path / "nope.toml")
    assert cfg["veto"] == DEFAULTS["veto"]
    with pytest.raises(ConfigError):
        load_config(tmp_path / "nope.toml", required=True)


def test_extends_and_relative_paths(tmp_path):
    (tmp_path / "base.toml").write_text("[book]\npath = 'b.json'\n[maia]\nbase_elo = 1200\n")
    (tmp_path / "child.toml").write_text("extends = 'base.toml'\n[maia]\nbase_elo = 1900\n")
    cfg = load_config(tmp_path / "child.toml", required=True)
    assert cfg["maia"]["base_elo"] == 1900
    assert resolve_path(cfg, cfg["book"]["path"]) == tmp_path / "b.json"


def test_config_with_utf8_bom(tmp_path):
    (tmp_path / "bom.toml").write_bytes(b"\xef\xbb\xbf[maia]\nbase_elo = 1234\n")
    assert load_config(tmp_path / "bom.toml", required=True)["maia"]["base_elo"] == 1234


def test_extends_loop_and_bad_values(tmp_path):
    (tmp_path / "a.toml").write_text("extends = 'b.toml'\n")
    (tmp_path / "b.toml").write_text("extends = 'a.toml'\n")
    with pytest.raises(ConfigError, match="loop"):
        load_config(tmp_path / "a.toml", required=True)
    (tmp_path / "bad.toml").write_text("[blunders]\nmin = 3\nmax = 1\n")
    with pytest.raises(ConfigError):
        load_config(tmp_path / "bad.toml", required=True)

# ----- mood ---------------------------------------------------------------


def test_mood_dice_distribution():
    cfg = load_config(REPO / "config.toml", required=True)
    rng = random.Random(42)
    moods = [Mood.roll(cfg, rng) for _ in range(4000)]
    clean = sum(m.blunders_total == 0 for m in moods) / len(moods)
    assert abs(clean - cfg["blunders"]["clean_game_chance"]) < 0.03
    dirty = [m.blunders_total for m in moods if m.blunders_total]
    assert set(dirty) == {1, 2}
    assert all(-150 <= m.form_elo <= 150 for m in moods)
    assert all(0.8 <= m.veto_scale <= 1.2 for m in moods)
    # Good form tightens the veto window.
    for m in moods[:50]:
        assert (m.form_elo > 0) == (m.veto_scale < 1.0) or m.form_elo == 0


def test_tilt_recovers_linearly():
    cfg = load_config(REPO / "config.toml", required=True)
    m = Mood(0, 1.0, 1, 1)
    m.start_tilt(cfg, random.Random(3))
    n = m.tilt_length
    assert 3 <= n <= 6
    factors = []
    while m.tilting:
        factors.append(m.tilt_factor())
        m.advance_tilt()
    assert factors[0] == 1.0 and len(factors) == n
    assert all(a > b for a, b in zip(factors, factors[1:]))
    assert m.tilt_factor() == 0.0

# ----- book ---------------------------------------------------------------


@pytest.fixture
def book():
    return Book.load(REPO / "data" / "sample_book.json", max_ply=30, min_games=3)


def test_book_start_position(book):
    moves = dict(book.moves(chess.Board()))
    assert set(m.uci() for m in moves) == {"e2e4", "d2d4", "c2c4", "g1f3"}
    rng = random.Random(0)
    picks = {book.choose(chess.Board(), rng).uci() for _ in range(300)}
    assert picks == {"e2e4", "d2d4", "c2c4", "g1f3"}


def test_book_out_of_book_and_limits(book):
    board = chess.Board()
    board.push_uci("h2h4")
    assert book.choose(board, random.Random()) is None
    assert Book(book.positions, max_ply=0).choose(chess.Board(), random.Random()) is None
    assert Book(book.positions, min_games=10_000).choose(chess.Board(), random.Random()) is None


def test_book_ignores_illegal_and_matches_transpositions():
    board = chess.Board()
    b = Book({board.epd(): {"games": 5, "moves": {"e2e5": 5, "e7e5": 3, "d2d4": 5}}})
    assert [m.uci() for m, _ in b.moves(board)] == ["d2d4"]
    # 1.Nf3 Nf6 2.c4 and 1.c4 Nf6 2.Nf3 reach the same EPD.
    a, c = chess.Board(), chess.Board()
    for u in "g1f3 g8f6 c2c4".split():
        a.push_uci(u)
    for u in "c2c4 g8f6 g1f3".split():
        c.push_uci(u)
    assert Book.key(a) == Book.key(c)

# ----- time management ----------------------------------------------------


def test_parse_go():
    p = parse_go("wtime 60000 btime 50000 winc 1000 binc 1000 movestogo 20".split())
    assert (p.wtime, p.btime, p.winc, p.movestogo) == (60000, 50000, 1000, 20)
    assert parse_go(["infinite"]).infinite
    assert parse_go("depth 7".split()).depth == 7
    assert parse_go("searchmoves e2e4 d2d4 movetime 500".split()).movetime == 500


def test_think_time():
    assert think_time(parse_go(["infinite"]), chess.WHITE) is None
    assert think_time(parse_go([]), chess.WHITE) is None
    assert think_time(parse_go("movetime 1000".split()), chess.WHITE, 50) == pytest.approx(0.95)
    t = think_time(parse_go("wtime 60000 btime 1000".split()), chess.WHITE, 50)
    assert 1.0 < t < 3.0
    low = think_time(parse_go("wtime 60000 btime 1000".split()), chess.BLACK, 50)
    assert 0.01 <= low < 0.2
