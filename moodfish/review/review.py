"""Builds a game review (Addenda K and R) as a plain dict: everything the page shows, also written as JSON (R11)."""

from __future__ import annotations

import io
import json
import math
import re
import time
from pathlib import Path

import chess
import chess.pgn

from moodfish.book import Book
from moodfish.review import patterns as pat
from moodfish.review.judge import (DEPTH, Eval, analyse_moves, analyse_positions, default_workers, game_accuracy,
                                   win_percent)

INACCURACY, MISTAKE, BLUNDER = 5.0, 10.0, 15.0     # R1: win% points (Lichess's 0.1 / 0.2 / 0.3 on -1..+1)
CLASS_ORDER = ["blunder", "mistake", "inaccuracy"]
TRAP_RE = re.compile(r"Trap|Mate")                 # T2: opening-list lines with these in their name aren't book
KEY_MOMENTS = 5                                    # R7
KEY_GAP = 3                                        # R7: at least this many of the player's moves apart
DEFAULT_RATING = 1500                              # R4
MAIA_MIN, MAIA_MAX = 600, 2600
BANDS = [(0.5, "most", "Most players at this level find a good move here"),
         (0.2, "some", "Some players at this level find a good move here"),
         (0.0, "few", "Few players at this level find a good move here")]
PATTERN_LABEL = {"hanging": "A piece left hanging", "free_piece": "A free piece missed", "fork": "A fork",
                 "pin_skewer": "A pin or skewer", "missed_mate": "A missed mate", "into_mate": "Walking into mate"}


class ReviewError(Exception):
    """A PGN the review can't take (R8: unfinished games, or no moves)."""


def classify(drop: float) -> str | None:
    if drop >= BLUNDER:
        return "blunder"
    if drop >= MISTAKE:
        return "mistake"
    if drop >= INACCURACY:
        return "inaccuracy"
    return None


def win_uncapped(cp: float) -> float:
    """T1: Lichess's win% on an uncapped score (the class uses it; accuracy keeps the capped one)."""
    cp = max(-20000.0, min(20000.0, cp))
    return 50 + 50 * (2 / (1 + math.exp(-0.00368208 * cp)) - 1)


def class_win(cp: float | None, mate: int | None) -> float:
    """T1: the win% a move is shown and ranked by: a forced mate counts as 100% (the mover mates) or 0%."""
    if mate is not None:
        return 100.0 if mate > 0 else 0.0
    return win_uncapped(cp or 0.0)


def classify_move(b_cp: float | None, b_mate: int | None, a_cp: float | None, a_mate: int | None) -> str | None:
    """T1: Lichess's grader (lila, modules/tree/src/main/Advice.scala), from the mover's view before (b) and after (a)
    the move; mates are positive when the mover mates.

    Both scores in centipawns: the drop in uncapped win% (5 / 10 / 15 points). Otherwise its mate rules:
    walking into a forced mate (none before, one against after) is an inaccuracy if the score was already below
    -999 cp, a mistake below -700, otherwise a blunder; throwing a forced mate away (one before, none after, or one
    against) is an inaccuracy if the score stays above +999 cp, a mistake above +700, otherwise a blunder (a mate
    against counts as 0 cp). A slower mate, and anything while already being mated, isn't classed."""
    if b_mate is None and a_mate is None:
        return classify(max(0.0, win_uncapped(b_cp or 0.0) - win_uncapped(a_cp or 0.0)))
    if b_mate is None and a_mate is not None and a_mate < 0:        # Lichess's MateCreated
        prev = b_cp or 0.0
        return "inaccuracy" if prev < -999 else "mistake" if prev < -700 else "blunder"
    if b_mate is not None and b_mate > 0 and (a_mate is None or a_mate < 0):   # MateLost
        nxt = a_cp if a_mate is None and a_cp is not None else 0.0
        return "inaccuracy" if nxt > 999 else "mistake" if nxt > 700 else "blunder"
    return None


def band(findability: float) -> tuple[str, str]:
    for low, key, text in BANDS:
        if findability >= low:
            return key, text
    return BANDS[-1][1], BANDS[-1][2]


def read_game(pgn_text: str) -> chess.pgn.Game:
    game = chess.pgn.read_game(io.StringIO(pgn_text))
    if game is None:
        raise ReviewError("No game found in the PGN.")
    if game.errors:
        raise ReviewError(f"The PGN has errors: {game.errors[0]}")
    result = game.headers.get("Result", "*").strip()
    if result not in ("1-0", "0-1", "1/2-1/2"):
        raise ReviewError("Only finished games can be reviewed: this game's result is '*' (unfinished).")  # R8
    if game.headers.get("Variant", "Standard").lower() not in ("standard", "chess", "from position"):
        raise ReviewError(f"Only standard chess can be reviewed (this game is {game.headers['Variant']}).")
    if game.next() is None:
        raise ReviewError("The game has no moves.")
    return game


