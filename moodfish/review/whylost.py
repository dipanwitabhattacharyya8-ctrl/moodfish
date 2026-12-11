"""'Why Moodfish lost': the review's optional section built from Moodfish's own decision log (the LogFile JSONL).

The review knows what happened on the board; the log knows why Moodfish played each move: a fired blunder or
time-trouble slip roll, a misclick, this game's blind spot, tilt, and where it left its opening repertoire. This
module matches the log's move records to the review's moves (same position, same move), picks the logged game
that matches best, and writes one plain sentence per human moment, linked to the review's key moments.
Nothing here changes how Moodfish plays; it only reads the log.
"""

from __future__ import annotations

import json
from pathlib import Path

import chess

CLASSED = ("inaccuracy", "mistake", "blunder")
THEME_WORDS = {"king_safety": "its own king's safety", "loose_pieces": "loose pieces",
               "forks": "forks", "pawn_greed": "grabbing pawns"}
EXIT_WORDS = {
    "memory_slip": ("it misremembered its prepared line", True),
    "deviation": ("the opponent left its prepared line", False),
    "memory_end": ("its prepared line ran out", False),
    "out_of_book": ("the position left its opening book", False),
    "no_book": ("it had no book for this position", False),
}


class LogError(Exception):
    pass


def load_decision_log(path: Path) -> list[dict]:
    """Every JSON object in the log, in file order. Lines that are not JSON objects are skipped."""
    try:
        text = Path(path).read_text(encoding="utf-8-sig")
    except (OSError, UnicodeDecodeError) as e:
        raise LogError(f"cannot read the decision log {path}: {e}") from None
    out = []
    for line in text.splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            rec = json.loads(line)
        except ValueError:
            continue
        if isinstance(rec, dict):
            out.append(rec)
    return out


def _game_key(rec: dict) -> tuple:
    return (rec.get("session_index"), rec.get("game_in_session"), rec.get("game"))


def _pick_game(records: list[dict], moves: list[dict]) -> tuple[list[dict], dict | None, dict[int, dict]]:
    """The logged game whose move records match the most review moves (ties: the later game), its 'game'
    manifest record if the log has one, and {review ply: log record}."""
    by_pos = {(m["fen"], m["uci"]): m["ply"] for m in moves}
    groups: dict[tuple, list[tuple[int, dict]]] = {}
    manifests: list[tuple[int, dict]] = []
    for i, rec in enumerate(records):
        if rec.get("event") == "game":
            manifests.append((i, rec))
        elif "fen" in rec and "move" in rec:
            groups.setdefault(_game_key(rec), []).append((i, rec))
    best, best_score = None, (0, -1)
    for key, recs in groups.items():
        score = (sum((r["fen"], r["move"]) in by_pos for _, r in recs), recs[-1][0])
        if score[0] > 0 and score > best_score:
            best, best_score = key, score
    if best is None:
        return [], None, {}
    recs = groups[best]
    first = recs[0][0]
    manifest = None
    for i, m in manifests:   # the last 'game' record for this game number written before its first move
        if i < first and m.get("game") == best[2]:
            manifest = m
    matched = {}
    for _, r in recs:
        ply = by_pos.get((r["fen"], r["move"]))
        if ply is not None and ply not in matched:
            matched[ply] = r
    return [r for _, r in recs], manifest, matched


def _label(m: dict) -> str:
    return f"{m['number']}{'.' if m['colour'] == 'white' else '...'} {m['san']}"


def _san(fen: str, uci: str | None) -> str | None:
    if not uci:
        return None
    try:
        board = chess.Board(fen)
        move = chess.Move.from_uci(uci)
        return board.san(move) if board.is_legal(move) else uci
    except ValueError:
        return uci


def _chances(m: dict) -> str:
    return f"its winning chances went from {round(m['win_before'])}% to {round(m['win_after'])}%"


def _moodfish_won_lost(result: str | None, colour: str) -> str:
    if result in ("1-0", "0-1"):
        return "won" if (result == "1-0") == (colour == "white") else "lost"
    return "drew" if result == "1/2-1/2" else "unknown"


