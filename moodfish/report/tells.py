"""Addendum S5: the human-tells figures, from graded games (the test report's, or the Maia-against-Maia baseline's).

Every figure is computed the same way for Moodfish and for its baselines, from the judge's figures on the side being
measured ("own" moves):

- resign share: lost games that ended by resignation (S1);
- hopeless moves: in a lost game, the own moves played at the end while the judge's win% before the move was 2 or less
  (counted back from the last move to the first one above). Lichess's win% caps the score at +-10 pawns, so it never
  goes below about 2.5 except for a mate; "2 or less" is read as the floor of the scale: 10 pawns or more down, or mated
  (the judge's score of -1000, its own cap);
- draw and repetition share: games drawn, and games drawn by repetition, among finished games;
- misclicks per 1000 own moves (S3);
- blind-spot fit (S2): in themed games, the share of blunders and slips that fit the game's theme; in unthemed games,
  the share that fits a theme by chance (each theme's share, averaged over the themes);
- Stockfish top-1 agreement: own moves from move 10 on with a choice, where the move played is the judge's first choice;
- eval-curve smoothness: the mean change in the judge's win% (0-100, mover's view) between one own move and the next,
  and the share of such steps that move by more than 20 points.

Win% is Lichess's formula on the judge's centipawns, capped at +-1000 as Lichess does.
"""

from __future__ import annotations

import math
from collections import Counter

from moodfish.config import THEMES

TOP1_FROM_MOVE = 10       # agreement is counted from this move number on (the opening is mostly book or theory)
BIG_SWING = 20.0          # win% points: an eval-curve step bigger than this is a swing
HOPELESS_CP = -1000       # S5's "win% 2 or less": the floor of Lichess's capped scale (10 pawns down, or mated)


def win_pct(cp: float | None) -> float | None:
    if cp is None:
        return None
    cp = max(-1000, min(1000, cp))
    return 50 + 50 * (2 / (1 + math.exp(-0.00368208 * cp)) - 1)


def _mean(xs):
    xs = [x for x in xs if x is not None]
    return sum(xs) / len(xs) if xs else None


def hopeless_tail(moves: list[dict]) -> int:
    """Own moves at the end of a game whose pre-move judge score was at the floor (win% 2 or less), counted back."""
    n = 0
    for m in reversed(moves):
        cp = m.get("best_cp")
        if cp is None or cp > HOPELESS_CP:
            break
        n += 1
    return n


def curve_steps(moves: list[dict]) -> list[float]:
    """Absolute win% changes between consecutive own moves (judge, mover's view)."""
    wps = [win_pct(m.get("best_cp")) for m in moves if m.get("best_cp") is not None]
    return [abs(b - a) for a, b in zip(wps, wps[1:])]


