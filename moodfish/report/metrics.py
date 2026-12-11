"""Turns raw games into numbers and pass / warn / fail checks.

Every threshold lives in TARGETS so it can be shown next to the check and changed
in one place. Statuses: pass, warn, fail, na (not enough data to judge).
"""

from __future__ import annotations

import json
import math
import statistics
from collections import Counter
from pathlib import Path

import chess

from moodfish.book import Book
from moodfish.config import resolve_path
from moodfish.report import quality, tells
from moodfish.report.rt import rt_checks
from moodfish.report.tells import mean_interval, ratio_ci, wilson_interval

_UNSET = object()
_BOOK_CACHE: dict = {}


def _load_book(cfg: dict) -> Book:
    """R22: the book file is read once per run (per process), not once per analyse call. Keyed by the file and its
    settings, so a changed file or setting is read again."""
    bcfg = cfg["book"]
    path = resolve_path(cfg, bcfg["path"])
    key = (str(path), path.stat().st_mtime_ns, bcfg["max_ply"], bcfg["min_games"])
    if key not in _BOOK_CACHE:
        _BOOK_CACHE.clear()
        _BOOK_CACHE[key] = Book.load(path, bcfg["max_ply"], bcfg["min_games"])
    return _BOOK_CACHE[key]
STRONG_ANCHOR_ELO = 2235

PHASES = ("opening", "middlegame", "endgame")
# Moves where the engine really had a choice. Book moves, forced moves and
# forced-mate conversions are lossless by construction, so they would flatter every average.
JUDGED = {"normal", "fallback", "blunder", "slip", "misclick"}   # S3: a misclick is judged like any chosen move
DICE = ("blunder", "slip")   # Q1: a slip is a time-trouble blunder outside the per-game count; F3 counts only "blunder"

TARGETS = {
    "share_tolerance": 0.10,        # brief section 8: within 10 percentage points
    "endgame_blunder_pass": 0.05,   # share of all blunders that happen in the endgame
    "endgame_blunder_warn": 0.15,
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
    "across_pass": 0.10,            # E4: pass if the 95% interval across sessions lies within +/- this
    "across_fail": 0.05,            # E4: fail if the interval lies entirely outside +/- this
    "mate_tolerance": 0.05,         # F1: measured mate-miss rate within this of the expected rate
    "maia_missing": 0.01,           # share of moves allowed to fall back to the stand-in
    "min_maia_games": 20,           # Maia games needed to judge strength on the Maia scale
    "autocorr_r": 0.1,              # C18: blunder timing and opening choice, below this
    "autocorr_games": 100,          # C18: "across 100 games"
    "mood_bad_mult": 1.2,           # Y2: bad-day sessions have slip_multiplier > this
    "mood_good_mult": 0.8,          # Y2: good-day sessions have slip_multiplier < this
    "mood_min_ratio": 1.5,          # Y2: bad-day blundering-game share >= this * good-day share
    "mood_min_games": 10,           # Y2: minimum games in each mood bucket to judge
    "min_pairs": 20,                # fewest pairs before any correlation is judged
    "min_mate_positions": 20,
    "mate_unseen_share": 0.02,      # my own line: misses because the quick search saw no mate
}

# D7: everything else is reported as not built, so a clean report never implies it was tested.
PARKED = "parked (Addenda J2 and P1)"
LATER = "not built yet"
NOT_BUILT = [
    ("Seed sweep (C18, C7)", "parked by J2", PARKED),
    ("Config consistency (C18, C8)", "parked by P1", PARKED),
    ("Rating trajectory (C18)", "account labels (C2) are parked by J2", PARKED),
    ("Outcome realism: resigns, draws, forfeits (C18, C3)", "outcome labels (C3) are parked by J2; S1's resigning and draw-seeking "
     "are measured in the S checks and reports/human-tells.md", PARKED),
    ("Profile contamination filter (C18, C4)", "parked by J2", PARKED),
    ("Rating blend on unfamiliar positions (C18, C5, A6)", "the rating blend (C5) is parked by J2", PARKED),
    ("Reference-detector agreement (C18, C1, C11)", "parked by J2 and P1", PARKED),
    ("Fatigue, warm-up and break effects on play (A16)", "not in D7's list", LATER),
    ("Think-time autocorrelation (A15, C13)", "C13 is parked by P1", PARKED),
    ("C18 strict session independence (|r| < 0.05)", "E4: needs about 1,500 sessions; run before freezing a corpus", LATER),
]


BOOK_REASONS = {"opponent_not_in_book": "the opponent's move was not in the book", "book_ran_out": "the book ran out (max ply)",
                "below_min_games": "the line fell below the minimum-games cut-off", "book_off": "the book is off",
                "no_legal_book_move": "no legal book move"}


def pl(n: int, word: str) -> str:
    """'1 blunder', '2 blunders'."""
    return f"{n} {word}" + ("" if n == 1 else "s")


def opponent_label(kind: str, elo: int, opp_config: str | None = None) -> str:
    if kind == "moodfish":
        return f"Moodfish {Path(opp_config).stem}" if opp_config else f"Moodfish {elo}"
    return f"{'Maia' if kind == 'maia' else 'Stockfish'} {elo}"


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


def fisher_interval(r: float | None, n: int) -> tuple[float, float] | None:
    """95% confidence interval for a correlation over n pairs (Fisher's z)."""
    if r is None or n < 4:
        return None
    r = max(-0.999999, min(0.999999, r))
    z, half = math.atanh(r), 1.96 / math.sqrt(n - 3)
    return math.tanh(z - half), math.tanh(z + half)


def load_human_baseline(path: Path | None = None) -> dict | None:
    """Load reports/human-baseline.json if present."""
    p = path or (Path(__file__).resolve().parent.parent.parent / "reports" / "human-baseline.json")
    if not p.exists():
        return None
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def match_human_baseline(human_baseline: dict | None, cfg: dict, clock: dict | None) -> tuple[str | None, dict | None, dict | None]:
    """Return (preset_name, 10+0/matching-TC preset baseline, think-time baseline for the run's clock)."""
    if not human_baseline:
        return None, None, None
    aim = cfg["maia"]["base_elo"] + cfg["strength"]["ramp"]["middlegame"]
    presets = human_baseline.get("presets") or {}
    best_name, best_p, best_d = None, None, 10**9
    for name, p in presets.items():
        d = abs((p.get("aim") or 0) - aim)
        if d <= 150 and d < best_d:
            best_name, best_p, best_d = name, p, d
    tc_label = clock.get("label") if clock else None
    matched_p = best_p if (best_p and (tc_label is None or best_p.get("tc") == tc_label)) else None
    thinks = None
    if tc_label:
        tc_block = (human_baseline.get("thinks_by_tc") or {}).get(tc_label) or {}
        by_p = (tc_block.get("by_preset") or {}).get(best_name or "")
        if by_p and (by_p.get("sides") or 0) >= 100:
            thinks = by_p
        else:
            thinks = tc_block.get("overall")
    return best_name, matched_p, thinks


def interval_status(interval: tuple[float, float] | None) -> str:
    """E4: pass within +/-0.1, fail entirely outside +/-0.05, otherwise undecided ("na")."""
    if interval is None:
        return "na"
    lo, hi = interval
    if -TARGETS["across_pass"] <= lo and hi <= TARGETS["across_pass"]:
        return "pass"
    if lo > TARGETS["across_fail"] or hi < -TARGETS["across_fail"]:
        return "fail"
    return "na"


def worst(statuses: list[str]) -> str:
    order = ("fail", "warn", "na", "pass")
    return min(statuses, key=order.index) if statuses else "na"


def _r(r: float | None) -> str:
    return "N/A" if r is None else f"{r:+.2f}"


