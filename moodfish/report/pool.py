"""Addendum W2 / Step 5: pool several runs of one preset into one set of cards with 95% intervals.

    python -m moodfish.report.pool --label "default-pooled" --out pooled-default RUN1 RUN2 ...

Run and output names are folders under reports/runs unless they are absolute paths.
"""

from __future__ import annotations

import argparse
import copy
import json
import re
from datetime import datetime
from pathlib import Path

from moodfish.config import app_dir, load_config
from moodfish.report import metrics, page, quality, summary, tells
from moodfish.report.tells import mean_interval, opponent_would_resign, ratio_ci, wilson_interval

REPO = app_dir()
RUNS_DIR = REPO / "reports" / "runs"
NOT_IN_OLDER_RUN = "not in the older run"


def under_runs(name: str | Path) -> Path:
    """The one rule for run and output names: under RUNS_DIR unless the path is absolute."""
    p = Path(name)
    return p if p.is_absolute() else RUNS_DIR / p


def resolve_run_dir(name: str | Path) -> Path:
    p = under_runs(name)
    if p.is_dir():
        return p
    raise FileNotFoundError(f"Run directory not found: {p}")


def _load_pgns_by_round(pgn_path: Path) -> dict[int, str]:
    """Extract individual game PGNs keyed by Round integer without touching any other files."""
    if not pgn_path.exists():
        return {}
    text = pgn_path.read_text(encoding="utf-8", errors="replace").strip()
    if not text:
        return {}
    out: dict[int, str] = {}
    for chunk in re.split(r"\n\n+(?=\[Event )", text):
        m = re.search(r'^\[Round "(\d+)"\]', chunk, flags=re.MULTILINE)
        if m:
            out[int(m.group(1))] = chunk
    return out


def load_run_dir(run_dir: Path) -> tuple[dict, list[dict]]:
    res = json.loads((run_dir / "results.json").read_text(encoding="utf-8"))
    by_game: dict[int, list[dict]] = {}
    moves_path = run_dir / "moves.jsonl"
    if moves_path.exists():
        for line in moves_path.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            m = json.loads(line)
            by_game.setdefault(m["game"], []).append(m)
    pgns = _load_pgns_by_round(run_dir / "games.pgn")
    games = []
    for g in res.get("games", []):
        gc = copy.deepcopy(g)
        gc["moves"] = sorted(by_game.get(g["index"], []), key=lambda x: x.get("ply", 0))
        if not gc.get("pgn") and g["index"] in pgns:
            gc["pgn"] = pgns[g["index"]]
        games.append(gc)
    return res, games


def _ci_item(est: float | None, ci: list[float] | tuple[float, float] | None, n: int | None = None, k: int | None = None) -> dict:
    d = {"est": est, "lo": ci[0] if ci else None, "hi": ci[1] if ci else None}
    if n is not None:
        d["n"] = n
    if k is not None:
        d["k"] = k
    return d


