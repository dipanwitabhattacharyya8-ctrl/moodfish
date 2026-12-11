"""tools/slim_book.py (Dec 11 queue, item 1): the engine-only book drops the per-region counts and nothing the
engine reads, so the engine picks the same moves from the slim and the full book."""

from __future__ import annotations

import json
import random

import chess
import pytest

from conftest import make_game
from moodfish.book import Book
from moodfish.corpus.blend import blend_node
from moodfish.corpus.players import REGIONS
from moodfish.decide import decide
from moodfish.repertoire import Repertoire

import tools.slim_book as sb


def full_book(walks=400, plies=18, seed=7, min_games=3) -> dict:
    """A blend.py-shaped book (games, blended moves, per-region counts) from seeded random walks."""
    rng = random.Random(seed)
    counts: dict[str, dict[str, dict[str, int]]] = {}
    for _ in range(walks):
        board, region = chess.Board(), rng.choice(sorted(REGIONS))
        for _ in range(plies):
            legal = sorted(board.legal_moves, key=lambda m: m.uci())
            if not legal:
                break
            move = legal[min(int(rng.expovariate(1.0)), len(legal) - 1)] if rng.random() < 0.8 else rng.choice(legal)
            node = counts.setdefault(board.epd(), {}).setdefault(region, {})
            node[move.uci()] = node.get(move.uci(), 0) + 1
            board.push(move)
    weights = {r: 1.0 for r in REGIONS}
    positions = {}
    for epd, per_region in counts.items():
        games = sum(sum(m.values()) for m in per_region.values())
        if games < min_games:
            continue
        positions[epd] = {"games": games, "moves": blend_node(per_region, weights, 5.0),
                          "regions": {r: {"games": sum(m.values()), "moves": m} for r, m in sorted(per_region.items())}}
    return {"format": 1, "max_ply": 30, "min_games": min_games, "smoothing": 5.0, "region_weights": weights,
            "positions": positions}


@pytest.fixture(scope="module")
def books(tmp_path_factory):
    d = tmp_path_factory.mktemp("book")
    full = d / "blend_book.json"
    full.write_text(json.dumps(full_book(), separators=(",", ":")), encoding="utf-8")
    assert sb.main([str(full)]) == 0
    return full, d / "blend_book.engine.json"


def test_slim_drops_only_the_region_counts(books):
    full, slim = books
    a, b = json.loads(full.read_text()), json.loads(slim.read_text())
    assert len(a["positions"]) > 100 and a["positions"].keys() == b["positions"].keys()
    for epd, node in a["positions"].items():
        assert b["positions"][epd] == {"games": node["games"], "moves": node["moves"]}
    assert {k: v for k, v in b.items() if k != "positions"} == {
        **{k: v for k, v in a.items() if k != "positions"}, "engine_only": True, "slimmed_from": "blend_book.json"}
    assert slim.stat().st_size < 0.7 * full.stat().st_size


def test_book_moves_and_choices_are_identical(books):
    full, slim = (Book.load(p, max_ply=30, min_games=3) for p in books)
    for epd in full.positions:
        board = chess.Board(epd + " 0 1")
        assert full.moves(board) == slim.moves(board), epd
        for s in range(3):
            assert full.choose(board, random.Random(s)) == slim.choose(board, random.Random(s))


def test_repertoire_picks_are_identical(books, cfg):
    full, slim = (Repertoire(Book.load(p), cfg["repertoire"]) for p in books)
    for color in (chess.WHITE, chess.BLACK):
        assert full.systems(color) == slim.systems(color)
        for system in range(full.systems(color)):
            assert full.structures(color, system) == slim.structures(color, system)
    for epd in list(full.book.positions)[:300]:
        board = chess.Board(epd + " 0 1")
        for system in range(2):
            assert full.pick(board, board.turn, system) == slim.pick(board, board.turn, system)


class _OutOfBook(Exception):
    pass


class _StopGrader:
    """decide() reaches the grader only once the book has no move: stop there."""
    def __getattr__(self, name):
        raise _OutOfBook(name)


def _book_game(cfg, path, seed, use_repertoire):
    book = Book.load(path, cfg["book"]["max_ply"], cfg["book"]["min_games"])
    rep = Repertoire(book, cfg["repertoire"]) if use_repertoire else None
    games = {c: make_game(cfg, seed=seed + i) for i, c in enumerate((chess.WHITE, chess.BLACK))}
    board, played = chess.Board(), []
    while not board.is_game_over() and len(played) < 40:
        try:
            d = decide(board, games[board.turn], cfg, _StopGrader(), book=book, repertoire=rep)
        except _OutOfBook:
            played.append("out of book")
            break
        played.append((d.move.uci(), d.kind))
        board.push(d.move)
    return played


@pytest.mark.parametrize("use_repertoire", [False, True])
@pytest.mark.parametrize("seed", [1, 2, 3, 4, 5])
def test_the_engine_plays_the_same_moves_from_both_books(books, cfg, seed, use_repertoire):
    cfg["repertoire"]["enabled"] = use_repertoire
    full = _book_game(cfg, books[0], seed, use_repertoire)
    assert full and full[0] != "out of book"
    assert full == _book_game(cfg, books[1], seed, use_repertoire)


def test_refuses_to_overwrite_the_full_book(books, capsys):
    full, _ = books
    assert sb.main([str(full), str(full)]) == 2
    assert "overwrite" in capsys.readouterr().err


def test_refuses_an_unknown_format(tmp_path, capsys):
    p = tmp_path / "b.json"
    p.write_text('{"format": 2, "positions": {}}', encoding="utf-8")
    assert sb.main([str(p)]) == 2
    assert "unsupported book format 2" in capsys.readouterr().err


def test_explicit_output_path(books, tmp_path):
    out = tmp_path / "mine.json"
    assert sb.main([str(books[0]), str(out)]) == 0
    assert json.loads(out.read_text())["engine_only"] is True