def session_checks(ok_games: list[dict]) -> tuple[list[dict], dict]:
    """I5 + Y2: session_in becomes information only (per-game loss is too noisy for N3; see mood_check).
    session_out still checks across-session independence."""
    T = TARGETS
    games = sorted((g for g in ok_games if g.get("session")), key=lambda g: g["index"])
    crit_in = (f"Y2 (information only): lag-1 correlation of the per-game loss (adjusted for opponent and colour) inside a session "
               f"(needs {T['min_pairs']}+ pairs). C18's r > {T['session_within_r']} target was dropped because per-game loss is too noisy to show N3; "
               "N3 is judged by the mood check instead. The form setting is correlated by design and is shown as a detail.")
    crit_out = (f"E4: separate sessions are independent in play (adjusted per-game loss). Judged on 95% confidence intervals: pass if an interval lies within "
                f"+/-{T['across_pass']}; fail if it lies entirely outside +/-{T['across_fail']}; otherwise undecided (more sittings needed). "
                "C18's strict |r| < 0.05 is for an occasional large run of about 1,500 sessions.")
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

    level: dict[tuple, list[float]] = {}
    for g in games:
        if g.get("avg_loss") is not None:
            level.setdefault((g["opp_elo"], g["color"]), []).append(g["avg_loss"])
    has_loss = lambda g: g.get("avg_loss") is not None
    rel = lambda g: g["avg_loss"] - mean(level[(g["opp_elo"], g["color"])])

    within_form = [(form(a), form(b)) for sess in order for a, b in lagged(sess, 1)]
    r_form = pearson(within_form)

    # L3: does the game's form reach the rating and the limit actually applied to its moves?
    def game_mean(g: dict, key: str):
        vals = [m[key] for m in g.get("moves", []) if m.get(key) is not None and m.get("kind") not in ("book", "only")]
        return sum(vals) / len(vals) if vals else None
    reach = [(form(g), game_mean(g, "rating_effective"), game_mean(g, "limit_cp")) for g in games]
    r_rating = pearson([(f, r) for f, r, _ in reach if r is not None])
    r_limit = pearson([(f, lim) for f, _, lim in reach if lim is not None])
    within = [(rel(a), rel(b)) for sess in order for a, b in lagged(sess, 1) if has_loss(a) and has_loss(b)]
    r_in = pearson(within)
    i_in = fisher_interval(r_in, len(within))
    if r_in is None or len(within) < T["min_pairs"] or i_in is None:
        st_in = "na"
    else:
        st_in = "pass"
    head_in = (f"{len(games)} games in {len(order)} sessions. In play (per-game loss adjusted for opponent and colour), neighbouring games in a session "
               f"have r = {_r(r_in)} " + (f"(95% interval {i_in[0]:+.2f} to {i_in[1]:+.2f}) " if i_in else "")
               + f"over {len(within)} pairs (information only; Y2).")
    c_in = chk("session_in", "Games within a session go together", st_in, head_in,
               [f"The form setting itself (shared by design): r = {_r(r_form)} over {len(within_form)} pairs. Whether it reaches the moves is what the check above measures.",
                f"Form reaches the logged rating and limit (L3): across games, form vs the average effective rating r = {_r(r_rating)} (expect near +1), "
                f"form vs the average limit r = {_r(r_limit)} (expect negative: better form, tighter limit).",
                f"Sessions in this run held {min(len(x) for x in order)} to {max(len(x) for x in order)} games; "
                f"{sum(1 for g in games if g['session'].get('after_break'))} games followed a break."],
               crit_in, fix=None)

    boundary = [(rel(a[-1]), rel(b[0])) for a, b in lagged(order, 1) if has_loss(a[-1]) and has_loss(b[0])]
    session_means = [mean([rel(g) for g in sess if has_loss(g)] or [0.0]) for sess in order]
    means = lagged(session_means, 1)
    r_b, r_m = pearson(boundary), pearson(means)
    i_b, i_m = fisher_interval(r_b, len(boundary)), fisher_interval(r_m, len(means))
    st_out = worst([interval_status(i_b), interval_status(i_m)])
    span = lambda i: "no interval" if i is None else f"95% interval {i[0]:+.2f} to {i[1]:+.2f}"
    head_out = (f"In play, last game of one session vs first game of the next: r = {_r(r_b)} ({span(i_b)}); consecutive sessions' average loss: "
                f"r = {_r(r_m)} ({span(i_m)}); {len(boundary)} pairs.")
    if st_out == "na":
        head_out = "Undecided: more sittings needed. " + head_out
    forms_b = [(form(a[-1]), form(b[0])) for a, b in lagged(order, 1)]
    forms_m = lagged([mean([form(g) for g in sess]) for sess in order], 1)
    blunders = [sum(g["blunders"] for g in sess) / len(sess) for sess in order]
    mult_bl = [((g.get("slip_multiplier") if g.get("slip_multiplier") is not None else (g.get("session") or {}).get("slip_multiplier")), g["blunders"])
               for g in games if (g.get("slip_multiplier") is not None or (g.get("session") or {}).get("slip_multiplier") is not None)]
    r_mult = pearson([(float(mm), float(bb)) for mm, bb in mult_bl]) if mult_bl else None
    high_m = [bb for mm, bb in mult_bl if mm > T["mood_bad_mult"]]
    low_m = [bb for mm, bb in mult_bl if mm < T["mood_good_mult"]]
    c_in["details"].append(
        f"N3 slip multiplier vs blunders played: r = {_r(r_mult)}"
        + (f"; bad-day sessions (>{T['mood_bad_mult']:g}x, n={len(high_m)}) averaged {mean(high_m):.2f} blunders vs "
           f"{mean(low_m):.2f} on good-day sessions (<{T['mood_good_mult']:g}x, n={len(low_m)})"
           if high_m and low_m else "") + "."
    )
    c_out = chk("session_out", "Separate sessions are independent", st_out, head_out,
                [f"The form setting across sessions: last-to-first r = {_r(pearson(forms_b))}, session means r = {_r(pearson(forms_m))} (a detail: form is drawn from each session's own seed).",
                 f"Blunders per game in consecutive sessions: r = {_r(pearson(lagged(blunders, 1)))}.",
                 "Each session draws its form from its own seed, so independence also follows from how it is built."],
                crit_out, fix="Check that sessions do not share seeds or fatigue." if st_out in ("warn", "fail") else None)
    return [c_in, c_out], {"sessions": len(order), "within_r": r_in, "within_interval": i_in, "within_pairs": len(within),
                           "within_form_r": r_form, "boundary_r": r_b, "means_r": r_m, "across_pairs": len(boundary),
                           "boundary_interval": i_b, "means_interval": i_m}


def mood_check(ok_games: list[dict]) -> tuple[dict, dict]:
    """Y2: N3 mood check — games in bad-day sessions (slip multiplier > 1.2) blunder >= 1.5x as often as in good-day (< 0.8)."""
    T = TARGETS
    bad_lim, good_lim = T["mood_bad_mult"], T["mood_good_mult"]
    min_ratio, min_n = T["mood_min_ratio"], T["mood_min_games"]
    crit = (f"Y2 (N3): pass when games in bad-day sessions (slip multiplier > {bad_lim:g}) have a per-game blunder at least "
            f"{min_ratio:g}x as often as games in good-day sessions (slip multiplier < {good_lim:g}), with at least {min_n} games each.")
    mult_games = []
    for g in ok_games:
        mm = g.get("slip_multiplier")
        if mm is None:
            mm = (g.get("session") or {}).get("slip_multiplier")
        if mm is not None:
            mult_games.append((float(mm), g))
    if not mult_games:
        return chk("mood", "Session mood shifts blunder rate (N3, Y2)", "na",
                   "This engine version or run has no logged N3 slip multipliers.", criterion=crit), {"logged": False}

    bad = [g for mm, g in mult_games if mm > bad_lim]
    good = [g for mm, g in mult_games if mm < good_lim]
    bad_k = sum(1 for g in bad if g["blunders"] > 0)
    good_k = sum(1 for g in good if g["blunders"] > 0)
    bad_rate = (bad_k / len(bad)) if bad else None
    good_rate = (good_k / len(good)) if good else None
    ratio = (bad_rate / good_rate) if (bad_rate is not None and good_rate is not None and good_rate > 0) else None
    r_ci = ratio_ci(bad_k, len(bad), good_k, len(good)) if (bad and good) else None
    _, _, bad_sess_ci, bad_sess = session_share_stats(bad, lambda g: g["blunders"] > 0)
    _, _, good_sess_ci, good_sess = session_share_stats(good, lambda g: g["blunders"] > 0)
    bad_ci = bad_sess_ci if bad_sess_ci is not None else wilson_interval(bad_k, len(bad))
    good_ci = good_sess_ci if good_sess_ci is not None else wilson_interval(good_k, len(good))

    data = {
        "logged": True,
        "bad_games": len(bad), "bad_blunder_games": bad_k, "bad_rate": bad_rate,
        "bad_ci": list(bad_ci) if bad_ci else None, "bad_sessions": bad_sess,
        "good_games": len(good), "good_blunder_games": good_k, "good_rate": good_rate,
        "good_ci": list(good_ci) if good_ci else None, "good_sessions": good_sess,
        "ratio": ratio, "ratio_ci": list(r_ci) if r_ci else None,
    }
    if len(bad) < min_n or len(good) < min_n:
        st = "na"
        head = (f"Only {len(bad)} bad-day (>{bad_lim:g}x) and {len(good)} good-day (<{good_lim:g}x) games; "
                f"need at least {min_n} each to judge N3.")
    elif good_k == 0 and bad_k == 0:
        st = "na"
        head = f"No per-game blunders in {len(bad)} bad-day or {len(good)} good-day games, so no ratio can be computed."
    elif good_k == 0:
        st = "pass"
        head = (f"Bad-day sessions (>{bad_lim:g}x): {bad_k}/{len(bad)} games ({bad_rate:.1%}) had a blunder vs "
                f"0/{len(good)} (0.0%) in good-day sessions (<{good_lim:g}x).")
    else:
        st = "pass" if ratio >= min_ratio else "fail"
        head = (f"Bad-day sessions (>{bad_lim:g}x): {bad_k}/{len(bad)} games ({bad_rate:.1%}) had a blunder vs "
                f"{good_k}/{len(good)} ({good_rate:.1%}) in good-day sessions (<{good_lim:g}x) — {ratio:.2f}x "
                f"(target >= {min_ratio:g}x).")
    details = []
    if bad_ci is not None and good_ci is not None:
        details.append(f"Bad-day 95% CI: {bad_ci[0]:.1%} to {bad_ci[1]:.1%}; good-day 95% CI: {good_ci[0]:.1%} to {good_ci[1]:.1%}.")
    if r_ci is not None:
        details.append(f"Blunder-rate ratio 95% CI: {r_ci[0]:.2f}x to {r_ci[1]:.2f}x.")
    fix = "Check [session] session_blunder_scale (N3) and Mood.roll slip_multiplier wiring." if st == "fail" else None
    return chk("mood", "Session mood shifts blunder rate (N3, Y2)", st, head, details, crit, fix), data


