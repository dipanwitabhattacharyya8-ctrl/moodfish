"""Opening book keyed by EPD (so transpositions match and the side to move counts).

File format (JSON):
    {"format": 1,
     "positions": {"<epd>": {"games": 12, "moves": {"e2e4": 7, "d2d4": 5}}}}
"""

from __future__ import annotations

import json
import random
from pathlib import Path

import chess


class Book:
    def __init__(self, positions: dict[str, dict], max_ply: int = 30, min_games: int = 3):
        self.positions = positions
        self.max_ply = max_ply
        self.min_games = min_games

    @classmethod
    def load(cls, path: Path | str, max_ply: int = 30, min_games: int = 3) -> "Book":
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        if data.get("format") != 1:
            raise ValueError(f"{path}: unsupported book format {data.get('format')!r}")
        return cls(data["positions"], max_ply=max_ply, min_games=min_games)

    def __len__(self) -> int:
        return len(self.positions)

    @staticmethod
    def key(board: chess.Board) -> str:
        return board.epd()

    def moves(self, board: chess.Board) -> list[tuple[chess.Move, int]]:
        """Legal book moves with their counts, or [] when out of book."""
        if board.ply() >= self.max_ply:
            return []
        node = self.positions.get(self.key(board))
        if not node:
            return []
        counts = node.get("moves", {})
        if node.get("games", sum(counts.values())) < self.min_games:
            return []
        out = []
        for uci, count in counts.items():
            try:
                move = chess.Move.from_uci(uci)
            except ValueError:
                continue
            if count > 0 and board.is_legal(move):
                out.append((move, count))
        return out

    def choose(self, board: chess.Board, rng: random.Random) -> chess.Move | None:
        options = self.moves(board)
        if not options:
            return None
        moves, weights = zip(*sorted(options, key=lambda mc: mc[0].uci()))
        return rng.choices(moves, weights=weights)[0]
