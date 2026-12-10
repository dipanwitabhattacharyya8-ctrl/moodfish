"""Addendum Z3-Z5: move-level human quality measures, quality rating curve, and band-Maia evaluation."""

from __future__ import annotations

import io
import json
import math
import statistics
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from typing import Any

import chess
import chess.pgn

from moodfish.config import app_dir, load_config
from moodfish.maia import MaiaClient, MaiaError, sidecar_command, start_maia
from moodfish.report.tells import mean_interval, wilson_interval

REPO = app_dir()
DEFAULT_QUALITY_PATH = REPO / "reports" / "human-quality.json"

QUALITY_MIN_PLY = 17               # 0-based board.ply() >= 17, matching Moodfish's ply thresholds (resign_min_ply, min_ply)
QUALITY_MAX_EVAL_CP = 400          # |best_cp| <= 400 before the move (position not already decided)
QUALITY_MIN_CLOCK_S = 60.0         # Z3: moves with >= 60 s left; < 60 s shown apart
QUALITY_MIN_CLOCK_MS = 60_000.0
QUALITY_LOSS_CAP_CP = 1000         # Z3: mean loss capped at 1000 cp
QUALITY_ENGINE_ONLY_MAIA_PCT = 0.05
QUALITY_BAND_AIMS = (1100, 1700, 2000, 2300, 2500)
BAND_NAMES_BY_AIM = {1100: "beginner", 1700: "default", 2000: "2000", 2300: "strong", 2500: "master"}


def _share_stat(k: int, n: int) -> dict[str, Any]:
    ci = wilson_interval(k, n)
    return {
        "count": k,
        "n": n,
        "share": (k / n) if n else None,
        "ci": [ci[0], ci[1]] if ci else None,
    }


def _mean_stat(xs: list[float]) -> dict[str, Any]:
    n = len(xs)
    if not n:
        return {"n": 0, "mean": None, "sd": None, "ci": None}
    mu = sum(xs) / n
    sd = math.sqrt(sum((x - mu) ** 2 for x in xs) / (n - 1)) if n > 1 else 0.0
    ci = mean_interval(xs)
    return {"n": n, "mean": mu, "sd": sd, "ci": [ci[0], ci[1]] if ci else None}


def is_qualifying_z3_move(ply: int | None, forced: bool, best_cp: int | float | None) -> bool:
    """Return True if a move meets Z3 filters: ply >= 17, not forced, and judged |eval| <= 400 cp."""
    if ply is None or ply < QUALITY_MIN_PLY or forced or best_cp is None:
        return False
    return abs(best_cp) <= QUALITY_MAX_EVAL_CP


def summarize_z3_records(records: list[dict]) -> dict[str, Any]:
    """Compute Z3 move-level loss shares, capped mean loss, Stockfish top-1, and Maia-3 metrics with 95% CIs."""
    n = len(records)
    losses = [min(QUALITY_LOSS_CAP_CP, max(0, int(r["loss"]))) for r in records]
    c50 = sum(1 for x in losses if x >= 50)
    c100 = sum(1 for x in losses if x >= 100)
    c150 = sum(1 for x in losses if x >= 150)
    c300 = sum(1 for x in losses if x >= 300)
    sf_top = sum(1 for r in records if r.get("sf_top1"))

    maia_recs = [r for r in records if r.get("maia_p") is not None]
    n_maia = len(maia_recs)
    maia_probs = [float(r["maia_p"]) for r in maia_recs]
    maia_top = sum(1 for r in maia_recs if r.get("maia_top1"))
    eng_only = sum(1 for r in maia_recs if r.get("engine_only"))

    return {
        "moves": n,
        "loss_50": _share_stat(c50, n),
        "loss_100": _share_stat(c100, n),
        "loss_150": _share_stat(c150, n),
        "loss_300": _share_stat(c300, n),
        "mean_loss": _mean_stat([float(x) for x in losses]),
        "sf_top1": _share_stat(sf_top, n),
        "maia_moves": n_maia,
        "maia_mean_chance": _mean_stat(maia_probs),
        "maia_top1": _share_stat(maia_top, n_maia),
        "engine_only": _share_stat(eng_only, n_maia),
    }


