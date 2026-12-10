"""Plain-English wording shared by the terminal summary and the HTML report."""

from __future__ import annotations

from moodfish.report.metrics import pawns

LABEL = {"pass": "PASS", "warn": "WARN", "fail": "FAIL", "na": "NOT ENOUGH DATA"}


def blunder_story(m: dict, game: dict | None) -> str:
    """One blunder, in words: what was played, what it lost, why it looked fine."""
    why = m.get("why") or {}
    eng = m.get("engine") or {}
    san = why.get("san") or m["san"]
    parts = []
    first = f"Played {san}"
    if why.get("best_san") and why["best_san"] != san:
        first += f" (the best move was {why['best_san']})"
    first += (f". It cost about {m['loss'] / 100:.1f} pawns: the position went from "
              f"{pawns(m['best_cp'])} to {pawns(m['played_cp'])} for Moodfish.")
    parts.append(first)
    g_cp, g_best = eng.get("glance_cp"), eng.get("glance_best_cp")
    if g_cp is not None and g_best is not None:
        parts.append(f"Why it looked fine: a quick shallow look rated it {pawns(g_cp)}, only "
                     f"{abs(g_best - g_cp) / 100:.1f} below the best shallow move ({pawns(g_best)}). "
                     f"A deeper search sees the problem.")
    if why.get("mate_against"):
        parts.append(f"The reply {why.get('reply_san')} leads to a forced checkmate against Moodfish.")
    elif why.get("reply_san"):
        swing = why.get("material_swing", 0)
        if swing <= -2:
            took = f" taking a {why['captured']}" if why.get("captured") else ""
            parts.append(f"What goes wrong: after {why['reply_san']}{took}, Moodfish ends up about {abs(swing)} points of material down within a few moves.")
        else:
            parts.append(f"What goes wrong: after {why['reply_san']} the opponent gets a lasting positional edge (no immediate material loss).")
    return " ".join(parts)


REASONS = {"no_move_in_range": "no good-looking move lost the right amount",
           "allows_mate": "every suitable move allowed a forced mate", "other": "other (see note)"}


def roll_lines(rolls: dict, preset: str) -> list[str]:
    """F2's per-preset blunder diagnostics in words."""
    if not rolls.get("logged"):
        return ["This engine version does not log blunder rolls."]
    lines = [f"Preset {preset}: {rolls['fired']} blunder rolls fired ({rolls['fired_per_game']:.2f} per game), "
             f"{rolls['played']} became blunders ({rolls['blunders_per_game']:.2f} per game)."]
    if rolls["execution"] is not None:
        lines.append(f"Execution rate (played / fired): {rolls['execution']:.0%}.")
    if rolls.get("sources"):
        lines.append("Blunders came from: " + ", ".join(f"{k} {v}" for k, v in sorted(rolls["sources"].items())) + " (H3: Maia first, glance as the fallback).")
    if rolls["reasons"]:
        lines.append("Fired rolls without a blunder: " + "; ".join(
            f"{REASONS.get(k, k)} [{k}]: {v}" for k, v in sorted(rolls["reasons"].items(), key=lambda kv: -kv[1])) + ".")
    lines += [f"Note: {n}" for n in rolls.get("notes", [])]
    return lines


def plain_summary(results: dict, previous: dict | None = None) -> str:
    meta, checks, v = results["meta"], results["checks"], results["verdict"]
    opp_parts = []
    if meta.get("levels"):
        opp_parts.append(f"Stockfish at {', '.join(str(x) for x in meta['levels'])}")
    if meta.get("maia_levels"):
        opp_parts.append(f"Maia at {', '.join(str(x) for x in meta['maia_levels'])}")
    if meta.get("opp_config"):
        opp_parts.append(f"Moodfish ({meta['opp_config']})")
    opp_str = " and ".join(opp_parts) or "Stockfish at none and Maia at none"
    lines = [
        f"MOODFISH TEST REPORT: {meta['label']}",
        f"{meta['games']} games ({meta.get('config', 'config.toml')}) against {opp_str}, "
        f"{meta['started'][:16].replace('T', ' ')}, took {meta['duration_s'] / 60:.1f} min.",
        "",
        f"Overall: {v['pass']} passed, {v['warn']} warnings, {v['fail']} failed"
        + (f", {v['na']} without enough data" if v["na"] else "") + ".",
        *([f"Warnings: {'; '.join(c['title'] for c in checks if c['status'] == 'warn')}."] if v["warn"] else []),
        *([f"Failed: {'; '.join(c['title'] for c in checks if c['status'] == 'fail')}."] if v["fail"] else []),
        "",
        "WHAT PASSED",
    ]
    passed = [c for c in checks if c["status"] == "pass"]
    lines += [f"  + {c['title']}: {c['headline']}" for c in passed] or ["  (nothing)"]
    rest = [c for c in checks if c["status"] != "pass"]
    lines += ["", "WHAT DID NOT PASS, AND WHAT I WOULD FIX"]
    if not rest:
        lines.append("  (nothing)")
    for c in rest:
        lines.append(f"  - [{LABEL[c['status']]}] {c['title']}: {c['headline']}")
        if c.get("fix"):
            lines.append(f"      Fix: {c['fix']}")
    rolls = (results.get("metrics") or {}).get("blunder_rolls")
    if rolls:
        lines += ["", "BLUNDER ROLLS (F2)"] + [f"  . {line}" for line in roll_lines(rolls, str(meta.get("config", "config.toml")))]
    mates = (results.get("metrics") or {}).get("mates") or {}
    if mates.get("table"):
        lines += ["", "FORCED MATES SEEN (F1, W5)"]
        for r in mates["table"]:
            roll_txt = "none" if r["roll"] is None else ("pass" if r["roll"] else "fail")
            tag = "in base" if r["in_base"] else "outside base"
            lines.append(f"  . {r['kind']} (roll {roll_txt}, {tag}): {r['count']} (kept {r['mate_kept']}, lost {r['mate_lost']})")
    if results.get("not_built"):
        lines += ["", "NOT YET BUILT (so not tested)"]
        lines += [f"  . {x['name']}: {x['status']} ({x['why']})" for x in results["not_built"]]
    if previous:
        lines += ["", f"VERSUS PREVIOUS RUN ({previous['meta']['label']})"]
        prev = {c["id"]: c["status"] for c in previous["checks"]}
        changed = [(c["title"], prev[c["id"]], c["status"]) for c in checks if c["id"] in prev and prev[c["id"]] != c["status"]]
        lines += [f"  {t}: {LABEL[a]} -> {LABEL[b]}" for t, a, b in changed] or ["  No check changed status."]
    return "\n".join(lines) + "\n"