def autocorr_check(ok_games: list[dict]) -> tuple[dict, dict]:
    T = TARGETS
    games = sorted(ok_games, key=lambda g: g["index"])
    sid = lambda g: (g.get("session") or {}).get("session_index")
    has_sessions = any(sid(g) is not None for g in games)
    had = [1 if g["blunders"] else 0 for g in games]
    if has_sessions:
        had_pairs1 = [(1 if a["blunders"] else 0, 1 if b["blunders"] else 0)
                      for a, b in lagged(games, 1) if sid(a) is not None and sid(b) is not None and sid(a) != sid(b)]
        had_pairs2 = [(1 if a["blunders"] else 0, 1 if b["blunders"] else 0)
                      for a, b in lagged(games, 2) if sid(a) is not None and sid(b) is not None and sid(a) != sid(b)]
    else:
        had_pairs1 = lagged(had, 1)
        had_pairs2 = lagged(had, 2)
    first = [next(m["number"] for m in g["moves"] if m["kind"] == "blunder") for g in games if g["blunders"]]
    openings = [g["moves"][0]["uci"] for g in games if g["color"] == "white" and g["moves"]]
    rows = []
    for name, r1, r2, n, constant in (
        ("whether a game has a blunder", pearson(had_pairs1), pearson(had_pairs2), len(had_pairs1),
         len(had) > 2 and len(set(had)) == 1),
        ("the move of the first blunder",
         pearson(lagged(first, 1)) if len(first) > 1 else None,
         pearson(lagged(first, 2)) if len(first) > 2 else None,
         max(len(first) - 1, 0),
         len(first) > 2 and len(set(first)) == 1),
        ("the first move as White",
         categorical_autocorr(openings, 1) if len(openings) > 1 else None,
         categorical_autocorr(openings, 2) if len(openings) > 2 else None,
         max(len(openings) - 1, 0),
         len(openings) > 2 and len(set(openings)) == 1),
    ):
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
    details = ["Two games apart (lag 2): " + "; ".join(f"{x['name']} r = {_r(x['r2'])}" for x in rows) + "."]
    if has_sessions:
        details.append("Y3: whether a game has a blunder counts only pairs across session boundaries (within-session links are N3's design).")
    return (chk("autocorr", "No pattern from game to game (blunder timing, openings)", st, head,
                details,
                f"C18 with Y3: |lag-1 r| below {T['autocorr_r']} on blunder timing (across session boundaries when sessions are logged) and opening choice across {T['autocorr_games']} games. "
                "Above it but within chance for the sample size = not enough data; beyond 2x / 3x chance = warn / fail.",
                fix="Check that every game draws from its own random streams (A15)." if st in ("warn", "fail") else None),
            {"series": rows})


def mate_check(ok_games: list[dict], moves: list[dict], cfg: dict) -> tuple[dict, dict]:
    """F1 with W5: find roll on one base (moves that had a roll, plus blunders); other seen-mate moves listed by kind."""
    T = TARGETS
    p = cfg["mate"]["find_mate_probability"]
    spots = [m for m in moves if m.get("mate_pos")]
    seen = [m for m in spots if m.get("saw_mate")]
    blunders_seen = [m for m in seen if m["kind"] == "blunder"]
    rolled = [m for m in seen if m["kind"] != "blunder" and m.get("mate_find_roll") is not None]
    base = rolled + blunders_seen
    other_seen = [m for m in seen if m["kind"] != "blunder" and m.get("mate_find_roll") is None]

    misses_base = [m for m in base if not m.get("mate_kept")]
    deliberate = [m for m in misses_base if m["kind"] == "mate_miss"]
    by_blunder = [m for m in misses_base if m["kind"] == "blunder"]
    other_seen_counts = Counter((m.get("kind") or "unknown") for m in other_seen)
    other_seen_lost = Counter((m.get("kind") or "unknown") for m in other_seen if not m.get("mate_kept"))
    unseen = [m for m in spots if not m.get("saw_mate") and not m.get("mate_kept") and m["kind"] != "blunder"]
    unsafe = [m for m in spots if m["kind"] == "mate_miss" and m.get("allows_mate")]
    blocked = Counter(m["mate_miss_blocked"] for m in spots if m.get("mate_miss_blocked"))
    deep_rejected = sum(len(m.get("mate_miss_deep_rejected") or []) for m in spots)   # Q2's deeper check
    has_roll = any(m.get("mate_find_roll") is not None for m in moves)

    b = len(blunders_seen) / len(base) if base else 0.0
    expected = b + (1 - b) * (1 - p)
    measured = len(misses_base) / len(base) if base else None
    # The find roll itself: what the engine decided, on the W5 base (moves with a roll, plus blunders).
    roll_failed = sum(1 for m in rolled if m["mate_find_roll"] is False)
    roll_failure_rate = (roll_failed / len(rolled)) if rolled else None
    roll_miss = ((roll_failed + len(blunders_seen)) / len(base)) if rolled and base else None
    roll_failure_ci = wilson_interval(roll_failed, len(rolled))
    roll_miss_ci = wilson_interval(roll_failed + len(blunders_seen), len(base))
    measured_ci = wilson_interval(len(misses_base), len(base))
    expected_roll_se = math.sqrt(p * (1 - p) / len(rolled)) if rolled else None
    expected_roll_ci = ((1 - p) - 1.96 * expected_roll_se, (1 - p) + 1.96 * expected_roll_se) if expected_roll_se is not None else None

    deliberate_rows = [m for m in base if m["kind"] == "mate_miss"]
    still_mating = [m for m in deliberate_rows if m.get("mate_kept")]
    labels = Counter(m.get("mate_label") for m in seen if m.get("mate_label"))
    ones = [m for m in base if m.get("mate_in") == 1]

    groups: dict[tuple[str, bool | None], list[dict]] = {}
    for m in seen:
        groups.setdefault((m.get("kind") or "unknown", m.get("mate_find_roll")), []).append(m)
    table = []
    for (kind, roll), rows in sorted(groups.items(), key=lambda kv: (kv[0][0], "" if kv[0][1] is None else str(kv[0][1]))):
        table.append({
            "kind": kind,
            "roll": roll,
            "in_base": kind == "blunder" or roll is not None,
            "count": len(rows),
            "mate_kept": sum(1 for m in rows if m.get("mate_kept")),
            "mate_lost": sum(1 for m in rows if not m.get("mate_kept")),
        })

    data = {"positions": len(spots), "seen": len(seen), "base": len(base), "rolled": len(rolled),
            "roll_failed": roll_failed, "roll_failure_rate": roll_failure_rate, "roll_failure_ci": roll_failure_ci,
            "expected_roll_fail": 1 - p, "expected_roll_ci": expected_roll_ci,
            "misses": len(misses_base), "miss_rate": measured, "measured_ci": measured_ci,
            "expected": expected, "roll_miss_rate": roll_miss, "roll_miss_ci": roll_miss_ci,
            "deliberate_kept_mate": len(still_mating),
            "find_probability": p, "blunder_share": b, "deliberate": len(deliberate),
            "by_blunder": len(by_blunder), "other_seen": dict(other_seen_counts),
            "other_seen_lost": dict(other_seen_lost), "other": sum(other_seen_lost.values()),
            "unseen": len(unseen), "unsafe": len(unsafe),
            "blocked": dict(blocked), "deep_rejected": deep_rejected,
            "sources": dict(Counter(m.get("mate_miss_source") for m in deliberate)),
            "mate_in_1": len(ones), "mate_in_1_missed": sum(1 for m in ones if not m.get("mate_kept")),
            "has_find_roll": has_roll, "mate_kept": labels["mate_kept"], "mate_lost": labels["mate_lost"],
            "table": table}
    other_text = (", ".join(f"{k} {v} ({other_seen_lost[k]} lost mate)" for k, v in sorted(other_seen_counts.items()))
                  if other_seen_counts else "none")
    details = [f"{len(deliberate)} deliberate misses (sources: {data['sources'] or 'none'}), {len(by_blunder)} through blunders; "
               f"{len(unseen)} more moves where only the judge saw a mate.",
               f"W5 base: {len(base):,} moves ({len(rolled):,} with a find roll, {len(blunders_seen):,} blunders). "
               f"Other moves where Moodfish saw a mate: {other_text}.",
               f"Blocked misses (the mate was played after all): {dict(blocked) or 'none'}. "
               f"Q2's deeper check (depth {cfg['mate'].get('miss_check_depth', 0)}) turned down {deep_rejected} chosen miss{'es' if deep_rejected != 1 else ''}.",
               (f"The find roll failed on {roll_failure_rate:.1%} of rolled moves ({roll_failed}/{len(rolled)}, target {1 - p:.1%}); "
                f"combined with blunders on the W5 base: {roll_miss:.1%}. Of the {len(deliberate_rows)} moves played as deliberate misses, "
                f"the judge found that {len(still_mating)} still kept a forced mate (deeper than Moodfish searched), which F1 counts as finding it.")
               if roll_miss is not None else "No find-roll data.",
               f"Mate-in-1 (in base): {data['mate_in_1_missed']} of {len(ones)} missed.",
               f"I5 labels, judged at depth 20 on the move played: mate_kept {labels['mate_kept']}, mate_lost {labels['mate_lost']} "
               f"(every move where Moodfish saw a forced mate; a deliberate miss that is labelled mate_kept still leaves a slower mate only a deeper search finds, as a human's can).",
               "Measured with the judge Stockfish on moves where Moodfish saw the mate itself; a move that keeps a forced mate counts as finding it."]
    crit = (f"F1 (W5): on the base of moves with a find roll plus blunders, the miss rate should be blunder + (1 - blunder) x (1 - find probability {p:.0%}), "
            f"within {T['mate_tolerance']:.0%} (warn if only luck for the sample size explains the gap). Other seen-mate moves (such as time-trouble slips) "
            f"are listed by kind outside the base. Fail if a deliberate miss lets the opponent mate.")
    fix = None
    if not has_roll:
        st = "na"
        head = (f"This engine version has no find roll (F1), so a mate miss rate is not expected: it missed {len(misses_base)} of {len(base)} "
                f"mates it saw. A 0 here is expected at that stage, not a pass.")
    elif unsafe:
        st, head = "fail", f"{len(unsafe)} deliberate misses let the opponent force mate, which must never happen."
        fix = "Check the unsafe-move filter in decide.deliberate_miss."
    elif len(base) < T["min_mate_positions"]:
        st, head = "na", f"Only {len(base)} moves in the F1 base (find roll or blunder); need {T['min_mate_positions']} to judge."
    else:
        shown = roll_miss if roll_miss is not None else measured
        gap = abs(shown - expected)
        se = math.sqrt(expected * (1 - expected) / len(base))
        st = "pass" if gap <= T["mate_tolerance"] else "warn" if gap <= 2 * se else "fail"
        other_note = (f" ({len(base):,} in W5 base; {len(other_seen):,} other: "
                      + ", ".join(f"{k} {v}" for k, v in sorted(other_seen_counts.items())) + ")") if other_seen else ""
        head = (f"Moodfish saw a forced mate on {len(seen):,} moves{other_note}; its find roll failed on {shown:.1%} (expected {expected:.1%}) and "
                f"the judge confirmed a lost mate on {len(misses_base)} ({measured:.1%}). Deliberate misses {len(deliberate)}, "
                f"through blunders {len(by_blunder)}.")
        if st != "pass":
            fix = "Check the find roll; mates only seen by the judge at greater depth are counted separately."
    return chk("mates", "Forced mates: found and missed (F1)", st, head, details, crit, fix), data