def compute(games: list[dict], moves_by_game: dict[int, list[dict]], themes: tuple[str, ...] = THEMES) -> dict:
    """`games` are finished-game summaries (index, result, termination, opp_kind); `moves_by_game` maps a game's index
    to its graded own moves, in order."""
    done = [g for g in games if g.get("result") in ("win", "draw", "loss")]
    n = len(done)
    losses = [g for g in done if g["result"] == "loss"]
    resigned = [g for g in losses if g.get("termination") == "resignation"]
    draws = [g for g in done if g["result"] == "draw"]
    repetition = [g for g in draws if "repetition" in str(g.get("termination", ""))]
    tails = [hopeless_tail(moves_by_game.get(g["index"], [])) for g in losses]
    tails_resigned = [hopeless_tail(moves_by_game.get(g["index"], [])) for g in resigned]
    tails_mated = [hopeless_tail(moves_by_game.get(g["index"], [])) for g in losses if g.get("termination") == "checkmate"]
    own = [m for g in done for m in moves_by_game.get(g["index"], [])]
    misclicks = [m for m in own if m.get("kind") == "misclick"]

    # S2: blind spots. A game's theme is on every one of its rows (None when the game has none).
    themed_fit, unthemed_chance, themed_games, unthemed_games = [], [], set(), set()
    for g in done:
        gm = moves_by_game.get(g["index"], [])
        theme = next((m.get("blind_spot") for m in gm if m.get("blind_spot")), None)
        logged = any("blind_spot" in m for m in gm)
        if not logged:
            continue
        (themed_games if theme else unthemed_games).add(g["index"])
        for m in gm:
            if m.get("kind") not in ("blunder", "slip") or m.get("blunder_themes") is None:
                continue
            if theme:
                themed_fit.append(theme in m["blunder_themes"])
            else:
                unthemed_chance.append(sum(t in m["blunder_themes"] for t in themes) / len(themes))
    theme_counts = Counter(t for m in own if m.get("kind") in ("blunder", "slip") for t in (m.get("blunder_themes") or []))

    # Stockfish top-1 agreement: the judge's first choice where it is logged, else (older runs) a lossless move.
    choice = [m for m in own if (m.get("number") or 0) >= TOP1_FROM_MOVE and m.get("kind") != "only"
              and (m.get("judge_best") is not None or m.get("best_cp") is not None)]
    exact = [m for m in choice if m.get("judge_best") is not None]
    if exact:
        top1 = sum(1 for m in exact if m["uci"] == m["judge_best"]) / len(exact)
        top1_how = "judge's first choice"
    elif choice:
        top1 = sum(1 for m in choice if (m.get("loss") or 0) == 0) / len(choice)
        top1_how = "lossless move (older run: the judge's first choice was not logged)"
    else:
        top1, top1_how = None, None

    steps = [s for g in done for s in curve_steps(moves_by_game.get(g["index"], []))]
    resign_evals = [win_pct(g.get("resign_eval_cp")) for g in resigned if g.get("resign_eval_cp") is not None]
    return {
        "games": n, "losses": len(losses), "resigned": len(resigned),
        "resign_share": len(resigned) / len(losses) if losses else None,
        "hopeless_moves_mean": _mean(tails), "hopeless_moves_resigned_mean": _mean(tails_resigned),
        "hopeless_moves_mated_mean": _mean(tails_mated),
        "resign_judge_win_pct_max": max(resign_evals) if resign_evals else None,
        "resign_judge_win_pct_mean": _mean(resign_evals),
        "draw_share": len(draws) / n if n else None, "repetition_share": len(repetition) / n if n else None,
        "draws": len(draws), "repetitions": len(repetition),
        "own_moves": len(own), "misclicks": len(misclicks),
        "misclicks_per_1000": 1000 * len(misclicks) / len(own) if own else None,
        "misclicks_max_per_game": max(Counter(m.get("game") for m in misclicks).values()) if misclicks else 0,
        "themed_games": len(themed_games), "unthemed_games": len(unthemed_games),
        "themed_blunders": len(themed_fit), "themed_fit_share": _mean([float(x) for x in themed_fit]),
        "unthemed_blunders": len(unthemed_chance), "unthemed_chance_fit_share": _mean(unthemed_chance),
        "theme_counts": dict(theme_counts),
        "top1_moves": len(exact) or len(choice), "top1_agreement": top1, "top1_how": top1_how,
        "curve_steps": len(steps), "curve_mean_step": _mean(steps),
        "curve_swing_share": (sum(1 for s in steps if s > BIG_SWING) / len(steps)) if steps else None,
    }


def from_report(results: dict, moves: list[dict], opp_kind: str | None = None) -> dict:
    """The figures for a test-report run (results.json and moves.jsonl rows), optionally only against one kind of
    opponent ("maia" for the like-for-like comparison with the Maia baseline)."""
    games = [g for g in results.get("games", []) if opp_kind is None or g.get("opp_kind", "sf") == opp_kind]
    keep = {g["index"] for g in games}
    by_game: dict[int, list[dict]] = {}
    for m in moves:
        if m.get("game") in keep:
            by_game.setdefault(m["game"], []).append(m)
    for rows in by_game.values():
        rows.sort(key=lambda m: m.get("ply", 0))
    return compute(games, by_game)
