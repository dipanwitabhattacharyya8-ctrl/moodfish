"""Turns raw games into numbers and pass / warn / fail checks.

Every threshold lives in TARGETS so it can be shown next to the check and changed
in one place. Statuses: pass, warn, fail, na (not enough data to judge).
"""

from __future__ import annotations

import math
import statistics
from collections import Counter

import chess

from moodfish.book import Book
from moodfish.config import resolve_path

PHASES = ("opening", "middlegame", "endgame")
# Moves where the engine really had a choice. Book moves, forced moves and
# forced-mate conversions are lossless by construction, so they would flatter every average.
JUDGED = {"normal", "fallback", "blunder"}

TARGETS = {
    "share_tolerance": 0.10,        # brief section 8: within 10 percentage points
    "endgame_blunder_pass": 0.05,   # share of all blunders that happen in the endgame
    "endgame_blunder_warn": 0.15,
    "short_dirty_warn": 0.35,       # share of blunder-planning games that never blundered
    "strength_band": 300,           # Elo from the config's typical level
    "min_phase_moves": 60,          # judged moves needed per phase to compare accuracy
    "min_tilt_moves": 15,
    "tilt_extra_cp": 10,            # tilting moves should lose at least this much more
    "unique_game_share": 0.95,
    "tilt_len": (3, 6),
    "unplanned_pass": 0.005,        # my own check: share of ordinary moves losing min_loss_cp or more
    "unplanned_warn": 0.02,
    "form_r": 0.3,                  # correlation between form roll and per-game loss
    "phase_min_blunders": 20,       # fewer blunders than this: a phase share is mostly luck
    "session_within_r": 0.2,        # C18: form correlation between neighbouring games of a session, above this
    "session_across_r": 0.05,       # C18: ...and across session boundaries, below this
    "autocorr_r": 0.1,              # C18: blunder timing and opening choice, below this
    "autocorr_games": 100,          # C18: "across 100 games"
    "min_pairs": 20,                # fewest pairs before any correlation is judged
    "min_mate_positions": 20,
    "mate_unseen_share": 0.02,      # my own line: misses because the quick search saw no mate
}

# D7: everything else is reported as not yet built, so a clean report never implies it was tested.
LATER = "not yet built - milestone 3.5 or later"
NOT_BUILT = [
    ("Seed sweep (C18, C7)", "needs C7's tolerance and list of metrics", LATER),
    ("Config consistency (C18, C8)", "needs C8's list of contradictions", LATER),
    ("Rating trajectory (C18)", "the account rating and IPR are not defined yet", LATER),
    ("Outcome realism: resigns, draws, forfeits (C18, C3)", "the engine does not resign, offer draws or run out of time yet", LATER),
    ("Profile contamination filter (C18, C4)", "needs the game corpus", LATER),
    ("Rating blend on unfamiliar positions (C18, C5, A6)", "needs the novelty score", LATER),
    ("Log-normal think time (C18, C6, A4)", "there is no think-time model yet", LATER),
    ("Reference-detector agreement (C18, C1, C11)", "there is no reference detector", LATER),
    ("Repertoire, regime change, clock, time pressure, long-think, candidate set, novelty (A11)",
     "needs the repertoire, clock, timing, novelty and candidate-set modules", LATER),
    ("Fatigue, warm-up and break effects on play (A16)", "not in D7's list for this milestone", LATER),
    ("Think-time autocorrelation (A15)", "there is no think-time model yet", LATER),
    ("Opponents at human ratings (Maia)", "needs the Maia sidecar", "not yet built - milestone 2"),
]


def pl(n: int, word: str) -> str:
    """'1 blunder', '2 blunders'."""
    return f"{n} {word}" + ("" if n == 1 else "s")


def pawns(cp: float, sign: bool = True) -> str:
    return f"{cp / 100:+.1f}" if sign else f"{cp / 100:.1f}"


def chk(cid, title, status, headline, details=None, criterion="", fix=None, data=None) -> dict:
    return {"id": cid, "title": title, "status": status, "headline": headline,
            "details": details or [], "criterion": criterion, "fix": fix, "data": data or {}}


# ---------------------------------------------------------------- correlations

def pearson(pairs: list[tuple[float, float]]) -> float | None:
    """Correlation of (x, y) pairs; None when there are too few or one side never changes."""
    if len(pairs) < 3:
        return None
    xs, ys = [p[0] for p in pairs], [p[1] for p in pairs]
    if len(set(xs)) < 2 or len(set(ys)) < 2:
        return None
    return statistics.correlation(xs, ys)


def lagged(series: list, lag: int) -> list[tuple]:
    return list(zip(series[:-lag], series[lag:]))


def categorical_autocorr(series: list, lag: int = 1) -> float | None:
    """Lag correlation for choices (A note 4): each category as a yes/no series, covariances pooled.
    None (shown as N/A) when the choice never changes."""
    pairs = lagged(series, lag)
    if len(pairs) < 3:
        return None
    freq = {c: n / len(series) for c, n in Counter(series).items()}
    var = sum(p * (1 - p) for p in freq.values())
    if var <= 0:
        return None
    cov = sum(sum(((a == c) - p) * ((b == c) - p) for a, b in pairs) / len(pairs) for c, p in freq.items())
    return cov / var


