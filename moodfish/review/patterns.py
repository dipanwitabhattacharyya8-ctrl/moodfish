"""Pattern spotting for the review (R3). A pattern is named only when Stockfish's own line confirms it: the
material really changes hands within the line, or the mate is a real forced mate in the depth-20 search.
Otherwise the review uses the code's plain sentence.

Patterns: a piece left hanging, a free piece missed, a fork, a pin or skewer, a missed mate, walking into mate.
Forks and pins/skewers are checked both ways: one the opponent's reply line plays against the mover (walked into)
and one the mover's best line had (missed).
"""

from __future__ import annotations

import chess

VALUES = {chess.PAWN: 1, chess.KNIGHT: 3, chess.BISHOP: 3, chess.ROOK: 5, chess.QUEEN: 9, chess.KING: 0}
NAMES = {chess.PAWN: "pawn", chess.KNIGHT: "knight", chess.BISHOP: "bishop", chess.ROOK: "rook",
         chess.QUEEN: "queen", chess.KING: "king"}
LINE_PLIES = 10          # how much of a line counts for "the material changes hands"
EXTEND_CAPTURES = 4      # a line cut mid-exchange is followed up to this many more plies while captures continue
MIN_SWING = 2            # pawns: the least material that counts as really changing hands
PRIORITY = ["into_mate", "missed_mate", "fork_against", "skewer_against", "pin_against", "hanging",
            "fork_missed", "skewer_missed", "pin_missed", "free_piece"]


def balance(board: chess.Board, colour: chess.Color) -> int:
    total = 0
    for piece_type, v in VALUES.items():
        total += v * (len(board.pieces(piece_type, colour)) - len(board.pieces(piece_type, not colour)))
    return total


def _line_boards(board: chess.Board, moves: list[chess.Move]) -> list[chess.Board]:
    """Boards after each move of the line (up to LINE_PLIES, longer while an exchange continues)."""
    out, b = [], board.copy(stack=False)
    for i, m in enumerate(moves):
        if i >= LINE_PLIES and (i >= LINE_PLIES + EXTEND_CAPTURES or not b.is_capture(m)):
            break
        if not b.is_legal(m):
            break
        b.push(m)
        out.append(b.copy(stack=False))
    return out


def net(board: chess.Board, moves: list[chess.Move], colour: chess.Color) -> int:
    """Material change for `colour` along the line (pawns)."""
    boards = _line_boards(board, moves)
    if not boards:
        return 0
    return balance(boards[-1], colour) - balance(board, colour)


def _captures_on(board: chess.Board, moves: list[chess.Move], by: chess.Color, squares: set[int]) -> bool:
    b = board.copy(stack=False)
    for i, m in enumerate(moves[:LINE_PLIES + EXTEND_CAPTURES]):
        if not b.is_legal(m):
            return False
        if b.turn == by and m.to_square in squares and b.is_capture(m):
            return True
        b.push(m)
    return False


def fork_targets(board: chess.Board, move: chess.Move) -> list[int]:
    """Squares of the pieces `move` forks: after it, the moved piece attacks two or more targets, a target being
    the king, a piece worth more than the forker, or an undefended piece worth at least a knight. A fork whose
    second target is protected and worth no more than the forker is not a fork."""
    mover = board.turn
    after = board.copy(stack=False)
    after.push(move)
    piece = after.piece_at(move.to_square)
    if piece is None:
        return []
    v = VALUES[piece.piece_type] if piece.piece_type != chess.KING else 100
    targets = []
    for sq in after.attacks(move.to_square):
        t = after.piece_at(sq)
        if t is None or t.color == mover:
            continue
        if t.piece_type == chess.KING:
            targets.append(sq)
        elif VALUES[t.piece_type] > v:
            targets.append(sq)
        elif VALUES[t.piece_type] >= 3 and not after.attackers(not mover, sq):
            targets.append(sq)
    return targets if len(targets) >= 2 else []