MOODFISH_RE = re.compile(r"moodfish", re.I)
LEVEL_RE = re.compile(r"about\s+(\d{3,4})", re.I)


def ratings(headers: chess.pgn.Headers, opponent_setting: int = 0) -> dict:
    """R4: Moodfish's side uses its level (from its name, e.g. "Moodfish (Beginner: about 1000)"); the other side
    uses the setting, which defaults to the level of the Moodfish it played, else 1500. Ratings from other
    sources (WhiteElo, BlackElo) are shown but never converted."""
    out = {}
    levels = {}
    for colour in ("White", "Black"):
        name = headers.get(colour, "?")
        if MOODFISH_RE.search(name):
            m = LEVEL_RE.search(name)
            if m:
                levels[colour] = int(m.group(1))
    for colour in ("White", "Black"):
        other = "Black" if colour == "White" else "White"
        name = headers.get(colour, "?")
        pgn_elo = headers.get(f"{colour}Elo", "")
        pgn_elo = pgn_elo if pgn_elo not in ("", "?", "-") else None
        if colour in levels:
            r, src = levels[colour], f"Moodfish's level (about {levels[colour]}, from its name)"
        elif opponent_setting:
            r, src = int(opponent_setting), "the review's opponent-rating setting"
        elif other in levels:
            r, src = levels[other], "default: the level of the Moodfish this player faced"
        else:
            r, src = DEFAULT_RATING, "default: 1500 (no Moodfish in this game)"
        maia = min(MAIA_MAX, max(MAIA_MIN, r))
        out[colour.lower()] = {"name": name, "rating": r, "maia_rating": maia, "source": src,
                               "scale": "Maia's (Lichess) scale", "pgn_elo": pgn_elo,
                               "is_moodfish": bool(MOODFISH_RE.search(name))}
    return out


def _book_set(game: chess.pgn.Game, book: Book | None, openings: dict) -> tuple[int, str | None, str | None]:
    """(number of leading book plies, ECO, opening name). R1: a move is book while every move so far is in the
    blended book or reaches a position on the opening-name list. The name is the last named position reached."""
    board = game.board()
    book_plies, still = 0, True
    eco = name = None
    for node in game.mainline():
        move = node.move
        in_book = False
        if still and book is not None:
            in_book = any(m == move for m, _ in book.moves(board))
        board.push(move)
        named = openings.get(board.epd())
        if named:
            eco, name = named[0], named[1]
        book_named = bool(named) and not TRAP_RE.search(named[1])   # T2: trap and mate lines name, but aren't book
        if still and (in_book or book_named):
            book_plies += 1
        else:
            still = False
    return book_plies, eco, name


def _clock_facts(nodes: list[chess.pgn.ChildNode], headers) -> list[dict]:
    """R10: time left after each move and the time it took, when the PGN has [%clk] comments."""
    # Only "seconds" or "seconds+increment"; other controls ("40/7200:3600", "-", "?") give no start or increment.
    inc, start = 0.0, None
    m = re.match(r"^\s*(\d+)(?:\+(\d+(?:\.\d+)?))?\s*$", headers.get("TimeControl", ""))
    if m:
        start = float(m.group(1))
        inc = float(m.group(2) or 0.0)
    last = {chess.WHITE: start, chess.BLACK: start}
    out = []
    for node in nodes:
        mover = not node.board().turn
        clk = node.clock()
        spent = None
        if clk is not None and last[mover] is not None:
            spent = max(0.0, last[mover] - clk + inc)
        if clk is not None:
            last[mover] = clk
        out.append({"left_s": clk, "spent_s": spent})
    return out


def fmt_clock(s: float | None) -> str | None:
    if s is None:
        return None
    s = max(0.0, s)
    h, rem = divmod(int(round(s)), 3600)
    mnt, sec = divmod(rem, 60)
    if s < 10:
        return f"{s:.1f} s"
    return f"{h}:{mnt:02d}:{sec:02d}" if h else f"{mnt}:{sec:02d}"


def _mate(e: Eval) -> int | None:
    return e.mate if e.mate not in (None, 0) else None


def _san_line(board: chess.Board, moves: list[chess.Move], limit: int = 6) -> list[str]:
    out, b = [], board.copy()
    for m in moves[:limit]:
        if not b.is_legal(m):
            break
        out.append(b.san(m))
        b.push(m)
    return out