def summarize_fallbacks(moves: list[dict]) -> dict[str, Any]:
    """Summarize Maia-list and Stockfish-best fallback shares across all moves (and non-book decisions)."""
    n_all = len(moves)
    weighed = sum(1 for m in moves if m.get("kind") in ("normal", "fallback", "blunder", "slip"))
    maia_list_n = sum(1 for m in moves if m.get("selection_fallback") == "maia_list")
    sf_best_n = sum(1 for m in moves if m.get("selection_fallback") == "stockfish_best")
    rand_n = sum(1 for m in moves if m.get("selection_fallback") == "random_legal")

    ml_stat = _share_stat(maia_list_n, n_all)
    sf_stat = _share_stat(sf_best_n, n_all)
    ml_stat["weighed_share"] = (maia_list_n / weighed) if weighed else None
    sf_stat["weighed_share"] = (sf_best_n / weighed) if weighed else None
    return {
        "total_moves": n_all,
        "weighed_moves": weighed,
        "maia_list": ml_stat,
        "stockfish_best": sf_stat,
        "random_legal_count": rand_n,
    }


def summarize_z3_moves(moves: list[dict], band_aim: int | None = None) -> dict[str, Any]:
    """Compute Z3 calm (>= 60 s) and time-trouble (< 60 s) summaries plus fallback shares from Moodfish moves."""
    calm_recs: list[dict] = []
    zt_recs: list[dict] = []
    for m in moves:
        ply = m.get("ply")
        forced = m.get("kind") == "only" or m.get("judge_best") is None
        best_cp = m.get("best_cp")
        if not is_qualifying_z3_move(ply, forced, best_cp):
            continue
        loss = m.get("loss")
        if loss is None:
            continue
        bm = m.get("band_maia")
        if bm and band_aim is not None and bm.get("aim") not in (None, band_aim):
            bm = None
        uci = m.get("uci")
        jbest = m.get("judge_best")
        sf_top1 = bool(uci and jbest and uci == jbest)
        rec = {
            "loss": loss,
            "sf_top1": sf_top1,
            "maia_p": bm.get("p") if bm else None,
            "maia_top1": bm.get("is_top1") if bm else None,
            "engine_only": (sf_top1 and (bm.get("p") is not None and bm["p"] < QUALITY_ENGINE_ONLY_MAIA_PCT))
            if bm is not None else None,
        }
        clk_ms = m.get("clock_before_ms")
        if clk_ms is not None and clk_ms < QUALITY_MIN_CLOCK_MS:
            zt_recs.append(rec)
        else:
            calm_recs.append(rec)
    return {
        "calm": summarize_z3_records(calm_recs),
        "zeitnot": summarize_z3_records(zt_recs),
        "fallbacks": summarize_fallbacks(moves),
    }


def band_aim_for_config(cfg: dict) -> int:
    """Return the Z3 band aim in {1100, 1700, 2000, 2300, 2500} closest to cfg['maia']['base_elo']."""
    base = cfg["maia"]["base_elo"]
    return min(QUALITY_BAND_AIMS, key=lambda aim: (abs(aim - base), aim))


def load_human_quality(path: Path | None = None) -> dict | None:
    """Load reports/human-quality.json if present."""
    p = path or DEFAULT_QUALITY_PATH
    if not p.exists():
        return None
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def get_quality_bands(human_quality: dict | None) -> list[dict]:
    """Return sorted list of band dicts (each having `aim` and `z3`) from human-quality data."""
    if not human_quality:
        return []
    raw = human_quality.get("bands")
    if isinstance(raw, dict):
        items = list(raw.values())
    elif isinstance(raw, list):
        items = list(raw)
    else:
        presets = human_quality.get("presets") or {}
        items = list(presets.values())
    out = [b for b in items if isinstance(b, dict) and b.get("aim") is not None]
    out.sort(key=lambda b: b["aim"])
    return out


def match_quality_band(human_quality: dict | None, cfg: dict | None = None,
                       aim: int | None = None) -> tuple[str | None, dict | None]:
    """Return (band_name, band_dict) for the run's aim band (1100, 1700, 2000, 2300, 2500)."""
    bands = get_quality_bands(human_quality)
    if not bands:
        return None, None
    target = aim if aim is not None else (band_aim_for_config(cfg) if cfg is not None else None)
    if target is None:
        return None, None
    best = min(bands, key=lambda b: (abs(b["aim"] - target), b["aim"]))
    name = best.get("band") or BAND_NAMES_BY_AIM.get(best["aim"], str(best["aim"]))
    return name, best


def _band_z3_calm(band: dict) -> dict | None:
    z3 = band.get("z3") or {}
    if "calm" in z3:
        return z3["calm"]
    if "loss_150" in z3:
        return z3
    return None


