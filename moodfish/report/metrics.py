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
}


def pl(n: int, word: str) -> str:
    """'1 blunder', '2 blunders'."""
    return f"{n} {word}" + ("" if n == 1 else "s")


def pawns(cp: float, sign: bool = True) -> str:
    return f"{cp / 100:+.1f}" if sign else f"{cp / 100:.1f}"


def chk(cid, title, status, headline, details=None, criterion="", fix=None, data=None) -> dict:
    return {"id": cid, "title": title, "status": status, "headline": headline,
            "details": details or [], "criterion": criterion, "fix": fix, "data": data or {}}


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
    """For each blunder: how many moves tilted afterwards, and whether that run was cut short."""
    out = []
    for i, m in enumerate(game_moves):
        if m["kind"] != "blunder":
            continue
        run, cut = 0, False
        for nxt in game_moves[i + 1:]:
            if nxt["tilt"] > 0:
                if nxt["kind"] == "blunder":
                    cut = True
                    break
                run += 1
            else:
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
        st = "warn" if far else "pass"
        direction = "stronger" if (strength["kind"] == "at_least" or (strength["est"] or 0) > centre) else "weaker"
        head = (f"Moodfish plays at {txt} on Stockfish's own rating scale. "
                + (f"That is much {direction} than the {centre:.0f} the config aims for." if far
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
        fix5 = ("Blunders only happen when a per-move roll comes up AND a suitable move exists, so many games that planned blunders never made them. "
                "Fix: pick the blunder moments when the game starts (and retry until a suitable move shows up) instead of rolling on every move.")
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
                      fix="Same fix as above: schedule the blunders at the start of the game so a planned blunder is not lost." if short else None))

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
                      fix=("In this stand-in the Elo only nudges a probability temperature, so a +/-150 roll barely changes which moves are picked. "
                           "It becomes real once Maia supplies Elo-specific moves (milestone 2); until then I would not tune it. "
                           "(Addendum A16 also replaces the per-game form with sessions.)") if st != "pass" else None))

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
                      fix=("In this stand-in a 250 Elo drop only raises a probability temperature by about 20 cp, so tilt is nearly invisible by construction. "
                           "It becomes real once Maia supplies Elo-specific moves (milestone 2). Until then, the quick lever is a larger tilt.veto_extra_cp, but I would wait for Maia.") if st in ("warn", "fail") else None))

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

    blunder_list = []
    for m in blunder_moves:
        blunder_list.append(m)
    return {"metrics": metrics, "checks": checks, "blunders": blunder_list,
            "games": [{k: v for k, v in g.items() if k not in ("moves", "pgn")} for g in games]}


def verdict(checks: list[dict]) -> dict:
    c = Counter(x["status"] for x in checks)
    return {k: c.get(k, 0) for k in ("pass", "warn", "fail", "na")}
