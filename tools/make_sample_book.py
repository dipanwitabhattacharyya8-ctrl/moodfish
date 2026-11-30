"""Build data/sample_book.json, a small hand-written placeholder book.

The real blended book comes from the 7-region corpus in milestone 3. Run:
    python tools/make_sample_book.py
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import chess

# (moves in UCI, how many "games" the line stands for)
LINES = [
    ("e2e4 e7e5 g1f3 b8c6 f1b5 a7a6 b5a4 g8f6 e1g1 f8e7", 20),   # Ruy Lopez
    ("e2e4 e7e5 g1f3 b8c6 f1c4 f8c5 c2c3 g8f6 d2d3", 15),         # Giuoco Piano
    ("e2e4 e7e6 d2d4 d7d5 b1c3 g8f6 c1g5 f8e7", 15),               # French, Classical
    ("e2e4 e7e6 d2d4 d7d5 e4e5 c7c5 c2c3 b8c6 g1f3 d8b6", 10),     # French, Advance
    ("e2e4 c7c5 g1f3 d7d6 d2d4 c5d4 f3d4 g8f6 b1c3 a7a6", 20),     # Sicilian Najdorf
    ("e2e4 c7c6 d2d4 d7d5 b1c3 d5e4 c3e4 c8f5", 10),               # Caro-Kann
    ("d2d4 d7d5 c2c4 e7e6 b1c3 g8f6 c1g5 f8e7", 15),               # Queen's Gambit Declined
    ("d2d4 d7d5 c2c4 c7c6 g1f3 g8f6 b1c3 d5c4", 10),               # Slav
    ("d2d4 g8f6 c2c4 g7g6 b1c3 f8g7 e2e4 d7d6 g1f3 e8g8", 15),     # King's Indian
    ("d2d4 g8f6 c2c4 e7e6 b1c3 f8b4 e2e3 e8g8", 12),               # Nimzo-Indian
    ("c2c4 e7e5 b1c3 g8f6 g1f3 b8c6 g2g3", 10),                    # English
    ("g1f3 d7d5 g2g3 g8f6 f1g2 e7e6 e1g1 f8e7", 8),                # Reti
]


def build() -> dict:
    positions: dict[str, dict] = {}
    for line, count in LINES:
        board = chess.Board()
        for uci in line.split():
            move = chess.Move.from_uci(uci)
            if not board.is_legal(move):
                raise ValueError(f"illegal move {uci} in line: {line}")
            node = positions.setdefault(board.epd(), {"games": 0, "moves": {}})
            node["games"] += count
            node["moves"][uci] = node["moves"].get(uci, 0) + count
            board.push(move)
    return {
        "format": 1,
        "description": "Placeholder sample book (hand-written lines), not the 7-region blend.",
        "positions": positions,
    }


def main() -> None:
    out = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parent.parent / "data" / "sample_book.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    book = build()
    out.write_text(json.dumps(book, indent=1, sort_keys=True) + "\n", encoding="utf-8")
    print(f"wrote {len(book['positions'])} positions to {out}")


if __name__ == "__main__":
    main()
