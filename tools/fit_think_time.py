"""Milestone 3.5 (Addendum P): fit think times from the region games' clock times.

    .venv\\Scripts\\python.exe tools\\fit_think_time.py [--games-per-region 600] [--workers 12] [--seed 20261204]

Reads data/region_games.jsonl (games with per-move `clocks`) and data/blend_book.json, and writes
data/think_time.json (git-ignored: it is built from the games, Addendum G):

- For each region player's move: the time it took (from the clock before and after, plus the increment, plus a
  time-control bonus when the clock jumps), as a share of the time left. "Time left" counts the increments still to
  come (20 moves' worth) and any bonus still to come, so clocks with and without an increment compare.
- Complexity (P2) from Maia's move chances at a fixed reference rating: 1 - the top move's chance, or the spread
  (entropy) of the chances; the one that predicts think times better (rank correlation, out of book, within each
  phase) is kept, and cut into three levels each holding a third of the sampled positions.
- A log-normal (mean and spread of the log share) for each cell: book, exit (the first 3 own moves after leaving the
  book), and phase x complexity level.
- How much of the whole time budget players have left when the game ends, per time-control class (A11's clock
  conservation check).
- The think-time cap (Addendum U1): per class, the 99th percentile of one move's think as a share of the clock
  before it (`think_cap`).

Regions are weighted equally: the same number of games is sampled from each region and time-control class (blitz,
rapid, classical; fewer where a region has fewer). Cells are fitted over all games and per class; play uses the class
of the game's clock (10+0 is rapid), as the classes spend their time differently.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import random
import re
import sys
import threading
import time
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))

import chess  # noqa: E402

from moodfish.book import Book  # noqa: E402
from moodfish.config import load_config  # noqa: E402
from moodfish.maia import start_maia  # noqa: E402
from moodfish.phase import detect_phase  # noqa: E402
from moodfish.timing import LEVELS, MIN_BAND_CLASS_SIDES, complexity_value, think_ms_for, zeitnot_threshold_ms  # noqa: E402
from tools.lichess_baseline import BANDS, extract_thinks, is_berserk, is_rated_valid, matching_bands, parse_movetext, side_clocks  # noqa: E402

REGIONS = ("FRA", "BEN", "SGP", "MAS", "CHN", "KOR", "JPN")
FUTURE_INC_MOVES = 20
EXIT_MOVES = 3
ZEITNOT_SHARE = load_config(REPO / "config.toml", required=False)["clock"]["zeitnot_share"]   # R36: from config [clock]
MIN_THINK_S = 0.5            # the clocks have whole seconds: a 0 s move counts as half a second
REFERENCE_ELO = 2000         # complexity is read at this rating for both sides (the same in play)
MIN_CAP_MOVES = 1000         # a class's think-time cap (U1) needs at least this many moves behind it
STANDARD_INC = (0, 1, 2, 3, 5, 10, 15, 20, 30, 60)


def parse_tc(tag: str) -> tuple[float | None, float | None, float]:
    """(initial s, increment s, bonus s at move 40) from a TimeControl tag, or (None, None, 0) when unreadable.
    Bare numbers under 200 are minutes ("90+30"), larger ones seconds ("5400+30")."""
    if not tag:
        return None, None, 0.0
    t = tag.lower().replace(" ", "")
    m = re.fullmatch(r"40/(\d+)(?:\+(\d+))?:(\d+)(?:\+(\d+))?", t)
    if m:
        base, inc, bonus = float(m.group(1)), float(m.group(2) or 0), float(m.group(3))
        base = base * 60 if base < 200 else base
        bonus = bonus * 60 if bonus < 200 else bonus
        return base, inc, bonus
    m = re.fullmatch(r"(\d+)(m|min|mins|minutes)?\+(\d+)(s|sec|secs|secsincrement|secondsincrement|increment)?", t)
    if m:
        base, inc = float(m.group(1)), float(m.group(3))
        base = base * 60 if (m.group(2) or base < 200) else base
        return base, inc, 0.0
    m = re.fullmatch(r"(\d+)(m|min|mins)?", t)
    if m:
        base = float(m.group(1))
        return (base * 60 if (m.group(2) or base < 200) else base), 0.0, 0.0
    return None, None, 0.0


def infer_increment(own: list[float]) -> float:
    """The smallest standard increment that explains the biggest clock gain between two own moves (bonuses aside)."""
    gains = [b - a for a, b in zip(own, own[1:]) if 0 < b - a <= 120]
    top = max(gains, default=0.0)
    return next((c for c in STANDARD_INC if c >= top - 1), 60.0)


def tc_class(initial: float, inc: float) -> str:
    """Lichess's classes by estimated game time: initial + 40 x increment."""
    est = initial + 40 * inc
    return "bullet" if est < 180 else "blitz" if est < 480 else "rapid" if est < 1500 else "classical"