def compute_pooled_intervals(pooled_games: list[dict], results: dict, cfg: dict) -> dict:
    """Compute 95% confidence intervals across all pooled games/moves."""
    ok_games = [g for g in pooled_games if g.get("result") in ("win", "draw", "loss")]
    all_moves = [m for g in ok_games for m in g.get("moves", [])]
    m = results["metrics"]
    t = m.get("tells") or {}
    rt = m.get("rt") or {}
    mates = m.get("mates") or {}
    n_games = len(ok_games)

    # F3 (N3: compute error range over sessions when >= 2 sessions present, else Wilson over games)
    blundering = sum(1 for g in ok_games if g.get("blunders", 0) > 0)
    per_bg = [float(g["blunders"]) for g in ok_games if g.get("blunders", 0) > 0]
    f3_share, _, f3_sess_ci, f3_sessions = metrics.session_share_stats(ok_games, lambda g: g.get("blunders", 0) > 0)

    # Q1 logged + judged
    judged = [x for x in all_moves if x.get("kind") in metrics.JUDGED]
    zt = [x for x in judged if x.get("zeitnot_active")]
    zt_bad = sum(1 for x in zt if x.get("kind") in ("blunder", "slip"))
    all_bl = sum(1 for x in judged if x.get("kind") == "blunder")
    zt_info = rt.get("zeitnot") or {}
    j150 = zt_info.get("judged_150") or {}

    # Draws vs Maia (as played and S1-adjusted)
    maia_games = [g for g in ok_games if g.get("opp_kind") == "maia"]
    maia_adj_vals = [
        (0.15 if opponent_would_resign(g, g.get("moves", [])) else 1.0) if g["result"] == "draw" else 0.0
        for g in maia_games
    ]

    # Hopeless moves per lost game
    losses = [g for g in ok_games if g["result"] == "loss"]
    resigned = [g for g in losses if g.get("termination") == "resignation"]
    mated = [g for g in losses if g.get("termination") == "checkmate"]
    hm_all = [float(tells.hopeless_tail(g.get("moves", []))) for g in losses]
    hm_res = [float(tells.hopeless_tail(g.get("moves", []))) for g in resigned]
    hm_mat = [float(tells.hopeless_tail(g.get("moves", []))) for g in mated]

    # Accuracy by phase
    phase_ivs = {}
    for ph in metrics.PHASES:
        xs = [float(x["loss"]) for x in judged if x.get("phase") == ph and x.get("loss") is not None]
        phase_ivs[ph] = _ci_item(sum(xs) / len(xs) if xs else None, mean_interval(xs), n=len(xs))

    # Unplanned 150+ cp ordinary mistakes
    plain = [x for x in all_moves if x.get("kind") in ("normal", "fallback")]
    plain_big = sum(1 for x in plain if (x.get("loss") or 0) >= cfg["blunders"]["min_loss_cp"])

    # Eval curve & top-1 agreement
    steps = [s for g in ok_games for s in tells.curve_steps(g.get("moves", []))]
    swings = sum(1 for s in steps if s > tells.BIG_SWING)
    choice = [x for x in all_moves if (x.get("number") or 0) >= tells.TOP1_FROM_MOVE
              and x.get("kind") != "only" and x.get("judge_best") is not None]
    top1_hits = sum(1 for x in choice if x["uci"] == x["judge_best"])

    # Clocks & thinks
    clk = rt.get("clock") or {}
    lt10 = rt.get("think_over_10pct") or {}
    sess = m.get("sessions") or {}
    mood = m.get("mood") or {}

    f3_item = _ci_item(blundering / n_games if n_games else None,
                       f3_sess_ci if f3_sess_ci is not None else wilson_interval(blundering, n_games),
                       n=n_games, k=blundering)
    if f3_sess_ci is not None:
        f3_item["sessions"] = f3_sessions
    q = m.get("quality") or {}
    q_calm = q.get("calm") or {}
    q_fb = q.get("fallbacks") or {}

    def q_share(key: str) -> dict:
        s = q_calm.get(key) or {}
        return _ci_item(s.get("share"), s.get("ci"), n=s.get("n"), k=s.get("count"))

    def q_mean(key: str) -> dict:
        s = q_calm.get(key) or {}
        return _ci_item(s.get("mean"), s.get("ci"), n=s.get("n"))

    fb_ml = q_fb.get("maia_list") or {}
    fb_sf = q_fb.get("stockfish_best") or {}

    return {
        "strength_maia": m.get("strength_maia"),
        "strength_sf": m.get("strength"),
        "f3_blunder_game_share": f3_item,
        "f3_blunders_per_blundering_game": _ci_item(sum(per_bg) / len(per_bg) if per_bg else None,
                                                    mean_interval(per_bg), n=len(per_bg)),
        "f1_roll_failure_rate": _ci_item(mates.get("roll_failure_rate"), mates.get("roll_failure_ci"),
                                         n=mates.get("rolled"), k=mates.get("roll_failed")),
        "f1_expected_roll_fail": _ci_item(mates.get("expected_roll_fail"), mates.get("expected_roll_ci"),
                                          n=mates.get("rolled")),
        "f1_roll_miss_rate": _ci_item(mates.get("roll_miss_rate"), mates.get("roll_miss_ci"),
                                      n=mates.get("base")),
        "f1_measured_miss_rate": _ci_item(mates.get("miss_rate"), mates.get("measured_ci"),
                                          n=mates.get("base"), k=mates.get("misses")),
        "q1_logged_ratio": _ci_item(
            (zt_info["blunder_rate"] / zt_info["average_rate"])
            if zt_info.get("blunder_rate") is not None and zt_info.get("average_rate") else None,
            ratio_ci(zt_bad, len(zt), all_bl, len(judged)),
            n=len(zt), k=zt_bad,
        ),
        "q1_judged_150_ratio": _ci_item(j150.get("ratio"), j150.get("ratio_ci")),
        "q1_zeitnot_150_rate": _ci_item((j150.get("zeitnot") or {}).get("big_150_rate"),
                                        (j150.get("zeitnot") or {}).get("big_150_ci"),
                                        n=(j150.get("zeitnot") or {}).get("moves"),
                                        k=(j150.get("zeitnot") or {}).get("big_150_count")),
        "q1_other_150_rate": _ci_item((j150.get("other") or {}).get("big_150_rate"),
                                      (j150.get("other") or {}).get("big_150_ci"),
                                      n=(j150.get("other") or {}).get("moves"),
                                      k=(j150.get("other") or {}).get("big_150_count")),
        "session_within_r": _ci_item(sess.get("within_r"), sess.get("within_interval"), n=sess.get("within_pairs")),
        "session_boundary_r": _ci_item(sess.get("boundary_r"), sess.get("boundary_interval"), n=sess.get("across_pairs")),
        "session_means_r": _ci_item(sess.get("means_r"), sess.get("means_interval"), n=sess.get("across_pairs")),
        "form_r": _ci_item(m.get("form_r"), metrics.fisher_interval(m.get("form_r"), m.get("form_pairs", 0)),
                          n=m.get("form_pairs", 0)),   # R28: over the games with a form value
        "mood_bad_share": _ci_item(mood.get("bad_rate"), mood.get("bad_ci"),
                                   n=mood.get("bad_games"), k=mood.get("bad_blunder_games")),
        "mood_good_share": _ci_item(mood.get("good_rate"), mood.get("good_ci"),
                                    n=mood.get("good_games"), k=mood.get("good_blunder_games")),
        "mood_ratio": _ci_item(mood.get("ratio"), mood.get("ratio_ci")),
        "draws_all": _ci_item(t.get("draw_share"), wilson_interval(t.get("draws", 0), n_games),
                              n=n_games, k=t.get("draws")),
        "draws_vs_maia": _ci_item(t.get("maia_draw_share"), wilson_interval(t.get("maia_draws", 0), len(maia_games)),
                                  n=len(maia_games), k=t.get("maia_draws")),
        "draws_vs_maia_adj": _ci_item(sum(maia_adj_vals) / len(maia_adj_vals) if maia_adj_vals else None,
                                      mean_interval(maia_adj_vals), n=len(maia_adj_vals)),
        "resign_not_time": _ci_item(t.get("resign_share_not_time"),
                                    wilson_interval(t.get("resigned", 0), t.get("losses_not_time", 0)),
                                    n=t.get("losses_not_time"), k=t.get("resigned")),
        "resign_all": _ci_item(t.get("resign_share"), wilson_interval(t.get("resigned", 0), t.get("losses", 0)),
                               n=t.get("losses"), k=t.get("resigned")),
        "premature_resign_10pct": _ci_item(t.get("resign_10pct_share"),
                                           wilson_interval(t.get("resign_10pct_count", 0), t.get("resign_evals", 0)),
                                           n=t.get("resign_evals"), k=t.get("resign_10pct_count")),
        "time_loss_share": _ci_item(t.get("time_loss_share"),
                                    wilson_interval(t.get("time_losses", 0), t.get("losses", 0)),
                                    n=t.get("losses"), k=t.get("time_losses")),
        "hopeless_moves_mean": _ci_item(t.get("hopeless_moves_mean"), mean_interval(hm_all), n=len(hm_all)),
        "hopeless_moves_resigned_mean": _ci_item(t.get("hopeless_moves_resigned_mean"), mean_interval(hm_res), n=len(hm_res)),
        "hopeless_moves_mated_mean": _ci_item(t.get("hopeless_moves_mated_mean"), mean_interval(hm_mat), n=len(hm_mat)),
        "clock_left_raw": _ci_item(clk.get("fraction"), clk.get("raw_ci"), n=clk.get("games")),
        "clock_left_reweighted": _ci_item(clk.get("reweighted_fraction"), clk.get("reweighted_ci"), n=clk.get("games")),
        "thinks_over_10pct_sides": _ci_item(lt10.get("share"), lt10.get("ci"),
                                            n=lt10.get("games"), k=lt10.get("sides_over")),
        "thinks_over_10pct_reweighted": _ci_item(lt10.get("reweighted_share"), lt10.get("reweighted_ci"),
                                                 n=lt10.get("games"), k=lt10.get("sides_over")),
        "unplanned_150_share": _ci_item(plain_big / len(plain) if plain else None,
                                        wilson_interval(plain_big, len(plain)), n=len(plain), k=plain_big),
        "accuracy": phase_ivs,
        "top1_agreement": _ci_item(t.get("top1_agreement"), wilson_interval(top1_hits, len(choice)),
                                   n=len(choice), k=top1_hits),
        "curve_mean_step": _ci_item(t.get("curve_mean_step"), mean_interval(steps), n=len(steps)),
        "curve_swing_share": _ci_item(t.get("curve_swing_share"), wilson_interval(swings, len(steps)),
                                      n=len(steps), k=swings),
        "z3_loss_50": q_share("loss_50"),
        "z3_loss_100": q_share("loss_100"),
        "z3_loss_150": q_share("loss_150"),
        "z3_loss_300": q_share("loss_300"),
        "z3_mean_loss": q_mean("mean_loss"),
        "z3_sf_top1": q_share("sf_top1"),
        "z3_maia_mean_chance": q_mean("maia_mean_chance"),
        "z3_maia_top1": q_share("maia_top1"),
        "z3_engine_only": q_share("engine_only"),
        "fallback_maia_list": _ci_item(fb_ml.get("share"), fb_ml.get("ci"), n=fb_ml.get("n"), k=fb_ml.get("count")),
        "fallback_stockfish_best": _ci_item(fb_sf.get("share"), fb_sf.get("ci"), n=fb_sf.get("n"), k=fb_sf.get("count")),
    }


