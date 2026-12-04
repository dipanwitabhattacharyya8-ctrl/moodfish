"""Per-player opening repertoire (Addendum A2, drawn from the blended book as J3 says) and novelty (A6).

A player knows 1-3 White systems and 1-2 Black defences. A system is a line tree inside the blended book: wherever
the player is to move, the system holds one memorised move (picked once for the player, weighted by how often the
region players chose it); wherever the opponent is to move, every book reply is covered. White's systems start with
different first moves. Each line has its own memory depth (`depth_range`, in plies from the start), fixed per player
and per line (the first four plies name the line).

Everything is picked from the player seed (A15 note 1), which comes from `repertoire.player`, so the same player keeps
the same repertoire in every game, whatever the game seeds. With `consistent = true` the player always uses its first
system for each colour; otherwise each game picks one of its systems (the game's `book` stream).

Novelty (A6, only the distance from the repertoire lines, J3): how far the pawns are from the nearest position on the
player's lines for this game: the number of pawn squares that differ (white and black pawns), divided by
`novelty_scale`, at most 1. A position on the lines has novelty 0.
"""

from __future__ import annotations

import hashlib
import random
import threading

import chess

from moodfish.book import Book

MAX_TREE_NODES = 30000


def player_seed(name: str) -> bytes:
    return hashlib.sha256(b"moodfish-player\x00" + name.encode("utf-8")).digest()[:16]


def _rng(seed: bytes, *parts: str) -> random.Random:
    h = hashlib.sha256(seed + "\x00".join(parts).encode("utf-8")).digest()
    return random.Random(int.from_bytes(h[:16], "big"))


class Repertoire:
    def __init__(self, book: Book, cfg_rep: dict):
        self.book = book
        self.cfg = cfg_rep
        self.seed = player_seed(cfg_rep["player"])
        lo_w, hi_w = cfg_rep["white_systems"]
        lo_b, hi_b = cfg_rep["black_defenses"]
        r = _rng(self.seed, "counts")
        self.counts = {chess.WHITE: r.randint(lo_w, hi_w), chess.BLACK: r.randint(lo_b, hi_b)}
        self._first: list[chess.Move] | None = None
        self._structures: dict[tuple, list[tuple[int, int]]] = {}
        self._lock = threading.Lock()

    def warm(self) -> threading.Thread:
        """Build the first system's pawn structures for both colours in the background, so the first move out of the
        book doesn't wait for them (about 0.2-0.9 s each with the blended book) and `stop` stays prompt."""
        def run():
            for color in (chess.WHITE, chess.BLACK):
                self.structures(color, 0)
        t = threading.Thread(target=run, daemon=True)
        t.start()
        return t

    # ----- systems ---------------------------------------------------------------
    def systems(self, color: chess.Color) -> int:
        return self.counts[color]

    def choose_system(self, color: chess.Color, rng: random.Random) -> int:
        if self.cfg["consistent"] or self.counts[color] == 1:
            return 0
        return rng.randrange(self.counts[color])

    def system_name(self, color: chess.Color, system: int) -> str:
        """A short label: the colour, the system's number and its first move (White) for the log."""
        if color == chess.WHITE:
            first = self._white_first()
            move = first[system] if system < len(first) else None
            san = chess.Board().san(move) if move else "?"
            return f"white-{system + 1} 1.{san}"
        return f"black-{system + 1}"

    def _white_first(self) -> list[chess.Move]:
        """White's first moves, one per system, all different: drawn without replacement by book counts."""
        if self._first is None:
            options = sorted(self.book.moves(chess.Board()), key=lambda mc: mc[0].uci())
            r = _rng(self.seed, "white-first")
            out = []
            while options and len(out) < self.counts[chess.WHITE]:
                i = r.choices(range(len(options)), weights=[c for _, c in options])[0]
                out.append(options.pop(i)[0])
            self._first = out
        return self._first

    def pick(self, board: chess.Board, color: chess.Color, system: int) -> chess.Move | None:
        """The memorised move here, or None if the position is not in the book."""
        options = sorted(self.book.moves(board), key=lambda mc: mc[0].uci())
        if not options:
            return None
        if color == chess.WHITE and board.ply() == 0 and board.epd() == chess.Board().epd():
            first = self._white_first()
            if system < len(first):
                return first[system]
        r = _rng(self.seed, "pick", str(int(color)), str(system), board.epd())
        moves, weights = zip(*options)
        return r.choices(moves, weights=weights)[0]

    def line_depth(self, board: chess.Board, color: chess.Color, system: int) -> int:
        """Memory depth (plies from the start) of the line this game is on, named by its first four plies."""
        lo, hi = self.cfg["depth_range"]
        line = " ".join(m.uci() for m in board.move_stack[:4]) if board.move_stack else board.epd()
        return _rng(self.seed, "depth", str(int(color)), str(system), line).randint(lo, hi)

    # ----- novelty ---------------------------------------------------------------
    def structures(self, color: chess.Color, system: int) -> list[tuple[int, int]]:
        """Pawn structures (white pawns, black pawns) of every position on this system's lines, up to the deepest
        memory depth. Built once per system and kept."""
        key = (color, system)
        if key in self._structures:
            return self._structures[key]
        with self._lock:
            if key not in self._structures:
                self._structures[key] = self._build(color, system)
        return self._structures[key]

    def _build(self, color: chess.Color, system: int) -> list[tuple[int, int]]:
        seen_epd, found = set(), set()
        stack = [chess.Board()]
        limit = self.cfg["depth_range"][1]
        while stack and len(seen_epd) < MAX_TREE_NODES:
            b = stack.pop()
            epd = b.epd()
            if epd in seen_epd:
                continue
            seen_epd.add(epd)
            found.add((int(b.pieces_mask(chess.PAWN, chess.WHITE)), int(b.pieces_mask(chess.PAWN, chess.BLACK))))
            if b.ply() >= limit:
                continue
            if b.turn == color:
                if b.ply() >= self.line_depth(b, color, system):
                    continue
                m = self.pick(b, color, system)
                nexts = [m] if m is not None else []
            else:
                nexts = [m for m, _ in self.book.moves(b)]
            for m in nexts:
                child = b.copy(stack=True)
                child.push(m)
                stack.append(child)
        return sorted(found)

    def novelty(self, board: chess.Board, color: chess.Color, system: int) -> float:
        wp = int(board.pieces_mask(chess.PAWN, chess.WHITE))
        bp = int(board.pieces_mask(chess.PAWN, chess.BLACK))
        best = min(((wp ^ w).bit_count() + (bp ^ b).bit_count() for w, b in self.structures(color, system)),
                   default=16)
        return min(1.0, best / self.cfg["novelty_scale"])


class RepertoireState:
    """Where this game stands with the repertoire: still in it, or out since which ply and why (A2)."""

    def __init__(self):
        self.system: int | None = None
        self.active = True
        self.exit_ply: int | None = None
        self.exit_reason: str | None = None
        self.own_moves_since_exit = 0
        self.slipped = False   # the last repertoire move was not the memorised one (A2's imperfect memory)

    def leave(self, ply: int, reason: str) -> None:
        if self.active:
            self.active = False
            self.exit_ply, self.exit_reason = ply, reason