def near_zero(r: float | None, n: int, limit: float) -> str:
    """Judge a correlation that should be zero, without pretending small samples can prove it.
    pass: below the limit. na: above it but within what chance gives for n pairs.
    warn / fail: more than 2 / 3 times the chance spread (1/sqrt(n))."""
    if r is None or n < TARGETS["min_pairs"]:
        return "na"
    if abs(r) < limit:
        return "pass"
    spread = 1 / math.sqrt(n)
    return "na" if abs(r) < 2 * spread else "warn" if abs(r) < 3 * spread else "fail"


def worst(statuses: list[str]) -> str:
    order = ("fail", "warn", "na", "pass")
    return min(statuses, key=order.index) if statuses else "na"


def _r(r: float | None) -> str:
    return "N/A" if r is None else f"{r:+.2f}"


def session_checks(ok_games: list[dict]) -> tuple[list[dict], dict]:
    T = TARGETS
    games = sorted((g for g in ok_games if g.get("session")), key=lambda g: g["index"])
    crit_in = (f"C18: the form of neighbouring games inside a session correlates above r = {T['session_within_r']} "
               f"(needs {T['min_pairs']}+ pairs).")
    crit_out = (f"C18 (and A16): across session boundaries |r| stays below {T['session_across_r']}. A result above that "
                "but within chance for the sample size is reported as not enough data.")
    if not games:
        why = "This version of the engine has no sessions (Addendum A16 was not built yet), so there is nothing to measure."
        return ([chk("session_in", "Games within a session go together", "na", why, criterion=crit_in),
                 chk("session_out", "Separate sessions are independent", "na", why, criterion=crit_out)], {})

    by_session: dict[int, list[dict]] = {}
    for g in games:
        by_session.setdefault(g["session"]["session_index"], []).append(g)
    order = [sorted(by_session[k], key=lambda g: g["session"]["game_in_session"]) for k in sorted(by_session)]
    form = lambda g: g["session"]["form_elo"]
    mean = lambda xs: sum(xs) / len(xs)

    within = [(form(a), form(b)) for sess in order for a, b in lagged(sess, 1)] if order else []
    r_in = pearson(within)
    # The same pairs on play itself: average loss, minus the typical loss against that opponent and colour.
    level: dict[tuple, list[float]] = {}
    for g in games:
        if g.get("avg_loss") is not None:
            level.setdefault((g["opp_elo"], g["color"]), []).append(g["avg_loss"])
    rel = lambda g: g["avg_loss"] - mean(level[(g["opp_elo"], g["color"])])
    acc_pairs = [(rel(a), rel(b)) for sess in order for a, b in lagged(sess, 1)
                 if a.get("avg_loss") is not None and b.get("avg_loss") is not None]
    r_acc = pearson(acc_pairs)

    limit = T["session_within_r"]
    if r_in is None or len(within) < T["min_pairs"]:
        st_in = "na"
    elif r_in > limit:
        st_in = "pass"
    else:
        st_in = "warn" if r_in + 2 / math.sqrt(len(within)) > limit else "fail"
    head_in = (f"{len(games)} games in {len(order)} sessions. Neighbouring games in a session have form correlation r = {_r(r_in)} "
               f"over {len(within)} pairs (target above {limit}).")
    c_in = chk("session_in", "Games within a session go together", st_in, head_in,
               [f"In actual play (average loss per game, adjusted for opponent) the same pairs give r = {_r(r_acc)}. "
                "The form number is shared by design; whether it shows in the moves is a different matter, "
                "and with the stand-in for Maia it barely does.",
                f"Sessions in this run held {min(len(x) for x in order)} to {max(len(x) for x in order)} games; "
                f"{sum(1 for g in games if g['session'].get('after_break'))} games followed a break."],
               crit_in, fix="Check how session form is carried from game to game." if st_in in ("warn", "fail") else None)

    boundary = [(form(a[-1]), form(b[0])) for a, b in lagged(order, 1)]
    means = lagged([mean([form(g) for g in sess]) for sess in order], 1)
    r_b, r_m = pearson(boundary), pearson(means)
    st_out = worst([near_zero(r_b, len(boundary), T["session_across_r"]), near_zero(r_m, len(means), T["session_across_r"])])
    losses = [mean([g["avg_loss"] for g in sess if g.get("avg_loss") is not None] or [0.0]) for sess in order]
    blunders = [sum(g["blunders"] for g in sess) / len(sess) for sess in order]
    head_out = (f"Last game of one session vs first game of the next: r = {_r(r_b)}; consecutive sessions' average form: "
                f"r = {_r(r_m)} ({len(boundary)} pairs; target within +/-{T['session_across_r']}).")
    if len(boundary) < T["min_pairs"]:
        head_out += f" Too few sessions to judge: need at least {T['min_pairs']} pairs."
    elif st_out == "na":
        head_out += (f" That is within chance for so few sessions (about +/-{2 / math.sqrt(len(boundary)):.2f}), "
                     "and proving the target would take well over a thousand sessions.")
    c_out = chk("session_out", "Separate sessions are independent", st_out, head_out,
                [f"Same consecutive-session comparison for average loss: r = {_r(pearson(lagged(losses, 1)))}; "
                 f"for blunders per game: r = {_r(pearson(lagged(blunders, 1)))}.",
                 "Each session draws its form from its own seed, so independence also follows from how it is built."],
                crit_out, fix="Check that sessions do not share seeds or fatigue." if st_out in ("warn", "fail") else None)
    return [c_in, c_out], {"sessions": len(order), "within_r": r_in, "within_pairs": len(within), "within_accuracy_r": r_acc,
                           "boundary_r": r_b, "means_r": r_m, "across_pairs": len(boundary)}