def _annotate_cards_with_intervals(checks: list[dict], intervals: dict) -> None:
    """Attach 95% confidence interval lines to pooled check cards."""
    by_id = {c["id"]: c for c in checks}

    def fmt_pct(iv: dict | None, label: str = "95% CI") -> str | None:
        if not iv or iv.get("est") is None or iv.get("lo") is None:
            return None
        return f"{label}: {iv['est']:.1%} (95% CI {iv['lo']:.1%} to {iv['hi']:.1%})"

    def fmt_num(iv: dict | None, label: str = "95% CI", digits: int = 2) -> str | None:
        if not iv or iv.get("est") is None or iv.get("lo") is None:
            return None
        return f"{label}: {iv['est']:.{digits}f} (95% CI {iv['lo']:.{digits}f} to {iv['hi']:.{digits}f})"

    mapping = {
        "clean": [fmt_pct(intervals.get("f3_blunder_game_share"), "Pooled F3 share")],
        "mates": [
            fmt_pct(intervals.get("f1_roll_failure_rate"), "Pooled find-roll failure rate"),
            fmt_pct(intervals.get("f1_expected_roll_fail"), "95% sampling interval of 1 - p"),
            fmt_pct(intervals.get("f1_roll_miss_rate"), "Pooled W5 base roll-miss rate"),
            fmt_pct(intervals.get("f1_measured_miss_rate"), "Pooled judge-confirmed miss rate"),
        ],
        "form": [fmt_num(intervals.get("form_r"), "Pooled form r")],
        "a11_zeitnot": [
            fmt_num(intervals.get("q1_logged_ratio"), "Pooled logged Q1 ratio"),
            fmt_num(intervals.get("q1_judged_150_ratio"), "Pooled judged 150+ cp ratio"),
        ],
        "s1_resign": [
            fmt_pct(intervals.get("resign_not_time"), "Pooled resign share (non-time losses)"),
            fmt_pct(intervals.get("premature_resign_10pct"), "Pooled premature resigns (>=10% win)"),
            fmt_num(intervals.get("hopeless_moves_mean"), "Pooled hopeless moves"),
            fmt_pct(intervals.get("draws_vs_maia"), "Pooled draws vs Maia (as played)"),
            fmt_pct(intervals.get("draws_vs_maia_adj"), "Pooled draws vs Maia (S1 opp resign)"),
        ],
    }
    for cid, lines in mapping.items():
        if cid in by_id:
            by_id[cid]["details"].extend([x for x in lines if x])