def interpolate_quality_rating(value: float | None, curve: list[tuple[int, float]]) -> dict | None:
    """Piecewise-linearly interpolate `value` onto sorted `(aim, human_value)` anchors; extend end segments outside range."""
    if value is None or len(curve) < 2:
        return None
    pts = sorted(curve, key=lambda p: p[0])
    a0, x0 = pts[0]
    a1, x1 = pts[-1]
    if x1 == x0:
        return None
    decreasing = x1 < x0
    above_best = (value < x1) if decreasing else (value > x1)
    worse_bottom = (value > x0) if decreasing else (value < x0)

    def _lerp(p_a: tuple[int, float], p_b: tuple[int, float]) -> float | None:
        (ra, va), (rb, vb) = p_a, p_b
        if va == vb:
            return None
        return ra + (value - va) * (rb - ra) / (vb - va)

    if worse_bottom:
        r = _lerp(pts[0], pts[1])
        return {"value": value, "rating": r, "extrapolated": True} if r is not None else None
    if above_best:
        r = _lerp(pts[-2], pts[-1])
        return {"value": value, "rating": r, "extrapolated": True} if r is not None else None

    for left, right in zip(pts, pts[1:]):
        va, vb = left[1], right[1]
        lo, hi = (vb, va) if va >= vb else (va, vb)
        if lo <= value <= hi and va != vb:
            r = _lerp(left, right)
            return {"value": value, "rating": r, "extrapolated": False} if r is not None else None

    # Fallback if curve has non-monotonic inner segments: use nearest valid segment.
    r = _lerp(pts[0], pts[1])
    return {"value": value, "rating": r, "extrapolated": True} if r is not None else None


def quality_ratings(z3_calm: dict | None, human_quality: dict | None) -> dict | None:
    """Compute Z3 quality ratings on human-quality curve using calm 150+ share and capped mean loss."""
    if not z3_calm or not human_quality:
        return None
    bands = get_quality_bands(human_quality)
    curve_150: list[tuple[int, float]] = []
    curve_mean: list[tuple[int, float]] = []
    for b in bands:
        calm = _band_z3_calm(b)
        if not calm:
            continue
        s150 = (calm.get("loss_150") or {}).get("share")
        ml = (calm.get("mean_loss") or {}).get("mean")
        if s150 is not None:
            curve_150.append((int(b["aim"]), float(s150)))
        if ml is not None:
            curve_mean.append((int(b["aim"]), float(ml)))
    s150_val = (z3_calm.get("loss_150") or {}).get("share")
    ml_val = (z3_calm.get("mean_loss") or {}).get("mean")
    r150 = interpolate_quality_rating(s150_val, curve_150)
    rmean = interpolate_quality_rating(ml_val, curve_mean)
    if r150 is None and rmean is None:
        return None
    return {"loss_150": r150, "mean_loss": rmean}


# ---------------------------------------------------------------- band-Maia scoring on Moodfish runs

_MAIA_WORKER: MaiaClient | None = None
_MAIA_AIM: int = 1700


def _init_maia_worker(cfg: dict, band_aim: int) -> None:
    global _MAIA_WORKER, _MAIA_AIM
    _MAIA_AIM = band_aim
    mcfg = dict(cfg["maia"], enabled=True)
    _MAIA_WORKER = start_maia(dict(cfg, maia=mcfg))


def _annotate_game_item(item: dict) -> tuple[int, dict[int, dict]]:
    """Score qualifying moves of one Moodfish game with Maia-3 at `_MAIA_AIM`."""
    assert _MAIA_WORKER is not None
    targets: dict[int, dict] = {m["ply"]: m for m in item["moves"]}
    out: dict[int, dict] = {}
    pgn = item.get("pgn") or ""
    if pgn.strip():
        game = chess.pgn.read_game(io.StringIO(pgn))
        if game is not None:
            board = game.board()
            for node in game.mainline():
                ply = board.ply()
                t = targets.get(ply)
                if t is not None and board.fen() == t["fen"]:
                    probs = _MAIA_WORKER.probabilities(board, _MAIA_AIM, _MAIA_AIM)
                    out[ply] = _score_pos_from_probs(probs, t["uci"], t.get("judge_best"), _MAIA_AIM)
                board.push(node.move)
    for ply, t in targets.items():
        if ply not in out:
            board = chess.Board(t["fen"])
            probs = _MAIA_WORKER.probabilities(board, _MAIA_AIM, _MAIA_AIM)
            out[ply] = _score_pos_from_probs(probs, t["uci"], t.get("judge_best"), _MAIA_AIM)
    return item["index"], out