def _numbered(start_board: chess.Board, sans: list[str]) -> str:
    """'12. Nf3 Nc6 13. Bb5' style text for a line from `start_board`."""
    n, white = start_board.fullmove_number, start_board.turn == chess.WHITE
    parts = []
    for i, s in enumerate(sans):
        if white:
            parts.append(f"{n}. {s}")
        elif i == 0:
            parts.append(f"{n}... {s}")
        else:
            parts.append(s)
        if not white:
            n += 1
        white = not white
    return " ".join(parts)


def pick_key_moments(moves: list[dict], colour: str, limit: int = KEY_MOMENTS, gap: int = KEY_GAP) -> list[int]:
    """R7: the player's classed moves, largest drops first, at least `gap` of their moves apart, never book."""
    mine = [m for m in moves if m["colour"] == colour and m["class"] in CLASS_ORDER]
    mine.sort(key=lambda m: (-m["drop"], m["ply"]))
    chosen: list[dict] = []
    for m in mine:
        if all(abs(m["number"] - c["number"]) >= gap for c in chosen):
            chosen.append(m)
        if len(chosen) >= limit:
            break
    return sorted(c["ply"] for c in chosen)


def short_name(name: str) -> str:
    """'Moodfish (Beginner: about 1000)' -> 'Moodfish' for sentences; the header keeps the full name."""
    short = re.sub(r"\s*\(.*\)\s*$", "", name).strip()
    return short or name


def plain_sentence(m: dict, player: dict) -> str:
    """The code's own words for a key moment (also the narrator's fallback)."""
    f = m["facts"]
    parts = [f"{f['move_label']} was {'an' if m['class'] == 'inaccuracy' else 'a'} {m['class']}: "
             f"{f['player']}'s winning chances went from {f['win_before']}% to {f['win_after']}%."]
    p = m["pattern"]
    if p:
        n = p["name"]
        if n == "into_mate":
            parts.append(f"It walks into a forced mate in {p['mate_in']}: {f['after_line']}.")
        elif n == "missed_mate":
            parts.append(f"It missed a forced mate in {p['mate_in']}, starting with {p['best']}.")
        elif n == "hanging":
            how = "with nothing defending it" if p["undefended"] else "where a cheaper piece can take it"
            parts.append(f"It left the {p['piece']} on {p['square']} hanging, {how}: {p['reply']} takes it.")
        elif n == "free_piece":
            parts.append(f"It missed a free {p['piece']} on {p['square']}: {p['best']} wins it.")
        elif n == "fork_against":
            parts.append(f"It allows a fork: {p['move']} attacks the {p['targets'][0]} and the {p['targets'][1]}.")
        elif n == "fork_missed":
            parts.append(f"{p['move']} would have forked the {p['targets'][0]} and the {p['targets'][1]}.")
        elif n in ("pin_against", "skewer_against"):
            kind = "pins" if n.startswith("pin") else "skewers"
            parts.append(f"It allows {p['move']}, which {kind} the {p['targets'][0]} and the {p['targets'][1]}.")
        elif n in ("pin_missed", "skewer_missed"):
            kind = "pinned" if n.startswith("pin") else "skewered"
            parts.append(f"{p['move']} would have {kind} the {p['targets'][0]} and the {p['targets'][1]}.")
    elif f["after_line"]:
        parts.append(f"Stockfish's line after it: {f['after_line']}.")
    if f["best"] and f["best"] != f["san"] and not (p and p["name"] in ("missed_mate", "free_piece")):
        parts.append(f"Better was {f['best']}" + (f" ({f['best_line']})." if f["best_line"] else "."))
    if m.get("find"):
        parts.append(f"{m['find']['band_text']}: Maia at {player['maia_rating']} plays a good move "
                     f"{m['find']['pct']}% of the time.")
    if m.get("clock_text"):
        parts.append(m["clock_text"])
    return " ".join(parts)