def pool_runs(run_dirs: list[Path], label: str | None = None, cfg: dict | None = None,
              human_baseline=None, human_quality=None, annotate_maia: bool = False,
              workers: int = 4) -> tuple[dict, list[dict]]:
    """Pool several runs of one preset into one analysed results dict and combined game list."""
    if not run_dirs:
        raise ValueError("Need at least one run directory to pool")
    loaded = [load_run_dir(d) for d in run_dirs]
    metas = [r["meta"] for r, _ in loaded]
    if cfg is None:
        cfg_rel = metas[0].get("config") or "config.toml"
        cfg_path = Path(cfg_rel)
        if not cfg_path.is_absolute():
            cfg_path = REPO / cfg_path
        cfg = load_config(cfg_path, required=True)

    pooled_games: list[dict] = []
    per_run: list[dict] = []
    game_offset = 0
    sess_offset = 0
    for r_idx, (d, (res, games)) in enumerate(zip(run_dirs, loaded)):
        meta_r = res["meta"]
        m_r = res["metrics"]
        max_sess = 0
        for g in games:
            game_offset += 1
            gc = copy.deepcopy(g)
            gc["run_index"] = r_idx + 1
            gc["run_seed"] = meta_r.get("seed")
            gc["orig_index"] = g["index"]
            gc["index"] = game_offset
            if gc.get("session"):
                orig_s = gc["session"]["session_index"]
                max_sess = max(max_sess, orig_s)
                gc["session"] = dict(gc["session"], session_index=sess_offset + orig_s)
            for mv in gc.get("moves", []):
                mv["game"] = game_offset
            pooled_games.append(gc)
        sess_offset += max_sess

        rt_r = m_r.get("rt") or {}
        t_r = m_r.get("tells") or {}
        per_run.append({
            "dir": d.name,
            "label": meta_r.get("label"),
            "seed": meta_r.get("seed"),
            "games": m_r.get("completed"),
            "strength_maia": (m_r.get("strength_maia") or {}).get("est"),
            "f3_share": (NOT_IN_OLDER_RUN if "observed_clean" not in m_r   # R26
                         else (1 - m_r["observed_clean"] / m_r["completed"]) if m_r.get("completed") else None),
            "mates": m_r.get("mates"),
            "form_r": m_r.get("form_r"),
            "session_within_r": (m_r.get("sessions") or {}).get("within_r"),
            "clock_raw": (rt_r.get("clock") or {}).get("fraction"),
            "clock_reweighted": (rt_r.get("clock") or {}).get("reweighted_fraction"),
            "thinks_over_10pct": (rt_r.get("think_over_10pct") or {}).get("share"),
            "resign_not_time": t_r.get("resign_share_not_time"),
            "draw_share": t_r.get("draw_share"),
            "maia_draw_adj": t_r.get("maia_draw_share_adj"),
        })

    mate_test = next((m.get("mate_test") for m in metas if m.get("mate_test") and "skipped" not in m["mate_test"]), None)
    if mate_test is None:
        mate_test = metas[0].get("mate_test")
    tests = next((m.get("tests") for m in metas if m.get("tests") is not None), None)

    pooled_meta = {
        "label": label or f"pooled ({len(run_dirs)} runs)",
        "started": datetime.now().isoformat(timespec="seconds"),
        "duration_s": round(sum(float(m.get("duration_s") or 0) for m in metas), 1),
        "games": len(pooled_games),
        "levels": metas[0].get("levels", []),
        "maia_levels": metas[0].get("maia_levels", []),
        "movetime": metas[0].get("movetime"),
        "opp_movetime": metas[0].get("opp_movetime"),
        "mate_test": mate_test,
        "clock": metas[0].get("clock"),
        "judge_depth": metas[0].get("judge_depth", 12),
        "workers": metas[0].get("workers", 1),
        "seed": metas[0].get("seed"),
        "seeds": [m.get("seed") for m in metas],
        "seed_mode": "pooled",
        "run_dirs": [d.name for d in run_dirs],
        "sessions": sess_offset,
        "config": metas[0].get("config"),
        "commit": metas[0].get("commit"),
        "dirty": any(m.get("dirty") for m in metas),
        "branch": metas[0].get("branch"),
        "tests": tests,
    }
    if annotate_maia:
        quality.annotate_games_band_maia(pooled_games, cfg, workers=workers)
    kwargs: dict = {}
    if human_baseline is not None:
        kwargs["human_baseline"] = human_baseline
    if human_quality is not None:
        kwargs["human_quality"] = human_quality
    results = metrics.analyse(pooled_games, cfg, pooled_meta, **kwargs)
    results["meta"] = pooled_meta
    intervals = compute_pooled_intervals(pooled_games, results, cfg)
    results["metrics"]["intervals"] = intervals
    results["metrics"]["per_run"] = per_run
    _annotate_cards_with_intervals(results["checks"], intervals)
    results["verdict"] = metrics.verdict(results["checks"])
    return results, pooled_games


