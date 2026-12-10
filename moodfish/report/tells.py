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


def wilson_interval(k: int, n: int, z: float = 1.96) -> tuple[float, float] | None:
    """95% Wilson score confidence interval for k successes in n trials."""
    if n <= 0:
        return None
    p = k / n
    z2 = z * z
    denom = 1 + z2 / n
    centre = (p + z2 / (2 * n)) / denom
    half = z * math.sqrt((p * (1 - p) + z2 / (4 * n)) / n) / denom
    return max(0.0, centre - half), min(1.0, centre + half)


def mean_interval(xs: list[float], z: float = 1.96) -> tuple[float, float] | None:
    """95% normal confidence interval for a sample mean."""
    if len(xs) < 2:
        return None
    mu = sum(xs) / len(xs)
    sd = math.sqrt(sum((x - mu) ** 2 for x in xs) / (len(xs) - 1))
    half = z * sd / math.sqrt(len(xs))
    return mu - half, mu + half


def ratio_ci(k1: int, n1: int, k2: int, n2: int, z: float = 1.96) -> tuple[float, float] | None:
    """95% Katz log relative-risk CI for (k1/n1) / (k2/n2)."""
    if min(k1, k2, n1, n2) <= 0:
        return None
    p1, p2 = k1 / n1, k2 / n2
    se = math.sqrt(max(0.0, (1.0 - p1) / k1 + (1.0 - p2) / k2))
    log_rr = math.log(p1 / p2)
    return math.exp(log_rr - z * se), math.exp(log_rr + z * se)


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


def opponent_would_resign(g: dict, own_moves: list[dict]) -> bool:
    """W4: would the opponent have triggered S1's resign rule (judge win% <= 3 for 2 moves in a row, ply >= 12,
    no forced mate on the board)? Uses `opp_moves` when graded with best_cp, else Moodfish's `-played_cp`."""
    opp_moves = sorted(g.get("opp_moves") or [], key=lambda m: m.get("ply", 0))
    if opp_moves and any(m.get("best_cp") is not None for m in opp_moves):
        streak = 0
        for om in opp_moves:
            cp = om.get("best_cp")
            if cp is None:
                continue
            wp = win_pct(cp)
            streak = streak + 1 if wp is not None and wp <= 3.0 else 0
            if streak >= 2 and (om.get("ply") or 0) >= 12 and not om.get("is_mate"):
                return True
        return False

    # Fallback for older runs whose opp_moves did not record best_cp / is_mate.
    streak = 0
    for m in sorted(own_moves, key=lambda r: r.get("ply", 0)):
        if m.get("played_cp") is None:
            continue
        opp_mate = bool(m.get("mate_kept") or m.get("allows_mate"))
        wp = 0.0 if m.get("mate_kept") else (100.0 if m.get("allows_mate") else win_pct(-m["played_cp"]))
        streak = streak + 1 if wp is not None and wp <= 3.0 else 0
        if streak >= 2 and (m.get("ply", 0) + 1) >= 12 and not opp_mate:
            return True
    return False


def compute(games: list[dict], moves_by_game: dict[int, list[dict]], themes: tuple[str, ...] = THEMES) -> dict:
    """`games` are finished-game summaries (index, result, termination, opp_kind); `moves_by_game` maps a game's index
    to its graded own moves, in order."""
    done = [g for g in games if g.get("result") in ("win", "draw", "loss")]
    n = len(done)
    losses = [g for g in done if g["result"] == "loss"]
    resigned = [g for g in losses if g.get("termination") == "resignation"]
    time_losses = [g for g in losses if g.get("termination") == "time forfeit"]
    losses_not_time = [g for g in losses if g.get("termination") != "time forfeit"]
    draws = [g for g in done if g["result"] == "draw"]
    repetition = [g for g in draws if "repetition" in str(g.get("termination", ""))]
    tails = [hopeless_tail(moves_by_game.get(g["index"], [])) for g in losses]
    tails_resigned = [hopeless_tail(moves_by_game.get(g["index"], [])) for g in resigned]
    tails_mated = [hopeless_tail(moves_by_game.get(g["index"], [])) for g in losses if g.get("termination") == "checkmate"]
    own = [m for g in done for m in moves_by_game.get(g["index"], [])]
    misclicks = [m for m in own if m.get("kind") == "misclick"]

    maia_games = [g for g in done if g.get("opp_kind") == "maia"]
    maia_draws = [g for g in maia_games if g["result"] == "draw"]
    maia_opp_resign_draws = [g for g in maia_draws if opponent_would_resign(g, moves_by_game.get(g["index"], []))]
    maia_opp_resign_all = [g for g in maia_games if opponent_would_resign(g, moves_by_game.get(g["index"], []))]
    maia_draws_adj = len(maia_draws) - 0.85 * len(maia_opp_resign_draws)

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
    resign_10pct = sum(1 for wp in resign_evals if wp is not None and wp >= 10.0)
    return {
        "games": n, "losses": len(losses), "resigned": len(resigned),
        "losses_not_time": len(losses_not_time), "time_losses": len(time_losses),
        "resign_share": len(resigned) / len(losses) if losses else None,
        "resign_share_not_time": len(resigned) / len(losses_not_time) if losses_not_time else None,
        "time_loss_share": len(time_losses) / len(losses) if losses else None,
        "hopeless_moves_mean": _mean(tails), "hopeless_moves_resigned_mean": _mean(tails_resigned),
        "hopeless_moves_mated_mean": _mean(tails_mated),
        "resign_evals": len(resign_evals), "resign_10pct_count": resign_10pct,
        "resign_10pct_share": (resign_10pct / len(resign_evals)) if resign_evals else None,
        "resign_judge_win_pct_max": max(resign_evals) if resign_evals else None,
        "resign_judge_win_pct_mean": _mean(resign_evals),
        "draw_share": len(draws) / n if n else None, "repetition_share": len(repetition) / n if n else None,
        "draws": len(draws), "repetitions": len(repetition),
        "maia_games": len(maia_games), "maia_draws": len(maia_draws),
        "maia_opp_resign_games": len(maia_opp_resign_all),
        "maia_opp_resign_draws": len(maia_opp_resign_draws),
        "maia_draws_adj": maia_draws_adj if maia_games else None,
        "maia_draw_share": (len(maia_draws) / len(maia_games)) if maia_games else None,
        "maia_draw_share_adj": (maia_draws_adj / len(maia_games)) if maia_games else None,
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
