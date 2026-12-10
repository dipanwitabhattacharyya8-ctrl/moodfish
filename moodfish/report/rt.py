"""Milestone 3.5's checks (Addendum A11, with P): repertoire, regime change, clock, time trouble, long think,
candidate set, novelty, and the log-normal think times (C6, C18).

Each check returns the same card shape as metrics.chk. Statistical tests use Mann-Whitney U with the normal
approximation (A notes 7: non-parametric, p < 0.01).
"""

from __future__ import annotations

import math
import statistics
from collections import Counter, defaultdict

from moodfish.report.tells import mean_interval, ratio_ci, wilson_interval

JUDGED = {"normal", "fallback", "blunder", "slip", "misclick"}
SELECTED = {"normal", "blunder", "slip"}   # moves chosen from the considered set (A5); fallbacks, mates and book moves are not
PLY_BINS = ("<=60", "61-90", "91-120", ">120")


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


def _ply_bin(plies: int) -> str:
    if plies <= 60:
        return "<=60"
    if plies <= 90:
        return "61-90"
    if plies <= 120:
        return "91-120"
    return ">120"


def _quantile(sorted_xs: list[float], q: float) -> float | None:
    if not sorted_xs:
        return None
    pos = q * (len(sorted_xs) - 1)
    lo = int(pos)
    hi = min(lo + 1, len(sorted_xs) - 1)
    return sorted_xs[lo] + (sorted_xs[hi] - sorted_xs[lo]) * (pos - lo)