def render_intervals_markdown(results: dict) -> str:
    meta = results["meta"]
    ivs = results["metrics"].get("intervals") or {}
    lines = [
        f"# Pooled Report: {meta['label']}",
        "",
        f"- **Runs ({len(meta.get('run_dirs', []))}):** {', '.join(f'`{r}`' for r in meta.get('run_dirs', []))}",
        f"- **Seeds:** {', '.join(str(s) for s in meta.get('seeds', []))}",
        f"- **Games:** {results['metrics']['completed']} completed ({meta.get('clock', {}).get('label', 'no clock') if meta.get('clock') else 'no clock'})",
        "",
        "| Metric | Estimate | 95% CI | Count |",
        "|---|---:|---:|---:|",
    ]

    def row_pct(name, key):
        v = ivs.get(key) or {}
        est = f"{v['est']:.1%}" if v.get("est") is not None else "n/a"
        ci = f"{v['lo']:.1%} to {v['hi']:.1%}" if v.get("lo") is not None else "n/a"
        cnt = f"{v['k']}/{v['n']}" if v.get("k") is not None and v.get("n") is not None else str(v.get("n") or "-")
        lines.append(f"| {name} | {est} | {ci} | {cnt} |")

    def row_num(name, key, digits=2):
        v = ivs.get(key) or {}
        est = f"{v['est']:.{digits}f}" if v.get("est") is not None else "n/a"
        ci = f"{v['lo']:.{digits}f} to {v['hi']:.{digits}f}" if v.get("lo") is not None else "n/a"
        cnt = f"{v['k']}/{v['n']}" if v.get("k") is not None and v.get("n") is not None else str(v.get("n") or "-")
        lines.append(f"| {name} | {est} | {ci} | {cnt} |")

    sm = ivs.get("strength_maia") or {}
    if sm and sm.get("est") is not None:
        lines.append(f"| Strength (Maia scale) | {sm['est']:.0f} | {sm['lo']:.0f} to {sm['hi']:.0f} | {sm['n']} |")
    ssf = ivs.get("strength_sf") or {}
    if ssf and ssf.get("est") is not None:
        lines.append(f"| Strength (Stockfish scale) | {ssf['est']:.0f} | {ssf['lo']:.0f} to {ssf['hi']:.0f} | {ssf['n']} |")

    row_pct("F3: games with per-game blunder", "f3_blunder_game_share")
    row_num("F3: blunders per blundering game", "f3_blunders_per_blundering_game")
    row_pct("F1: find-roll failure rate (rolled moves)", "f1_roll_failure_rate")
    row_pct("F1: expected 1 - find_mate_probability (95% interval)", "f1_expected_roll_fail")
    row_pct("F1: W5 base roll-miss rate", "f1_roll_miss_rate")
    row_pct("F1: judge-confirmed miss rate (W5 base)", "f1_measured_miss_rate")
    row_num("Q1: logged blunder+slip ratio (zeitnot / avg)", "q1_logged_ratio")
    row_num("Q1: judged 150+ cp ratio (zeitnot / other)", "q1_judged_150_ratio")
    row_pct("Q1: judged 150+ cp rate in zeitnot", "q1_zeitnot_150_rate")
    row_pct("Q1: judged 150+ cp rate outside zeitnot", "q1_other_150_rate")
    row_num("Session within-r (adjusted loss)", "session_within_r")
    row_num("Form vs loss r", "form_r")
    row_pct("N3 mood: bad-day (>1.2x) blunder share", "mood_bad_share")
    row_pct("N3 mood: good-day (<0.8x) blunder share", "mood_good_share")
    row_num("N3 mood: bad/good blunder ratio", "mood_ratio")
    row_pct("Draws (all games)", "draws_all")
    row_pct("Draws vs Maia (as played)", "draws_vs_maia")
    row_pct("Draws vs Maia (S1 opponent resign, 0.85)", "draws_vs_maia_adj")
    row_pct("Resigning (of non-time losses, W4)", "resign_not_time")
    row_pct("Premature resigns (judge >= 10% win, W4)", "premature_resign_10pct")
    row_pct("Losses on time (of losses)", "time_loss_share")
    row_num("Hopeless moves at end (all losses)", "hopeless_moves_mean")
    row_pct("Clock left at end (raw)", "clock_left_raw")
    row_pct("Clock left at end (length-reweighted, W4)", "clock_left_reweighted")
    row_pct("Game sides with think > 10% of start (raw)", "thinks_over_10pct_sides")
    row_pct("Game sides with think > 10% of start (length-reweighted, X3)", "thinks_over_10pct_reweighted")
    row_pct("Z3 (>=60 s): loss 50+ cp", "z3_loss_50")
    row_pct("Z3 (>=60 s): loss 100+ cp", "z3_loss_100")
    row_pct("Z3 (>=60 s): loss 150+ cp", "z3_loss_150")
    row_pct("Z3 (>=60 s): loss 300+ cp", "z3_loss_300")
    row_num("Z3 (>=60 s): mean loss (cap 1000)", "z3_mean_loss", digits=1)
    row_pct("Z3 (>=60 s): Stockfish Top-1", "z3_sf_top1")
    row_pct("Z3 (>=60 s): Maia-3 mean chance", "z3_maia_mean_chance")
    row_pct("Z3 (>=60 s): Maia-3 Top-1", "z3_maia_top1")
    row_pct("Z3 (>=60 s): engine-only (<5%)", "z3_engine_only")
    row_pct("Fallback: Maia list", "fallback_maia_list")
    row_pct("Fallback: Stockfish best", "fallback_stockfish_best")

    q = results["metrics"].get("quality") or {}
    rat = q.get("ratings") or {}
    for k, title in (("loss_150", "Quality rating (150+ share)"), ("mean_loss", "Quality rating (mean loss)")):
        r = rat.get(k) or {}
        if r.get("rating") is not None:
            tag = " (extrapolated)" if r.get("extrapolated") else ""
            lines.append(f"| {title} | {r['rating']:.0f}{tag} | - | {q.get('band')} ({q.get('aim')}) |")

    per_run = results["metrics"].get("per_run") or []
    if per_run:
        lines += ["", "## Per-run F1 seen-mate breakdown", "",
                  "| Run | Seed | W5 base | Rolled (fail) | Blunders | Other seen | Roll fail rate | Judge lost |",
                  "|---|---:|---:|---:|---:|---:|---:|---:|"]
        for r in per_run:
            mt = r.get("mates") or {}
            rf = mt.get("roll_failure_rate")
            mr = mt.get("miss_rate")
            other_s = ", ".join(f"{k}:{v}" for k, v in sorted((mt.get("other_seen") or {}).items())) or "-"
            lines.append(
                f"| `{r['dir']}` | {r.get('seed')} | {mt.get('base', 0)} | "
                f"{mt.get('rolled', 0)} ({mt.get('roll_failed', 0)}) | {mt.get('by_blunder', 0)} | "
                f"{other_s} | {f'{rf:.1%}' if rf is not None else 'n/a'} | "
                f"{mt.get('misses', 0)} ({f'{mr:.1%}' if mr is not None else 'n/a'}) |"
            )

    lines.append("")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--label", default=None, help="label for the pooled report")
    ap.add_argument("--config", default=None, help="override config file")
    ap.add_argument("--workers", type=int, default=4, help="workers for band Maia annotation when missing")
    ap.add_argument("--no-quality-maia", action="store_true", help="skip Maia-3 band scoring when moves lack band_maia")
    ap.add_argument("--out", required=True, help="output folder (under reports/runs or a full path) for results.json, report.html, summary.txt")
    ap.add_argument("runs", nargs="+", help="run folders (under reports/runs or full paths)")
    args = ap.parse_args(argv)

    run_dirs = [resolve_run_dir(r) for r in args.runs]
    cfg = load_config(Path(args.config).resolve(), required=True) if args.config else None
    results, games = pool_runs(run_dirs, label=args.label, cfg=cfg,
                               annotate_maia=not args.no_quality_maia, workers=args.workers)

    out_dir = under_runs(args.out)   # R27: one rule, whatever folder this is run from
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "results.json").write_text(json.dumps(results, indent=1), encoding="utf-8")
    (out_dir / "report.html").write_text(page.render(results, None), encoding="utf-8")
    txt = summary.plain_summary(results, None)
    (out_dir / "summary.txt").write_text(txt, encoding="utf-8")
    (out_dir / "pooled-intervals.md").write_text(render_intervals_markdown(results), encoding="utf-8")
    print(txt)
    print(f"Pooled report: {out_dir / 'report.html'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
