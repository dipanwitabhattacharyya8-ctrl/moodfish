"""Stage 2: the blended opening book (section 5.3, Addendum H5).

For every position where a region player was to move (up to `max_ply`), count the moves that player
chose, per region. Only the region player's moves are recorded; the opponent's moves are just the path.

Balancing: each region has the same total weight (`region_weights`, equal by default), so France and
China do not drown out Malaysia or Japan. At a node, a region's share is its own move distribution,
scaled by `n / (n + smoothing)` where n is that region's number of games at the node, so a region with
only 3 games at a node cannot dominate it. `moves` holds the blended weights (the engine's book reads
`games` and `moves`); `regions` keeps every region's raw counts for milestone 3.5 (H5).

Output: data/blend_book.json (git-ignored, Addendum G):
    {"format": 1, "max_ply": 30, "min_games": 3, "smoothing": 5.0, "region_weights": {...},
     "positions": {"<epd>": {"games": 12, "moves": {"e2e4": 61.2, ...},
                             "regions": {"FRA": {"games": 4, "moves": {"e2e4": 3, "d2d4": 1}}, ...}}}}
"""

from __future__ import annotations

import json
import time
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import chess

from moodfish.corpus.players import REGIONS

MAX_PLY = 30
MIN_GAMES = 3
SMOOTHING = 5.0
CHUNK_GAMES = 20000


def count_chunk(lines: list[str], max_ply: int = MAX_PLY) -> Counter:
    """Counter of (epd, region, uci) over the sides of these games that belong to a region."""
    counts: Counter = Counter()
    for line in lines:
        g = json.loads(line)
        sides = {chess.WHITE: g.get("wr"), chess.BLACK: g.get("br")}
        if not (sides[chess.WHITE] or sides[chess.BLACK]):
            continue
        board = chess.Board()
        for ply, uci in enumerate(g["moves"].split()[:max_ply]):
            region = sides[board.turn]
            move = chess.Move.from_uci(uci)
            if region:
                counts[(board.epd(), region, uci)] += 1
            board.push(move)
    return counts


def _count_file_chunk(args) -> Counter:
    return count_chunk(*args)


def read_chunks(path: Path, size: int = CHUNK_GAMES):
    chunk: list[str] = []
    with open(path, encoding="utf-8") as f:
        for line in f:
            chunk.append(line)
            if len(chunk) >= size:
                yield chunk
                chunk = []
    if chunk:
        yield chunk


def blend_node(per_region: dict[str, dict[str, int]], weights: dict[str, float], smoothing: float) -> dict[str, float]:
    """Blend the regions' move counts at one node into one weight per move (they sum to 100)."""
    total: Counter = Counter()
    norm = 0.0
    for region, moves in per_region.items():
        n = sum(moves.values())
        if n <= 0:
            continue
        share = weights.get(region, 1.0) * n / (n + smoothing)
        norm += share
        for uci, c in moves.items():
            total[uci] += share * c / n
    if norm <= 0:
        return {}
    return {uci: round(100.0 * w / norm, 3) for uci, w in total.items()}


def build_book(data_dir: Path, workers: int = 12, max_ply: int = MAX_PLY, min_games: int = MIN_GAMES,
               smoothing: float = SMOOTHING, region_weights: dict[str, float] | None = None, log=print) -> dict:
    started = time.time()
    weights = {r: 1.0 for r in REGIONS}
    weights.update(region_weights or {})
    source = data_dir / "region_games.jsonl"
    counts: Counter = Counter()
    with ProcessPoolExecutor(workers) as pool:
        for i, part in enumerate(pool.map(_count_file_chunk, ((c, max_ply) for c in read_chunks(source)))):
            counts.update(part)
            if i % 5 == 4:
                log(f"  {i + 1} chunks counted, {len(counts):,} (position, region, move) entries ({time.time() - started:.0f} s)")
    log(f"counted {len(counts):,} entries in {time.time() - started:.0f} s; building nodes")

    nodes: dict[str, dict[str, dict[str, int]]] = {}
    for (epd, region, uci), c in counts.items():
        nodes.setdefault(epd, {}).setdefault(region, {})[uci] = c
    counts.clear()

    positions = {}
    dropped = 0
    for epd, per_region in nodes.items():
        games = sum(sum(m.values()) for m in per_region.values())
        if games < min_games:
            dropped += 1
            continue
        positions[epd] = {
            "games": games,
            "moves": blend_node(per_region, weights, smoothing),
            "regions": {r: {"games": sum(m.values()), "moves": m} for r, m in sorted(per_region.items())},
        }
    book = {"format": 1, "max_ply": max_ply, "min_games": min_games, "smoothing": smoothing,
            "region_weights": weights, "positions": positions}
    path = data_dir / "blend_book.json"
    with open(path, "w", encoding="utf-8") as f:
        json.dump(book, f, separators=(",", ":"))
    log(f"book: {len(positions):,} positions kept ({dropped:,} dropped for fewer than {min_games} games), "
        f"{path.stat().st_size / 1e6:.0f} MB, {time.time() - started:.0f} s")
    return {"positions": len(positions), "dropped": dropped, "bytes": path.stat().st_size}