def mate_test_check(result: dict | None) -> dict | None:
    """F1's repeated-trials mate test, run alongside the games."""
    if not result:
        return None
    crit = "F1: mate-in-2 and mate-in-3 positions, 200+ trials each, blunders off: find rate within 5 points of the setting; every miss from its logged source; no miss lets the opponent mate."
    if "skipped" in result:
        return chk("mate_test", "Mate test (F1)", "na", f"Not run: {result['skipped']}.", criterion=crit)
    p = result["expected"]
    lengths = result["by_length"]
    good = not result["problems"] and all(abs(v["rate"] - p) <= TARGETS["mate_tolerance"] for v in lengths.values())
    head = ("; ".join(f"mate-in-{n}: {v['rate']:.1%} found over {v['trials']:,} trials" for n, v in sorted(lengths.items()))
            + f" (setting {p:.0%}, {'with Maia' if result['maia'] else 'WITHOUT Maia'}); problems: {len(result['problems'])}.")
    splits = []
    for n, v in sorted(lengths.items()):
        if v.get("split"):
            s = v["split"]
            line = (f"I5, mate-in-{n}, the move played: Moodfish fastest mate {s['fastest']:.0%}, slower mate {s['slower']:.0%}, no mate {s['none']:.0%}")
            if v.get("maia_split"):
                m = v["maia_split"]
                line += f"; Maia at the same rating: fastest mate {m['fastest']:.0%}, slower mate {m['slower']:.0%}, no mate {m['none']:.0%} (report only, not tuned)"
            splits.append(line + ".")
    return chk("mate_test", "Mate test (F1)", "pass" if good and result["maia"] else "warn" if good else "fail", head,
               splits + result["problems"][:8], crit)


def maia_check(moves: list[dict], cfg: dict) -> tuple[dict, dict]:
    asked = [m for m in moves if m.get("prior")]
    missing = [m for m in asked if m["prior"] != "maia"]
    covered = [m["maia_covered"] for m in asked if m.get("maia_covered") is not None]
    tops = [m["maia_top_in_candidates"] for m in asked if m.get("maia_top_in_candidates") is not None]
    stand_in_games = sorted({m["game"] for m in missing if m.get("game") is not None})   # R4: games not fully played by Maia
    data = {"moves": len(asked), "stand_in": len(missing), "stand_in_games": stand_in_games, "covered": _mean(covered),
            "top_in_candidates": _mean([1.0 if t else 0.0 for t in tops])}
    crit = (f"With Maia switched on, at most {TARGETS['maia_missing']:.0%} of moves may fall back to the stand-in. "
            "The other numbers are information, not targets.")
    if not asked:
        return chk("maia", "Maia chooses the human-like moves", "na", "This engine version does not use Maia.", criterion=crit), data
    if not cfg["maia"]["enabled"]:
        return chk("maia", "Maia chooses the human-like moves", "na", "Maia is switched off in this config.", criterion=crit), data
    st = "pass" if len(missing) <= TARGETS["maia_missing"] * len(asked) else "fail"
    head = f"Maia ({cfg['maia']['model']}) weighed {len(asked) - len(missing):,} of {len(asked):,} decisions."
    details = []
    if missing:
        shown = ", ".join(str(g) for g in stand_in_games[:20]) + (", ..." if len(stand_in_games) > 20 else "")
        details.append(f"{len(missing):,} moves were played with the stand-in instead of Maia, in {pl(len(stand_in_games), 'game')} "
                       f"(marked with a dagger in the games table): game {shown}.")
    if data["top_in_candidates"] is not None:
        details.append(f"Maia's favourite move was among Stockfish's candidates {data['top_in_candidates']:.0%} of the time, and the moves "
                       f"allowed by the quality limit held {data['covered'] or 0:.0%} of Maia's probability on average (D4 limits the "
                       "choice to Stockfish's candidates until milestone 3.5).")
    return chk("maia", "Maia chooses the human-like moves", st, head, details, crit,
               "Look at the error messages: the sidecar failed to start or answer." if st == "fail" else None), data


def blunder_rolls(ok_games: list[dict], moves: list[dict], blunder_moves: list[dict]) -> dict:
    """F2: every roll, how many fired, how many became blunders, and why the rest did not."""
    logged = [m for m in moves if m.get("blunder_roll") is not None]
    if not logged:
        return {"logged": False}
    n = len(ok_games) or 1
    fired = [m for m in logged if m.get("blunder_fired")]
    played = [m for m in fired if m["kind"] == "blunder"]
    reasons = Counter(m.get("blunder_reason") or "unknown" for m in fired if m["kind"] != "blunder")
    sources = Counter(m.get("blunder_source") or "unknown" for m in played)
    return {"logged": True, "sources": dict(sources), "eligible": sum(1 for m in logged if m["blunder_roll"]), "fired": len(fired),
            "played": len(played), "execution": len(played) / len(fired) if fired else None,
            "fired_per_game": len(fired) / n, "blunders_per_game": len(blunder_moves) / n, "reasons": dict(reasons),
            "notes": sorted({m["blunder_note"] for m in fired if m.get("blunder_note")})}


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

BLUNDER_FIX = ("F2-F3: first make more fired rolls turn into blunders (glance width and depth, loss range), then set "
               "blunders.chance_per_move so the share of games with a blunder meets 1 - clean_game_chance. D4 keeps no catch-up.")


def share_status(observed: float, target: float, n: int, se: float | None = None) -> str:
    diff = abs(observed - target)
    if diff <= TARGETS["share_tolerance"]:
        return "pass"
    if se is None:
        se = math.sqrt(max(target * (1 - target), 1e-9) / max(n, 1))
    return "warn" if diff <= 2 * se else "fail"


def f3_status(ci: tuple[float, float] | None, target: float) -> str:
    """Y4: F3 passes when its 95% confidence interval reaches within share_tolerance (10 pp) of target."""
    if ci is None:
        return "na"
    tol = TARGETS["share_tolerance"]
    return "pass" if (ci[0] <= target + tol and ci[1] >= target - tol) else "fail"


def session_share_stats(games: list[dict], pred) -> tuple[float | None, float | None, tuple[float, float] | None, int]:
    """N3: cluster-robust share, SE, and 95% CI over sessions (falling back to None SE if <2 sessions)."""
    if not games:
        return None, None, None, 0
    clusters: dict[int, list[int]] = {}
    for g in games:
        sid = (g.get("session") or {}).get("session_index")
        if sid is None:
            return sum(1 for g in games if pred(g)) / len(games), None, None, 0
        c = clusters.setdefault(int(sid), [0, 0])
        c[0] += 1 if pred(g) else 0
        c[1] += 1
    S = len(clusters)
    n_tot = sum(ns for _, ns in clusters.values())
    p = sum(ks for ks, _ in clusters.values()) / n_tot
    if S < 2 or n_tot <= 0:
        return p, None, None, S
    var = (S / ((S - 1) * n_tot * n_tot)) * sum((ks - p * ns) ** 2 for ks, ns in clusters.values())
    se = math.sqrt(max(0.0, var))
    if se == 0.0 and S < 5:
        return p, None, None, S
    ci = (max(0.0, p - 1.96 * se), min(1.0, p + 1.96 * se))
    return p, se, ci, S


def _mean(xs):
    return sum(xs) / len(xs) if xs else None


def _phase_stats(moves: list[dict], skip_blunders: bool = False) -> dict:
    out = {}
    for ph in PHASES:
        losses = [m["loss"] for m in moves
                  if m["phase"] == ph and m["kind"] in JUDGED and not (skip_blunders and m["kind"] in DICE)]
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
        if m["kind"] not in DICE:
            continue
        run, unrecorded, cut = 0, 0, False
        for nxt in game_moves[i + 1:]:
            if nxt["kind"] in ("only", "book"):
                unrecorded += 1
            elif (nxt.get("tilt") or 0) > 0:
                if nxt["kind"] in DICE:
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