RAYS = {chess.BISHOP: [(1, 1), (1, -1), (-1, 1), (-1, -1)], chess.ROOK: [(1, 0), (-1, 0), (0, 1), (0, -1)]}
RAYS[chess.QUEEN] = RAYS[chess.BISHOP] + RAYS[chess.ROOK]


def line_tactic(board: chess.Board, move: chess.Move) -> tuple[str, int, int] | None:
    """('pin' | 'skewer', front square, back square) if the slider `move` moves pins or skewers two enemy pieces."""
    mover = board.turn
    after = board.copy(stack=False)
    after.push(move)
    piece = after.piece_at(move.to_square)
    if piece is None or piece.piece_type not in RAYS:
        return None
    f0, r0 = chess.square_file(move.to_square), chess.square_rank(move.to_square)
    for df, dr in RAYS[piece.piece_type]:
        found = []
        f, r = f0 + df, r0 + dr
        while 0 <= f < 8 and 0 <= r < 8 and len(found) < 2:
            sq = chess.square(f, r)
            p = after.piece_at(sq)
            if p is not None:
                if p.color == mover:
                    break
                found.append((sq, p))
            f, r = f + df, r + dr
        if len(found) < 2:
            continue
        (a_sq, a), (b_sq, b) = found
        va = 100 if a.piece_type == chess.KING else VALUES[a.piece_type]
        vb = 100 if b.piece_type == chess.KING else VALUES[b.piece_type]
        if a.piece_type == chess.PAWN:
            continue
        if vb > va:
            return ("pin", a_sq, b_sq)
        if va > vb and vb >= 3:
            return ("skewer", a_sq, b_sq)
    return None


def _san_line(board: chess.Board, moves: list[chess.Move], limit: int = 8) -> list[str]:
    out, b = [], board.copy(stack=False)
    for m in moves[:limit]:
        if not b.is_legal(m):
            break
        out.append(b.san(m))
        b.push(m)
    return out


def _tactics_in(board: chess.Board, line: list[chess.Move], side: chess.Color, swing: int) -> list[dict]:
    """Forks and pins/skewers that `side` plays at its first two moves of `line` and that the line confirms
    (material swing of at least MIN_SWING for `side`, and a capture on one of the target squares)."""
    found = []
    if swing < MIN_SWING:
        return found
    b = board.copy(stack=False)
    own_moves = 0
    for i, m in enumerate(line[:LINE_PLIES]):
        if not b.is_legal(m):
            break
        if b.turn == side:
            own_moves += 1
            if own_moves > 2:
                break
            rest = line[i:]
            targets = fork_targets(b, m)
            if targets and _captures_on(b, rest, side, set(targets)):
                found.append({"kind": "fork", "move": b.san(m), "square": chess.square_name(m.to_square),
                              "piece": NAMES[b.piece_at(m.from_square).piece_type],
                              "targets": [NAMES[b.piece_at(t).piece_type] for t in targets],
                              "target_squares": [chess.square_name(t) for t in targets]})
            lt = line_tactic(b, m)
            if lt and _captures_on(b, rest, side, {lt[1], lt[2]}):
                kind, a_sq, b_sq = lt
                found.append({"kind": kind, "move": b.san(m), "square": chess.square_name(m.to_square),
                              "piece": NAMES[b.piece_at(m.from_square).piece_type],
                              "targets": [NAMES[b.piece_at(a_sq).piece_type], NAMES[b.piece_at(b_sq).piece_type]],
                              "target_squares": [chess.square_name(a_sq), chess.square_name(b_sq)]})
        b.push(m)
    return found


