"""Milestone 3.5's checks (Addendum A11, with P): repertoire, regime change, clock, time trouble, long think,
candidate set, novelty, and the log-normal think times (C6, C18).

Each check returns the same card shape as metrics.chk. Statistical tests use Mann-Whitney U with the normal
approximation (A notes 7: non-parametric, p < 0.01).
"""

from __future__ import annotations

import math
import statistics
from collections import Counter, defaultdict

JUDGED = {"normal", "fallback", "blunder", "slip", "misclick"}
SELECTED = {"normal", "blunder", "slip"}   # moves chosen from the considered set (A5); fallbacks, mates and book moves are not


def card(cid, title, status, headline, details=None, criterion="", fix=None) -> dict:
    return {"id": cid, "title": title, "status": status, "headline": headline, "details": details or [],
            "criterion": criterion, "fix": fix, "data": None}


def mann_whitney_p(xs: list[float], ys: list[float]) -> float | None:
    """Two-sided p-value that xs and ys come from the same distribution (normal approximation, tie-corrected)."""
    n1, n2 = len(xs), len(ys)
    if n1 < 5 or n2 < 5:
        return None
    pooled = sorted([(v, 0) for v in xs] + [(v, 1) for v in ys])
    ranks = [0.0] * len(pooled)
    ties = 0.0
    i = 0
    while i < len(pooled):
        j = i
        while j + 1 < len(pooled) and pooled[j + 1][0] == pooled[i][0]:
            j += 1
        for k in range(i, j + 1):
            ranks[k] = (i + j) / 2 + 1
        t = j - i + 1
        ties += t ** 3 - t
        i = j + 1
    r1 = sum(r for r, (_, g) in zip(ranks, pooled) if g == 0)
    u = r1 - n1 * (n1 + 1) / 2
    n = n1 + n2
    var = n1 * n2 / 12 * ((n + 1) - ties / (n * (n - 1)))
    if var <= 0:
        return 1.0
    z = (u - n1 * n2 / 2) / math.sqrt(var)
    return math.erfc(abs(z) / math.sqrt(2))


def _mean(xs):
    xs = [x for x in xs if x is not None]
    return sum(xs) / len(xs) if xs else None


def _p(p):
    return "n/a" if p is None else ("< 0.0001" if p < 1e-4 else f"{p:.4f}")