def quality_check(q: dict) -> dict:
    """Addendum Z3 (information only): move-level quality measures, fallback shares and human-curve ratings."""
    calm = q.get("calm") or {}
    zt = q.get("zeitnot") or {}
    fb = q.get("fallbacks") or {}
    ratings = q.get("ratings") or {}
    n = calm.get("moves", 0)
    band = q.get("band") or str(q.get("aim") or "")
    aim = q.get("aim")

    def pct(st: dict | None, digits: int = 1) -> str:
        s = (st or {}).get("share")
        return f"{100 * s:.{digits}f}%" if s is not None else "n/a"

    def mean_s(st: dict | None, digits: int = 1, as_pct: bool = False) -> str:
        v = (st or {}).get("mean")
        if v is None:
            return "n/a"
        return f"{100 * v:.{digits}f}%" if as_pct else f"{v:.{digits}f}"

    def rate_txt(r: dict | None) -> str:
        if not r or r.get("rating") is None:
            return "n/a"
        return f"{r['rating']:.0f}" + (" (extrapolated)" if r.get("extrapolated") else "")

    fb_ml = fb.get("maia_list") or {}
    fb_sf = fb.get("stockfish_best") or {}
    if n < 20:
        st = "na"
        head = f"Only {n} qualifying moves from ply 17 on with |eval| <= 400 cp and >= 60 s left (needs 20)."
    else:
        st = "pass"
        head = (
            f"{n:,} calm qualifying moves (band {band} / {aim}): "
            f"50+ {pct(calm.get('loss_50'))}, 100+ {pct(calm.get('loss_100'))}, "
            f"150+ {pct(calm.get('loss_150'))}, 300+ {pct(calm.get('loss_300'))}; "
            f"mean loss {mean_s(calm.get('mean_loss'))} cp; SF Top-1 {pct(calm.get('sf_top1'))}. "
            f"Maia-3 at {aim}: mean p {mean_s(calm.get('maia_mean_chance'), as_pct=True)}, "
            f"Top-1 {pct(calm.get('maia_top1'))}, engine-only {pct(calm.get('engine_only'))}. "
            f"Quality rating: {rate_txt(ratings.get('loss_150'))} (150+), {rate_txt(ratings.get('mean_loss'))} (mean loss). "
            f"Fallbacks: Maia list {pct(fb_ml, 2)}, SF best {pct(fb_sf, 2)}."
        )

    details = [
        f"Filter: ply >= {quality.QUALITY_MIN_PLY}, non-forced, judged |eval| <= {quality.QUALITY_MAX_EVAL_CP} cp, "
        f">= {int(quality.QUALITY_MIN_CLOCK_S)} s left (time-trouble shown apart); loss capped at {quality.QUALITY_LOSS_CAP_CP} cp.",
        f"Fallbacks ({fb.get('total_moves', 0):,} moves, {fb.get('weighed_moves', 0):,} weighed): "
        f"Maia list {fb_ml.get('count', 0)} ({pct(fb_ml, 2)}), "
        f"Stockfish best {fb_sf.get('count', 0)} ({pct(fb_sf, 2)}).",
    ]
    if zt.get("moves"):
        details.append(
            f"Time-trouble (< 60 s, {zt['moves']:,} moves): "
            f"50+ {pct(zt.get('loss_50'))}, 100+ {pct(zt.get('loss_100'))}, "
            f"150+ {pct(zt.get('loss_150'))}, 300+ {pct(zt.get('loss_300'))}; "
            f"mean loss {mean_s(zt.get('mean_loss'))} cp; SF Top-1 {pct(zt.get('sf_top1'))}; "
            f"engine-only {pct(zt.get('engine_only'))}."
        )
    hb = ((q.get("human_band") or {}).get("z3") or {}).get("calm")
    if hb and hb.get("moves"):
        details.append(
            f"Lichess {aim} humans ({hb['moves']:,} moves): "
            f"50+ {pct(hb.get('loss_50'))}, 100+ {pct(hb.get('loss_100'))}, "
            f"150+ {pct(hb.get('loss_150'))}, 300+ {pct(hb.get('loss_300'))}; "
            f"mean loss {mean_s(hb.get('mean_loss'))} cp; SF Top-1 {pct(hb.get('sf_top1'))}; "
            f"Maia mean p {mean_s(hb.get('maia_mean_chance'), as_pct=True)}, Top-1 {pct(hb.get('maia_top1'))}, "
            f"engine-only {pct(hb.get('engine_only'))}."
        )
    return chk("z3_quality", "Move quality yardstick (Z3)", st, head, details,
               "Z3 (information only): move-level quality and Maia-3 alignment vs Lichess band, with human-curve quality ratings.")