def autocorr_check(ok_games: list[dict]) -> tuple[dict, dict]:
    T = TARGETS
    games = sorted(ok_games, key=lambda g: g["index"])
    had = [1 if g["blunders"] else 0 for g in games]
    first = [next(m["number"] for m in g["moves"] if m["kind"] == "blunder") for g in games if g["blunders"]]
    openings = [g["moves"][0]["uci"] for g in games if g["color"] == "white" and g["moves"]]
    rows = []
    for name, series, fn in (("whether a game has a blunder", had, lambda s, k: pearson(lagged(s, k))),
                             ("the move of the first blunder", first, lambda s, k: pearson(lagged(s, k))),
                             ("the first move as White", openings, categorical_autocorr)):
        r1 = fn(series, 1) if len(series) > 1 else None
        r2 = fn(series, 2) if len(series) > 2 else None
        n = max(len(series) - 1, 0)
        constant = len(series) > 2 and len(set(series)) == 1
        rows.append({"name": name, "r1": r1, "r2": r2, "pairs": n, "constant": constant,
                     "status": None if constant else near_zero(r1, n, T["autocorr_r"])})
    judged = [x["status"] for x in rows if x["status"] is not None]
    st = worst(judged)
    if len(games) < T["autocorr_games"] and st == "pass":
        st = "na"
    parts = "; ".join(f"{x['name']}: " + ("N/A (never changes)" if x["constant"] else f"r = {_r(x['r1'])} over {x['pairs']} pairs")
                      for x in rows)
    head = f"From one game to the next: {parts}. Target: within +/-{T['autocorr_r']}."
    if len(games) < T["autocorr_games"]:
        head += f" C18 asks for {T['autocorr_games']} games; this run has {len(games)}."
    elif st == "na":
        head += " Anything above the target here is within chance for the number of pairs, so it cannot be settled yet."
    return (chk("autocorr", "No pattern from game to game (blunder timing, openings)", st, head,
                [f"Two games apart (lag 2): " + "; ".join(f"{x['name']} r = {_r(x['r2'])}" for x in rows) + "."],
                f"C18: |lag-1 r| below {T['autocorr_r']} on blunder timing and opening choice across {T['autocorr_games']} games. "
                "Above it but within chance for the sample size = not enough data; beyond 2x / 3x chance = warn / fail.",
                fix="Check that every game draws from its own random streams (A15)." if st in ("warn", "fail") else None),
            {"series": rows})


def mate_check(ok_games: list[dict], moves: list[dict], blunder_moves: list[dict]) -> tuple[dict, dict]:
    T = TARGETS
    spots = [m for m in moves if m.get("mate_pos")]
    misses = [m for m in spots if not m.get("mate_kept")]
    deliberate = [m for m in misses if m["kind"] == "blunder"]
    unseen = [m for m in misses if m["kind"] != "blunder" and not m.get("saw_mate")]
    seen = [m for m in misses if m["kind"] != "blunder" and m.get("saw_mate")]
    decisions = [m for m in moves if m["kind"] in JUDGED | {"mate"}]
    rate = len(blunder_moves) / len(decisions) if decisions else 0.0
    data = {"positions": len(spots), "misses": len(misses), "deliberate": len(deliberate), "unseen": len(unseen),
            "seen_not_played": len(seen), "miss_rate": len(misses) / len(spots) if spots else None, "blunder_rate": rate}
    if len(spots) < T["min_mate_positions"]:
        st, head = "na", f"Only {len(spots)} moves had a forced checkmate on offer; need {T['min_mate_positions']} to judge."
    else:
        st = "fail" if seen else "warn" if len(unseen) / len(spots) > T["mate_unseen_share"] else "pass"
        head = (f"A forced checkmate was on offer on {len(spots):,} moves and Moodfish let it slip on {len(misses)} "
                f"({len(misses) / len(spots):.1%}): {len(deliberate)} through deliberate blunders, {len(unseen)} because its own quick "
                f"search did not see the mate, {len(seen)} although it saw it. For comparison, {rate:.1%} of all its decisions were blunders.")
    fix = None
    if seen:
        fix = "Moodfish saw a mate and played something else without it being a planned blunder: that is a bug in the mate step."
    elif st == "warn":
        fix = ("The extra misses come from searches too short to find the mate at this test speed (0.25 s a move). A run with --movetime 1 "
               "would confirm it. D4 leaves calibrating the miss rate until M9's find-mate probability is defined.")
    return (chk("mates", "Missed forced checkmates", st, head,
                ["Measured with the judge Stockfish. A 'miss' means the move played no longer forces mate; "
                 "playing a mate Moodfish had found itself counts as kept."],
                f"D4: misses should happen only through blunders, so the miss rate is roughly the blunder rate. Fail if a seen mate was "
                f"dropped without a blunder; warn if more than {T['mate_unseen_share']:.0%} are missed for lack of search (my own line).",
                fix), data)


# ---------------------------------------------------------------- strength

def _expected(r: float, opps: list[float]) -> float:
    return sum(1 / (1 + 10 ** ((o - r) / 400)) for o in opps)


