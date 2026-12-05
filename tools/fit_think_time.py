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
from moodfish.timing import LEVELS, complexity_value, think_ms_for, zeitnot_threshold_ms  # noqa: E402

REGIONS = ("FRA", "BEN", "SGP", "MAS", "CHN", "KOR", "JPN")
FUTURE_INC_MOVES = 20
EXIT_MOVES = 3
ZEITNOT_SHARE = 0.1          # as config [clock] zeitnot_share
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
        book_state, out_since = [], None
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


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--games-per-class", type=int, default=300,
                    help="games sampled per region and per time-control class (blitz, rapid, classical)")
    ap.add_argument("--row-share", type=float, default=0.5, help="share of each game's moves read by Maia (the slow part)")
    ap.add_argument("--workers", type=int, default=12)
    ap.add_argument("--seed", type=int, default=20261204)
    ap.add_argument("--out", default=str(REPO / "data" / "think_time.json"))
    args = ap.parse_args()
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
                                     c.removesuffix("-sd"))   # with play's U1 cap for this class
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

    by_cls = defaultdict(list)
    for e in ends:
        if e["fraction"] is not None and 0 <= e["fraction"] <= 1.5:
            by_cls[e["cls"]].append(e["fraction"])
    end_fraction = {c: {"mean": round(sum(v) / len(v), 4), "n": len(v)} for c, v in sorted(by_cls.items())}
    all_f = [f for v in by_cls.values() for f in v]
    end_fraction["all"] = {"mean": round(sum(all_f) / len(all_f), 4), "n": len(all_f)}

    level_share = {lv: round(sum(1 for v in values if level(v) == lv) / len(values), 4) for lv in LEVELS}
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