def analyse(games: list[dict], cfg: dict, meta: dict, human_baseline=_UNSET, human_quality=_UNSET) -> dict:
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
        g["stand_in_moves"] = sum(1 for m in g["moves"] if m.get("prior") and m["prior"] != "maia")   # R4

    # ---- results by opponent (Stockfish, Maia and Moodfish H2H ratings kept apart)
    levels = sorted({(g.get("opp_kind", "sf"), g["opp_elo"]) for g in games},
                    key=lambda k: ({"sf": 0, "maia": 1, "moodfish": 2}.get(k[0], 3), k[1]))
    by_level = []
    for kind, lv in levels:
        gs = [g for g in ok_games if g.get("opp_kind", "sf") == kind and g["opp_elo"] == lv]
        w, d, l = (sum(1 for g in gs if g["result"] == r) for r in ("win", "draw", "loss"))
        lbl = opponent_label(kind, lv, meta.get("opp_config") if kind == "moodfish" else None)
        by_level.append({"opp_kind": kind, "opp_elo": lv, "label": lbl, "n": len(gs), "win": w,
                         "draw": d, "loss": l, "score": (w + d / 2) / len(gs) if gs else None})
    points = {"win": 1.0, "draw": 0.5, "loss": 0.0}
    family = lambda kind: [(g["opp_elo"], points[g["result"]]) for g in ok_games if g.get("opp_kind", "sf") == kind]
    strength = estimate_strength(family("sf"))
    strength_maia = estimate_strength(family("maia"))

    mf_games = [g for g in ok_games if g.get("opp_kind") == "moodfish"]
    h2h = None
    if mf_games:
        scores = [points[g["result"]] for g in mf_games]
        sc_mean = sum(scores) / len(scores)
        sc_ci = mean_interval(scores)

        def _elo_diff(p: float | None) -> float | None:
            if p is None or p <= 0.0 or p >= 1.0:
                return None
            return -400.0 * math.log10(1.0 / p - 1.0)

        diff = _elo_diff(sc_mean)
        diff_lo = _elo_diff(max(0.0, sc_ci[0])) if sc_ci else None
        diff_hi = _elo_diff(min(1.0, sc_ci[1])) if sc_ci else None
        h2h = {
            "opp_config": meta.get("opp_config"),
            "opp_elo": mf_games[0]["opp_elo"],
            "anchor_elo": STRONG_ANCHOR_ELO,
            "n": len(mf_games),
            "win": sum(1 for g in mf_games if g["result"] == "win"),
            "draw": sum(1 for g in mf_games if g["result"] == "draw"),
            "loss": sum(1 for g in mf_games if g["result"] == "loss"),
            "score": sc_mean,
            "score_ci": [sc_ci[0], sc_ci[1]] if sc_ci else None,
            "diff": diff,
            "diff_ci": [diff_lo, diff_hi] if (diff_lo is not None and diff_hi is not None) else None,
            "anchored_elo": (STRONG_ANCHOR_ELO + diff) if diff is not None else None,
            "anchored_ci": ([STRONG_ANCHOR_ELO + diff_lo, STRONG_ANCHOR_ELO + diff_hi]
                            if (diff_lo is not None and diff_hi is not None) else None),
            "estimate": estimate_strength([(STRONG_ANCHOR_ELO, sc) for sc in scores]),
        }

    # ---- blunders
    blunder_moves = [m for m in all_moves if m["kind"] == "blunder"]
    dirty = [g for g in ok_games if (g.get("budget") or 0) > 0]
    rolled_clean = sum(1 for g in ok_games if (g.get("budget") or 0) == 0)
    observed_clean = sum(1 for g in ok_games if g["blunders"] == 0)
    exceeded = [g for g in ok_games if g["blunders"] > bl["max"]]
    blundering = [g for g in ok_games if g["blunders"] > 0]
    outside = [g for g in blundering if not bl["min"] <= g["blunders"] <= bl["max"]]
    rolled_dist = Counter(g.get("budget") or 0 for g in ok_games)
    played_dist = Counter(g["blunders"] for g in ok_games)
    blunder_phase = Counter(m["phase"] for m in blunder_moves)

    phase_all = _phase_stats(all_moves)
    phase_clean = _phase_stats(all_moves, skip_blunders=True)

    # ---- tilt
    non_blunder = [m for m in all_moves if m["kind"] in JUDGED and m["kind"] not in DICE]
    tilt_rows = [m for m in non_blunder if (m.get("tilt") or 0) > 0]   # R20: older rows may have no tilt value
    base_rows = [m for m in non_blunder if (m.get("tilt") or 0) == 0]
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
    book_problem = book_unreadable = 0
    try:
        book = _load_book(cfg)
    except (OSError, ValueError, KeyError):
        book = None
    if book is not None:
        for m in book_rows:
            try:   # R22: a row whose position or move cannot be read is counted apart, not taken as an unloadable book
                board = chess.Board(m["fen"])
                mv = chess.Move.from_uci(m["uci"])
            except (ValueError, KeyError, TypeError):
                book_unreadable += 1
                continue
            if mv not in {bm for bm, _ in book.moves(board)}:
                book_problem += 1
    games_with_book = sum(1 for g in ok_games if g["book_moves"] > 0)
    exits = [g["book_exit"] for g in ok_games if g.get("book_exit")]
    exit_plies = sorted(e["ply"] for e in exits)
    exit_info = {"games": len(exits), "median_ply": exit_plies[len(exit_plies) // 2] if exit_plies else None,
                 "mean_ply": (sum(exit_plies) / len(exit_plies)) if exit_plies else None,
                 "reasons": dict(Counter(e["reason"] for e in exits))}

    # ---- variety
    sequences = [tuple(m["uci"] for m in g["moves"]) for g in ok_games]
    unique_games = len(set(sequences))
    openings = Counter(tuple(m["uci"] for m in g["moves"][:3]) + (g["color"],) for g in ok_games)
    forms = [g["form_elo"] for g in ok_games if g.get("form_elo") is not None]
    game_losses = [g["avg_loss"] for g in ok_games if g["avg_loss"] is not None]

    metrics = {
        "games": len(games), "completed": n, "levels": by_level, "strength": strength, "strength_maia": strength_maia,
        "head_to_head": h2h,
        "plies_avg": _mean([g["plies"] for g in ok_games]),
        "rolled_clean": rolled_clean, "observed_clean": observed_clean,
        "rolled_dist": dict(rolled_dist), "played_dist": dict(played_dist),
        "blunders_total": len(blunder_moves), "blunders_per_game": len(blunder_moves) / n if n else None,
        "blunder_phase": {ph: blunder_phase.get(ph, 0) for ph in PHASES},
        "phase_all": phase_all, "phase_clean": phase_clean,
        "tilt": {"n": len(tilt_rows), "mean": tilt_mean, "baseline": expected_cp, "runs": len(runs),
                 "veto_extra_cp": cfg["tilt"]["veto_extra_cp"], "extra_cp": (tilt_mean - expected_cp) if tilt_rows and expected_cp is not None else None},
        "book": {"moves": len(book_rows), "games": games_with_book, "bad": book_problem, "unreadable": book_unreadable,
                 "exit": exit_info},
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

    # 3. strength: on the Maia (human-like) scale when there are enough Maia games, else Stockfish's.
    base = cfg["maia"]["base_elo"]
    centre = base + cfg["strength"]["ramp"]["middlegame"]
    maia_games = sum(1 for g in ok_games if g.get("opp_kind") == "maia")
    use_maia = strength_maia is not None and maia_games >= T["min_maia_games"]
    primary, scale = (strength_maia, "Maia's human-rating scale") if use_maia else (strength, "Stockfish's own rating scale")
    if primary is None:
        primary, scale = strength_maia, "Maia's human-rating scale"
    if primary is None and h2h is not None:
        sc = h2h["score"]
        sci = h2h["score_ci"]
        sc_txt = f"{sc:.1%}" + (f" (95% CI {sci[0]:.1%} to {sci[1]:.1%})" if sci else "")
        if h2h["anchored_elo"] is not None:
            aci = h2h["anchored_ci"]
            elo_txt = (f"{h2h['diff']:+.0f} Elo -> {h2h['anchored_elo']:.0f} anchored at {STRONG_ANCHOR_ELO}"
                       + (f" (95% CI {aci[0]:.0f} to {aci[1]:.0f})" if aci else ""))
        else:
            elo_txt = strength_text(h2h["estimate"]) if h2h.get("estimate") else "one-sided"
        st = "pass" if (h2h["n"] >= 20 and h2h["anchored_elo"] is not None) else "na"
        checks.append(chk("strength", "Estimated strength", st,
                          f"Head-to-head vs {opponent_label('moodfish', h2h['opp_elo'], h2h.get('opp_config'))}: "
                          f"score {sc_txt} over {h2h['n']} games ({h2h['win']} won, {h2h['draw']} drawn, {h2h['loss']} lost); {elo_txt}.",
                          ["Anchored to strong's M5b measured 2235 per Addendum Z4."],
                          "Head-to-head score on the same simulated clock (Z4).",
                          data=h2h))
    elif primary is None:
        checks.append(chk("strength", "Estimated strength", "na", "No finished games, so no estimate."))
    else:
        if primary["kind"] == "at_least":
            far = primary["lo"] > centre + T["strength_band"]
        elif primary["kind"] == "at_most":
            far = primary["hi"] < centre - T["strength_band"]
        else:
            far = abs(primary["est"] - centre) > T["strength_band"]
        one_sided = primary["kind"] != "range"
        st = "warn" if far else "na" if one_sided else "pass"
        direction = "stronger" if (primary["kind"] == "at_least" or (primary["est"] or 0) > centre) else "weaker"
        head = (f"Moodfish plays at {strength_text(primary)} on {scale}. "
                + (f"That is much {direction} than the {centre:.0f} the config aims for." if far
                   else f"With results this one-sided it cannot be compared with the {centre:.0f} the config aims for." if one_sided
                   else f"That is close to the {centre:.0f} the config aims for."))
        other = strength if use_maia else strength_maia
        if other is not None:
            head += f" On {'Stockfish' if use_maia else 'Maia'}'s scale: {strength_text(other)}."
        # H4: say what the time odds were, because a time-limited opponent can play below its label.
        head += (f" Time odds: Moodfish had {meta.get('movetime')} s a move; Stockfish opponents had {meta.get('opp_movetime')} s a move "
                 "(a time-limited Stockfish can play weaker than its UCI_Elo label, which would flatter Moodfish); "
                 "Maia opponents have no clock.")
        details = ["; ".join(f"vs {x['label']}: {x['win']} won, {x['draw']} drawn, {x['loss']} lost" for x in by_level),
                   "Stockfish's rating scale is not the same as human ratings (the brief warns about this). Maia's ratings imitate "
                   "online (Lichess) players, a closer guide to human strength, but still not an official rating."]
        checks.append(chk("strength", "Estimated strength", st, head, details,
                          f"Aim: base_elo {base} + middlegame ramp {cfg['strength']['ramp']['middlegame']} = {centre}. Judged on Maia's scale "
                          f"with {T['min_maia_games']}+ Maia games, else Stockfish's. Pass if within +/-{T['strength_band']}; otherwise warn.",
                          fix="Tune base_elo and the phase ramp against this report (milestone 5)." if far else None,
                          data=primary))

    # 4. dice
    rolled_share = rolled_clean / n if n else 0
    _, dice_se, dice_ci, dice_sess = session_share_stats(ok_games, lambda g: (g.get("budget") or 0) == 0)
    st = share_status(rolled_share, clean_target, n, se=dice_se) if n else "na"
    dice_details = ["Blunders planned per game: " + ", ".join(f"{pl(k, 'blunder')}: {pl(v, 'game')}" for k, v in sorted(rolled_dist.items()))]
    if dice_ci is not None:
        dice_details.append(f"N3 session-clustered 95% range over {dice_sess} sessions: {dice_ci[0]:.1%} to {dice_ci[1]:.1%}.")
    checks.append(chk("dice", "Per-game blunder dice", st,
                      f"{rolled_clean} of {n} games ({rolled_share:.0%}) rolled \"no blunders planned\"; the config asks for {clean_target:.0%}.",
                      dice_details,
                      f"Pass if within {T['share_tolerance']:.0%} points of clean_game_chance; warn if outside that but within what luck explains"
                      + (f" over {dice_sess} sessions;" if dice_sess >= 2 else f" for {n} games;") + " fail otherwise.",
                      fix="Check how Mood.roll draws the blunder budget." if st == "fail" else None))

    # 5. F3 (Y4): the share of games with at least one blunder, judged on its 95% interval
    share = len(blundering) / n if n else 0
    target = 1 - clean_target
    _, _, f3_sess_ci, f3_sess = session_share_stats(ok_games, lambda g: g["blunders"] > 0)
    f3_ci = f3_sess_ci if f3_sess_ci is not None else (wilson_interval(len(blundering), n) if n else None)
    st = f3_status(f3_ci, target) if n else "na"
    f3_details = [f"{len([g for g in dirty if g['blunders']])} of {len(dirty)} games that planned blunders made at least one."] if dirty else []
    if f3_ci is not None:
        if f3_sess_ci is not None:
            f3_details.append(f"N3 session-clustered 95% error range over {f3_sess} sessions: {f3_ci[0]:.1%} to {f3_ci[1]:.1%}.")
        else:
            f3_details.append(f"95% error range over {n} games: {f3_ci[0]:.1%} to {f3_ci[1]:.1%}.")
    checks.append(chk("clean", "Games with at least one blunder (F3)", st,
                      f"{len(blundering)} of {n} games ({share:.0%}) had a blunder; the target is {target:.0%} "
                      f"(1 - clean_game_chance), so {observed_clean} ({observed_clean / n if n else 0:.0%}) were blunder-free.",
                      f3_details,
                      f"F3 (Y4): pass when the 95% error range (computed over {f'{f3_sess} sessions, N3' if f3_sess_ci is not None else 'games'}) "
                      f"reaches within {T['share_tolerance']:.0%} points of 1 - clean_game_chance.",
                      fix=BLUNDER_FIX if st != "pass" else None))

    # 6. F3: blunders per blundering game
    if not blundering:
        st, head = "na", "No game had a blunder, so there is nothing to count."
    elif exceeded:
        st, head = "fail", f"{len(exceeded)} games made more than the maximum of {bl['max']} blunders."
    elif outside:
        st, head = "fail", f"{len(outside)} blundering games fell outside {bl['min']} to {bl['max']} blunders."
    else:
        st = "pass"
        head = (f"Every blundering game made between {bl['min']} and {bl['max']} blunders "
                f"({sum(g['blunders'] for g in blundering) / len(blundering):.2f} on average).")
    checks.append(chk("counts", "Blunders per blundering game (F3)", st, head,
                      ["Blunders played per game: " + ", ".join(f"{pl(k, 'blunder')}: {pl(v, 'game')}" for k, v in sorted(played_dist.items())),
                       f"Total {len(blunder_moves)} blunders in {n} games ({len(blunder_moves) / n:.2f} per game)." if n else ""],
                      f"F3: blunders per blundering game within [min {bl['min']}, max {bl['max']}]."))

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
    big = [m for m in plain if m["loss"] >= bl["min_loss_cp"]]
    tilt_mistakes = [m for m in big if (m.get("tilt") or 0) > 0]   # H1: tilt widens the window, so these are expected
    oops = [m for m in big if (m.get("tilt") or 0) <= 0]   # the unexplained ones (E5)
    oops_share = len(oops) / len(plain) if plain else 0
    own = [m for m in oops if m.get("own_loss_cp") is not None]
    misjudged = [m for m in own if m["own_loss_cp"] < bl["min_loss_cp"] / 2]
    mid_share = (sum(1 for m in plain if 50 <= m["loss"] < bl["min_loss_cp"]) / len(plain)) if plain else 0
    big_share = len(big) / len(plain) if plain else 0
    metrics["unplanned"] = {"moves": len(oops), "of": len(plain), "share": oops_share, "mid_share": mid_share, "big_share": big_share,
                            "rejudged": sum(1 for m in plain if m.get("rejudged")),
                            "tilt_mistakes": len(tilt_mistakes),
                            "own_logged": len(own), "own_misjudged": len(misjudged),
                            "own_mean": _mean([m["own_loss_cp"] for m in own]), "judge_mean": _mean([m["loss"] for m in own]),
                            "by_phase": dict(Counter(m["phase"] for m in oops)),
                            "games_lost_without_blunder": sum(1 for g in ok_games if g["result"] == "loss" and g["blunders"] == 0)}
    if not plain:
        st, head = "na", "No ordinary moves to judge."
    else:
        st = "pass"   # I3/I5: with a rating-based limit, ordinary mistakes are part of human-like play: information, not a target
        head = (f"{big_share:.1%} of {len(plain):,} ordinary moves (not planned blunders) lost {bl['min_loss_cp'] / 100:.1f} pawns or more, and {mid_share:.1%} lost 0.5 to {bl['min_loss_cp'] / 100:.1f} pawns "
                f"(judged at depth 12, and again at depth 20 when the quick judge saw 100 cp or more). "
                f"Of the big ones, {len(tilt_mistakes)} came while tilted (tilt mistakes) and {len(oops)} did not.")
    checks.append(chk("unplanned", "Ordinary mistakes (not planned blunders)", st, head,
                      (["By phase: " + ", ".join(f"{k} {v}" for k, v in sorted(Counter(m['phase'] for m in oops).items(), key=lambda kv: -kv[1]))] if oops else [])
                      + ([f"H4, the engine's own estimate: for these {len(own)} moves the judge says they lost {_mean([m['loss'] for m in own]):.0f} cp on average; "
                          f"Moodfish's own search thought {_mean([m['own_loss_cp'] for m in own]):.0f} cp. In {len(misjudged)} of them its own search "
                          f"saw a loss below {bl['min_loss_cp'] // 2} cp, so it misjudged the move (search too shallow); in the other {len(own) - len(misjudged)} "
                          "it knew the move was costly and the veto window or Maia let it through."] if own else []),
                      f"I3/I5: the rating-based limit lets ordinary moves lose {bl['min_loss_cp']} cp or more at low ratings, so these are reported separately from the dice blunders (H3) "
                      "and are information, not a target (H4: human-like, not zero). The Maia yardstick check shows Maia's own rates beside them.",
                      fix=None))

    # 8b2. Maia as the human yardstick (I5): Maia's own moves judged the same way, next to Moodfish's
    def _rates(losses: list[float]) -> dict:
        n_ = len(losses)
        return {"n": n_, "mean": (sum(losses) / n_) if n_ else None,
                "mid": (sum(1 for x in losses if 50 <= x < bl["min_loss_cp"]) / n_) if n_ else None,
                "big": (sum(1 for x in losses if x >= bl["min_loss_cp"]) / n_) if n_ else None}
    yard = {}
    for g in ok_games:
        if g.get("opp_kind") == "maia":
            y = yard.setdefault(g["opp_elo"], {"maia": [], "us": [], "us_ordinary": []})
            y["maia"] += [m["loss"] for m in g.get("opp_moves") or []]
            y["us"] += [m["loss"] for m in g["moves"] if m["kind"] in JUDGED]
            y["us_ordinary"] += [m["loss"] for m in g["moves"] if m["kind"] in ("normal", "fallback")]
    metrics["yardstick"] = {str(k): {"maia": _rates(v["maia"]), "moodfish": _rates(v["us"]), "moodfish_ordinary": _rates(v["us_ordinary"])}
                            for k, v in sorted(yard.items())}
    if not yard or not any(v["maia"] for v in yard.values()):
        checks.append(chk("yardstick", "Maia as the human yardstick", "na",
                          "No games against Maia with judged Maia moves (run with --maia-levels).",
                          criterion="I5: in runs against Maia, Maia's moves are judged too; its rates of 50-150 cp and 150+ cp losses are shown beside Moodfish's. Information only."))
    else:
        lines, parts = [], []
        for k, v in metrics["yardstick"].items():
            mm, us, uo = v["maia"], v["moodfish"], v["moodfish_ordinary"]
            fmt = lambda r: ("no judged moves" if not r["n"] else
                             f"mean loss {r['mean']:.0f} cp, 50-{bl['min_loss_cp']} cp on {r['mid']:.1%} of moves, {bl['min_loss_cp']}+ cp on {r['big']:.1%} ({r['n']:,} moves)")
            lines.append(f"Maia {k}: {fmt(mm)}. Moodfish against it, all moves: {fmt(us)}; ordinary moves only: {fmt(uo)}.")
            if mm["n"] and us["n"]:   # R17: a level whose Maia moves were not judged has no rate to compare
                parts.append(f"Maia {k} loses {bl['min_loss_cp']}+ cp on {mm['big']:.1%} of moves, Moodfish on {us['big']:.1%}")
        checks.append(chk("yardstick", "Maia as the human yardstick", "pass", "; ".join(parts) + ".", lines,
                          "I5: in runs against Maia, Maia's moves are judged the same way as Moodfish's (depth 12, depth 20 for 100+ cp). "
                          "Information only: it shows what a human-like player at that rating does, next to Moodfish."))

    # 8c. does the form roll change how well it plays? (Y2: information only)
    pairs = [(g["form_elo"], _mean([m["loss"] for m in g["moves"] if m["kind"] in JUDGED and m["kind"] not in DICE]))
             for g in ok_games if g.get("form_elo") is not None]
    pairs = [(f, a) for f, a in pairs if a is not None]
    r = None
    if len(pairs) >= 20 and len({f for f, _ in pairs}) > 1 and len({a for _, a in pairs}) > 1:
        r = statistics.correlation([f for f, _ in pairs], [a for _, a in pairs])
    metrics["form_r"] = r
    metrics["form_pairs"] = len(pairs)   # R28: the games the correlation is over
    if r is None:
        st, head = "na", f"Only {len(pairs)} games, too few to compute the form-vs-loss correlation (needs 20)."
    else:
        st = "pass"
        head = (f"Across {len(pairs)} games the correlation between a game's form roll and its average loss is {r:+.2f} "
                f"(information only; Y2).")
    checks.append(chk("form", "Strength varies from game to game", st, head,
                      criterion="Y2 (information only): correlation between a game's form roll and its average ordinary-move loss (needs 20+ games). "
                                "Per-game average loss is too noisy to judge N3; see the mood check instead.",
                      fix=None))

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
                f"({diff:+.0f}), with the tilt veto widening at {cfg['tilt']['veto_extra_cp']:g} cp "
                f"({'rating only' if not cfg['tilt']['veto_extra_cp'] else 'H1 on'}). "
                + ("Tilt makes it play measurably worse." if st == "pass" else "No clear effect yet."))
    checks.append(chk("tilt", "Tilt after a blunder", st, head,
                      [f"{pl(tm['n'], 'tilted move')} after {pl(tm['runs'], 'blunder')}."],
                      f"Pass if tilted moves lose at least {T['tilt_extra_cp']} cp more than normal moves in the same phases (needs {T['min_tilt_moves']}+ tilted moves) and each tilt lasts {T['tilt_len'][0]}-{T['tilt_len'][1]} moves.",
                      fix=("Tilt lowers the rating Maia imitates by tilt.elo_penalty (D4). If more games still show no effect, "
                           "a larger penalty is the lever (tuning, milestone 5).") if st in ("warn", "fail") else None))

    # 10. book
    if book is None:
        st, head = "warn", "The opening book could not be loaded."
    elif metrics["book"]["bad"]:
        st, head = "fail", f"{metrics['book']['bad']} book moves are not in the book file."
    elif book_unreadable:
        st, head = "warn", (f"{book_unreadable} book moves have a position or move that could not be read, "
                            "so they were not checked against the book file.")
    elif not book_rows:
        st, head = "warn", "No game used the opening book."
    else:
        st = "pass"
        head = (f"{metrics['book']['games']} of {n} games used the book ({metrics['book']['moves']} book moves, "
                f"{metrics['book']['moves'] / max(metrics['book']['games'], 1):.1f} per game), and every one of them is in the book file.")
    checks.append(chk("book", "Opening book use", st, head,
                      ([f"I5, where games left the book: on average at ply {exit_info['mean_ply']:.1f} (median {exit_info['median_ply']}); reasons: "
                        + ", ".join(f"{BOOK_REASONS.get(k, k)} {v}" for k, v in sorted(exit_info['reasons'].items(), key=lambda kv: -kv[1])) + "."]
                       if exit_info["games"] else []),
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

    # 12-18. Maia, mates (F1), sessions (E4), mood (Y2), autocorrelation (Y3)
    maia_card, metrics["maia"] = maia_check(all_moves, cfg)
    mate_card, metrics["mates"] = mate_check(ok_games, all_moves, cfg)
    session_cards, metrics["sessions"] = session_checks(ok_games)
    mood_card, metrics["mood"] = mood_check(ok_games)
    auto_card, metrics["autocorr"] = autocorr_check(ok_games)
    checks += [maia_card, mate_card, *session_cards, mood_card, auto_card]
    extra = mate_test_check(meta.get("mate_test"))
    if extra:
        checks.append(extra)
    try:   # milestone 3.5 (A11): the human games' end-of-game clock share, for the clock check
        from moodfish.timing import load_fit
        from pathlib import Path
        fit_end = load_fit(cfg, Path(cfg["_base_dir"])).get("end_fraction")
    except Exception:
        fit_end = None
    if human_baseline is _UNSET:
        human_baseline = load_human_baseline()
    _, human_preset, human_thinks = match_human_baseline(human_baseline, cfg, meta.get("clock"))
    rt_cards, metrics["rt"] = rt_checks(ok_games, all_moves, cfg, meta, fit_end,
                                        human_preset=human_preset, human_thinks=human_thinks)
    checks += rt_cards
    metrics["blunder_rolls"] = blunder_rolls(ok_games, all_moves, blunder_moves)
    s_cards, metrics["tells"] = s_checks(ok_games, cfg, human_preset=human_preset)
    checks += s_cards

    if human_quality is _UNSET:
        human_quality = quality.load_human_quality()
    band_aim = quality.band_aim_for_config(cfg)
    band_name, human_qband = quality.match_quality_band(human_quality, cfg=cfg, aim=band_aim)
    ok_moves = [dict(m, game=g["index"]) for g in ok_games for m in g["moves"]]
    z3 = quality.summarize_z3_moves(ok_moves, band_aim=band_aim)
    q_ratings = quality.quality_ratings(z3["calm"], human_quality)
    metrics["quality"] = {
        "band": band_name,
        "aim": band_aim,
        "calm": z3["calm"],
        "zeitnot": z3["zeitnot"],
        "fallbacks": z3["fallbacks"],
        "ratings": q_ratings,
        "human_band": ({"band": band_name, "aim": human_qband["aim"], "z3": human_qband.get("z3")}
                       if human_qband else None),
    }
    checks.append(quality_check(metrics["quality"]))

    return {"metrics": metrics, "checks": checks, "blunders": blunder_moves,
            "not_built": [{"name": n, "why": w, "status": st_} for n, w, st_ in NOT_BUILT],
            "games": [{k: v for k, v in g.items() if k not in ("moves", "pgn")} for g in games]}


def s_checks(ok_games: list[dict], cfg: dict, human_preset: dict | None = None) -> tuple[list[dict], dict]:
    """Addendum S with W3-W4: resigning (S1), blind spots (S2) and misclicks (S3), with the S5 figures behind them."""
    by_game = {g["index"]: [dict(m, game=g["index"]) for m in g["moves"]] for g in ok_games}
    f = tells.compute(ok_games, by_game, tuple(cfg["blind_spot"]["themes"]))
    cards = []
    logged = any("own_win_pct" in m for ms in by_game.values() for m in ms)
    if not logged:
        cards.append(chk("s1_resign", "Resigning (S1)", "na", "This engine version does not log S1 (no resigning)."))
    elif not f["resigned"]:
        cards.append(chk("s1_resign", "Resigning (S1)", "na",
                         f"No resignations in {f['losses']} lost games (games lost by mate played on for "
                         f"{(f['hopeless_moves_mated_mean'] or 0):.1f} hopeless moves on average)."))
    else:
        premature = f["resign_10pct_share"]
        prem_n = f["resign_evals"]
        prem_k = f["resign_10pct_count"]
        prem_ci = wilson_interval(prem_k, prem_n)
        worst_wp = f["resign_judge_win_pct_max"]
        jl = (human_preset or {}).get("judged_losses") or {}
        h_prem = jl.get("resign_10pct_share")
        h_prem_ci = jl.get("resign_10pct_ci")
        if premature is None:
            st = "na"
        elif h_prem is not None:
            overlap = prem_ci and h_prem_ci and prem_ci[0] <= h_prem_ci[1]
            st = "pass" if (premature <= h_prem + 0.05 or overlap) else "warn" if premature <= h_prem + 0.15 else "fail"
        else:
            st = "pass" if premature <= 0.05 else "warn" if premature <= 0.15 else "fail"

        nt_share = f["resign_share_not_time"]
        nt_txt = f"{f['resigned']} of {f['losses_not_time']} non-time losses ({nt_share:.1%})" if nt_share is not None else f"{f['resigned']} of {f['losses']} losses"
        prem_txt = (f"The judge gave 10%+ to win in {prem_k} of {prem_n} resigned positions ({premature:.1%}"
                    + (f", 95% CI {prem_ci[0]:.1%} to {prem_ci[1]:.1%}" if prem_ci else "") + ")") if premature is not None else "No resign position evals"
        h_part = ""
        if human_preset:
            h_nt = human_preset.get("resign_share_not_time")
            h_hm = jl.get("hopeless_moves_mean")
            h_part = (f" Lichess {human_preset['aim']}: "
                      + (f"{h_nt:.1%} of non-time losses resigned" if h_nt is not None else "no non-time-loss resign share")
                      + (f", {h_prem:.1%} with 10%+ to win" if h_prem is not None else "")
                      + (f", {h_hm:.2f} hopeless moves" if h_hm is not None else "") + ".")
        details = [
            f"All losses: {f['resigned']} resigned, {f['time_losses']} lost on time ({f['time_loss_share']:.1%}). "
            f"Resigned games had {(f['hopeless_moves_resigned_mean'] or 0):.2f} hopeless moves at the end; "
            f"highest judge win% at resignation: {(worst_wp or 0):.1f}%.",
            f"Draws overall: {f['draw_share']:.1%} ({f['draws']}/{f['games']}); repetition {f['repetition_share']:.1%}."
            + (f" Vs Maia: {f['maia_draw_share']:.1%} as played ({f['maia_draws']}/{f['maia_games']}), "
               f"{f['maia_draw_share_adj']:.1%} with S1 opponent resigning ({f['maia_draws_adj']:.1f}/{f['maia_games']})."
               if f.get("maia_games") else ""),
        ]
        if human_preset and human_preset.get("draw_share") is not None:
            details.append(f"Lichess {human_preset['aim']} draws: {human_preset['draw_share']:.1%} "
                           f"(time losses {human_preset.get('time_loss_share_of_losses', 0):.1%}).")
        cards.append(chk(
            "s1_resign", "Resigning (S1, W3-W4)", st,
            f"Moodfish resigned {nt_txt} (all losses: {f['resign_share']:.1%}). {prem_txt}. "
            f"Lost games had {(f['hopeless_moves_mean'] or 0):.2f} hopeless moves (win% 2 or less) at the end on average.{h_part}",
            details,
            "S1 with W4: resign share is measured over lost games not lost on time; premature-resign check compares the share of resignations "
            "where the judge gives 10%+ to win against the Lichess human share."))
    themed, unthemed = f["themed_fit_share"], f["unthemed_chance_fit_share"]
    if not f["themed_games"] and not f["unthemed_games"]:
        cards.append(chk("s2_blind_spot", "Blind spots (S2)", "na", "This engine version does not log S2."))
    elif f["themed_blunders"] < 20 or themed is None or unthemed is None:
        cards.append(chk("s2_blind_spot", "Blind spots (S2)", "na",
                         f"Only {f['themed_blunders']} blunders and slips in themed games (needs 20)."))
    else:
        st = "pass" if themed > unthemed else "warn"
        cards.append(chk(
            "s2_blind_spot", "Blind spots (S2)", st,
            f"{f['themed_games']} games had a blind spot, {f['unthemed_games']} had none. In themed games {themed:.0%} of "
            f"{f['themed_blunders']} blunders and slips fitted the game's theme; in the others {unthemed:.0%} of "
            f"{f['unthemed_blunders']} fitted a theme by chance.",
            ["Blunders and slips by theme fitted: " + ", ".join(f"{k} {v}" for k, v in sorted(f["theme_counts"].items()))],
            "S2: a themed game's blunders fit its theme more often than chance."))
    if not any("misclick_roll" in m for ms in by_game.values() for m in ms):
        cards.append(chk("s3_misclick", "Misclicks (S3)", "na", "This engine version does not log S3."))
    else:
        mc = cfg["misclick"]
        st = "fail" if f["misclicks_max_per_game"] > mc["max_per_game"] else "pass" if f["misclicks"] else "warn"
        cards.append(chk(
            "s3_misclick", "Misclicks (S3)", st,
            f"{f['misclicks']} misclicks in {f['own_moves']} moves ({f['misclicks_per_1000']:.1f} per 1000; the setting is "
            f"{1000 * mc['chance_per_move']:.1f} per 1000, x{mc['fast_multiplier']:g} on quick moves). At most "
            f"{f['misclicks_max_per_game']} in a game.",
            [], f"S3: at most {mc['max_per_game']} a game. Warn if none happened."))
    return cards, f


def verdict(checks: list[dict]) -> dict:
    c = Counter(x["status"] for x in checks)
    return {k: c.get(k, 0) for k in ("pass", "warn", "fail", "na")}