def side_moves(rec: dict, book: Book):
    """For each region side: its moves with the timing facts and the board (with history) before each one."""
    moves = rec["moves"].split()
    clocks = rec["clocks"]
    initial, inc, tag_bonus = parse_tc(rec.get("tc", ""))
    sides = [(chess.WHITE, rec["wr"]), (chess.BLACK, rec["br"])]
    phase_at, book_at = [], []      # per ply: the phase, and whether the move played is a book move
    b = chess.Board()
    for u in moves:
        mv = chess.Move.from_uci(u)
        phase_at.append(detect_phase(b))
        book_at.append(any(m == mv for m, _ in book.moves(b)))
        b.push(mv)
    out = []
    for color, region in sides:
        if not region:
            continue
        idx = [i for i in range(len(moves)) if (i % 2 == 0) == (color == chess.WHITE)]
        own = [clocks[i] for i in idx]
        if sum(c is not None for c in own) < 10:
            continue
        g_inc = inc if inc is not None else infer_increment([c for c in own if c is not None])
        first = next((c for c in own if c is not None), None)
        g_initial = initial if initial is not None and first is not None and first <= initial + g_inc + 60 else None
        if g_initial is None and first is not None:
            g_initial = math.ceil(first / 60) * 60
        # Bonuses: a clock gain far above the increment (a time-control bonus, usually at move 40).
        bonuses = []
        for k in range(1, len(own)):
            a, c = own[k - 1], own[k]
            if a is not None and c is not None and c - a > 120:
                bonuses.append((k, math.ceil((c - a - g_inc) / 300) * 300))
        if not bonuses and tag_bonus and len(own) < 40:
            bonuses.append((40, tag_bonus))   # the tag promises one the game did not reach
        out_since = None
        rows = []
        for k, i in enumerate(idx):
            in_book = book_at[i]
            if not in_book and out_since is None:
                out_since = k
            kind = "book" if out_since is None else ("exit" if k - out_since < EXIT_MOVES else "out")
            prev, cur = (own[k - 1] if k else None), own[k]
            think = share = None
            trouble = False
            if prev is not None and cur is not None:
                bonus_now = sum(bv for bk, bv in bonuses if bk == k)
                think = prev - cur + g_inc + bonus_now
                pending = sum(bv for bk, bv in bonuses if bk > k)
                effective = prev + pending + FUTURE_INC_MOVES * g_inc
                if -2 <= think <= prev + 5 and effective > 0:
                    share = max(think, MIN_THINK_S) / effective
                # Time trouble (A3's rule, as in play): Moodfish handles it apart, so these moves are not in the cells.
                trouble = bool(g_initial) and prev + pending < ZEITNOT_SHARE * (g_initial + 40 * g_inc)
            # U1: the think as a share of the clock before the move (no increments to come), for the think-time cap.
            clock_share = max(think, MIN_THINK_S) / prev if share is not None and prev > 0 else None
            rows.append({"ply": i, "kind": kind, "phase": phase_at[i], "share": share, "region": region,
                         "moves": moves, "key": f"{rec['id']}:{i}", "trouble": trouble, "clock_share": clock_share})
        last = next((c for c in reversed(own) if c is not None), None)
        budget = (g_initial or 0) + g_inc * len(own) + sum(bv for _, bv in bonuses)
        end = {"cls": tc_class(g_initial or 0, g_inc) + ("-sd" if g_inc == 0 else ""), "fraction": last / budget if (last is not None and budget > 0) else None,
               "initial": g_initial, "inc": g_inc, "tc_from_tag": initial is not None}
        out.append((rows, end))
    return out


CLASSES = ("blitz", "rapid", "classical", "blitz-sd", "rapid-sd")


def game_class(rec: dict) -> str:
    """The game's time-control class, from its TimeControl tag, or from its clock times when the tag is missing.
    Games with no increment get "-sd" (sudden death) after the class: they spend their time differently."""
    initial, inc, _ = parse_tc(rec.get("tc", ""))
    own = [c for c in rec["clocks"][0::2] if c is not None]
    if not own:
        return "unknown"
    if inc is None:
        inc = infer_increment(own)
    if initial is None or own[0] > initial + inc + 60:
        initial = math.ceil(own[0] / 60) * 60
    return tc_class(initial, inc) + ("-sd" if inc == 0 else "")


def ranks(xs: list[float]) -> list[float]:
    order = sorted(range(len(xs)), key=xs.__getitem__)
    r = [0.0] * len(xs)
    i = 0
    while i < len(order):
        j = i
        while j + 1 < len(order) and xs[order[j + 1]] == xs[order[i]]:
            j += 1
        for k in range(i, j + 1):
            r[order[k]] = (i + j) / 2
        i = j + 1
    return r


def spearman(xs: list[float], ys: list[float]) -> float:
    if len(xs) < 3:
        return float("nan")
    rx, ry = ranks(xs), ranks(ys)
    mx, my = sum(rx) / len(rx), sum(ry) / len(ry)
    sxy = sum((a - mx) * (b - my) for a, b in zip(rx, ry))
    sx = math.sqrt(sum((a - mx) ** 2 for a in rx))
    sy = math.sqrt(sum((b - my) ** 2 for b in ry))
    return sxy / (sx * sy) if sx and sy else float("nan")


def quantile(sorted_xs: list[float], q: float) -> float:
    pos = q * (len(sorted_xs) - 1)
    lo = int(pos)
    hi = min(lo + 1, len(sorted_xs) - 1)
    return sorted_xs[lo] + (sorted_xs[hi] - sorted_xs[lo]) * (pos - lo)


def parse_lichess_tc(tag: str) -> tuple[float | None, float | None]:
    """Parse Lichess numeric `TimeControl` (`initial+inc` in seconds, e.g. `180+2`, `600+0`)."""
    if not tag or "+" not in tag:
        return None, None
    a, b = tag.split("+", 1)
    if not (a.isdigit() and b.isdigit()):
        return None, None
    ini, inc = float(a), float(b)
    return (ini, inc) if ini > 0 else (None, None)