def rt_checks(ok_games: list[dict], all_moves: list[dict], cfg: dict, meta: dict, fit_end: dict | None,
              human_preset: dict | None = None, human_thinks: dict | None = None) -> tuple[list[dict], dict]:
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

    # 3. Clock conservation, and time forfeits (W3-W4: Lichess human target, bin-reweighted by game length when available)
    ends = [g["clock"]["end_ms"] for g in ok_games if g.get("clock")]
    flags = sum(1 for g in ok_games if g.get("termination") == "time forfeit")
    m["clock"] = {"games": len(ends), "mean_end_ms": _mean(ends), "flags": flags, "setting": clock}
    if not clock or not ends:
        checks.append(card("a11_clock", "Clock conservation (A11)", "na", "No clock in this run (use --clock, for example 10+0)."))
    else:
        initial = clock["initial_ms"]
        budget = initial + clock["inc_ms"] * 40
        cls = clock.get("class")
        if not clock["inc_ms"] and (fit_end or {}).get(f"{cls}-sd"):
            cls = f"{cls}-sd"   # the same kind of clock without an increment (sudden death)
        exp = (fit_end or {}).get(cls) or (fit_end or {}).get("all")
        timed_g = [g for g in ok_games if g.get("clock")]
        end_shares = [g["clock"]["end_ms"] / budget for g in timed_g]
        frac = _mean(end_shares)
        raw_ci = mean_interval(end_shares)
        by_bin: dict[str, list[float]] = {b: [] for b in PLY_BINS}
        for g in timed_g:
            plies = g.get("plies") if g.get("plies") is not None else len(g.get("moves") or []) * 2
            by_bin[_ply_bin(plies)].append(g["clock"]["end_ms"] / budget)
        mood_bins = {
            b: {"n": len(xs), "share": len(xs) / len(timed_g), "mean": _mean(xs),
                "ci": list(mean_interval(xs)) if mean_interval(xs) else None}
            for b, xs in by_bin.items()
        }
        m["clock"].update(fraction=frac, raw_ci=list(raw_ci) if raw_ci else None, expected=exp, by_plies=mood_bins)

        h_clock = (human_preset or {}).get("clock_left") or {}
        h_bins = h_clock.get("by_plies") or {}
        pop = [b for b in PLY_BINS if mood_bins[b]["n"] > 0 and (h_bins.get(b) or {}).get("share_of_sides")]
        if h_bins and pop:
            w_tot = sum(h_bins[b]["share_of_sides"] for b in pop)
            rew = sum(h_bins[b]["share_of_sides"] * mood_bins[b]["mean"] for b in pop) / w_tot
            h_target = sum(h_bins[b]["share_of_sides"] * h_bins[b]["mean"] for b in pop if h_bins[b].get("mean") is not None) / w_tot
            var = 0.0
            for b in pop:
                wb = h_bins[b]["share_of_sides"] / w_tot
                xs = by_bin[b]
                if len(xs) > 1:
                    mu_b = sum(xs) / len(xs)
                    s2 = sum((x - mu_b) ** 2 for x in xs) / (len(xs) - 1)
                    var += (wb ** 2) * (s2 / len(xs))
            half = 1.96 * math.sqrt(var) if var > 0 else None
            rew_ci = [rew - half, rew + half] if half is not None else None
            m["clock"].update(reweighted_fraction=rew, reweighted_ci=rew_ci, human_target=h_target,
                              human_source="lichess", human_sides=h_clock.get("sides"))
            st = "pass" if abs(rew - h_target) <= 0.10 * h_target else "warn"
            ci_txt = f" (95% CI {rew_ci[0]:.1%} to {rew_ci[1]:.1%})" if rew_ci else ""
            head = (f"With a {clock['label']} clock Moodfish ended its games with {m['clock']['mean_end_ms'] / 1000:.0f} s on average "
                    f"({frac:.1%} raw; {rew:.1%} reweighted to the human game-length mix{ci_txt}). Lichess {human_preset['aim']} players "
                    f"at {clock['label']} end with {h_target:.1%} ({h_clock.get('sides', 0):,} sides; target {h_target * 0.9:.1%} to {h_target * 1.1:.1%}). "
                    f"{flags} game{'s' if flags != 1 else ''} lost on time.")
            details = [
                "By game length (plies): " + "; ".join(
                    f"{b}: Moodfish {mood_bins[b]['mean']:.1%} ({mood_bins[b]['n']}, {mood_bins[b]['share']:.0%}) vs "
                    f"Lichess {h_bins[b]['mean']:.1%} ({h_bins[b]['share_of_sides']:.0%})"
                    for b in pop
                ) + ".",
                "Time is simulated in the test report (P4): each move's think time is taken off a simulated clock; the run itself is as fast as before.",
            ]
            if exp:
                details.append(f"Region OTB reference ({cls}, unadjusted): {exp['mean']:.0%} ({exp['n']:,} game sides).")
            checks.append(card(
                "a11_clock", "Clock conservation (A11, W3-W4)", st, head, details,
                "A11 with W3-W4: clock left at the end compared within game-length bins and reweighted to the Lichess mix; within 10% of the human target."))
        else:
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

    # 3b. Long thinks over 10% of starting clock (X2-X3, length-reweighted like W4 clock card)
    timed_games = [g for g in ok_games if g.get("clock") and g.get("moves")]
    if not clock or not timed_games:
        m["think_over_10pct"] = {"games": 0}
        checks.append(card("w6_long_think", "Thinks over 10% of starting time (X2-X3)", "na", "No timed games with moves in this run."))
    else:
        start_ms = clock["initial_ms"]
        limit_ms = 0.10 * start_ms
        over_flags = [1.0 if any((x.get("think_ms") or 0) > limit_ms for x in g["moves"]) else 0.0 for g in timed_games]
        sides_over = int(sum(over_flags))
        n_tg = len(timed_games)
        share_over = sides_over / n_tg
        ci_over = wilson_interval(sides_over, n_tg)
        by_bin_lt: dict[str, list[float]] = {b: [] for b in PLY_BINS}
        for g, flag in zip(timed_games, over_flags):
            plies = g.get("plies") if g.get("plies") is not None else len(g.get("moves") or []) * 2
            by_bin_lt[_ply_bin(plies)].append(flag)
        lt_bins = {
            b: {"n": len(xs), "share": len(xs) / n_tg, "mean": _mean(xs),
                "ci": list(wilson_interval(int(sum(xs)), len(xs))) if xs else None}
            for b, xs in by_bin_lt.items()
        }
        rew_lt, rew_lt_ci = None, None
        h_clock_lt = (human_preset or {}).get("clock_left") or {}
        h_bins_lt = h_clock_lt.get("by_plies") or {}
        pop_lt = [b for b in PLY_BINS if lt_bins[b]["n"] > 0 and (h_bins_lt.get(b) or {}).get("share_of_sides")]
        if h_bins_lt and pop_lt:
            w_tot = sum(h_bins_lt[b]["share_of_sides"] for b in pop_lt)
            rew_lt = sum(h_bins_lt[b]["share_of_sides"] * lt_bins[b]["mean"] for b in pop_lt) / w_tot
            var = 0.0
            for b in pop_lt:
                wb = h_bins_lt[b]["share_of_sides"] / w_tot
                xs = by_bin_lt[b]
                if len(xs) > 1:
                    mu_b = sum(xs) / len(xs)
                    s2 = sum((x - mu_b) ** 2 for x in xs) / (len(xs) - 1)
                    var += (wb ** 2) * (s2 / len(xs))
            half = 1.96 * math.sqrt(var) if var > 0 else None
            rew_lt_ci = [max(0.0, rew_lt - half), min(1.0, rew_lt + half)] if half is not None else None

        move_shares = sorted(x["think_ms"] / start_ms for x in timed if start_ms > 0)
        moves_over = sum(1 for s in move_shares if s > 0.10)
        p99 = _quantile(move_shares, 0.99)
        p999 = _quantile(move_shares, 0.999)
        m["think_over_10pct"] = {
            "games": n_tg, "sides_over": sides_over, "share": share_over,
            "ci": list(ci_over) if ci_over else None,
            "reweighted_share": rew_lt, "reweighted_ci": rew_lt_ci, "by_plies": lt_bins,
            "moves": len(move_shares), "moves_over": moves_over,
            "p99_share": p99, "p999_share": p999, "limit_s": limit_ms / 1000.0,
            "human": human_thinks,
            "human_target": human_thinks.get("side_over_10pct_share") if human_thinks else None,
        }
        ht_txt = ""
        val = rew_lt if rew_lt is not None else share_over
        val_ci = rew_lt_ci if rew_lt_ci is not None else (list(ci_over) if ci_over else None)
        if human_thinks and human_thinks.get("side_over_10pct_share") is not None:
            hs = human_thinks["side_over_10pct_share"]
            hci = human_thinks.get("side_over_10pct_ci")
            ht_txt = f" Lichess {clock['label']} humans: {hs:.1%}" + (f" (95% CI {hci[0]:.1%} to {hci[1]:.1%})." if hci else ".")
            overlap = val_ci and hci and val_ci[0] <= hci[1] and val_ci[1] >= hci[0]
            st = "pass" if (abs(val - hs) <= 0.05 or overlap) else "warn"
        else:
            st = "pass" if sides_over == 0 else "warn"
        ci_txt = f" (95% CI {val_ci[0]:.1%} to {val_ci[1]:.1%})" if val_ci else ""
        rate_txt = (f"{share_over:.1%} raw; {rew_lt:.1%} reweighted to the human game-length mix{ci_txt}"
                    if rew_lt is not None else f"{share_over:.1%}{ci_txt}")
        head = (f"{sides_over} of {n_tg} game sides ({rate_txt}) had a think over 10% of the start ({limit_ms / 1000:.0f} s); "
                f"{moves_over} of {len(move_shares):,} moves.{ht_txt}")
        det = [f"Think as a share of starting clock: 99th percentile {p99:.1%} ({p99 * start_ms / 1000:.1f} s), "
               f"99.9th percentile {p999:.1%} ({p999 * start_ms / 1000:.1f} s)." if p99 is not None else ""]
        if pop_lt:
            det.append("By game length (plies): " + "; ".join(
                f"{b}: Moodfish {lt_bins[b]['mean']:.1%} ({lt_bins[b]['n']}, {lt_bins[b]['share']:.0%}, human mix {h_bins_lt[b]['share_of_sides']:.0%})"
                for b in pop_lt
            ) + ".")
        if human_thinks and human_thinks.get("p99_share") is not None:
            det.append(f"Lichess ({human_thinks.get('sides', 0):,} sides): 99th pct {human_thinks['p99_share']:.1%}, "
                       f"99.9th pct {human_thinks['p999_share']:.1%}.")
        checks.append(card("w6_long_think", "Thinks over 10% of starting time (X2-X3)", st, head, det,
                           "X2-X3: length-reweighted share of game sides with any think over 10% of starting clock within 5 points of Lichess (with X2 99.9th-pct cap)."))

    # 4. Time trouble (A11, with Q1 and W4): time-trouble moves blunder (per-game blunders plus Q1's slips) about 1.8 times as
    # often as an average move. W4 also measures the judged 150+ cp loss rate in time trouble vs other moves.
    judged = [x for x in all_moves if x["kind"] in JUDGED]
    zt = [x for x in judged if x.get("zeitnot_active")]
    other_zt = [x for x in judged if x.get("zeitnot_active") is False]
    bad = lambda xs: sum(1 for x in xs if x["kind"] in ("blunder", "slip"))
    avg = (sum(1 for x in judged if x["kind"] == "blunder") / len(judged)) if judged else None
    slips = [x for x in all_moves if x["kind"] == "slip"]
    # Q1: a fired roll that finds no move carries over, so a roll is counted once (where it fired) and every
    # attempt that found nothing is counted with its reason.
    attempts = [x for x in all_moves if x.get("slip_fired")]
    rolls = [x for x in attempts if not x.get("slip_carried")]
    carried = [x for x in attempts if x.get("slip_carried")]

    zt_150 = sum(1 for x in zt if (x.get("loss") or 0) >= 150)
    ot_150 = sum(1 for x in other_zt if (x.get("loss") or 0) >= 150)
    zt_150_rate = (zt_150 / len(zt)) if zt else None
    ot_150_rate = (ot_150 / len(other_zt)) if other_zt else None
    ratio_150 = (zt_150_rate / ot_150_rate) if (zt_150_rate is not None and ot_150_rate) else None
    ratio_150_ci = ratio_ci(zt_150, len(zt), ot_150, len(other_zt))
    judged_150 = {
        "zeitnot": {"moves": len(zt), "big_150_count": zt_150, "big_150_rate": zt_150_rate,
                    "big_150_ci": list(wilson_interval(zt_150, len(zt))) if zt else None},
        "other": {"moves": len(other_zt), "big_150_count": ot_150, "big_150_rate": ot_150_rate,
                  "big_150_ci": list(wilson_interval(ot_150, len(other_zt))) if other_zt else None},
        "ratio": ratio_150, "ratio_ci": list(ratio_150_ci) if ratio_150_ci else None,
    }

    m["zeitnot"] = {"moves": len(zt), "blunder_rate": (bad(zt) / len(zt)) if zt else None, "average_rate": avg,
                    "slips": len(slips), "slip_rolls_fired": len(rolls), "slip_attempts": len(attempts),
                    "slips_carried_over": sum(1 for x in carried if x["kind"] == "slip"),
                    "slip_reasons": dict(Counter(x.get("slip_reason") or "unknown" for x in attempts if x["kind"] != "slip")),
                    "games_reaching_it": len({x["game"] for x in zt}),
                    "judged_150": judged_150}
    if len(zt) < 30 or not avg:
        checks.append(card("a11_zeitnot", "Time trouble raises the blunder rate (A11, Q1)", "na",
                           f"Only {len(zt)} judged moves were played in time trouble (needs 30)."
                           + (f" {m['zeitnot']['games_reaching_it']} games reached it." if clock else " No clock in this run.")))
    else:
        ratio = m["zeitnot"]["blunder_rate"] / avg
        st = "pass" if ratio > 1.5 else "warn"
        zt_details = [f"{m['zeitnot']['games_reaching_it']} games reached time trouble."]
        if ratio_150 is not None:
            r150_txt = (f"W4 judged 150+ cp loss rate: {zt_150}/{len(zt)} ({zt_150_rate:.1%}) in time trouble vs "
                        f"{ot_150}/{len(other_zt)} ({ot_150_rate:.1%}) on other moves ({ratio_150:.2f}x"
                        + (f", 95% CI {ratio_150_ci[0]:.2f} to {ratio_150_ci[1]:.2f}" if ratio_150_ci else "") + ").")
            hz = (human_preset or {}).get("judged_zeitnot")
            if hz and hz.get("ratio") is not None:
                r150_txt += (f" Lichess {human_preset['aim']}: {hz['zeitnot']['big_150_rate']:.1%} "
                             f"({hz['zeitnot']['big_150_count']}/{hz['zeitnot']['moves']}) vs "
                             f"{hz['other']['big_150_rate']:.1%} ({hz['other']['big_150_count']}/{hz['other']['moves']}; "
                             f"{hz['ratio']:.2f}x).")
            zt_details.append(r150_txt)
        if m["zeitnot"]["slip_reasons"]:
            zt_details.append(f"Slip attempts that found no move ({len(attempts)} attempts in all): "
                              + ", ".join(f"{k} {v}" for k, v in m["zeitnot"]["slip_reasons"].items()))
        checks.append(card(
            "a11_zeitnot", "Time trouble raises the blunder rate (A11, Q1)", st,
            f"In time trouble {m['zeitnot']['blunder_rate']:.1%} of {len(zt)} judged moves were blunders or slips, against {avg:.1%} "
            f"for an average move ({ratio:.1f} times). {len(slips)} time-trouble slips were played ({len(rolls)} slip rolls fired, "
            f"{m['zeitnot']['slips_carried_over']} of the slips after a roll carried over); "
            "they are counted apart from the per-game blunders, so the F3 checks don't include them."
            + (f" Judged 150+ cp rate: {zt_150_rate:.1%} vs {ot_150_rate:.1%} ({ratio_150:.2f}x)." if ratio_150 is not None else ""),
            zt_details,
            f"A11 with Q1: the logged blunder+slip rate in time trouble is more than 1.5 times an average move's (Q1 aims at {cfg['clock']['zeitnot_blunder_multiplier']} times). "
            "W4 also reports the judged 150+ cp loss rate in time trouble vs other moves beside the Lichess baseline. Few moves make this noisy, so a miss is a warn."))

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
