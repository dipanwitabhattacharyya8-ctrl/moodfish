"""Parsing `go` and turning the clock into a thinking-time budget."""

from __future__ import annotations

from dataclasses import dataclass

import chess


@dataclass
class GoParams:
    wtime: int | None = None
    btime: int | None = None
    winc: int = 0
    binc: int = 0
    movestogo: int | None = None
    movetime: int | None = None
    depth: int | None = None
    nodes: int | None = None
    infinite: bool = False
    ponder: bool = False


_INT_FIELDS = {"wtime", "btime", "winc", "binc", "movestogo", "movetime", "depth", "nodes"}


def parse_go(tokens: list[str]) -> GoParams:
    p = GoParams()
    i = 0
    while i < len(tokens):
        t = tokens[i]
        if t in ("infinite", "ponder"):
            setattr(p, t, True)
        elif t in _INT_FIELDS and i + 1 < len(tokens):
            try:
                setattr(p, t, int(tokens[i + 1]))
            except ValueError:
                pass
            i += 1
        elif t in ("searchmoves", "mate") :
            # Not supported; skip the arguments that follow.
            i += 1
            while i < len(tokens) and tokens[i] not in _INT_FIELDS | {"infinite", "ponder"}:
                i += 1
            continue
        i += 1
    return p


def think_time(p: GoParams, turn: chess.Color, overhead_ms: int = 50) -> float | None:
    """Seconds to spend on this move, or None for no time limit."""
    if p.infinite or p.ponder:
        return None
    if p.movetime is not None:
        return max(0.01, (p.movetime - overhead_ms) / 1000)
    remaining = p.wtime if turn == chess.WHITE else p.btime
    if remaining is None:
        return None
    inc = p.winc if turn == chess.WHITE else p.binc
    moves_left = p.movestogo if p.movestogo else 30
    alloc = remaining / moves_left + 0.75 * inc
    alloc = min(alloc, remaining * 0.2, remaining - 2 * overhead_ms)
    return max(0.01, (alloc - overhead_ms) / 1000)
