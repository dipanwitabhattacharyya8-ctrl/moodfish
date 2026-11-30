"""Game phase detection (BUILD_BRIEF section 3, step 3)."""

from __future__ import annotations

import chess

PIECE_UNITS = {chess.KNIGHT: 1, chess.BISHOP: 1, chess.ROOK: 2, chess.QUEEN: 4}


def non_pawn_material(board: chess.Board) -> int:
    """Both sides' non-pawn material in units (N/B 1, R 2, Q 4). The start position has 24."""
    return sum(
        len(board.pieces(piece, color)) * units
        for piece, units in PIECE_UNITS.items()
        for color in chess.COLORS
    )


def detect_phase(board: chess.Board, endgame_material: int = 8, opening_last_move: int = 12) -> str:
    if non_pawn_material(board) <= endgame_material:
        return "endgame"
    if board.fullmove_number <= opening_last_move:
        return "opening"
    return "middlegame"