def rt_checks(ok_games: list[dict], all_moves: list[dict], cfg: dict, meta: dict, fit_end: dict | None) -> tuple[list[dict], dict]:
    checks, m = [], {}
    clock = meta.get("clock")
    timed = [x for x in all_moves if x.get("think_ms") is not None]
    rep_moves = [x for x in all_moves if x.get("in_repertoire")]
    out_moves = [x for x in all_moves if not x.get("in_repertoire") and x["kind"] in JUDGED]

    # 1. Repertoire consistency
    whites = [g for g in ok_games if g["color"] == "white" and g["moves"]]
    first = Counter(g["moves"][0]["uci"] for g in whites if g["moves"][0]["ply"] == 0)
    by_pos = defaultdict(set)
    for x in all_moves:
        if x["kind"] == "book" and x["ply"] < 12:
            by_pos[x["fen"].rsplit(" ", 2)[0]].add(x["uci"])
    repeated = {k: v for k, v in by_pos.items() if len(v) > 1}
    errors = sum(1 for x in rep_moves if x.get("in_book_error"))
    systems = Counter(x.get("repertoire_system") for x in all_moves if x.get("repertoire_system"))
    m["repertoire"] = {"white_first_moves": dict(first), "positions_seen": len(by_pos), "positions_with_two_moves": len(repeated),
                       "repertoire_moves": len(rep_moves), "in_book_errors": errors,
                       "systems": dict(systems)}
    rcfg = cfg["repertoire"]
    if not rcfg["enabled"] or not rep_moves:
        checks.append(card("a11_repertoire", "Repertoire consistency (A11)", "na", "No repertoire moves (the repertoire is off or no game used it)."))
    else:
        ok = (len(first) <= 1 if rcfg["consistent"] else True) and not repeated
        checks.append(card(
            "a11_repertoire", "Repertoire consistency (A11)", "pass" if ok else "fail",
            f"As White the first move was {', '.join(f'{k} in {v} games' for k, v in first.most_common())}. "
            f"In {len(by_pos)} different early positions where Moodfish played from memory, "
            f"{'each always got the same move' if not repeated else f'{len(repeated)} got more than one memorised move'}. "
            f"{len(rep_moves)} moves were in the repertoire; {errors} of them ({errors / len(rep_moves):.1%}) were memory slips "
            f"(setting {rcfg['in_book_error_rate']:.0%}).",
            [f"Systems used: " + ", ".join(f"{k} ({v} moves)" for k, v in systems.most_common())],
            "A11: with consistent = true, the first move as White is the same in every game, and the repertoire gives the same move in the same position."))

    # 2. Regime change
    in_loss = [x["loss"] for x in rep_moves]
    out_loss = [x["loss"] for x in out_moves]
    in_think = [x["think_ms"] for x in rep_moves if x.get("think_ms") is not None]
    out_think = [x["think_ms"] for x in out_moves if x.get("think_ms") is not None]
    p_loss = mann_whitney_p(in_loss, out_loss)
    p_think = mann_whitney_p(in_think, out_think)
    m["regime"] = {"in_loss": _mean(in_loss), "out_loss": _mean(out_loss), "p_loss": p_loss,
                   "in_think_ms": _mean(in_think), "out_think_ms": _mean(out_think), "p_think": p_think,
                   "n_in": len(in_loss), "n_out": len(out_loss)}
    if p_loss is None or (clock and p_think is None):
        checks.append(card("a11_regime", "Regime change at the end of the repertoire (A11)", "na", "Too few moves in or out of the repertoire."))
    else:
        loss_ok = m["regime"]["in_loss"] < m["regime"]["out_loss"] and p_loss < 0.01
        think_ok = (not clock) or (m["regime"]["in_think_ms"] < m["regime"]["out_think_ms"] and p_think < 0.01)
        checks.append(card(
            "a11_regime", "Regime change at the end of the repertoire (A11)", "pass" if loss_ok and think_ok else "fail",
            f"In the repertoire moves lost {m['regime']['in_loss']:.0f} cp on average, out of it {m['regime']['out_loss']:.0f} cp (p {_p(p_loss)})"
            + (f"; they took {m['regime']['in_think_ms'] / 1000:.1f} s against {m['regime']['out_think_ms'] / 1000:.1f} s (p {_p(p_think)})." if clock else "; no clock in this run, so no think times."),
            [f"{len(in_loss)} repertoire moves, {len(out_loss)} judged moves out of it."],
            "A11: in-book moves lose less and are faster than out-of-book moves, both significant at p < 0.01 (Mann-Whitney U)."))

    # 3. Clock conservation, and time forfeits
    ends = [g["clock"]["end_ms"] for g in ok_games if g.get("clock")]
    flags = sum(1 for g in ok_games if g.get("termination") == "time forfeit")
    m["clock"] = {"games": len(ends), "mean_end_ms": _mean(ends), "flags": flags, "setting": clock}
    if not clock or not ends:
        checks.append(card("a11_clock", "Clock conservation (A11)", "na", "No clock in this run (use --clock, for example 10+0)."))
    else:
        initial = clock["initial_ms"]
        cls = clock.get("class")
        if not clock["inc_ms"] and (fit_end or {}).get(f"{cls}-sd"):
            cls = f"{cls}-sd"   # the same kind of clock without an increment (sudden death)
        exp = (fit_end or {}).get(cls) or (fit_end or {}).get("all")
        frac = m["clock"]["mean_end_ms"] / (initial + clock["inc_ms"] * 40)
        m["clock"].update(fraction=frac, expected=exp)
        if not exp:
            st, tail = "na", "There is no fitted human value to compare with (data/think_time.json)."
        else:
            st = "pass" if abs(frac - exp["mean"]) <= 0.10 * exp["mean"] else "warn"
            tail = (f"Region players in {cls} games end with {exp['mean']:.0%} of their time budget on average ({exp['n']:,} game sides), "
                    f"so the target is {exp['mean'] * 0.9:.0%} to {exp['mean'] * 1.1:.0%}.")
        checks.append(card(
            "a11_clock", "Clock conservation (A11)", st,
            f"With a {clock['label']} clock Moodfish ended its games with {m['clock']['mean_end_ms'] / 1000:.0f} s on average "
            f"({frac:.0%} of its time). {tail} {flags} game{'s' if flags != 1 else ''} lost on time.",
            ["Time is simulated in the test report (P4): each move's think time is taken off a simulated clock; the run itself is as fast as before."],
            "A11: the mean clock left at the end is within 10% of what the human games show for this kind of time control. "
            "Game length matters: games against engines can be longer or shorter than the region players' games, so a miss is a warn, not a fail."))

    # 4. Time trouble (A11, with Q1): time-trouble moves blunder (per-game blunders plus Q1's slips) about 1.8 times as
    # often as an average move. The average move's rate counts only the per-game blunders, over all judged moves.
    judged = [x for x in all_moves if x["kind"] in JUDGED]
    zt = [x for x in judged if x.get("zeitnot_active")]
    bad = lambda xs: sum(1 for x in xs if x["kind"] in ("blunder", "slip"))
    avg = (sum(1 for x in judged if x["kind"] == "blunder") / len(judged)) if judged else None
    slips = [x for x in all_moves if x["kind"] == "slip"]
    # Q1: a fired roll that finds no move carries over, so a roll is counted once (where it fired) and every
    # attempt that found nothing is counted with its reason.
    attempts = [x for x in all_moves if x.get("slip_fired")]
    rolls = [x for x in attempts if not x.get("slip_carried")]
    carried = [x for x in attempts if x.get("slip_carried")]
    m["zeitnot"] = {"moves": len(zt), "blunder_rate": (bad(zt) / len(zt)) if zt else None, "average_rate": avg,
                    "slips": len(slips), "slip_rolls_fired": len(rolls), "slip_attempts": len(attempts),
                    "slips_carried_over": sum(1 for x in carried if x["kind"] == "slip"),
                    "slip_reasons": dict(Counter(x.get("slip_reason") or "unknown" for x in attempts if x["kind"] != "slip")),
                    "games_reaching_it": len({x["game"] for x in zt})}
    if len(zt) < 30 or not avg:
        checks.append(card("a11_zeitnot", "Time trouble raises the blunder rate (A11, Q1)", "na",
                           f"Only {len(zt)} judged moves were played in time trouble (needs 30)."
                           + (f" {m['zeitnot']['games_reaching_it']} games reached it." if clock else " No clock in this run.")))
    else:
        ratio = m["zeitnot"]["blunder_rate"] / avg
        st = "pass" if ratio > 1.5 else "warn"
        checks.append(card(
            "a11_zeitnot", "Time trouble raises the blunder rate (A11, Q1)", st,
            f"In time trouble {m['zeitnot']['blunder_rate']:.1%} of {len(zt)} judged moves were blunders or slips, against {avg:.1%} "
            f"for an average move ({ratio:.1f} times). {len(slips)} time-trouble slips were played ({len(rolls)} slip rolls fired, "
            f"{m['zeitnot']['slips_carried_over']} of the slips after a roll carried over); "
            "they are counted apart from the per-game blunders, so the F3 checks don't include them.",
            [f"{m['zeitnot']['games_reaching_it']} games reached time trouble."]
            + ([f"Slip attempts that found no move ({len(attempts)} attempts in all): " + ", ".join(f"{k} {v}" for k, v in m["zeitnot"]["slip_reasons"].items())]
               if m["zeitnot"]["slip_reasons"] else []),
            f"A11 with Q1: the rate in time trouble is more than 1.5 times an average move's (Q1 aims at {cfg['clock']['zeitnot_blunder_multiplier']} times). "
            "Few moves make this noisy, so a miss is a warn."))

    # 5. Long think, then a mediocre move
    lt = [x for x in all_moves if x.get("long_think_fired") and x["kind"] in JUDGED and x["kind"] not in ("blunder", "slip")]
    rest = [x for x in all_moves if x.get("long_think_fired") is False and x["kind"] in JUDGED and x["kind"] not in ("blunder", "slip")]
    m["long_think"] = {"moves": len(lt), "mean_loss": _mean([x["loss"] for x in lt]), "rest_mean_loss": _mean([x["loss"] for x in rest]),
                       "mean_think_ms": _mean([x["think_ms"] for x in lt]), "rest_think_ms": _mean([x.get("think_ms") for x in rest])}
    if len(lt) < 15:
        checks.append(card("a11_long_think", "Long think, then a mediocre move (A11)", "na", f"Only {len(lt)} long thinks (needs 15)."))
    else:
        st = "pass" if m["long_think"]["mean_loss"] > m["long_think"]["rest_mean_loss"] else "fail"
        checks.append(card(
            "a11_long_think", "Long think, then a mediocre move (A11)", st,
            f"{len(lt)} long thinks ({m['long_think']['mean_think_ms'] / 1000:.0f} s on average against {m['long_think']['rest_think_ms'] / 1000:.0f} s) "
            f"lost {m['long_think']['mean_loss']:.0f} cp on average, other moves {m['long_think']['rest_mean_loss']:.0f} cp.",
            criterion="A11: moves after a long think lose more on average than the rest (A4's negative time-quality tail)."))

    # 6. Candidate set
    sel = [x for x in all_moves if x["kind"] in SELECTED and x.get("candidate_set")]
    outside = [x for x in sel if x["uci"] not in x["candidate_set"]]
    too_big = [x for x in sel if len(x["candidate_set"]) > cfg["selection"]["candidate_set_size"]]
    fallbacks = sum(1 for x in all_moves if x["kind"] == "fallback")
    sources = Counter(x.get("candidate_set_source") for x in sel)
    m["candidate_set"] = {"moves": len(sel), "outside": len(outside), "too_big": len(too_big), "fallbacks": fallbacks,
                          "sources": dict(sources)}
    if not sel:
        checks.append(card("a11_candidates", "Every move comes from the considered set (A11)", "na", "No moves chosen from a candidate set."))
    else:
        st = "pass" if not outside and not too_big else "fail"
        checks.append(card(
            "a11_candidates", "Every move comes from the considered set (A11)", st,
            f"{len(sel)} normal moves and blunders: {len(outside)} outside their considered set, {len(too_big)} with a set bigger than "
            f"{cfg['selection']['candidate_set_size']}. {fallbacks} moves were fallbacks (nothing in the set was inside the limit; I3's fallbacks, which J2 keeps).",
            ["Set sources: " + ", ".join(f"{k} {v}" for k, v in sources.most_common())],
            "A11 and D4: the chosen move is in the candidate set and the set has at most candidate_set_size moves. "
            "Book moves, forced moves, forced mates, mate misses (F1) and fallbacks are not chosen from the set and are counted apart."))

    # 7. Novelty
    nov_in = [x["novelty_score"] for x in rep_moves if x.get("novelty_score") is not None]
    nov_out = [x["novelty_score"] for x in out_moves if x.get("novelty_score") is not None]
    pairs = [(x["novelty_score"], x.get("limit_novelty_cp") or 0) for x in out_moves if x.get("novelty_score") is not None]
    r = None
    if len(pairs) > 20 and len({a for a, _ in pairs}) > 1 and len({b for _, b in pairs}) > 1:
        r = statistics.correlation([a for a, _ in pairs], [b for _, b in pairs])
    m["novelty"] = {"in_mean": _mean(nov_in), "out_mean": _mean(nov_out), "r_widening": r,
                    "widened_share": (sum(1 for _, b in pairs if b) / len(pairs)) if pairs else None}
    if not nov_out:
        checks.append(card("a11_novelty", "Novelty (A11)", "na", "No novelty scores (the repertoire is off)."))
    else:
        st = "pass" if (m["novelty"]["out_mean"] > (m["novelty"]["in_mean"] or 0) and (r or 0) > 0) else "fail"
        checks.append(card(
            "a11_novelty", "Novelty (A11)", st,
            f"Novelty averaged {m['novelty']['in_mean'] or 0:.2f} in the repertoire and {m['novelty']['out_mean']:.2f} out of it; "
            f"the limit was widened by {cfg['selection']['novelty_penalty_cp']} cp on {m['novelty']['widened_share']:.0%} of moves out of it "
            f"(correlation with novelty {r:+.2f})." if r is not None else
            f"Novelty averaged {m['novelty']['in_mean'] or 0:.2f} in the repertoire and {m['novelty']['out_mean']:.2f} out of it.",
            ["Novelty is the distance from the repertoire lines only (J3): pawn squares away from the nearest position on the player's lines."],
            "A11: out-of-book novelty is higher than in-book on average, and the window widening goes with novelty."))

    # 8. Log-normal think times (C6, C18)
    per_game = defaultdict(list)
    for x in timed:
        per_game[x["game"]].append(x["think_ms"])
    skews, ratios = [], []
    for ts in per_game.values():
        if len(ts) >= 10:
            mu, sd = statistics.fmean(ts), statistics.pstdev(ts)
            if sd > 0:
                skews.append(sum((t - mu) ** 3 for t in ts) / len(ts) / sd ** 3)
            q = sorted(ts)
            p50, p99 = q[len(q) // 2], q[min(len(q) - 1, int(0.99 * len(q)))]
            if p50 > 0:
                ratios.append(p99 / p50)
    by_cell = defaultdict(list)
    for x in timed:
        by_cell[x.get("think_cell") or "?"].append(x["think_ms"])
    m["think"] = {"moves": len(timed), "median_skew": statistics.median(skews) if skews else None,
                  "median_p99_p50": statistics.median(ratios) if ratios else None,
                  "by_cell": {k: {"n": len(v), "median_s": round(statistics.median(v) / 1000, 2)} for k, v in sorted(by_cell.items())}}
    if not skews:
        checks.append(card("c18_lognormal", "Think times are log-normal (C18, C6)", "na", "No think times in this run (no clock)."))
    else:
        st = "pass" if m["think"]["median_skew"] > 0.5 and m["think"]["median_p99_p50"] > 3.0 else "warn"
        checks.append(card(
            "c18_lognormal", "Think times are log-normal (C18, C6)", st,
            f"Per game, the think times' skew is {m['think']['median_skew']:.1f} (median over games) and the slowest move (99th percentile) takes "
            f"{m['think']['median_p99_p50']:.1f} times the typical one.",
            ["Typical think by kind of move: " + ", ".join(f"{k} {v['median_s']} s ({v['n']})" for k, v in m["think"]["by_cell"].items())],
            "C18: per-game think-time skew above 0.5 and P99/P50 above 3."))
    return checks, m