def _maia_cache_key(uci_moves: list[str], ply: int) -> str:
    """R34: the Lichess Maia cache key is what Maia is asked about: the moves up to this ply (so the position and its
    history) at REFERENCE_ELO for both sides. It no longer depends on where the game sits in the parquet files.
    Entries saved under the older keys are not reused."""
    digest = hashlib.sha1(" ".join(uci_moves[:ply]).encode("ascii")).hexdigest()[:24]
    return f"elo{REFERENCE_ELO}:{digest}"


def _end_fraction_summary(ends: list[dict]) -> dict:
    """End-of-game clock share per class and overall; an empty list gives no mean (R36)."""
    by_cls = defaultdict(list)
    for e in ends:
        if e["fraction"] is not None and 0 <= e["fraction"] <= 1.5:
            by_cls[e["cls"]].append(e["fraction"])
    out = {c: {"mean": round(sum(v) / len(v), 4), "n": len(v)} for c, v in sorted(by_cls.items())}
    all_f = [f for v in by_cls.values() for f in v]
    out["all"] = {"mean": round(sum(all_f) / len(all_f), 4) if all_f else None, "n": len(all_f)}
    return out


def _level_share(values: list[float], level) -> dict:
    """Share of the read positions at each complexity level; no values gives no shares (R36)."""
    return {lv: round(sum(1 for v in values if level(v) == lv) / len(values), 4) if values else None for lv in LEVELS}


def _lichess_side_moves(sans: list[str], clocks: list[float | None], color: str,
                        initial: float, inc: float, lost_on_time: bool,
                        book: Book, band: str):
    """Build fit rows + end summary for one Lichess side, matching side_moves' model."""
    is_w = color == "white"
    own = side_clocks(clocks, is_w)
    if len(own) < 10 or any(c is None for c in own) or is_berserk(own, initial):
        return None
    if extract_thinks(own, initial, inc) is None:
        return None
    b = chess.Board()
    phase_at, book_at = [], []
    try:
        for u in sans:
            mv = b.parse_san(u)
            phase_at.append(detect_phase(b))
            book_at.append(any(m == mv for m, _ in book.moves(b)))
            b.push(mv)
    except Exception:
        return None

    cls = tc_class(initial, inc) + ("-sd" if inc == 0 else "")
    idx = [i for i in range(len(sans)) if (i % 2 == 0) == is_w]
    uci_moves = [m.uci() for m in b.move_stack]
    out_since = None
    rows = []
    for k, i in enumerate(idx):
        if not book_at[i] and out_since is None:
            out_since = k
        kind = "book" if out_since is None else ("exit" if k - out_since < EXIT_MOVES else "out")
        prev, cur = (own[k - 1] if k else None), own[k]
        share = start_share = None
        trouble = False
        if prev is not None and cur is not None:
            think = prev - cur + inc
            effective = prev + FUTURE_INC_MOVES * inc
            if -2 <= think <= prev + inc + 2 and effective > 0:
                val_s = max(think, MIN_THINK_S)
                share = val_s / effective
                start_share = val_s / initial
            trouble = prev < ZEITNOT_SHARE * (initial + 40 * inc)
        rows.append({
            "ply": i, "kind": kind, "phase": phase_at[i], "share": share,
            "start_share": start_share, "trouble": trouble, "cls": cls,
            "band": band, "moves": uci_moves, "key": _maia_cache_key(uci_moves, i),
        })
    last = 0.0 if lost_on_time else own[-1]
    budget = initial + inc * len(own)
    end = {
        "cls": cls, "band": band, "fraction": (last / budget) if budget > 0 else None,
        "initial": initial, "inc": inc, "tc_from_tag": True,
        "over_10pct": any((own[k - 1] - own[k] + inc) > 0.10 * initial for k in range(1, len(own))),
    }
    return rows, end