def _solve(target: float, opps: list[float]) -> float:
    lo, hi = -1000.0, 5000.0
    for _ in range(80):
        mid = (lo + hi) / 2
        if _expected(mid, opps) < target:
            lo = mid
        else:
            hi = mid
    return (lo + hi) / 2


def estimate_strength(results: list[tuple[int, float]]) -> dict | None:
    """Elo (on Stockfish's UCI_Elo scale) that best explains the scores, with a 95% range."""
    if not results:
        return None
    opps = [float(o) for o, _ in results]
    n, s = len(results), sum(sc for _, sc in results)
    if s >= n - 1e-9:
        return {"kind": "at_least", "est": None, "lo": _solve(max(n - 3, 0.5), opps), "hi": None, "n": n, "score": s}
    if s <= 1e-9:
        return {"kind": "at_most", "est": None, "lo": None, "hi": _solve(min(3.0, n - 0.5), opps), "n": n, "score": s}
    est = _solve(s, opps)
    var = sum(p * (1 - p) for p in (1 / (1 + 10 ** ((o - est) / 400)) for o in opps))
    half = 1.96 * math.sqrt(var)
    return {"kind": "range", "est": est, "lo": _solve(max(s - half, 0.25), opps),
            "hi": _solve(min(s + half, n - 0.25), opps), "n": n, "score": s}


def strength_text(e: dict) -> str:
    if e["kind"] == "at_least":
        return f"at least {e['lo']:.0f}"
    if e["kind"] == "at_most":
        return f"at most {e['hi']:.0f}"
    return f"about {e['est']:.0f} (95% range {e['lo']:.0f} to {e['hi']:.0f})"


# ---------------------------------------------------------------- helpers

BLUNDER_FIX = ("A blunder needs both a lucky per-move roll and a suitable move, and D4 says a missed chance is not made up later, "
               "so many games that planned a blunder never make one. At tuning (milestone 5): raise blunders.chance_per_move, "
               "or loosen the glance settings so more positions offer a suitable move.")


def share_status(observed: float, target: float, n: int) -> str:
    diff = abs(observed - target)
    if diff <= TARGETS["share_tolerance"]:
        return "pass"
    se = math.sqrt(max(target * (1 - target), 1e-9) / max(n, 1))
    return "warn" if diff <= 2 * se else "fail"


def _mean(xs):
    return sum(xs) / len(xs) if xs else None


def _phase_stats(moves: list[dict], skip_blunders: bool = False) -> dict:
    out = {}
    for ph in PHASES:
        losses = [m["loss"] for m in moves
                  if m["phase"] == ph and m["kind"] in JUDGED and not (skip_blunders and m["kind"] == "blunder")]
        out[ph] = {"n": len(losses), "mean": _mean(losses),
                   "median": statistics.median(losses) if losses else None,
                   "big": sum(1 for x in losses if x >= 100)}
    return out


def tilt_lengths(game_moves: list[dict]) -> list[tuple[int, bool]]:
    """For each blunder: how many moves tilted afterwards, and whether that run cannot be judged
    (cut short by the game ending or another blunder, or its length is not visible).

    Forced and book moves record no tilt value although they use up a tilt move, so they count
    when tilted moves follow them. When the tilt ends right after them, the length is unknown."""
    out = []
    for i, m in enumerate(game_moves):
        if m["kind"] != "blunder":
            continue
        run, unrecorded, cut = 0, 0, False
        for nxt in game_moves[i + 1:]:
            if nxt["kind"] in ("only", "book"):
                unrecorded += 1
            elif nxt["tilt"] and nxt["tilt"] > 0:
                if nxt["kind"] == "blunder":
                    cut = True
                    break
                run += unrecorded + 1
                unrecorded = 0
            else:
                cut = unrecorded > 0 and run < TARGETS["tilt_len"][0]
                break
        else:
            cut = True  # the game ended while still tilted
        out.append((run, cut))
    return out


# ---------------------------------------------------------------- the analysis

