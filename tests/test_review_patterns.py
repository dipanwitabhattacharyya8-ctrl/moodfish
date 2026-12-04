"""R3 pattern spotting on hand-made positions, about 10-15 per pattern, near misses included (milestone 3.6).

Each case is a position, the move played and the pattern family expected (None for a near miss, where no
pattern may be named). The lines come from a real depth-20 Stockfish search, as in a review."""

from __future__ import annotations

import chess
import chess.engine
import pytest

from conftest import requires_stockfish
from moodfish.review import patterns as pat
from moodfish.review.judge import analyse_positions

pytestmark = requires_stockfish


def pos(turn: str, white: str, black: str) -> str:
    """A FEN from piece lists such as 'Kg1 Nf3 Pf2' (no castling, no en passant)."""
    board = chess.Board(None)
    for side, text in ((chess.WHITE, white), (chess.BLACK, black)):
        for item in text.split():
            piece = chess.Piece.from_symbol(item[0] if side else item[0].lower())
            board.set_piece_at(chess.parse_square(item[1:]), piece)
    board.turn = chess.WHITE if turn == "w" else chess.BLACK
    assert board.is_valid(), board.status()
    return board.fen()


R = "Kg1 Pf2 Pg2 Ph2"      # White's usual king corner
r = "Kg8 Pf7 Pg7 Ph7"      # Black's