def _score_pos_from_probs(probs: dict[chess.Move, float], uci: str, judge_best: str | None, band_aim: int) -> dict:
    mv = chess.Move.from_uci(uci)
    sf_best = chess.Move.from_uci(judge_best) if judge_best else None
    maia_top = max(probs, key=lambda x: (probs[x], x.uci())) if probs else None
    mp = probs.get(mv, 0.0)
    sbp = probs.get(sf_best, 0.0) if sf_best is not None else None
    return {
        "aim": band_aim,
        "p": round(mp, 6),
        "top_uci": maia_top.uci() if maia_top else None,
        "is_top1": bool(maia_top == mv) if maia_top else False,
        "sf_best_p": round(sbp, 6) if sbp is not None else None,
        "engine_only": bool(sf_best is not None and mv == sf_best and mp < QUALITY_ENGINE_ONLY_MAIA_PCT),
    }


def _maia_chunk_worker(args: tuple[dict, int, list[dict]]) -> list[tuple[int, dict[int, dict]]]:
    cfg, band_aim, chunk = args
    _init_maia_worker(cfg, band_aim)
    try:
        return [_annotate_game_item(it) for it in chunk]
    finally:
        global _MAIA_WORKER
        if _MAIA_WORKER is not None:
            _MAIA_WORKER.close()
            _MAIA_WORKER = None


def annotate_games_band_maia(games: list[dict], cfg: dict, band_aim: int | None = None,
                             workers: int = 4) -> int:
    """Populate `m['band_maia']` on qualifying moves where missing, replaying PGN for Maia history.

    Returns the count of newly annotated moves. No-op if Maia is unavailable or all qualifying moves are annotated.
    """
    aim = band_aim if band_aim is not None else band_aim_for_config(cfg)
    base_cfg = load_config(REPO / "config.toml", required=False)
    maia_cfg = dict(cfg, maia={**base_cfg["maia"], **cfg.get("maia", {}), "enabled": True})
    try:
        sidecar_command(maia_cfg)
    except MaiaError:
        return 0

    work_items: list[dict] = []
    by_idx: dict[int, dict] = {}
    for g in games:
        if g.get("result") not in ("win", "draw", "loss"):
            continue
        by_idx[g["index"]] = g
        needed = []
        for m in g.get("moves", []):
            bm = m.get("band_maia")
            if bm and bm.get("aim") == aim:
                continue
            forced = m.get("kind") == "only" or m.get("judge_best") is None
            if is_qualifying_z3_move(m.get("ply"), forced, m.get("best_cp")) and m.get("uci"):
                needed.append({
                    "ply": m["ply"],
                    "fen": m["fen"],
                    "uci": m["uci"],
                    "judge_best": m.get("judge_best"),
                })
        if needed:
            work_items.append({"index": g["index"], "pgn": g.get("pgn") or "", "moves": needed})

    if not work_items:
        return 0

    if workers <= 1 or len(work_items) < 4:
        results = _maia_chunk_worker((maia_cfg, aim, work_items))
    else:
        n_w = min(workers, len(work_items))
        chunks = [(maia_cfg, aim, work_items[k::n_w]) for k in range(n_w) if work_items[k::n_w]]
        results = []
        with ProcessPoolExecutor(max_workers=len(chunks)) as pool:
            for part in pool.map(_maia_chunk_worker, chunks):
                results.extend(part)

    annotated = 0
    for gidx, ply_map in results:
        g = by_idx[gidx]
        for m in g.get("moves", []):
            res = ply_map.get(m.get("ply"))
            if res is not None:
                m["band_maia"] = res
                annotated += 1
    return annotated


def rewrite_moves_jsonl(out_dir: Path, games: list[dict]) -> None:
    """Persist updated move entries (such as newly added `band_maia` fields) back into `moves.jsonl`."""
    path = out_dir / "moves.jsonl"
    if not path.exists():
        return
    rows = [dict(m, game=g["index"]) for g in sorted(games, key=lambda x: x["index"]) for m in g.get("moves", [])]
    path.write_text("\n".join(json.dumps(r) for r in rows) + ("\n" if rows else ""), encoding="utf-8")