def build_why_lost(review: dict, records: list[dict]) -> dict:
    """The section's data. `found` is False when no logged move matches this game."""
    moves = review["moves"]
    game_recs, manifest, matched = _pick_game(records, moves)
    if not matched:
        return {"found": False, "note": "The decision log has no moves from this game."}
    colours = {moves[p]["colour"] for p in matched}
    colour = max(colours, key=lambda c: sum(moves[p]["colour"] == c for p in matched))
    outcome = _moodfish_won_lost(review.get("result"), colour)
    key_plies = set(review.get("key_moments", {}).get(colour, []))
    blind_spot = (manifest or {}).get("blind_spot")
    if blind_spot is None:
        blind_spot = next((r.get("blind_spot") for r in game_recs if r.get("blind_spot")), None)
    budget = (manifest or {}).get("budget")
    if budget is None:
        budget = next((r.get("budget") for r in game_recs if r.get("budget") is not None), None)

    items = []
    for ply in sorted(matched):
        r, m = matched[ply], moves[ply]
        if m["colour"] != colour:
            continue
        kind = r.get("kind")
        label, cls = _label(m), m.get("class")
        reasons, text = [], None
        if kind == "blunder":
            reasons.append("dice")
            text = f"{label}: its mistake dice came up, so it chose a losing move on purpose; {_chances(m)}."
            if r.get("blunder_fit"):
                reasons.append("blind_spot")
                text += f" The move fits this game's blind spot ({THEME_WORDS.get(blind_spot, blind_spot)})."
        elif kind == "slip":
            reasons.append("time_trouble")
            text = f"{label}: it was short of time and slipped; {_chances(m)}."
        elif kind == "misclick":
            reasons.append("misclick")
            meant = _san(m["fen"], r.get("misclick_intended")) or "another move"
            text = f"{label}: a misclick. It meant {meant} but played the piece to the square next to it; {_chances(m)}."
        elif kind == "mate_miss":
            reasons.append("dice")
            n = r.get("mate_in")
            mate = f"a forced mate in {abs(n)}" if isinstance(n, int) else "a forced mate"
            text = f"{label}: it missed {mate}, the way people sometimes do (its mate-finding roll failed)."
        elif cls in CLASSED and r.get("zeitnot_active"):
            reasons.append("time_trouble")
            text = f"{label}: {'an' if cls == 'inaccuracy' else 'a'} {cls} in time trouble; {_chances(m)}."
        tilt = r.get("tilt") or 0
        if isinstance(tilt, (int, float)) and tilt > 0 and (text or cls in CLASSED):
            reasons.append("tilt")
            if text:
                text += " It was still rattled by an earlier mistake (tilted)."
            else:
                art = "an" if cls == "inaccuracy" else "a"
                text = (f"{label}: {art} {cls} while still rattled by an earlier mistake (tilted), "
                        f"so it played below its level; {_chances(m)}.")
        if text:
            items.append({"ply": ply, "move": label, "class": cls, "reasons": reasons, "text": text,
                          "key_moment": ply in key_plies})

    # Where it left its opening repertoire (one item, at the first move it chose itself after leaving).
    exit_rec = next((matched[p] for p in sorted(matched)
                     if moves[p]["colour"] == colour and matched[p].get("book_exit_reason")), None)
    if exit_rec is not None:
        reason = exit_rec["book_exit_reason"]
        words, own = EXIT_WORDS.get(reason, (reason.replace("_", " "), False))
        exit_ply = exit_rec.get("book_exit_ply")
        ply = next((p for p in sorted(matched) if moves[p]["colour"] == colour
                    and (exit_ply is None or p >= exit_ply)), None)
        if ply is not None:
            m = moves[ply]
            items.append({"ply": ply, "move": _label(m), "class": m.get("class"),
                          "reasons": ["book_exit"] + (["own"] if own else []),
                          "text": f"{_label(m)}: it left its opening book here, because {words}.",
                          "key_moment": ply in key_plies})
            items.sort(key=lambda it: (it["ply"], it["reasons"][0] == "book_exit"))

    used = sum(1 for r in game_recs if r.get("kind") == "blunder")
    notes = []
    if budget is not None:
        notes.append(f"Its dice allowed {budget} planned mistake{'s' if budget != 1 else ''} this game; it used {used}.")
    if blind_spot:
        notes.append(f"This game it had a blind spot for {THEME_WORDS.get(blind_spot, blind_spot)}.")
    missing = sum(1 for m in moves if m["colour"] == colour) - sum(1 for p in matched if moves[p]["colour"] == colour)
    if missing > 0:
        notes.append(f"{missing} of its moves are not in the log.")
    return {"found": True, "colour": colour, "outcome": outcome,
            "title": "Why Moodfish lost" if outcome == "lost" else "Moodfish's human moments",
            "game": game_recs[0].get("game"), "blind_spot": blind_spot, "budget": budget, "blunders_used": used,
            "items": items, "notes": notes}


def add_why_lost(review: dict, log_path: Path) -> dict:
    """Read the log and put the section in review['why_lost']. Raises LogError if the file cannot be read."""
    review["why_lost"] = build_why_lost(review, load_decision_log(log_path))
    return review["why_lost"]