CASES = [
    # --- A piece left hanging ---------------------------------------------------------------------------
    ("hang-knight-to-queen", pos("w", R + " Nf3", r + " Qd8"), "Nd4", "hanging"),
    ("hang-bishop-to-queen", pos("w", "Kg1 Pf2 Pg2 Ph3 Bc1", r + " Qd8"), "Bg5", "hanging"),
    ("hang-rook-to-knight", pos("w", R + " Rd1", r + " Nf6"), "Rd5", "hanging"),
    ("hang-queen-to-knight", pos("w", R + " Qd1", r + " Nf6"), "Qd5", "hanging"),
    ("hang-black-knight", pos("b", R + " Qd1", r + " Nc6"), "Nd4", "hanging"),
    ("hang-bishop-to-pawn", pos("w", R + " Bf1", r + " Pd5"), "Bc4", "hanging"),
    ("hang-knight-to-pawn", pos("w", R + " Nf3", "Kg8 Pf7 Pg7 Ph6"), "Ng5", "hanging"),
    ("hang-black-rook", pos("b", R + " Bc1", r + " Re8"), "Re3", "hanging"),
    ("hang-queen-to-pawn", pos("w", R + " Qd1", r + " Pe5"), "Qd4", "hanging"),
    ("near-defended-knight", pos("w", R + " Nf3 Pc3", r + " Rd8"), "Nd4", None),
    ("near-equal-trade", pos("w", R + " Nf3 Pd4", r + " Nc6"), "Ne5", None),
    ("near-defended-bishop", pos("w", R + " Bc1 Nf3", r + " Qd8"), "Bg5", None),
    ("near-pawn-not-piece", pos("w", R + " Pe3", r + " Pd5"), "e4", None),
    ("near-queen-trade", pos("w", R + " Rd1 Qd2", r + " Qd8"), "Qd5", None),
    ("near-black-defended", pos("b", R + " Qd1", r + " Nc6 Pe5"), "Nd4", None),

    # --- A free piece missed ----------------------------------------------------------------------------
    ("free-knight-queen", pos("w", R + " Qd1", r + " Nd4"), "h3", "free_piece"),
    ("free-bishop-rook", pos("w", "Kg1 Pf2 Pg2 Ph3 Rd1", r + " Bd5"), "Re1", "free_piece"),
    ("free-black-queen-takes", pos("b", "Kg1 Pf2 Pg2 Ph3 Ng5", r + " Qd8"), "h6", "free_piece"),
    ("free-rook-bishop", pos("w", R + " Bb2", r + " Re5"), "h3", "free_piece"),
    ("free-knight-pawn", pos("w", R + " Pe4", r + " Nd5"), "h3", "free_piece"),
    ("free-queen-knight", pos("w", R + " Nf3", r + " Qd4"), "h3", "free_piece"),
    ("free-black-bishop", pos("b", "Kg1 Nf3 Pf2 Pg3 Ph2", r + " Bb7"), "h6", "free_piece"),
    ("free-black-rook", pos("b", R + " Nd5", r + " Rd8"), "h6", "free_piece"),
    ("near-poisoned-defended", pos("w", R + " Qd1", r + " Nd4 Pe5"), "h3", None),
    ("near-poisoned-back-rank", pos("w", "Kg1 Re1 Pf2 Pg2 Ph2", "Kg8 Ra8 Ne5 Pf7 Pg7 Ph6"), "Kf1", None),
    ("near-equal-knights", pos("w", R + " Nf3", r + " Ne5 Pd6"), "h3", None),
    ("near-black-poisoned", pos("b", R + " Bg5 Nf3", r + " Qd8"), "h6", None),
    ("near-rook-defended", pos("w", R + " Rd1", r + " Rd5 Rd8"), "h3", None),
    ("near-played-takes-it", pos("w", R + " Qd1 Nf3", r + " Nd4"), "Nxd4", None),

    # --- A fork -----------------------------------------------------------------------------------------
    ("fork-missed-king-queen", pos("w", "Kg1 Nd4 Pa2", "Kg7 Qe7 Pa7"), "a3", "fork"),
    ("fork-walked-king", pos("b", "Kg1 Nd4 Pa2", "Kh8 Qe7 Pa7"), "Kg7", "fork"),
    ("fork-missed-pawn", pos("w", "Kb1 Rh1 Pd4 Pb2 Pa2", "Kg8 Nc6 Ne6 Pa7 Pb7"), "b3", "fork"),
    ("fork-walked-king-rook", pos("w", "Kh1 Re1 Pa3", "Kg8 Nd4 Pa6"), "Kg1", "fork"),
    ("fork-missed-black", pos("b", "Kg1 Re1 Pa3", "Kg8 Nd4 Pa6"), "a5", "fork"),
    ("fork-missed-royal", pos("w", "Kg1 Ne5 Pa2", "Kd8 Qh8 Pa7"), "a3", "fork"),
    ("fork-missed-bishop", pos("w", "Kg1 Be2", "Kg8 Ra2 Ph7"), "Kf1", "fork"),
    ("near-fork-protected-target", pos("w", "Kg1 Nd4 Pa2", "Kg7 Be7 Rd7 Pa7"), "a3", None),
    ("near-fork-pawn-taken", pos("w", "Kg1 Pd4 Pa2", "Kg8 Nc6 Be6 Pa7"), "a3", None),
    ("near-fork-knight-taken", pos("w", "Kh1 Re1 Pa3 Pg2", "Kg8 Nd4 Pa6"), "Kg1", None),

    # --- A pin or skewer --------------------------------------------------------------------------------
    ("skewer-missed-rook", pos("w", "Kg1 Ra2 Pg2", "Ke6 Qh6 Ph7"), "g3", "pin_skewer"),
    ("pin-missed-bishop-knight", pos("w", "Kg1 Bf1 Pd4 Pa2 Ph2", "Ke8 Nc6 Pa7 Ph7"), "a3", "pin_skewer"),
    ("pin-missed-bishop-rook", pos("w", "Kg1 Bf1 Pa2", "Kg8 Re6 Pa7"), "a3", "pin_skewer"),
    ("pin-walked-king", pos("b", "Kg1 Bf1 Pa2", "Kh8 Re6 Pa7"), "Kg8", "pin_skewer"),
    ("skewer-walked-king", pos("b", "Kg1 Rf1 Pa2", "Ke6 Qd8 Pa7 Ph7"), "Kd6", "pin_skewer"),
    ("skewer-missed-black", pos("b", "Ke3 Qh3 Pg2", "Kg8 Ra7 Ph7"), "h6", "pin_skewer"),
    ("skewer-missed-bishop", pos("w", "Kh1 Be1 Pa2", "Ke5 Rb8 Pa7"), "a3", "pin_skewer"),
    ("near-pin-defended-knight", pos("w", "Kg1 Bf1 Pa2", "Kg8 Ne6 Pd7 Pa7"), "a3", None),
    ("near-pin-defended-by-pawn", pos("w", "Kg1 Bf1 Pa2 Ph2", "Ke8 Nc6 Pb7 Pa7 Ph7"), "a3", None),
    ("near-skewer-defended-back", pos("w", "Kg1 Ra2 Pg2", "Ke6 Nh6 Pg7"), "g3", None),

    # --- A missed mate ----------------------------------------------------------------------------------
    ("mate-missed-back-rank", pos("w", R + " Rd1", r + " Pa7"), "h3", "missed_mate"),
    ("mate-missed-smothered", pos("w", "Kg1 Ng5 Pa2", "Kh8 Rg8 Pg7 Ph7 Pa7"), "a3", "missed_mate"),
    ("mate-missed-in-two", pos("w", "Kg1 Qb3 Nh6 Pa2 Pb2 Pg2 Ph2", "Kh8 Rd8 Pg7 Ph7 Pa7"), "a3", "missed_mate"),
    ("mate-missed-black", pos("b", "Kh1 Pg2 Ph2", "Kg8 Ra2 Pg7"), "Kf8", "missed_mate"),
    ("mate-missed-scholar", "r1bqkb1r/pppp1ppp/2n2n2/4p2Q/2B1P3/8/PPPP1PPP/RNB1K1NR w KQkq - 4 4", "d3", "missed_mate"),
    ("mate-missed-queen", pos("w", R + " Qe2", r + " Nb8"), "h3", "missed_mate"),
    ("mate-missed-black-queen", pos("b", "Kh1 Pg2 Ph2 Ra4", r + " Qb2"), "h6", "missed_mate"),
    ("mate-missed-arabian", pos("w", "Kg1 Nf6 Rb7 Pa2", "Kh8 Ra8"), "Rb1", "missed_mate"),
    ("near-mate-arabian-still-mates", pos("w", "Kg1 Nf6 Rb7 Pa2", "Kh8 Pa7"), "a3", None),
    ("near-mate-defended-back-rank", pos("w", R + " Rd1", r + " Re8"), "h3", None),
    ("near-mate-slower-still-mates", pos("w", "Kg1 Ra7 Rb1", "Kh8"), "Kf2", None),
    ("near-mate-check-not-mate", pos("w", R + " Rd1", "Kg8 Pf7 Pg7 Ph6 Pa7"), "h3", None),

    # --- Walking into mate ------------------------------------------------------------------------------
    ("into-mate-back-rank", pos("b", R + " Rd1", r + " Rc8"), "Rc2", "into_mate"),
    ("into-mate-in-two", pos("w", R + " Re1", "Kg8 Ra8 Pf7 Pg7 Ph6"), "Re7", "into_mate"),
    ("into-mate-fools", "rnbqkbnr/pppp1ppp/8/4p3/8/5P2/PPPPP1PP/RNBQKBNR w KQkq - 0 2", "g4", "into_mate"),
    ("into-mate-scholar", "r1bqkbnr/pppp1ppp/2n5/4p2Q/2B1P3/8/PPPP1PPP/RNB1K1NR b KQkq - 3 3", "Nf6", "into_mate"),
    ("into-mate-rook-leaves", pos("b", "Kg1 Ra1 Pf2 Pg2 Ph3", r + " Rb8"), "Rb2", "into_mate"),
    ("into-mate-queen-leaves", pos("w", R + " Qd2", "Kg8 Qa8 Pf7 Pg7 Ph6"), "Qd7", "into_mate"),
    ("into-mate-g5", "rnbqkbnr/ppppp1pp/5p2/8/3PP3/8/PPP2PPP/RNBQKBNR b KQkq - 0 2", "g5", "into_mate"),
    ("into-mate-g4", "rnbqkbnr/pppp1ppp/8/4p3/5P2/8/PPPPP1PP/RNBQKBNR w KQkq - 0 2", "g4", "into_mate"),
    ("near-into-luft", pos("b", "Kg1 Ra1 Pf2 Pg2 Ph3", "Kg8 Rb8 Pf7 Pg7 Ph6"), "Rb2", None),
    ("near-into-check-not-mate", pos("w", "Kg1 Re1 Pf2 Pg2 Ph3", "Kg8 Ra8 Pf7 Pg7 Ph6"), "Re7", None),
]