def _fit_band_from_data(band_name: str, aim: int, sides_data: list[tuple[list[dict], dict]],
                        class_sides_total: dict[str, int], play_cfg: dict, maia_rows: list[dict],
                        all_start_shares: dict[tuple[str, str], list[float]],
                        human_target_lt_by_cls: dict[str, float | None], seed: int) -> dict:
    """Fit one band's complexity cuts, cells, X2 caps, and X3-calibrated shifts. None when the band has no rows (R33)."""
    if not maia_rows:
        print(f"  [{band_name}] no positions were read for this band, so it is skipped", flush=True)
        return None
    timed = [r for r in maia_rows if r["share"] is not None]
    rho = {}
    for measure in ("top", "entropy"):
        per, total, n_all = {}, 0.0, 0
        for phase in ("opening", "middlegame", "endgame"):
            sub = [r for r in timed if r["kind"] == "out" and r["phase"] == phase]
            v = spearman([r[measure] for r in sub], [math.log(r["share"]) for r in sub])
            per[phase] = {"rho": round(v, 4), "n": len(sub)}
            if not math.isnan(v):
                total += v * len(sub)
                n_all += len(sub)
        rho[measure] = {"within_phase_weighted": round(total / n_all, 4) if n_all else None, "per_phase": per}
    measure = max(("top", "entropy"), key=lambda m: rho[m]["within_phase_weighted"] or -1)
    values = sorted(r[measure] for r in maia_rows)
    cuts = [quantile(values, 1 / 3), quantile(values, 2 / 3)]

    def level(v):
        return "low" if v < cuts[0] else "mid" if v < cuts[1] else "high"

    def fit_cells(subset):
        cells = defaultdict(list)
        for r in subset:
            cell = r["kind"] if r["kind"] in ("book", "exit") else f"{r['phase']}-{level(r[measure])}"
            cells[cell].append(math.log(r["share"]))
        fitted = {}
        for cell, logs in sorted(cells.items()):
            mu = sum(logs) / len(logs)
            sd = math.sqrt(sum((x - mu) ** 2 for x in logs) / max(1, len(logs) - 1))
            fitted[cell] = {
                "mu": round(mu, 4), "sigma": round(sd, 4), "n": len(logs),
                "median_share": round(math.exp(mu), 5),
                "median_s_at_10_0_full_clock": round(600 * math.exp(mu), 2),
                "mean_share": round(sum(math.exp(x) for x in logs) / len(logs), 5),
            }
        return fitted

    calm = [r for r in timed if not r["trouble"]]
    fitted = fit_cells(calm)
    fitted_classes = [c for c in CLASSES if class_sides_total.get(c, 0) >= MIN_BAND_CLASS_SIDES]
    by_class = {c: fit_cells([r for r in calm if r["cls"] == c]) for c in fitted_classes}

    # X2: 99.9th-percentile think as a share of starting clock per class over all calm moves in the slices
    think_cap = {}
    all_shares: list[float] = []
    for c in fitted_classes:
        xs = sorted(all_start_shares.get((str(aim), c), ()))
        if not xs:
            xs = sorted(r["start_share"] for r in calm if r.get("start_share") is not None and r["cls"] == c)
        all_shares.extend(xs)
        if len(xs) >= MIN_CAP_MOVES:
            p999 = quantile(xs, 0.999)
            think_cap[c] = {
                "p999_start_share": round(p999, 5),
                "n": len(xs),
                "sides": class_sides_total.get(c),
                "p999_s_at_10_0": round(600 * p999, 1),
            }
    all_shares.sort()
    if len(all_shares) >= MIN_CAP_MOVES:
        p999_all = quantile(all_shares, 0.999)
        think_cap["all"] = {
            "p999_start_share": round(p999_all, 5),
            "n": len(all_shares),
            "sides": sum(class_sides_total.values()),
            "p999_s_at_10_0": round(600 * p999_all, 1),
        }

    # Replay calibration per fitted class
    crng = random.Random(seed)
    shift = {}
    base_lt = play_cfg["timing"]["long_think_probability"]
    for c in fitted_classes:
        cls_ends = [e for _, e in sides_data if e["cls"] == c and e["fraction"] is not None and e["initial"] and len(e["seq"]) > 5]
        if len(cls_ends) < 50:
            continue
        seqs = []
        for e in cls_ends:
            cells_ = []
            for r in e["seq"]:
                if r["kind"] in ("book", "exit"):
                    cells_.append(r["kind"])
                    continue
                v = r.get(measure)
                lv = level(v) if v is not None else LEVELS[crng.randrange(3)]
                cells_.append(f"{r['phase']}-{lv}")
            seqs.append((cells_[1:], e["initial"], e["inc"]))
        target = sum(e["fraction"] for e in cls_ends) / len(cls_ends)
        table = {k: v for k, v in by_class[c].items() if v["n"] >= 200}

        def sim(d: float, sc: float) -> tuple[float, float]:
            fit_d = {
                "cells": {k: {"mu": v["mu"] + d, "sigma": v["sigma"] * sc} for k, v in {**fitted, **table}.items()},
                "future_increment_moves": FUTURE_INC_MOVES,
                "think_cap_start": {k: v["p999_start_share"] for k, v in think_cap.items()},
                "long_think_probability": base_lt,
            }
            out_frac, out_over = [], []
            rr = random.Random(1)
            for cells_, ini, inc in seqs:
                ini_ms, inc_ms = ini * 1000.0, inc * 1000.0
                clock, budget = ini_ms, ini_ms
                had_over = False
                for cell in cells_:
                    zeit = clock < zeitnot_threshold_ms(play_cfg["clock"], ini_ms, inc_ms)
                    t = think_ms_for(play_cfg, fit_d, cell, clock, inc_ms, zeit, rr, cell != "book",
                                     c.removesuffix("-sd"), start_ms=ini_ms)
                    if t.ms > 0.10 * ini_ms:
                        had_over = True
                    clock = clock - t.ms + inc_ms
                    budget += inc_ms
                out_frac.append(max(0.0, clock) / budget)
                out_over.append(1.0 if had_over else 0.0)
            return sum(out_frac) / len(out_frac), sum(out_over) / len(out_over)

        def best_shift(sc: float) -> float:
            lo, hi = -2.0, 2.0
            for _ in range(18):
                mid = (lo + hi) / 2
                if sim(mid, sc)[0] > target:
                    lo = mid
                else:
                    hi = mid
            return (lo + hi) / 2

        # Solve `sigma_scale` in [0.55, 1.0] so the single-player within-game spread matches human_target_lt
        # (removing between-player variance from pooled Lichess draws while keeping target_end_fraction exact).
        over_target = human_target_lt_by_cls.get(c)
        if over_target is None:
            over_target = sum(1 for e in cls_ends if e["over_10pct"]) / len(cls_ends)
        sc_lo, sc_hi = 0.55, 1.00
        d_hi = best_shift(sc_hi)
        ef_hi, ov_hi = sim(d_hi, sc_hi)
        if ov_hi <= over_target:
            best_sc, best_d, end_sim, over_sim = sc_hi, d_hi, ef_hi, ov_hi
        else:
            d_lo = best_shift(sc_lo)
            ef_lo, ov_lo = sim(d_lo, sc_lo)
            if ov_lo >= over_target:
                best_sc, best_d, end_sim, over_sim = sc_lo, d_lo, ef_lo, ov_lo
            else:
                best_sc, best_d, end_sim, over_sim = sc_hi, d_hi, ef_hi, ov_hi
                for _ in range(8):
                    sc_mid = (sc_lo + sc_hi) / 2
                    d_mid = best_shift(sc_mid)
                    ef_mid, ov_mid = sim(d_mid, sc_mid)
                    best_sc, best_d, end_sim, over_sim = sc_mid, d_mid, ef_mid, ov_mid
                    if ov_mid < over_target:
                        sc_lo = sc_mid
                    else:
                        sc_hi = sc_mid
        shift[c] = {
            "mu_shift": round(best_d, 4),
            "sigma_scale": round(best_sc, 4),
            "target_end_fraction": round(target, 4),
            "simulated_end_fraction": round(end_sim, 4),
            "target_over_10pct": round(over_target, 4),
            "simulated_over_10pct": round(over_sim, 4),
            "uncalibrated_end_fraction": round(sim(0.0, best_sc)[0], 4),
            "sides": class_sides_total[c],
            "sampled_sides": len(cls_ends),
        }
        print(f"  [{band_name} {c}] total_sides={class_sides_total[c]} shift={shift[c]} lt_prob={base_lt}", flush=True)

    end_fraction = {
        c: {"mean": round(sum(e["fraction"] for _, e in sides_data if e["cls"] == c and e["fraction"] is not None) /
                          max(1, sum(1 for _, e in sides_data if e["cls"] == c and e["fraction"] is not None)), 4),
            "n": class_sides_total[c]}
        for c in fitted_classes
    }
    band_out = {
        "aim": aim, "measure": measure, "cuts": [round(c, 5) for c in cuts], "rho": rho,
        "class_sides": dict(class_sides_total),
        "fallback_to_region": [c for c in CLASSES if class_sides_total.get(c, 0) < MIN_BAND_CLASS_SIDES],
        "cells": fitted, "cells_by_class": by_class, "class_shift": shift,
        "end_fraction": end_fraction, "think_cap": think_cap,
        "long_think_probability": base_lt,
    }
    return band_out


