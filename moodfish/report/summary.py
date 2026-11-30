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


def plain_summary(results: dict, previous: dict | None = None) -> str:
    meta, checks, v = results["meta"], results["checks"], results["verdict"]
    lines = [
        f"MOODFISH TEST REPORT: {meta['label']}",
        f"{meta['games']} games against Stockfish at {', '.join(str(x) for x in meta['levels'])} (its own Elo scale), "
        f"{meta['started'][:16].replace('T', ' ')}, took {meta['duration_s'] / 60:.1f} min.",
        "",
        f"Overall: {v['pass']} passed, {v['warn']} warnings, {v['fail']} failed"
        + (f", {v['na']} without enough data" if v["na"] else "") + ".",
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
    if results.get("not_built"):
        lines += ["", "NOT YET BUILT (so not tested)"]
        lines += [f"  . {x['name']}: {x['status']} ({x['why']})" for x in results["not_built"]]
    if previous:
        lines += ["", f"VERSUS PREVIOUS RUN ({previous['meta']['label']})"]
        prev = {c["id"]: c["status"] for c in previous["checks"]}
        changed = [(c["title"], prev[c["id"]], c["status"]) for c in checks if c["id"] in prev and prev[c["id"]] != c["status"]]
        lines += [f"  {t}: {LABEL[a]} -> {LABEL[b]}" for t, a, b in changed] or ["  No check changed status."]
    return "\n".join(lines) + "\n"