def analyse(games: list[dict], cfg: dict, meta: dict) -> dict:
    ok_games = [g for g in games if g.get("result") in ("win", "draw", "loss")]
    all_moves = [dict(m, game=g["index"]) for g in games for m in g["moves"]]
    n = len(ok_games)
    bl = cfg["blunders"]
    clean_target = bl["clean_game_chance"]

    for g in games:
        judged = [m["loss"] for m in g["moves"] if m["kind"] in JUDGED]
        g["avg_loss"] = _mean(judged)
        g["blunders"] = sum(1 for m in g["moves"] if m["kind"] == "blunder")
        g["book_moves"] = sum(1 for m in g["moves"] if m["kind"] == "book")

    # ---- results by opponent level
    levels = sorted({g["opp_elo"] for g in games})
    by_level = []
    for lv in levels:
        gs = [g for g in ok_games if g["opp_elo"] == lv]
        w, d, l = (sum(1 for g in gs if g["result"] == r) for r in ("win", "draw", "loss"))
        by_level.append({"opp_elo": lv, "n": len(gs), "win": w, "draw": d, "loss": l,
                         "score": (w + d / 2) / len(gs) if gs else None})
    strength = estimate_strength([(g["opp_elo"], {"win": 1.0, "draw": 0.5, "loss": 0.0}[g["result"]]) for g in ok_games])

    # ---- blunders
    blunder_moves = [m for m in all_moves if m["kind"] == "blunder"]
    dirty = [g for g in ok_games if (g.get("budget") or 0) > 0]
    rolled_clean = sum(1 for g in ok_games if (g.get("budget") or 0) == 0)
    observed_clean = sum(1 for g in ok_games if g["blunders"] == 0)
    exceeded = [g for g in ok_games if g["blunders"] > bl["max"]]
    short = [g for g in dirty if g["blunders"] < bl["min"]]
    rolled_dist = Counter(g.get("budget") or 0 for g in ok_games)
    played_dist = Counter(g["blunders"] for g in ok_games)
    blunder_phase = Counter(m["phase"] for m in blunder_moves)

    phase_all = _phase_stats(all_moves)
    phase_clean = _phase_stats(all_moves, skip_blunders=True)

    # ---- tilt
    non_blunder = [m for m in all_moves if m["kind"] in JUDGED and m["kind"] != "blunder"]
    tilt_rows = [m for m in non_blunder if m["tilt"] > 0]
    base_rows = [m for m in non_blunder if m["tilt"] == 0]
    base_by_phase = {ph: _mean([m["loss"] for m in base_rows if m["phase"] == ph]) for ph in PHASES}
    tilt_mean = _mean([m["loss"] for m in tilt_rows])
    expected_cp = None
    if tilt_rows:
        parts = [base_by_phase.get(m["phase"]) for m in tilt_rows]
        parts = [p for p in parts if p is not None]
        expected_cp = _mean(parts)
    runs = [r for g in ok_games for r in tilt_lengths(g["moves"])]
    bad_runs = [r for r, cut in runs if not cut and not (TARGETS["tilt_len"][0] <= r <= TARGETS["tilt_len"][1])]

    # ---- book
    book_rows = [m for m in all_moves if m["kind"] == "book"]
    book_problem = 0
    try:
        bcfg = cfg["book"]
        book = Book.load(resolve_path(cfg, bcfg["path"]), bcfg["max_ply"], bcfg["min_games"])
        for m in book_rows:
            board = chess.Board(m["fen"])
            if chess.Move.from_uci(m["uci"]) not in {mv for mv, _ in book.moves(board)}:
                book_problem += 1
    except (OSError, ValueError, KeyError):
        book = None
    games_with_book = sum(1 for g in ok_games if g["book_moves"] > 0)

    # ---- variety
    sequences = [tuple(m["uci"] for m in g["moves"]) for g in ok_games]
    unique_games = len(set(sequences))
    openings = Counter(tuple(m["uci"] for m in g["moves"][:3]) + (g["color"],) for g in ok_games)
    forms = [g["form_elo"] for g in ok_games if g.get("form_elo") is not None]
    game_losses = [g["avg_loss"] for g in ok_games if g["avg_loss"] is not None]

    metrics = {
        "games": len(games), "completed": n, "levels": by_level, "strength": strength,
        "plies_avg": _mean([g["plies"] for g in ok_games]),
        "rolled_clean": rolled_clean, "observed_clean": observed_clean,
        "rolled_dist": dict(rolled_dist), "played_dist": dict(played_dist),
        "blunders_total": len(blunder_moves), "blunders_per_game": len(blunder_moves) / n if n else None,
        "blunder_phase": {ph: blunder_phase.get(ph, 0) for ph in PHASES},
        "phase_all": phase_all, "phase_clean": phase_clean,
        "tilt": {"n": len(tilt_rows), "mean": tilt_mean, "baseline": expected_cp, "runs": len(runs)},
        "book": {"moves": len(book_rows), "games": games_with_book, "bad": book_problem},
        "variety": {"unique_games": unique_games, "openings": len(openings),
                    "form_min": min(forms) if forms else None, "form_max": max(forms) if forms else None,
                    "form_sd": statistics.pstdev(forms) if len(forms) > 1 else None,
                    "game_loss_min": min(game_losses) if game_losses else None,
                    "game_loss_max": max(game_losses) if game_losses else None},
        "errors": sum(len(g["errors"]) for g in games),
        "slow_moves": sum(g["slow_moves"] for g in games),
        "max_move_s": max((g["max_move_s"] for g in games), default=0.0),
    }

    # ================================================================ checks
    checks = []
    T = TARGETS

    # 1. unit tests
    t = meta.get("tests")
    if t is None:
        checks.append(chk("tests", "Unit tests", "na", "The unit tests were skipped for this run.",
                          criterion="Pass if the whole pytest suite passes."))
    else:
        checks.append(chk("tests", "Unit tests", "pass" if t["ok"] else "fail",
                          f"The project's own test suite {'passed' if t['ok'] else 'FAILED'}: {t['summary']}.",
                          criterion="Pass if the whole pytest suite passes.",
                          fix=None if t["ok"] else "Fix the failing tests before trusting anything else in this report."))

    # 2. errors
    err_games = [g for g in games if g["errors"]]
    errors_flat = [f"Game {g['index']}: {e}" for g in err_games for e in g["errors"]][:8]
    if err_games:
        st, head = "fail", f"{len(err_games)} of {len(games)} games hit a problem (crash, illegal move, engine error or missing log)."
    elif metrics["slow_moves"]:
        st, head = "warn", f"No crashes or illegal moves, but {metrics['slow_moves']} moves took much longer than the time given."
    else:
        st, head = "pass", f"No crashes, illegal moves, timeouts or error messages in {len(games)} games."
    checks.append(chk("errors", "Errors, crashes and timeouts", st, head,
                      errors_flat + [f"Slowest single move: {metrics['max_move_s']:.2f} s (time given: {meta['movetime']} s)."],
                      "Pass if there are no errors, illegal moves or crashes. Warn if any move took more than 3x its time plus 1 s.",
                      fix="Look at the errors listed; each one names the game and the move." if err_games else None))

    # 3. strength
    base = cfg["maia"]["base_elo"]
    centre = base + cfg["strength"]["ramp"]["middlegame"]
    if strength is None:
        checks.append(chk("strength", "Estimated strength", "na", "No finished games, so no estimate."))
    else:
        txt = strength_text(strength)
        lv_text = "; ".join(f"vs Stockfish {x['opp_elo']}: {x['win']} won, {x['draw']} drawn, {x['loss']} lost" for x in by_level)
        if strength["kind"] == "at_least":
            far = strength["lo"] > centre + T["strength_band"]
        elif strength["kind"] == "at_most":
            far = strength["hi"] < centre - T["strength_band"]
        else:
            far = abs(strength["est"] - centre) > T["strength_band"]
        one_sided = strength["kind"] != "range"
        st = "warn" if far else "na" if one_sided else "pass"
        direction = "stronger" if (strength["kind"] == "at_least" or (strength["est"] or 0) > centre) else "weaker"
        head = (f"Moodfish plays at {txt} on Stockfish's own rating scale. "
                + (f"That is much {direction} than the {centre:.0f} the config aims for." if far
                   else f"With results this one-sided it cannot be compared with the {centre:.0f} the config aims for." if one_sided
                   else f"That is close to the {centre:.0f} the config aims for."))
        checks.append(chk("strength", "Estimated strength", st, head,
                          [lv_text, "Stockfish's rating scale is not the same as human ratings (the brief warns about this), so treat the number as a rough guide until Maia is in."],
                          f"Aim: base_elo {base} + middlegame ramp {cfg['strength']['ramp']['middlegame']} = {centre}. Pass if within +/-{T['strength_band']}; otherwise warn (never fail: the scale is not human).",
                          fix="Expected at this stage: the stand-in for Maia is Stockfish's own top moves, so it plays far too well. Maia (milestone 2) and tuning against this report (milestone 5) bring it to the target." if far else None,
                          data=strength))

    # 4. dice
    rolled_share = rolled_clean / n if n else 0
    st = share_status(rolled_share, clean_target, n) if n else "na"
    checks.append(chk("dice", "Per-game blunder dice", st,
                      f"{rolled_clean} of {n} games ({rolled_share:.0%}) rolled \"no blunders planned\"; the config asks for {clean_target:.0%}.",
                      [f"Blunders planned per game: " + ", ".join(f"{pl(k, 'blunder')}: {pl(v, 'game')}" for k, v in sorted(rolled_dist.items()))],
                      f"Pass if within {T['share_tolerance']:.0%} points of clean_game_chance; warn if outside that but within what luck explains for {n} games; fail otherwise.",
                      fix="Check how Mood.roll draws the blunder budget." if st == "fail" else None))

    # 5. blunder-free games, as played
    obs_share = observed_clean / n if n else 0
    st = share_status(obs_share, clean_target, n) if n else "na"
    head = (f"{observed_clean} of {n} games ({obs_share:.0%}) were actually blunder-free; the config asks for {clean_target:.0%}.")
    fix5 = None
    if st != "pass":
        fix5 = BLUNDER_FIX
    checks.append(chk("clean", "Blunder-free games (as played)", st, head,
                      [f"{len(dirty) - len(short)} of {len(dirty)} games that planned blunders really made at least {bl['min']}."] if dirty else [],
                      "Brief section 8: the share of blunder-free games is within 10 percentage points of clean_game_chance (judged with luck allowed for small batches).",
                      fix=fix5))

    # 6. blunder counts
    if not n:
        st, head = "na", "No finished games."
    elif exceeded:
        st = "fail"
        head = f"{len(exceeded)} games made more than the maximum of {bl['max']} blunders."
    elif short:
        share = len(short) / len(dirty)
        st = "pass" if share == 0 else "warn" if share <= T["short_dirty_warn"] else "fail"
        head = (f"{len(short)} of {len(dirty)} games that planned blunders made fewer than the minimum of {bl['min']} "
                f"(the plan went unspent); none made too many.")
    else:
        st, head = "pass", f"Every game stayed between {bl['min']} and {bl['max']} blunders when it planned any (none went over)."
    checks.append(chk("counts", "Blunders per game", st, head,
                      [f"Blunders played per game: " + ", ".join(f"{pl(k, 'blunder')}: {pl(v, 'game')}" for k, v in sorted(played_dist.items())),
                       f"Total {len(blunder_moves)} blunders in {n} games ({len(blunder_moves) / n:.2f} per game)." if n else ""],
                      f"Brief section 8: games that plan blunders play between min ({bl['min']}) and max ({bl['max']}). Fail if any game goes over max; warn if up to {T['short_dirty_warn']:.0%} of planned games under-deliver; fail beyond that.",
                      fix=BLUNDER_FIX if short else None))

    # 7. phase of blunders
    total_b = len(blunder_moves)
    if not total_b:
        st, head = "na", "No blunders were played, so there is nothing to place in a phase."
    else:
        eg = blunder_phase.get("endgame", 0) / total_b
        st = "pass" if eg <= T["endgame_blunder_pass"] else "warn" if eg <= T["endgame_blunder_warn"] else "fail"
        head = (f"{blunder_phase.get('endgame', 0)} of {total_b} blunders ({eg:.0%}) came in the endgame; "
                f"{blunder_phase.get('middlegame', 0)} in the middlegame and {blunder_phase.get('opening', 0)} in the opening.")
    phase_fix = None
    if st in ("warn", "fail"):
        if total_b < T["phase_min_blunders"]:
            phase_fix = (f"Only {total_b} blunders so far, which is too few to be sure; the config deliberately allows a few endgame blunders "
                         f"(weight {bl['phase_weight']['endgame']}). Re-run with --games 200 before touching blunders.phase_weight.endgame.")
        else:
            phase_fix = "Lower blunders.phase_weight.endgame."
    checks.append(chk("phase", "Where the blunders happen", st, head,
                      criterion=f"Brief section 8: almost no endgame blunders. Pass if at most {T['endgame_blunder_pass']:.0%} of blunders are in the endgame, warn up to {T['endgame_blunder_warn']:.0%}.",
                      fix=phase_fix))

    # 8. accuracy by phase
    mg, eg_s = phase_all["middlegame"], phase_all["endgame"]
    if mg["n"] < T["min_phase_moves"] or eg_s["n"] < T["min_phase_moves"]:
        st = "na"
        head = (f"Not enough moves to compare the phases (middlegame {mg['n']}, endgame {eg_s['n']}; need {T['min_phase_moves']} each).")
    else:
        better = eg_s["mean"] < mg["mean"]
        st = "pass" if better else "fail"
        head = (f"Average loss per move: opening {phase_all['opening']['mean'] or 0:.0f}, middlegame {mg['mean']:.0f}, endgame {eg_s['mean']:.0f} centipawns "
                f"(100 = one pawn). The endgame is {'the most accurate phase, as intended' if better else 'NOT more accurate than the middlegame'}.")
    checks.append(chk("accuracy", "Accuracy by phase (the endgame should be best)", st, head,
                      [f"{ph.capitalize()}: {phase_all[ph]['n']} moves, average loss {phase_all[ph]['mean'] or 0:.0f} cp, typical (median) {phase_all[ph]['median'] or 0:.0f} cp, {phase_all[ph]['big']} costing a pawn or more."
                       for ph in PHASES if phase_all[ph]["n"]]
                      + ["Measured by a separate Stockfish judge at a fixed depth; book moves, forced moves and forced-mate conversions are left out because they cannot lose anything."],
                      "Brief section 8: average loss per move is lower in the endgame than in the middlegame.",
                      fix="Tighten veto.max_loss_cp.endgame or raise the endgame Elo ramp." if st == "fail" else None))

    # 8b. unplanned big mistakes (not deliberate blunders, but the judge says they cost a lot)
    plain = [m for m in all_moves if m["kind"] in ("normal", "fallback")]
    oops = [m for m in plain if m["loss"] >= bl["min_loss_cp"]]
    oops_share = len(oops) / len(plain) if plain else 0
    metrics["unplanned"] = {"moves": len(oops), "of": len(plain), "share": oops_share,
                            "by_phase": dict(Counter(m["phase"] for m in oops)),
                            "games_lost_without_blunder": sum(1 for g in ok_games if g["result"] == "loss" and g["blunders"] == 0)}
    if not plain:
        st, head = "na", "No ordinary moves to judge."
    else:
        st = "pass" if oops_share <= T["unplanned_pass"] else "warn" if oops_share <= T["unplanned_warn"] else "fail"
        head = (f"{len(oops)} of {len(plain):,} ordinary moves ({oops_share:.1%}) lost {bl['min_loss_cp'] / 100:.1f} pawns or more even though they were not planned blunders. "
                + ("That is rare." if st == "pass" else "These are accidents on top of the planned blunders."))
    checks.append(chk("unplanned", "Unplanned big mistakes", st, head,
                      [f"By phase: " + ", ".join(f"{k} {v}" for k, v in sorted(Counter(m['phase'] for m in oops).items(), key=lambda kv: -kv[1]))] if oops else [],
                      f"Not in the brief: my own check. A normal move should stay within the veto window of the best move, so one that loses {bl['min_loss_cp']}+ cp is a disagreement between Moodfish's quick search and the judge. Pass at {T['unplanned_pass']:.1%} of moves or fewer, warn up to {T['unplanned_warn']:.0%}, fail above.",
                      fix=("Most likely cause: the test gives Moodfish only {0} s a move, so its own evaluation is shallow and the veto lets bad moves through. "
                           "Re-run with --movetime 1 to confirm. If it persists, deepen the search or tighten veto.max_loss_cp.").format(meta['movetime']) if st != "pass" else None))

    # 8c. does the form roll change how well it plays?
    pairs = [(g["form_elo"], _mean([m["loss"] for m in g["moves"] if m["kind"] in JUDGED and m["kind"] != "blunder"]))
             for g in ok_games if g.get("form_elo") is not None]
    pairs = [(f, a) for f, a in pairs if a is not None]
    r = None
    if len(pairs) >= 20 and len({f for f, _ in pairs}) > 1 and len({a for _, a in pairs}) > 1:
        r = statistics.correlation([f for f, _ in pairs], [a for _, a in pairs])
    metrics["form_r"] = r
    if r is None:
        st, head = "na", f"Only {len(pairs)} games, too few to see whether the form roll changes play (needs 20)."
    else:
        st = "pass" if r <= -T["form_r"] else "fail" if r >= T["form_r"] else "warn"
        head = (f"Across {len(pairs)} games the correlation between a game's form roll and its average loss is {r:+.2f} "
                f"(good form should mean less loss, so strongly negative). "
                + ("Form visibly changes how well it plays." if st == "pass" else "Form has little visible effect on play." if st == "warn" else "Good form is playing WORSE."))
    checks.append(chk("form", "Strength varies from game to game", st, head,
                      criterion=f"Brief section 1: strength varies per game. Pass if the correlation is {-T['form_r']:+.1f} or lower (20+ games); fail if it is {T['form_r']:+.1f} or higher.",
                      fix=("In this stand-in the Elo only nudges a probability temperature, so a form swing of some tens of Elo barely "
                           "changes which moves are picked. It becomes real once Maia supplies Elo-specific moves (milestone 2); "
                           "until then I would not tune it.") if st != "pass" else None))

    # 9. tilt
    tm = metrics["tilt"]
    if tm["n"] < T["min_tilt_moves"] or tm["baseline"] is None:
        st = "na"
        head = (f"Only {pl(tm['n'], 'move')} {'was' if tm['n'] == 1 else 'were'} played while tilted (after {pl(tm['runs'], 'blunder')}), "
                f"too few to measure the effect. Run more games (for example --games 200).")
    elif bad_runs:
        st = "fail"
        head = f"Tilt lasted the wrong number of moves after {len(bad_runs)} blunders (should be {T['tilt_len'][0]} to {T['tilt_len'][1]})."
    else:
        diff = tm["mean"] - tm["baseline"]
        st = "pass" if diff >= T["tilt_extra_cp"] else "warn"
        head = (f"While tilted, moves lost {tm['mean']:.0f} cp on average versus {tm['baseline']:.0f} cp for normal moves in the same phases "
                f"({diff:+.0f}). " + ("Tilt makes it play measurably worse." if st == "pass" else "No clear effect yet."))
    checks.append(chk("tilt", "Tilt after a blunder", st, head,
                      [f"{pl(tm['n'], 'tilted move')} after {pl(tm['runs'], 'blunder')}."],
                      f"Pass if tilted moves lose at least {T['tilt_extra_cp']} cp more than normal moves in the same phases (needs {T['min_tilt_moves']}+ tilted moves) and each tilt lasts {T['tilt_len'][0]}-{T['tilt_len'][1]} moves.",
                      fix=("Tilt now only lowers the rating (D4), and in this stand-in a 250 Elo drop merely raises a probability "
                           "temperature by about 20 cp, so the effect is small by construction. It becomes real once Maia supplies "
                           "Elo-specific moves (milestone 2). The only lever before then is tilt.elo_penalty; I would wait.") if st in ("warn", "fail") else None))

    # 10. book
    if book is None:
        st, head = "warn", "The opening book could not be loaded."
    elif metrics["book"]["bad"]:
        st, head = "fail", f"{metrics['book']['bad']} book moves are not in the book file."
    elif not book_rows:
        st, head = "warn", "No game used the opening book."
    else:
        st = "pass"
        head = (f"{metrics['book']['games']} of {n} games used the book ({metrics['book']['moves']} book moves, "
                f"{metrics['book']['moves'] / max(metrics['book']['games'], 1):.1f} per game), and every one of them is in the book file.")
    checks.append(chk("book", "Opening book use", st, head,
                      ["The book is a small hand-written placeholder (12 lines); the real 7-region book comes in milestone 3."],
                      "Brief section 8: book moves come only from the book. Fail if any does not; warn if the book is never used."))

    # 11. variety
    ug = unique_games / n if n else 0
    st = "na" if not n else "pass" if ug >= T["unique_game_share"] else "warn"
    head = (f"{unique_games} of {n} games were all different move-for-move; {len(openings)} different openings were played. "
            + (f"Each game's form roll ranged from {metrics['variety']['form_min']:+d} to {metrics['variety']['form_max']:+d} Elo." if forms else ""))
    checks.append(chk("variety", "Variety between games", st, head,
                      [f"Average loss per move by game ranged from {metrics['variety']['game_loss_min']:.0f} to {metrics['variety']['game_loss_max']:.0f} cp."] if game_losses else [],
                      f"Pass if at least {T['unique_game_share']:.0%} of games are unique.",
                      fix="Check that random seeds differ between games." if st == "warn" else None))

    # 12-15. D4 / D7: mate misses, sessions, autocorrelation
    mate_card, metrics["mates"] = mate_check(ok_games, all_moves, blunder_moves)
    session_cards, metrics["sessions"] = session_checks(ok_games)
    auto_card, metrics["autocorr"] = autocorr_check(ok_games)
    checks += [mate_card, *session_cards, auto_card]

    return {"metrics": metrics, "checks": checks, "blunders": blunder_moves,
            "not_built": [{"name": n, "why": w, "status": st_} for n, w, st_ in NOT_BUILT],
            "games": [{k: v for k, v in g.items() if k not in ("moves", "pgn")} for g in games]}


def verdict(checks: list[dict]) -> dict:
    c = Counter(x["status"] for x in checks)
    return {k: c.get(k, 0) for k in ("pass", "warn", "fail", "na")}