def fit_lichess_bands(args) -> int:
    import pyarrow.parquet as pq
    started = time.time()
    cfg = load_config(REPO / "config.toml", required=True)
    book = Book.load(REPO / "data" / "blend_book.json", 30, 3)
    src_dir = Path(args.lichess)
    files = sorted(src_dir.rglob("*.parquet"))
    if not files:
        raise FileNotFoundError(f"No parquet files found under {src_dir}")

    # Load human-baseline.json if present for side_over_10pct_share targets per TC class
    hb_path = REPO / "reports" / "human-baseline.json"
    hb = json.loads(hb_path.read_text(encoding="utf-8")) if hb_path.exists() else {}
    cls_to_tc = {"rapid-sd": "10+0", "blitz-sd": "5+0", "blitz": "3+2", "rapid": "15+10"}
    hb_lt = {
        bname: {
            cls: hb.get("thinks_by_tc", {}).get(tc, {}).get("by_preset", {}).get(bname, {}).get("side_over_10pct_share")
            for cls, tc in cls_to_tc.items()
        }
        for bname in BANDS
    }

    rng = random.Random(args.seed)
    class_sides_total = {str(aim): Counter() for aim in BANDS.values()}
    reservoirs = {(str(aim), c): [] for aim in BANDS.values() for c in CLASSES}
    all_start_shares: dict[tuple[str, str], list[float]] = defaultdict(list)

    for p in files:
        pf = pq.ParquetFile(p)
        for rg in range(pf.num_row_groups):
            tbl = pf.read_row_group(rg, columns=["Event", "Result", "WhiteElo", "BlackElo", "Termination", "TimeControl", "movetext"])
            for row in tbl.to_pylist():
                if not is_rated_valid(row):
                    continue
                ini, inc = parse_lichess_tc(row.get("TimeControl") or "")
                if ini is None or inc is None:
                    continue
                cls = tc_class(ini, inc) + ("-sd" if inc == 0 else "")
                if cls not in CLASSES:
                    continue
                we, be = row["WhiteElo"], row["BlackElo"]
                w_bands = matching_bands(we, be)
                b_bands = matching_bands(be, we)
                if not w_bands and not b_bands:
                    continue
                sans, clocks = parse_movetext(row.get("movetext") or "")
                if len(sans) < 20:
                    continue
                res, term = row["Result"], row["Termination"]
                sides_spec = []
                if w_bands:
                    sides_spec.append(("white", res == "0-1" and term == "Time forfeit", w_bands))
                if b_bands:
                    sides_spec.append(("black", res == "1-0" and term == "Time forfeit", b_bands))
                for color, lot, matched in sides_spec:
                    own = side_clocks(clocks, color == "white")
                    if len(own) < 10 or any(c is None for c in own) or is_berserk(own, ini):
                        continue
                    ts = extract_thinks(own, ini, inc)
                    if ts is None:
                        continue
                    zt_limit = ZEITNOT_SHARE * (ini + 40 * inc)
                    calm_shares = [max(t, MIN_THINK_S) / ini for c_prev, t in zip(own[:-1], ts) if c_prev >= zt_limit]
                    for bname in matched:
                        aim_k = str(BANDS[bname])
                        class_sides_total[aim_k][cls] += 1
                        all_start_shares[(aim_k, cls)].extend(calm_shares)
                        k_seen = class_sides_total[aim_k][cls]
                        item = (sans, clocks, color, ini, inc, lot, f"{p.stem}:{rg}:{k_seen}:{color}")
                        res_list = reservoirs[(aim_k, cls)]
                        if len(res_list) < args.games_per_class:
                            res_list.append(item)
                        else:
                            j = rng.randrange(k_seen)
                            if j < args.games_per_class:
                                res_list[j] = item
    print(f"Scanned {len(files)} parquets ({time.time() - started:.0f} s): { {k: dict(v) for k, v in class_sides_total.items()} }", flush=True)

    # Extract move rows for classes >= MIN_BAND_CLASS_SIDES and ask Maia (cached)
    band_sides_data = {str(aim): [] for aim in BANDS.values()}
    band_rows = {str(aim): [] for aim in BANDS.values()}
    all_maia_todo = []
    cache_path = REPO / "data" / "lichess_think_time_cache.json"
    cache = json.loads(cache_path.read_text(encoding="utf-8")) if cache_path.exists() else {}

    for aim_k, counts in class_sides_total.items():
        for cls in CLASSES:
            if counts[cls] < MIN_BAND_CLASS_SIDES:
                continue
            for sans, clocks, color, ini, inc, lot, _key_p in reservoirs[(aim_k, cls)]:
                parsed = _lichess_side_moves(sans, clocks, color, ini, inc, lot, book, aim_k)
                if not parsed:
                    continue
                s_rows, end = parsed
                for r in s_rows:
                    r["seq_ref"] = True
                picked_rows = [r for r in s_rows if rng.random() < args.row_share]
                end["seq"] = s_rows
                band_sides_data[aim_k].append((s_rows, end))
                band_rows[aim_k].extend(picked_rows)
                for r in picked_rows:
                    hit = cache.get(r["key"])
                    if hit:
                        r["top"], r["entropy"] = hit
                        r.pop("moves", None)
                    else:
                        all_maia_todo.append(r)

    print(f"Queued {len(all_maia_todo):,} Lichess positions for Maia ({sum(len(v) for v in band_rows.values()):,} total moves)", flush=True)
    local = threading.local()
    clients, lock = [], threading.Lock()

    def ask(row):
        if not hasattr(local, "maia"):
            local.maia = start_maia(cfg)
            with lock:
                clients.append(local.maia)
        board = chess.Board()
        for u in row["moves"][:row["ply"]]:
            board.push_uci(u)
        probs = local.maia.probabilities(board, REFERENCE_ELO, REFERENCE_ELO)
        row["top"] = complexity_value(probs, "top")
        row["entropy"] = complexity_value(probs, "entropy")
        row.pop("moves", None)

    done = 0
    try:
        with ThreadPoolExecutor(args.workers) as pool:
            for _ in pool.map(ask, all_maia_todo, chunksize=64):
                done += 1
                if done % 20000 == 0:
                    print(f"  Maia: {done:,}/{len(all_maia_todo):,} ({time.time() - started:.0f} s)", flush=True)
    finally:
        for c in clients:
            c.close()
        for r in all_maia_todo:
            if "entropy" in r:
                cache[r["key"]] = [round(r["top"], 5), round(r["entropy"], 5)]
        cache_path.write_text(json.dumps(cache), encoding="utf-8")

    # Preserve existing region baseline at top level
    out_path = Path(args.out)
    existing = json.loads(out_path.read_text(encoding="utf-8")) if out_path.exists() else {}
    bands_out = {}
    for bname, aim in BANDS.items():
        aim_k = str(aim)
        fitted_band = _fit_band_from_data(
            f"{bname}-{aim_k}", aim, band_sides_data[aim_k], dict(class_sides_total[aim_k]),
            cfg, band_rows[aim_k], all_start_shares, hb_lt.get(bname), args.seed + aim,
        )
        if fitted_band is None:   # R33: an empty band keeps its earlier fit, if any
            if aim_k in (existing.get("bands") or {}):
                bands_out[aim_k] = existing["bands"][aim_k]
            continue
        bands_out[aim_k] = fitted_band
    existing["bands"] = bands_out
    existing["lichess_built"] = time.strftime("%Y-%m-%d %H:%M:%S")
    existing["lichess_seconds"] = round(time.time() - started)
    out_path.write_text(json.dumps(existing, indent=1), encoding="utf-8")
    print(f"Wrote Lichess bands into {out_path} ({time.time() - started:.0f} s)", flush=True)
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--lichess", default=None, help="folder of Lichess parquet slices (fits per band into `bands`, preserving region baseline)")
    ap.add_argument("--games-per-class", type=int, default=300,
                    help="games sampled per region and per time-control class (blitz, rapid, classical)")
    ap.add_argument("--row-share", type=float, default=0.5, help="share of each game's moves read by Maia (the slow part)")
    ap.add_argument("--workers", type=int, default=12)
    ap.add_argument("--seed", type=int, default=20261204)
    ap.add_argument("--out", default=str(REPO / "data" / "think_time.json"))
    args = ap.parse_args()
    if args.lichess:
        return fit_lichess_bands(args)
    started = time.time()
    cfg = load_config(REPO / "config.toml", required=True)
    play_cfg = cfg   # the calibration replays games with play's own think-time settings
    book = Book.load(REPO / "data" / "blend_book.json", 30, 3)

    by_region = defaultdict(list)
    with open(REPO / "data" / "region_games.jsonl", encoding="utf-8") as f:
        for line in f:
            if '"clk": true' not in line:
                continue
            r = json.loads(line)
            for reg in {r["wr"], r["br"]} - {None}:
                by_region[reg].append(r)
    rng = random.Random(args.seed)
    picked, seen = [], set()
    for reg in REGIONS:
        games = sorted(by_region[reg], key=lambda r: r["id"])
        rng.shuffle(games)
        n = Counter()
        for g in games:
            cls = game_class(g)
            if cls not in CLASSES or n[cls] >= args.games_per_class or g["id"] in seen:
                continue
            seen.add(g["id"])
            picked.append(g)
            n[cls] += 1
        print(f"  {reg}: {dict(n)}", flush=True)
    print(f"{len(picked)} games sampled ({time.time() - started:.0f} s)", flush=True)

    rows, ends = [], []
    for g in picked:
        for side_rows, end in side_moves(g, book):
            for r in side_rows:
                r["cls"] = end["cls"]
            rows += [r for r in side_rows if rng.random() < args.row_share]
            end["seq"] = side_rows   # the whole move sequence, for the calibration replay
            ends.append(end)
    print(f"{len(rows):,} region-player moves read, {sum(r['share'] is not None for r in rows):,} with a think time", flush=True)

    # Maia's chances at the reference rating for every move's position (complexity), in parallel sidecars.
    local = threading.local()
    clients, lock = [], threading.Lock()

    def ask(row):
        if not hasattr(local, "maia"):
            local.maia = start_maia(cfg)
            with lock:
                clients.append(local.maia)
        board = chess.Board()
        for u in row["moves"][:row["ply"]]:
            board.push_uci(u)
        probs = local.maia.probabilities(board, REFERENCE_ELO, REFERENCE_ELO)
        row["top"] = complexity_value(probs, "top")
        row["entropy"] = complexity_value(probs, "entropy")
        del row["moves"]

    cache_path = REPO / "data" / "think_time_cache.json"   # Maia's answers by game and ply, so a refit is quick
    cache = json.loads(cache_path.read_text(encoding="utf-8")) if cache_path.exists() else {}
    todo = []
    for r in rows:
        hit = cache.get(r["key"])
        if hit:
            r["top"], r["entropy"] = hit
            del r["moves"]
        else:
            todo.append(r)
    print(f"{len(rows) - len(todo):,} positions from the cache, {len(todo):,} to ask Maia", flush=True)
    done = 0
    try:
        with ThreadPoolExecutor(args.workers) as pool:
            for _ in pool.map(ask, todo, chunksize=64):
                done += 1
                if done % 20000 == 0:
                    print(f"  Maia: {done:,}/{len(rows):,} ({time.time() - started:.0f} s)", flush=True)
    finally:
        for c in clients:
            c.close()
        for r in todo:
            if "entropy" in r:
                cache[r["key"]] = [round(r["top"], 5), round(r["entropy"], 5)]
        cache_path.write_text(json.dumps(cache), encoding="utf-8")

    # Which measure predicts think time better: rank correlation with the log share, out of book, within each phase.
    timed = [r for r in rows if r["share"] is not None]
    rho = {}
    for measure in ("top", "entropy"):
        per, total = {}, 0.0
        n_all = 0
        for phase in ("opening", "middlegame", "endgame"):
            sub = [r for r in timed if r["kind"] == "out" and r["phase"] == phase]
            v = spearman([r[measure] for r in sub], [math.log(r["share"]) for r in sub])
            per[phase] = {"rho": round(v, 4), "n": len(sub)}
            if not math.isnan(v):
                total += v * len(sub)
                n_all += len(sub)
        rho[measure] = {"within_phase_weighted": round(total / n_all, 4) if n_all else None, "per_phase": per}
    measure = max(("top", "entropy"), key=lambda m: rho[m]["within_phase_weighted"] or -1)
    values = sorted(r[measure] for r in rows)
    cuts = [quantile(values, 1 / 3), quantile(values, 2 / 3)]

    def level(v):
        return "low" if v < cuts[0] else "mid" if v < cuts[1] else "high"

    def fit_cells(subset):
        cells = defaultdict(list)
        for r in subset:
            cell = r["kind"] if r["kind"] in ("book", "exit") else f"{r['phase']}-{level(r[measure])}"
            cells[cell].append(math.log(r["share"]))
        fitted = {}
        for cell, logs in sorted(cells.items()):
            mu = sum(logs) / len(logs)
            sd = math.sqrt(sum((x - mu) ** 2 for x in logs) / max(1, len(logs) - 1))
            fitted[cell] = {"mu": round(mu, 4), "sigma": round(sd, 4), "n": len(logs),
                            "median_share": round(math.exp(mu), 5),
                            "median_s_at_10_0_full_clock": round(600 * math.exp(mu), 2),
                            "mean_share": round(sum(math.exp(x) for x in logs) / len(logs), 5)}
        return fitted

    calm = [r for r in timed if not r["trouble"]]
    fitted = fit_cells(calm)
    by_class = {c: fit_cells([r for r in calm if r["cls"] == c]) for c in CLASSES}

    # U1: the think-time cap. Per class, the region players' 99th-percentile think as a share of the time left
    # (the clock before the move), over the same moves as the cells (out of time trouble).
    think_cap = {}
    for c in CLASSES + ("all",):
        xs = sorted(r["clock_share"] for r in calm if r["clock_share"] is not None and (c == "all" or r["cls"] == c))
        if len(xs) >= MIN_CAP_MOVES:
            think_cap[c] = {"p99_clock_share": round(quantile(xs, 0.99), 5), "n": len(xs),
                            "p99_s_at_10_0_full_clock": round(600 * quantile(xs, 0.99), 1)}

    # Calibration: drawing each move's share on its own ignores that players pace themselves to the clock, so the
    # draws spend more than the players did. For each class, one shift of every cell's log share is chosen so that
    # replaying the class's own games (their moves' cells, their clock) leaves the same share of time at the end.
    shift = {}
    crng = random.Random(args.seed)
    for c in CLASSES:
        sides = [e for e in ends if e["cls"] == c and e["fraction"] is not None and e["initial"] and len(e["seq"]) > 5]
        if len(sides) < 50:
            continue
        seqs = []
        for e in sides:
            cells_ = []
            for r in e["seq"]:
                if r["kind"] in ("book", "exit"):
                    cells_.append(r["kind"])
                    continue
                v = r.get(measure)
                lv = level(v) if v is not None else LEVELS[crng.randrange(3)]   # not read by Maia: a level at random
                cells_.append(f"{r['phase']}-{lv}")
            seqs.append((cells_[1:], e["initial"], e["inc"]))
        target = sum(e["fraction"] for e in sides) / len(sides)
        table = {k: v for k, v in by_class[c].items() if v["n"] >= 200}

        def replay(d):
            """The end-of-game clock share when these games are played with play's own think-time function
            (long thinks and time trouble included) and every log share moved by d."""
            fit_d = {"cells": {k: {"mu": v["mu"] + d, "sigma": v["sigma"]} for k, v in {**fitted, **table}.items()},
                     "future_increment_moves": FUTURE_INC_MOVES,
                     "think_cap": {k: v["p99_clock_share"] for k, v in think_cap.items()}}
            out_ = []
            rr = random.Random(1)
            for cells_, ini, inc in seqs:
                clock, budget = ini * 1000.0, ini * 1000.0
                for cell in cells_:
                    zeit = clock < zeitnot_threshold_ms(play_cfg["clock"], ini * 1000.0, inc * 1000.0)
                    t = think_ms_for(play_cfg, fit_d, cell, clock, inc * 1000.0, zeit, rr, cell != "book",
                                     c.removesuffix("-sd"), start_ms=ini * 1000.0)   # play's U1 cap; R35: Y5 start cap
                    clock = clock - t.ms + inc * 1000.0
                    budget += inc * 1000.0
                out_.append(max(0.0, clock) / budget)
            return sum(out_) / len(out_)

        lo, hi = -2.0, 1.0
        for _ in range(18):
            mid = (lo + hi) / 2
            if replay(mid) > target:
                lo = mid
            else:
                hi = mid
        shift[c] = {"mu_shift": round((lo + hi) / 2, 4), "target_end_fraction": round(target, 4),
                    "uncalibrated_end_fraction": round(replay(0.0), 4), "sides": len(sides)}
        print(f"  calibration {c}: {shift[c]}", flush=True)

    end_fraction = _end_fraction_summary(ends)
    level_share = _level_share(values, level)
    out = {
        "built": time.strftime("%Y-%m-%d %H:%M:%S"), "seconds": round(time.time() - started),
        "games": len(picked), "games_per_class": args.games_per_class, "row_share": args.row_share, "seed": args.seed,
        "moves": len(rows), "moves_with_think_time": len(timed),
        "moves_in_time_trouble_left_out": len(timed) - len(calm),
        "reference_elo": REFERENCE_ELO, "future_increment_moves": FUTURE_INC_MOVES, "exit_moves": EXIT_MOVES,
        "measure": measure, "rho": rho, "cuts": [round(c, 5) for c in cuts], "level_share": level_share,
        "cells": fitted,
        "cells_by_class": by_class,
        "class_shift": shift,
        "end_fraction": end_fraction,
        "think_cap": think_cap,
        "tc_classes": dict(Counter(e["cls"] for e in ends)),
        "tc_from_tag": sum(1 for e in ends if e["tc_from_tag"]), "sides": len(ends),
    }
    Path(args.out).write_text(json.dumps(out, indent=1), encoding="utf-8")
    print(json.dumps({k: v for k, v in out.items() if k not in ("rho", "cells_by_class")}, indent=1))
    for c, cells in by_class.items():
        print(c, {k: (v["median_s_at_10_0_full_clock"], v["mean_share"], v["n"]) for k, v in cells.items()})
    print("rho:", json.dumps(rho))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