@pytest.fixture(scope="module")
def results():
    from conftest import stockfish_path
    boards = []
    for _, fen, san, _ in CASES:
        b = chess.Board(fen)
        after = b.copy()
        after.push_san(san)
        boards += [b, after]
    evals = analyse_positions(str(stockfish_path()), boards, depth=20)
    out = {}
    for k, (name, fen, san, _) in enumerate(CASES):
        b = chess.Board(fen)
        move = b.parse_san(san)
        e0, e1 = evals[2 * k], evals[2 * k + 1]
        before_mate = e0.mate if e0.mate not in (None, 0) else None
        after_mate = e1.mate if e1.mate not in (None, 0) else None
        found = pat.detect(b, move, e1.pv, e0.pv, before_mate, after_mate)
        out[name] = found
    return out


@pytest.mark.parametrize("name,fen,san,expected", CASES, ids=[c[0] for c in CASES])
def test_pattern(results, name, fen, san, expected):
    families = [pat.family(p["name"]) for p in results[name]]
    if expected is None:
        # A near miss: the tempting pattern must not be named.
        tempting = {"near-mate-slower-still-mates": "missed_mate", "near-mate-check-not-mate": "missed_mate",
                    "near-mate-arabian-still-mates": "missed_mate", "near-mate-defended-back-rank": "missed_mate",
                    "near-into-check-not-mate": "into_mate", "near-into-luft": "into_mate"}.get(name)
        if tempting:
            assert tempting not in families, results[name]
        elif name.startswith("near-fork"):
            assert "fork" not in families, results[name]
        elif name.startswith(("near-pin", "near-skewer")):
            assert "pin_skewer" not in families, results[name]
        elif name.startswith(("near-poisoned", "near-equal-knights", "near-black-poisoned", "near-rook-defended",
                              "near-played-takes-it")):
            assert "free_piece" not in families, results[name]
        else:
            assert "hanging" not in families, results[name]
    else:
        assert expected in families, results[name]


def test_case_counts():
    """About 10-15 positions per pattern, near misses included (R3 testing, milestone 3.6)."""
    per = {}
    for name, _, _, expected in CASES:
        fam = expected or {"near-def": "hanging", "near-equ": "hanging", "near-paw": "hanging", "near-que": "hanging",
                           "near-bla": "hanging", "near-poi": "free_piece", "near-roo": "free_piece",
                           "near-pla": "free_piece", "near-for": "fork", "near-pin": "pin_skewer",
                           "near-ske": "pin_skewer", "near-mat": "missed_mate", "near-int": "into_mate"}[name[:8]]
        per[fam] = per.get(fam, 0) + 1
    assert all(per[f] >= 10 for f in ("hanging", "free_piece", "fork", "pin_skewer", "missed_mate", "into_mate")), per