def detect(board: chess.Board, played: chess.Move, after_line: list[chess.Move], best_line: list[chess.Move],
           before_mate: int | None, after_mate: int | None) -> list[dict]:
    """Patterns behind one move. `board` is the position before the move; `after_line` is Stockfish's line after
    the move played (the opponent moves first); `best_line` is Stockfish's line from `board`. `before_mate` is
    the mover's mate-in-n before the move (positive: the mover mates), `after_mate` the opponent's after it
    (positive: the opponent mates). Returns confirmed patterns, most important first."""
    mover = board.turn
    out: list[dict] = []
    after = board.copy(stack=False)
    after.push(played)
    played_san = board.san(played)
    best = best_line[0] if best_line else None
    best_san = board.san(best) if best is not None and board.is_legal(best) else None

    if after.is_checkmate():
        return []

    # Walking into mate: after the move the opponent has a forced mate the mover didn't face before.
    if after_mate is not None and after_mate > 0 and not (before_mate is not None and before_mate < 0):
        out.append({"name": "into_mate", "mate_in": after_mate, "line": _san_line(after, after_line, 2 * after_mate)})

    # Missed mate: the mover had a forced mate and the move played throws it away.
    if before_mate is not None and before_mate > 0 and best is not None and best != played:
        still = after_mate is not None and after_mate < 0  # the opponent is still being mated
        if not still:
            out.append({"name": "missed_mate", "mate_in": before_mate, "best": best_san,
                        "line": _san_line(board, best_line, 2 * before_mate - 1)})

    played_net = net(board, [played] + after_line, mover)  # the mover's material change along the real line

    # The opponent's reply line: forks, pins and skewers against the mover.
    for t in _tactics_in(after, after_line, not mover, -played_net):
        out.append({"name": f"{t['kind']}_against", **t, "line": _san_line(after, after_line)})

    # A piece left hanging: the opponent's first reply takes a mover's piece that had no defender or was
    # attacked by something cheaper, and the line confirms the loss.
    if after_line and after.is_legal(after_line[0]) and after.is_capture(after_line[0]):
        reply = after_line[0]
        target = after.piece_at(reply.to_square)
        attacker = after.piece_at(reply.from_square)
        if target is not None and target.color == mover and target.piece_type not in (chess.PAWN, chess.KING):
            undefended = not after.attackers(mover, reply.to_square)
            cheaper = attacker is not None and VALUES[attacker.piece_type] < VALUES[target.piece_type]
            if (undefended or cheaper) and played_net <= -MIN_SWING:
                out.append({"name": "hanging", "piece": NAMES[target.piece_type],
                            "square": chess.square_name(reply.to_square), "reply": after.san(reply),
                            "undefended": undefended, "line": _san_line(after, after_line)})

    if best is not None and best != played and board.is_legal(best):
        best_net = net(board, best_line, mover)
        gain = best_net - played_net
        # Forks, pins and skewers the mover's best line had.
        if gain >= MIN_SWING:
            for t in _tactics_in(board, best_line, mover, best_net):
                out.append({"name": f"{t['kind']}_missed", **t, "best": best_san,
                            "line": _san_line(board, best_line)})
        # A free piece missed: the best move takes an undefended piece (or one with a cheaper piece), the line
        # keeps the material, and the move played doesn't win it as well.
        if board.is_capture(best) and gain >= MIN_SWING and best_net >= MIN_SWING and not (board.is_capture(played) and played.to_square == best.to_square):
            target = board.piece_at(best.to_square)
            attacker = board.piece_at(best.from_square)
            if target is not None and target.piece_type not in (chess.PAWN, chess.KING):
                undefended = not board.attackers(not mover, best.to_square)
                cheaper = VALUES[attacker.piece_type] < VALUES[target.piece_type]
                if undefended or cheaper:
                    out.append({"name": "free_piece", "piece": NAMES[target.piece_type],
                                "square": chess.square_name(best.to_square), "best": best_san,
                                "undefended": undefended, "line": _san_line(board, best_line)})

    out.sort(key=lambda p: PRIORITY.index(p["name"]))
    for p in out:
        p.setdefault("played", played_san)
    return out


def family(name: str) -> str:
    """R3's six families: hanging, free_piece, fork, pin_skewer, missed_mate, into_mate."""
    if name.startswith("fork"):
        return "fork"
    if name.startswith("pin") or name.startswith("skewer"):
        return "pin_skewer"
    return name