def build_review(pgn_text: str, stockfish: str, *, maia=None, book: Book | None = None, openings: dict | None = None,
                 depth: int = DEPTH, workers: int | None = None, opponent_rating: int = 0,
                 find_mass: float = 0.95, find_max: int = 10, find_depth: int | None = None, find_hash_mb: int = 64,
                 progress=None, source: str = "") -> dict:
    t0 = time.perf_counter()
    game = read_game(pgn_text)
    openings = openings or {}
    headers = game.headers
    players = ratings(headers, opponent_rating)
    nodes = list(game.mainline())
    boards = [game.board()]
    for node in nodes:
        b = boards[-1].copy()
        b.push(node.move)
        boards.append(b)
    book_plies, eco, opening = _book_set(game, book, openings)
    if not opening and headers.get("Opening"):
        opening, eco = headers.get("Opening"), headers.get("ECO") or eco
    clocks = _clock_facts(nodes, headers)

    evals = analyse_positions(stockfish, boards, depth=depth, workers=workers, progress=progress)
    t_search = time.perf_counter() - t0

    def mover_win(i: int) -> float:
        """Win% for the side to move at position i, from its own view."""
        e = evals[i]
        if e.terminal == "checkmate":
            return 0.0
        return win_percent(e.score_cp())

    moves = []
    white_wins = [mover_win(0) if boards[0].turn == chess.WHITE else 100 - mover_win(0)]
    for i, node in enumerate(nodes):
        board = boards[i]
        mover = board.turn
        colour = "white" if mover == chess.WHITE else "black"
        capped_after = 100 - mover_win(i + 1)          # R2: accuracy keeps Lichess's capped win%
        # T1: the class, and the win% shown and ranked, use uncapped scores and a forced mate as 100% or 0%.
        eb, ea = evals[i], evals[i + 1]
        b_cp, b_mate = eb.cp, eb.mate
        if ea.terminal == "checkmate":                  # the move gave mate
            a_cp, a_mate = None, 1
        else:
            a_cp = -ea.cp if ea.cp is not None else None
            a_mate = -ea.mate if ea.mate is not None else None
        before = class_win(b_cp, b_mate)
        after = class_win(a_cp, a_mate)
        drop = max(0.0, before - after)
        best = evals[i].pv[0] if evals[i].pv else None
        is_book = i < book_plies
        cls = None if is_book else classify_move(b_cp, b_mate, a_cp, a_mate)
        if best is not None and best == node.move:
            cls = None  # the engine's own first choice is never a mistake, whatever the depth noise says
        white_wins.append(capped_after if mover == chess.WHITE else 100 - capped_after)
        san = board.san(node.move)
        number = board.fullmove_number
        best_san = board.san(best) if best is not None and board.is_legal(best) else None
        after_sans = _san_line(boards[i + 1], evals[i + 1].pv)
        best_sans = _san_line(board, evals[i].pv)
        row = {"ply": i, "number": number, "colour": colour, "san": san, "uci": node.move.uci(),
               "fen": board.fen(), "book": is_book, "class": "book" if is_book else cls,
               "win_before": round(before, 1), "win_after": round(after, 1), "drop": round(drop, 1),
               "best": best_san, "best_uci": best.uci() if best else None,
               "best_line": best_sans, "after_line": after_sans,
               "eval_before": evals[i].as_json(), "eval_after": evals[i + 1].as_json(),
               "clock_left_s": clocks[i]["left_s"], "clock_spent_s": clocks[i]["spent_s"],
               "pattern": None, "patterns": []}
        if cls in CLASS_ORDER:
            before_mate = _mate(evals[i])
            after_mate = _mate(evals[i + 1])
            found = pat.detect(board, node.move, evals[i + 1].pv, evals[i].pv, before_mate, after_mate)
            row["patterns"] = found
            row["pattern"] = found[0] if found else None
        moves.append(row)

    acc = game_accuracy(white_wins, first_white=boards[0].turn == chess.WHITE)
    summary = {}
    for colour in ("white", "black"):
        mine = [m for m in moves if m["colour"] == colour]
        summary[colour] = {"accuracy": round(acc[colour], 1) if acc[colour] is not None else None,
                           "moves": len(mine), "book": sum(m["book"] for m in mine),
                           **{c: sum(m["class"] == c for m in mine) for c in CLASS_ORDER}}

    key = {c: pick_key_moments(moves, c) for c in ("white", "black")}
    key_rows = [moves[p] for c in key for p in key[c]]

    # R6: findability at key moments. Maia at the player's rating; its moves covering `find_mass` of its
    # probability are judged in one restricted search; moves left out count as not good.
    # U2: the restricted searches use as many engines as the main search, with a bigger hash each.
    t_maia = t_find = 0.0
    find_depth = depth if find_depth is None else find_depth
    if maia is not None and key_rows:
        jobs = []
        for m in key_rows:
            pl = players[m["colour"]]
            opp = players["black" if m["colour"] == "white" else "white"]
            board = boards[m["ply"]]
            t1 = time.perf_counter()
            probs = maia.probabilities(board, pl["maia_rating"], opp["maia_rating"])
            t_maia += time.perf_counter() - t1
            ranked = sorted(probs.items(), key=lambda kv: -kv[1])
            cand, total = [], 0.0
            for mv, p in ranked:
                if total >= find_mass or len(cand) >= find_max:
                    break
                cand.append(mv)
                total += p
            # R46: the best move goes into the same restricted search, so the reference and the candidates come
            # from one search and are read on one scale.
            best = chess.Move.from_uci(m["best_uci"]) if m.get("best_uci") else None
            searched = cand + ([best] if best is not None and best not in cand and board.is_legal(best) else [])
            jobs.append((m, board, probs, cand, total, searched))
        t1 = time.perf_counter()
        scored = analyse_moves(stockfish, [(board, searched) for _, board, _, _, _, searched in jobs], depth=find_depth,
                               workers=min(len(jobs), workers or default_workers(find_hash_mb)), hash_mb=find_hash_mb)
        t_find = time.perf_counter() - t1
        found_scores = {job[0]["ply"]: sc for job, sc in zip(jobs, scored)}
        for m, board, probs, cand, total, _ in jobs:
            scores = found_scores.get(m["ply"], {})
            if not scores:
                continue

            def win(mv, e):
                return 100.0 if (board.copy(stack=False).is_legal(mv) and _gives_mate(board, mv)) else class_win(e.cp, e.mate)
            ref = max(win(mv, e) for mv, e in scores.items())
            scores = {mv: e for mv, e in scores.items() if mv in cand}   # the best move, if added, is the reference only
            good = []
            for mv, e in scores.items():
                if ref - win(mv, e) < INACCURACY:
                    good.append(mv)
            fnd = sum(probs.get(mv, 0.0) for mv in good)
            key_b, text = band(fnd)
            m["find"] = {"findability": round(fnd, 3), "pct": round(100 * fnd), "band": key_b, "band_text": text,
                         "judged_mass": round(total, 3), "judged_moves": len(scores),
                         "good_moves": [board.san(mv) for mv in sorted(good, key=lambda mv: -probs.get(mv, 0))][:5],
                         "played_prob": round(probs.get(chess.Move.from_uci(m["uci"]), 0.0), 3)}

    # Facts for the plain sentences and the narrator (code fills every one of them).
    for m in key_rows:
        pl = players[m["colour"]]
        board = boards[m["ply"]]
        label = f"{m['number']}{'.' if m['colour'] == 'white' else '...'} {m['san']}"
        m["facts"] = {"player": short_name(pl["name"]), "move_label": label, "san": m["san"],
                      "class": m["class"], "win_before": round(m["win_before"]), "win_after": round(m["win_after"]),
                      "drop": round(m["drop"]), "best": m["best"],
                      "best_line": _numbered(board, m["best_line"]) if m["best_line"] else "",
                      "after_line": _numbered(boards[m["ply"] + 1], m["after_line"]) if m["after_line"] else ""}
        ct = []
        if m["clock_left_s"] is not None:
            ct.append(f"{fmt_clock(m['clock_left_s'])} left on the clock")
        if m["clock_spent_s"] is not None and m["clock_spent_s"] < 1.0:
            ct.append("played in under a second")
        m["clock_text"] = (", ".join(ct).capitalize() + ".") if ct else None
        m["plain"] = plain_sentence(m, pl)
        m["narration"] = None

    bands = {c: {"most": 0, "some": 0, "few": 0, "unknown": 0} for c in ("white", "black")}
    for m in key_rows:
        bands[m["colour"]][m["find"]["band"] if m.get("find") else "unknown"] += 1

    fired = {}
    for m in moves:
        for p in m["patterns"]:
            fam = pat.family(p["name"])
            fired[fam] = fired.get(fam, 0) + 1

    return {
        "format": 1,
        "source": source,
        "headers": {k: v for k, v in headers.items()},
        "players": players,
        "result": headers.get("Result"),
        "termination": headers.get("Termination"),
        "opening": {"eco": eco, "name": opening},
        "book_plies": book_plies,
        "depth": depth,
        "findability_depth": find_depth,
        "summary": summary,
        "moves": moves,
        "key_moments": key,
        "findability_bands": bands,
        "patterns_fired": fired,
        "white_wins": [round(w, 1) for w in white_wins],
        "has_clock": any(c["left_s"] is not None for c in clocks),
        "timing": {"search_s": round(t_search, 1), "maia_s": round(t_maia, 2), "findability_search_s": round(t_find, 1),
                   "total_s": round(time.perf_counter() - t0, 1)},
        "narrator": None,
    }


def _gives_mate(board: chess.Board, mv: chess.Move) -> bool:
    b = board.copy(stack=False)
    b.push(mv)
    return b.is_checkmate()


def load_openings(path: Path | None) -> dict:
    if path is None or not path.exists():
        return {}
    return json.loads(path.read_text(encoding="utf-8"))
