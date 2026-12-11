"""Addendum W3-W4: human baselines from rated Lichess games (CC0) on Hugging Face.

    python tools/lichess_baseline.py [--dest X:\\Moodfish\\downloads\\lichess] [--max-mb 470] [--sample 300]

Source: huggingface.co/datasets/Lichess/standard-chess-games (newest month, spread across the month).
When whole shards fit inside the download cap, whole parquet files are fetched; when the newest month's shards
exceed the cap (in 2025-09 every shard is ~950-1020 MB > 500 MB), contiguous row-group slices are fetched via
HTTP Range requests across evenly spaced shards of the month so total HTTP bytes stay strictly under the cap.
Game data stays outside git in X:\\Moodfish\\downloads\\lichess; only aggregates go into reports\\human-baseline.json + .md.

`pyarrow` is imported lazily only when reading/writing parquet files; all metric logic runs without it.
"""

from __future__ import annotations

import argparse
import io
import json
import math
import random
import re
import struct
import sys
import time
import urllib.request
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import chess
import chess.engine
import chess.pgn

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))

from moodfish.config import load_config  # noqa: E402
from moodfish.grader import find_stockfish  # noqa: E402
from moodfish.maia import start_maia  # noqa: E402
from moodfish.report.cli import lower_priority  # noqa: E402
from moodfish.report.metrics import mean_interval, wilson_interval  # noqa: E402
from moodfish.report.quality import (  # noqa: E402
    QUALITY_ENGINE_ONLY_MAIA_PCT,
    QUALITY_LOSS_CAP_CP,
    QUALITY_MAX_EVAL_CP,
    QUALITY_MIN_CLOCK_S,
    QUALITY_MIN_PLY,
    summarize_z3_records,
)
from moodfish.report.runner import RECHECK_DEPTH, RECHECK_LOSS_CP, _cp, _popen, judge_move  # noqa: E402
from moodfish.report.tells import win_pct  # noqa: E402
from tools.region_resign_baseline import JUDGE_DEPTH, eval_hopeless_tail  # noqa: E402

HF_DATASET = "Lichess/standard-chess-games"
HF_API = f"https://huggingface.co/api/datasets/{HF_DATASET}/tree/main"
HF_RESOLVE = f"https://huggingface.co/datasets/{HF_DATASET}/resolve/main"
USER_AGENT = "moodfish-lichess-baseline/1.0"

BANDS = {"beginner": 1100, "1400": 1400, "default": 1700, "2000": 2000, "strong": 2300, "master": 2500}
BASELINE_BANDS = ("beginner", "1400", "default", "strong")
QUALITY_BANDS = ("beginner", "1400", "default", "2000", "strong", "master")
BOOTSTRAP_REPS = 2000
BOOTSTRAP_SEED = 20261211
BAND_HALF = 100
OPP_HALF = 200
TARGET_SIDES = 3000
MASTER_SAMPLE = 1000
MASTER_MIN_SIDES = 500
DEFAULT_MAX_BYTES = 470_000_000   # strictly below 500 MB (500,000,000 B) including metadata checks
NEEDED_COLS = ["Event", "Result", "WhiteElo", "BlackElo", "UTCDate", "Termination", "TimeControl", "movetext"]

THINK_TCS = {
    "600+0": ("10+0", 600.0, 0.0),
    "180+2": ("3+2", 180.0, 2.0),
    "300+0": ("5+0", 300.0, 0.0),
    "900+10": ("15+10", 900.0, 10.0),
}
EXTRA_QUALITY_TCS = {
    "600+5": ("10+5", 600.0, 5.0),
    "900+10": ("15+10", 900.0, 10.0),
}
PLY_BINS = ("<=60", "61-90", "91-120", ">120")
DRAW_KINDS = ("repetition", "stalemate", "insufficient_material", "50_moves", "agreement")

_TOK_RE = re.compile(r"\{([^}]*)\}|(\S+)")
_CLK_RE = re.compile(r"\[%clk\s+(\d+):(\d+):(\d+(?:\.\d+)?)\]")
_MOVE_NUM_RE = re.compile(r"^\d+\.+$")
_RESULT_TOKS = {"1-0", "0-1", "1/2-1/2", "*"}
_SAN_RE = re.compile(r"^(?:O-O-O|O-O|[KQRBN]?[a-h]?[1-8]?x?[a-h][1-8](?:=[QRBN])?)[+#]?$")


def default_dest() -> Path:
    return Path(REPO.anchor) / "Moodfish" / "downloads" / "lichess" if sys.platform == "win32" else Path.home() / "Moodfish" / "downloads" / "lichess"


def _require_pyarrow():
    try:
        import pyarrow.parquet as pq  # noqa: PLC0415
        return pq
    except ImportError as exc:
        raise RuntimeError(
            "pyarrow is required to read/download Lichess parquet files (optional extra: pip install -e .[lichess])."
        ) from exc


# ---------------------------------------------------------------------------------------------------- parsing & helpers

def parse_clk_seconds(comment: str) -> float | None:
    m = _CLK_RE.search(comment)
    if not m:
        return None
    h, mins, sec = int(m.group(1)), int(m.group(2)), float(m.group(3))
    return h * 3600.0 + mins * 60.0 + sec


def parse_movetext(movetext: str) -> tuple[list[str], list[float | None]]:
    """Extract SAN move list and per-ply clock seconds from Lichess PGN movetext."""
    if not movetext:
        return [], []
    if "(" in movetext or ";" in movetext:
        return _parse_movetext_pgn(movetext)
    sans: list[str] = []
    clocks: list[float | None] = []
    for m in _TOK_RE.finditer(movetext):
        comment, tok = m.group(1), m.group(2)
        if comment is not None:
            if clocks:
                clk = parse_clk_seconds(comment)
                if clk is not None and clocks[-1] is None:
                    clocks[-1] = clk
            continue
        if tok in _RESULT_TOKS or _MOVE_NUM_RE.match(tok) or tok.startswith("$"):
            continue
        clean = tok.rstrip("!?")
        if not clean:
            continue
        if _SAN_RE.match(clean):
            sans.append(clean)
            clocks.append(None)
        else:
            return _parse_movetext_pgn(movetext)
    return sans, clocks


def _parse_movetext_pgn(movetext: str) -> tuple[list[str], list[float | None]]:
    game = chess.pgn.read_game(io.StringIO(movetext))
    if game is None:
        return [], []
    sans: list[str] = []
    clocks: list[float | None] = []
    board = game.board()
    for node in game.mainline():
        sans.append(board.san(node.move))
        clocks.append(node.clock())
        board.push(node.move)
    return sans, clocks


def replay_sans(sans: list[str]) -> tuple[chess.Board, list[chess.Move]]:
    board = chess.Board()
    moves: list[chess.Move] = []
    for san in sans:
        mv = board.push_san(san)
        moves.append(mv)
    return board, moves


def classify_draw(board: chess.Board) -> str:
    """Classify a drawn game from its final position (repetition, stalemate, insufficient_material, 50_moves, agreement)."""
    if board.is_stalemate():
        return "stalemate"
    if board.is_insufficient_material():
        return "insufficient_material"
    if board.is_repetition(3) or board.can_claim_threefold_repetition():
        return "repetition"
    if board.is_fifty_moves() or board.can_claim_fifty_moves():
        return "50_moves"
    return "agreement"


def ply_bin(plies: int) -> str:
    if plies <= 60:
        return "<=60"
    if plies <= 90:
        return "61-90"
    if plies <= 120:
        return "91-120"
    return ">120"


def quantile(sorted_xs: list[float], q: float) -> float | None:
    if not sorted_xs:
        return None
    pos = q * (len(sorted_xs) - 1)
    lo = int(pos)
    hi = min(lo + 1, len(sorted_xs) - 1)
    return sorted_xs[lo] + (sorted_xs[hi] - sorted_xs[lo]) * (pos - lo)


def ratio_ci(k1: int, n1: int, k2: int, n2: int, z: float = 1.96) -> tuple[float, float] | None:
    """95% Katz log relative-risk CI for (k1/n1) / (k2/n2)."""
    if min(k1, k2, n1, n2) <= 0:
        return None
    p1, p2 = k1 / n1, k2 / n2
    se = math.sqrt(max(0.0, (1.0 - p1) / k1 + (1.0 - p2) / k2))
    log_rr = math.log(p1 / p2)
    return math.exp(log_rr - z * se), math.exp(log_rr + z * se)


def is_rated_valid(row: dict) -> bool:
    """Rated standard game with Termination Normal or Time forfeit and valid Elo tags."""
    term = row.get("Termination")
    res = row.get("Result")
    we, be = row.get("WhiteElo"), row.get("BlackElo")
    ev = str(row.get("Event") or "").lower()
    if term not in ("Normal", "Time forfeit"):
        return False
    if res not in ("1-0", "0-1", "1/2-1/2"):
        return False
    if not isinstance(we, int) or not isinstance(be, int) or we <= 0 or be <= 0:
        return False
    if "casual" in ev or "unrated" in ev:
        return False
    return True


def matching_bands(me_elo: int, opp_elo: int) -> list[str]:
    """Bands where measured side is within +-100 of aim and opponent is within +-200 of measured side."""
    if abs(opp_elo - me_elo) > OPP_HALF:
        return []
    return [name for name, aim in BANDS.items() if abs(me_elo - aim) <= BAND_HALF]


def side_clocks(clocks: list[float | None], is_white: bool) -> list[float | None]:
    return clocks[0::2] if is_white else clocks[1::2]


def is_berserk(own_clocks: list[float | None], initial_s: float) -> bool:
    first = next((c for c in own_clocks if c is not None), None)
    return first is not None and first < 0.75 * initial_s


def extract_thinks(own_clocks: list[float | None], initial_s: float, inc_s: float) -> list[float] | None:
    """Think times in seconds for moves k >= 1 from %clk. Returns None if clocks are missing or berserked."""
    if len(own_clocks) < 2 or is_berserk(own_clocks, initial_s):
        return None
    if any(c is None for c in own_clocks):
        return None
    thinks: list[float] = []
    for k in range(1, len(own_clocks)):
        prev, cur = own_clocks[k - 1], own_clocks[k]
        t = prev - cur + inc_s
        if t < -2.0 or t > prev + inc_s + 2.0:
            return None
        thinks.append(max(0.0, t))
    return thinks


def end_clock_share(own_clocks: list[float | None], initial_s: float, lost_on_time: bool) -> float | None:
    """Clock left at game end as a share of initial_s (0.0 when flagged; last %clk otherwise)."""
    if not own_clocks or is_berserk(own_clocks, initial_s) or initial_s <= 0:
        return None
    if lost_on_time:
        return 0.0
    last = next((c for c in reversed(own_clocks) if c is not None), None)
    if last is None:
        return None
    return min(1.0, max(0.0, last / initial_s))


# ---------------------------------------------------------------------------------------------------- aggregation (pure Python)

def _summarize_values(xs: list[float]) -> dict:
    n = len(xs)
    if not n:
        return {"n": 0, "mean": None, "sd": None, "ci": None}
    mu = sum(xs) / n
    sd = math.sqrt(sum((x - mu) ** 2 for x in xs) / (n - 1)) if n > 1 else 0.0
    ci = mean_interval(xs)
    return {"n": n, "mean": mu, "sd": sd, "ci": list(ci) if ci else None}


def _summarize_thinks(think_shares: list[float], side_max_shares: list[float], initial_s: float) -> dict:
    s = sorted(think_shares)
    p99 = quantile(s, 0.99)
    p999 = quantile(s, 0.999)
    n_sides = len(side_max_shares)
    over_sides = sum(1 for m in side_max_shares if m > 0.10)
    n_moves = len(s)
    over_moves = sum(1 for x in s if x > 0.10)
    ci = wilson_interval(over_sides, n_sides)
    return {
        "sides": n_sides,
        "moves": n_moves,
        "p99_share": p99,
        "p999_share": p999,
        "p99_s": (p99 * initial_s) if p99 is not None else None,
        "p999_s": (p999 * initial_s) if p999 is not None else None,
        "sides_over_10pct": over_sides,
        "side_over_10pct_share": (over_sides / n_sides) if n_sides else None,
        "side_over_10pct_ci": list(ci) if ci else None,
        "moves_over_10pct": over_moves,
        "move_over_10pct_share": (over_moves / n_moves) if n_moves else None,
    }


def _process_game_record(row: dict, idx: int, bands_acc: dict, thinks_acc: dict,
                         loss_pools: dict, side_pools: dict,
                         extra_side_pools: dict | None = None) -> None:
    """Process one filtered game row into band aggregates, think-time lists, and judge pools."""
    tc = row.get("TimeControl")
    is_think_tc = tc in THINK_TCS
    is_extra_tc = tc in EXTRA_QUALITY_TCS
    if (not is_think_tc and not is_extra_tc) or not is_rated_valid(row):
        return
    tc_label, initial_s, inc_s = THINK_TCS[tc] if is_think_tc else EXTRA_QUALITY_TCS[tc]
    sans, clocks = parse_movetext(row.get("movetext") or "")
    plies = len(sans)
    if plies < 2:
        return

    res = row["Result"]
    term = row["Termination"]
    we, be = row["WhiteElo"], row["BlackElo"]
    sides = [
        ("white", we, be, "win" if res == "1-0" else "loss" if res == "0-1" else "draw"),
        ("black", be, we, "win" if res == "0-1" else "loss" if res == "1-0" else "draw"),
    ]

    # Think-time stats across all 4 target time controls (overall and per band).
    if is_think_tc:
        for color, me_elo, opp_elo, _ in sides:
            own = side_clocks(clocks, color == "white")
            ts = extract_thinks(own, initial_s, inc_s)
            if ts:
                shares = [t / initial_s for t in ts]
                max_share = max(shares)
                thinks_acc[tc_label]["overall"]["moves"].extend(shares)
                thinks_acc[tc_label]["overall"]["side_max"].append(max_share)
                for bname in matching_bands(me_elo, opp_elo):
                    thinks_acc[tc_label]["by_preset"][bname]["moves"].extend(shares)
                    thinks_acc[tc_label]["by_preset"][bname]["side_max"].append(max_share)

    if is_extra_tc and extra_side_pools is not None and "master" in bands_acc:
        for color, me_elo, opp_elo, _ in sides:
            if "master" not in matching_bands(me_elo, opp_elo):
                continue
            own = side_clocks(clocks, color == "white")
            # R32: one clock per move by construction, so the length check that stood here was always true.
            if not is_berserk(own, initial_s) and all(c is not None for c in own):
                extra_side_pools["master"].append({
                    "idx": idx,
                    "color": color,
                    "sans": sans,
                    "own_clocks": own,
                    "initial_s": initial_s,
                    "inc_s": inc_s,
                    "aim": BANDS["master"],
                    "tc_label": tc_label,
                })

    if tc != "600+0":
        return

    # 10+0 per-band aggregates: check which bands either side hits before replaying board.
    side_bands = [(color, me_elo, opp_elo, outcome, matching_bands(me_elo, opp_elo))
                  for color, me_elo, opp_elo, outcome in sides]
    if not any(b for _, _, _, _, b in side_bands):
        return

    board: chess.Board | None = None
    try:
        board, _ = replay_sans(sans)
    except Exception:
        return
    mated = (term == "Normal") and board.is_checkmate()
    draw_kind = classify_draw(board) if res == "1/2-1/2" else None
    pbin = ply_bin(plies)

    for color, me_elo, opp_elo, outcome, matched in side_bands:
        if not matched:
            continue
        own = side_clocks(clocks, color == "white")
        end_share = end_clock_share(own, initial_s, outcome == "loss" and term == "Time forfeit")
        loss_kind = None
        if outcome == "loss":
            loss_kind = "time" if term == "Time forfeit" else ("mate" if mated else "resignation")

        for bname in matched:
            acc = bands_acc[bname]
            acc["sides"] += 1
            acc["results"][outcome] += 1
            acc["plies"][pbin] += 1
            if outcome == "loss":
                acc["losses_by_kind"][loss_kind] += 1
                loss_pools[bname].append({
                    "idx": idx,
                    "loser": color,
                    "loss_kind": loss_kind,
                    "sans": sans,
                })
            elif outcome == "draw" and draw_kind:
                acc["draws_by_kind"][draw_kind] += 1

            if end_share is not None:
                acc["clock_all"].append(end_share)
                acc["clock_by_result"][outcome].append(end_share)
                acc["clock_by_plies"][pbin].append(end_share)

            # R32: one clock per move by construction, so the length check that stood here was always true.
            if not is_berserk(own, initial_s) and all(c is not None for c in own):
                side_pools[bname].append({
                    "idx": idx,
                    "color": color,
                    "sans": sans,
                    "own_clocks": own,
                    "initial_s": initial_s,
                    "inc_s": inc_s,
                    "aim": BANDS[bname],
                    "tc_label": tc_label,
                })


def aggregate_rows(rows_iter, sample: int = 300, seed: int = 20261210, target_sides: int = TARGET_SIDES,
                   master_sample: int = MASTER_SAMPLE, master_min_sides: int = MASTER_MIN_SIDES) -> dict:
    """Aggregate game rows (dicts) into per-band 10+0 stats, think stats, and sampled judge pools."""
    bands_acc = {
        b: {
            "sides": 0,
            "results": Counter(),
            "plies": Counter(),
            "losses_by_kind": Counter(),
            "draws_by_kind": Counter(),
            "clock_all": [],
            "clock_by_result": defaultdict(list),
            "clock_by_plies": defaultdict(list),
        }
        for b in BANDS
    }
    thinks_acc = {
        label: {
            "overall": {"moves": [], "side_max": []},
            "by_preset": {b: {"moves": [], "side_max": []} for b in BANDS},
        }
        for _, (label, _, _) in THINK_TCS.items()
    }
    loss_pools: dict[str, list[dict]] = {b: [] for b in BANDS}
    side_pools: dict[str, list[dict]] = {b: [] for b in BANDS}
    extra_side_pools: dict[str, list[dict]] = {"master": []}

    total = 0
    for idx, row in enumerate(rows_iter):
        total += 1
        _process_game_record(row, idx, bands_acc, thinks_acc, loss_pools, side_pools, extra_side_pools)

    rng = random.Random(seed)
    sampled_losses = {}
    sampled_sides = {}
    for b in BANDS:
        lim = master_sample if b == "master" else sample
        lp = loss_pools[b]
        sp = side_pools[b]
        sampled_losses[b] = lp if len(lp) <= lim else rng.sample(lp, lim)
        sampled_sides[b] = sp if len(sp) <= lim else rng.sample(sp, lim)
    extra_master = extra_side_pools["master"]
    need_extra = len(sampled_sides.get("master", [])) < master_min_sides
    if need_extra and extra_master:
        cap = max(0, master_sample - len(sampled_sides["master"]))
        sampled_extra_sides = {"master": extra_master if len(extra_master) <= cap else rng.sample(extra_master, cap)}
    else:
        sampled_extra_sides = {"master": []}

    presets = {}
    for b, aim in BANDS.items():
        acc = bands_acc[b]
        n_sides = acc["sides"]
        wins = acc["results"]["win"]
        draws = acc["results"]["draw"]
        losses = acc["results"]["loss"]
        lk = acc["losses_by_kind"]
        l_mate, l_resign, l_time = lk["mate"], lk["resignation"], lk["time"]
        l_not_time = losses - l_time
        dk = {k: acc["draws_by_kind"][k] for k in DRAW_KINDS}

        clock_total_n = len(acc["clock_all"])
        by_plies = {}
        for pbin in PLY_BINS:
            s = _summarize_values(acc["clock_by_plies"][pbin])
            s["share_of_sides"] = (s["n"] / clock_total_n) if clock_total_n else None
            by_plies[pbin] = s

        resign_all_ci = wilson_interval(l_resign, losses)
        resign_nt_ci = wilson_interval(l_resign, l_not_time)
        time_ci = wilson_interval(l_time, losses)
        draw_ci = wilson_interval(draws, n_sides)
        th_band = thinks_acc["10+0"]["by_preset"][b]

        presets[b] = {
            "aim": aim,
            "tc": "10+0",
            "tc_raw": "600+0",
            "sides": n_sides,
            "thin_note": (f"reached {n_sides} of {target_sides} target sides before hitting the download cap"
                          if n_sides < target_sides else None),
            "wins": wins,
            "draws": draws,
            "losses": losses,
            "plies_counts": {k: acc["plies"][k] for k in PLY_BINS},
            "losses_by_kind": {"mate": l_mate, "resignation": l_resign, "time": l_time},
            "resign_share_all_losses": (l_resign / losses) if losses else None,
            "resign_share_all_losses_ci": list(resign_all_ci) if resign_all_ci else None,
            "resign_share_not_time": (l_resign / l_not_time) if l_not_time else None,
            "resign_share_not_time_ci": list(resign_nt_ci) if resign_nt_ci else None,
            "mate_share_of_losses": (l_mate / losses) if losses else None,
            "time_loss_share_of_losses": (l_time / losses) if losses else None,
            "time_loss_share_ci": list(time_ci) if time_ci else None,
            "draw_share": (draws / n_sides) if n_sides else None,
            "draw_share_ci": list(draw_ci) if draw_ci else None,
            "draws_by_kind": dk,
            "draw_shares_by_kind": {k: (dk[k] / draws) if draws else None for k in DRAW_KINDS},
            "clock_left": {
                "sides": clock_total_n,
                "overall": _summarize_values(acc["clock_all"]),
                "by_result": {r: _summarize_values(acc["clock_by_result"][r]) for r in ("win", "draw", "loss")},
                "by_plies": by_plies,
            },
            "thinks": _summarize_thinks(th_band["moves"], th_band["side_max"], 600.0),
        }

    thinks_by_tc = {}
    for _, (label, initial_s, _) in THINK_TCS.items():
        ov = thinks_acc[label]["overall"]
        thinks_by_tc[label] = {
            "overall": _summarize_thinks(ov["moves"], ov["side_max"], initial_s),
            "by_preset": {
                b: _summarize_thinks(thinks_acc[label]["by_preset"][b]["moves"],
                                     thinks_acc[label]["by_preset"][b]["side_max"], initial_s)
                for b in BANDS
            },
        }

    return {
        "games_scanned": total,
        "presets": presets,
        "thinks_by_tc": thinks_by_tc,
        "sampled_losses": sampled_losses,
        "sampled_sides": sampled_sides,
        "sampled_extra_sides": sampled_extra_sides,
        "pool_counts": {
            "side_10_0": {b: len(side_pools[b]) for b in BANDS},
            "side_extra_inc": {"master": len(extra_side_pools["master"])},
        },
    }


# ---------------------------------------------------------------------------------------------------- Stockfish judging

_JUDGE = None
_MAIA = None


_ZEITNOT_SHARE = load_config(REPO / "config.toml", required=False)["clock"]["zeitnot_share"]


def _init_judge_worker(with_maia: bool = False) -> None:
    global _JUDGE, _MAIA
    lower_priority("below_normal")
    _JUDGE = _popen(str(find_stockfish(None)))
    _JUDGE.configure({"Threads": 1, "Hash": 64})
    if with_maia:
        cfg = load_config(REPO / "config.toml", required=False)
        _MAIA = start_maia(dict(cfg, maia=dict(cfg["maia"], enabled=True)))


def _judge_lost_game(item: dict) -> dict:
    """Hopeless trailing moves (same logic as region_resign_baseline.py) + S1 resign eval when resigned."""
    loser = chess.WHITE if item["loser"] == "white" else chess.BLACK
    board = chess.Board()
    positions: list[chess.Board] = []
    for san in item["sans"]:
        if board.turn == loser:
            positions.append(board.copy(stack=False))
        board.push_san(san)
    tail = eval_hopeless_tail(_JUDGE, positions, loser, JUDGE_DEPTH)
    resign_eval_cp = None
    resign_wp = None
    if item["loss_kind"] == "resignation":
        resign_eval_cp = _cp(_JUDGE.analyse(board, chess.engine.Limit(depth=JUDGE_DEPTH))["score"], loser)
        resign_wp = win_pct(resign_eval_cp)
    return {
        "loss_kind": item["loss_kind"],
        "tail": tail,
        "resign_eval_cp": resign_eval_cp,
        "resign_win_pct": resign_wp,
    }


def _judge_side_moves(item: dict) -> dict:
    """Judge all non-forced moves of a game side (depth 12, depth 20 on 100+ cp loss) and split by zeitnot."""
    color = chess.WHITE if item["color"] == "white" else chess.BLACK
    thresh_s = _ZEITNOT_SHARE * (item["initial_s"] + 40.0 * item["inc_s"])
    board = chess.Board()
    own_idx = 0
    zt_losses: list[int] = []
    other_losses: list[int] = []
    for san in item["sans"]:
        mv = board.parse_san(san)
        if board.turn == color:
            clock_before = item["initial_s"] if own_idx == 0 else item["own_clocks"][own_idx - 1]
            in_zt = clock_before < thresh_s
            own_idx += 1
            if board.legal_moves.count() > 1:
                best_cp, played_cp, _, _, _ = judge_move(_JUDGE, board, mv, color, JUDGE_DEPTH)
                loss = max(0, best_cp - played_cp)
                if in_zt:
                    zt_losses.append(loss)
                else:
                    other_losses.append(loss)
        board.push(mv)
    return {"zt_losses": zt_losses, "other_losses": other_losses}


def _judge_quality_side(item: dict) -> dict:
    """Measure Z3 calm (>= 60 s) and time-trouble (< 60 s) moves with Stockfish and Maia-3 at the band's aim."""
    color = chess.WHITE if item["color"] == "white" else chess.BLACK
    aim = int(item["aim"])
    board = chess.Board()
    own_idx = 0
    calm: list[dict] = []
    zeitnot: list[dict] = []
    for san in item["sans"]:
        mv = board.parse_san(san)
        if board.turn == color:
            clock_before = item["initial_s"] if own_idx == 0 else item["own_clocks"][own_idx - 1]
            own_idx += 1
            if board.ply() >= QUALITY_MIN_PLY and board.legal_moves.count() > 1:
                best_cp, played_cp, best, _, _ = judge_move(_JUDGE, board, mv, color, JUDGE_DEPTH)
                if abs(best_cp) <= QUALITY_MAX_EVAL_CP:
                    probs = _MAIA.probabilities(board, aim, aim)
                    sf_best = best["pv"][0] if best.get("pv") else None
                    maia_top = max(probs, key=lambda m: (probs[m], m.uci())) if probs else None
                    maia_p = probs.get(mv, 0.0)
                    rec = {
                        "loss": min(QUALITY_LOSS_CAP_CP, max(0, best_cp - played_cp)),
                        "sf_top1": bool(sf_best == mv),
                        "maia_p": maia_p,
                        "maia_top1": bool(maia_top == mv),
                        "engine_only": bool(sf_best == mv and maia_p < QUALITY_ENGINE_ONLY_MAIA_PCT),
                    }
                    if clock_before >= QUALITY_MIN_CLOCK_S:
                        calm.append(rec)
                    else:
                        zeitnot.append(rec)
        board.push(mv)
    return {"calm": calm, "zeitnot": zeitnot}


def _judge_chunk_worker(args: tuple[str, list[dict]]) -> list[dict]:
    kind, chunk = args
    fn = _judge_lost_game if kind == "loss" else _judge_quality_side if kind == "quality" else _judge_side_moves
    try:   # R9: started inside the try, so a Maia that fails to start does not leave the judge running
        _init_judge_worker(with_maia=(kind == "quality"))
        return [fn(it) for it in chunk]
    finally:
        global _JUDGE, _MAIA
        if _JUDGE is not None:
            _JUDGE.quit()
            _JUDGE = None
        if _MAIA is not None:
            _MAIA.close()
            _MAIA = None


def _run_judge_pool(items: list[dict], kind: str, workers: int) -> list[dict]:
    if not items:
        return []
    if workers <= 1:
        return _judge_chunk_worker((kind, items))
    chunks = [(kind, items[k::workers]) for k in range(workers) if items[k::workers]]
    out: list[dict] = []
    with ProcessPoolExecutor(max_workers=len(chunks)) as pool:
        for part in pool.map(_judge_chunk_worker, chunks):
            out.extend(part)
    return out


def summarize_judged_losses(results: list[dict]) -> dict:
    tails_all = [r["tail"] for r in results]
    tails_res = [r["tail"] for r in results if r["loss_kind"] == "resignation"]
    tails_mate = [r["tail"] for r in results if r["loss_kind"] == "mate"]
    tails_time = [r["tail"] for r in results if r["loss_kind"] == "time"]
    wps = [r["resign_win_pct"] for r in results if r["resign_win_pct"] is not None]
    n_res = len(wps)
    over10 = sum(1 for w in wps if w >= 10.0)
    ci_10 = wilson_interval(over10, n_res)
    s_all = _summarize_values(tails_all)
    s_res = _summarize_values(tails_res)
    s_mate = _summarize_values(tails_mate)
    s_time = _summarize_values(tails_time)
    return {
        "sample_n": len(results),
        "resigned_n": len(tails_res),
        "mated_n": len(tails_mate),
        "time_n": len(tails_time),
        "hopeless_moves_mean": s_all["mean"],
        "hopeless_moves_ci": s_all["ci"],
        "hopeless_moves_resigned_mean": s_res["mean"],
        "hopeless_moves_resigned_ci": s_res["ci"],
        "hopeless_moves_mated_mean": s_mate["mean"],
        "hopeless_moves_mated_ci": s_mate["ci"],
        "hopeless_moves_time_mean": s_time["mean"],
        "resign_10pct_count": over10,
        "resign_10pct_share": (over10 / n_res) if n_res else None,
        "resign_10pct_ci": list(ci_10) if ci_10 else None,
        "resign_judge_win_pct_max": max(wps) if wps else None,
        "resign_judge_win_pct_mean": (sum(wps) / n_res) if n_res else None,
    }


def summarize_judged_zeitnot(results: list[dict]) -> dict:
    zt = [x for r in results for x in r["zt_losses"]]
    other = [x for r in results for x in r["other_losses"]]
    all_m = zt + other

    def bucket(xs: list[int]) -> dict:
        n = len(xs)
        big = sum(1 for x in xs if x >= 150)
        ci = wilson_interval(big, n)
        return {
            "moves": n,
            "big_150_count": big,
            "big_150_rate": (big / n) if n else None,
            "big_150_ci": list(ci) if ci else None,
            "mean_loss": (sum(xs) / n) if n else None,
        }

    bz, bo, ba = bucket(zt), bucket(other), bucket(all_m)
    rr = (bz["big_150_rate"] / bo["big_150_rate"]) if (bz["big_150_rate"] is not None and bo["big_150_rate"]) else None
    rr_ci = ratio_ci(bz["big_150_count"], bz["moves"], bo["big_150_count"], bo["moves"])
    return {
        "sides_judged": len(results),
        "zeitnot": bz,
        "other": bo,
        "all": ba,
        "ratio": rr,
        "ratio_ci": list(rr_ci) if rr_ci else None,
    }


def _percentile(sorted_vals: list[float], q: float) -> float:
    """Linear-interpolated percentile of an already sorted list (q in [0, 1])."""
    pos = q * (len(sorted_vals) - 1)
    lo = math.floor(pos)
    hi = min(lo + 1, len(sorted_vals) - 1)
    return sorted_vals[lo] + (sorted_vals[hi] - sorted_vals[lo]) * (pos - lo)


def side_bootstrap(side_records: list[list[dict]], reps: int = BOOTSTRAP_REPS, seed: int = BOOTSTRAP_SEED) -> dict:
    """Side-level percentile bootstrap 95% CIs for the pooled 150+ cp share and the capped mean loss.

    Moves from one side are not independent (one player, one game), so the move-level Wilson/normal
    intervals from `summarize_z3_records` are too narrow. Resample whole sides with replacement, pool
    their moves, and take the 2.5th/97.5th percentiles. Point estimates are the pooled values over all
    moves, so they equal the move-level `loss_150.share` and `mean_loss.mean`. Resamples with no moves
    are skipped. Seeded, so a re-run on the same records gives the same interval.
    """
    if reps < 1:
        raise ValueError("reps must be >= 1")
    per_side = []
    for recs in side_records:
        losses = [min(QUALITY_LOSS_CAP_CP, max(0, int(r["loss"]))) for r in recs]
        per_side.append((len(losses), sum(1 for x in losses if x >= 150), float(sum(losses))))
    n_sides = len(per_side)
    n_moves = sum(n for n, _, _ in per_side)
    out = {"sides": n_sides, "moves": n_moves, "reps": reps,
           "loss_150": {"share": None, "ci": None}, "mean_loss": {"mean": None, "ci": None}}
    if n_moves == 0:
        return out
    out["loss_150"]["share"] = sum(c for _, c, _ in per_side) / n_moves
    out["mean_loss"]["mean"] = sum(t for _, _, t in per_side) / n_moves
    rng = random.Random(seed)
    shares: list[float] = []
    means: list[float] = []
    for _ in range(reps):
        m = c = 0
        t = 0.0
        for _ in range(n_sides):
            sn, sc, st = per_side[rng.randrange(n_sides)]
            m += sn
            c += sc
            t += st
        if m:
            shares.append(c / m)
            means.append(t / m)
    shares.sort()
    means.sort()
    out["loss_150"]["ci"] = [_percentile(shares, 0.025), _percentile(shares, 0.975)]
    out["mean_loss"]["ci"] = [_percentile(means, 0.025), _percentile(means, 0.975)]
    return out


def summarize_judged_quality(results: list[dict]) -> dict:
    """Aggregate per-side Z3 records into calm (>= 60 s) and time-trouble (< 60 s) summaries.

    Each part also carries `side_bootstrap`: side-level 95% CIs for the 150+ cp share and mean loss.
    """
    out = {"sides": len(results)}
    for part in ("calm", "zeitnot"):
        summary = summarize_z3_records([r for res in results for r in res[part]])
        summary["side_bootstrap"] = side_bootstrap([res[part] for res in results])
        out[part] = summary
    return out


# ---------------------------------------------------------------------------------------------------- HuggingFace download + parquet I/O

def _hf_json(url: str) -> list[dict] | dict:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.loads(r.read().decode("utf-8"))


def _resolve_head(url: str) -> tuple[str, int]:
    req = urllib.request.Request(url, method="HEAD", headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=60) as r:
        return r.geturl(), int(r.headers["Content-Length"])


def _fetch_range(url: str, start: int, end: int) -> bytes:
    req = urllib.request.Request(url, headers={"Range": f"bytes={start}-{end}", "User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=120) as r:
        return r.read()


class _PartialParquetFile(io.RawIOBase):
    """Seekable file view over an HTTP-fetched prefix and Parquet footer."""

    def __init__(self, total: int, head: bytes, fstart: int, fbytes: bytes):
        self.total, self.head, self.fstart, self.fbytes, self.pos = total, head, fstart, fbytes, 0

    def readable(self) -> bool:
        return True

    def seekable(self) -> bool:
        return True

    def seek(self, offset: int, whence: int = io.SEEK_SET) -> int:
        if whence == io.SEEK_SET:
            self.pos = offset
        elif whence == io.SEEK_CUR:
            self.pos += offset
        elif whence == io.SEEK_END:
            self.pos = self.total + offset
        return self.pos

    def tell(self) -> int:
        return self.pos

    def read(self, n: int = -1) -> bytes:
        if self.pos >= self.total:
            return b""
        if self.pos < len(self.head):
            end = len(self.head) if n < 0 else min(len(self.head), self.pos + n)
            data = self.head[self.pos:end]
            self.pos += len(data)
            return data
        if self.pos >= self.fstart:
            off = self.pos - self.fstart
            data = self.fbytes[off:] if n < 0 else self.fbytes[off:off + n]
            self.pos += len(data)
            return data
        raise RuntimeError(f"Requested byte offset {self.pos} outside fetched prefix/footer")

    def readinto(self, b) -> int:
        data = self.read(len(b))
        b[:len(data)] = data
        return len(data)


def _spread_indices(total: int, count: int) -> list[int]:
    if count >= total:
        return list(range(total))
    if count <= 1:
        return [0]
    return sorted({round(i * (total - 1) / (count - 1)) for i in range(count)})


def _count_10_0_sides(table) -> dict[str, int]:
    counts = {b: 0 for b in BANDS}
    for ev, res, we, be, term, tc in zip(
        table["Event"].to_pylist(), table["Result"].to_pylist(),
        table["WhiteElo"].to_pylist(), table["BlackElo"].to_pylist(),
        table["Termination"].to_pylist(), table["TimeControl"].to_pylist(),
    ):
        if tc != "600+0":
            continue
        if not is_rated_valid({"Event": ev, "Result": res, "WhiteElo": we, "BlackElo": be, "Termination": term}):
            continue
        for b in matching_bands(we, be):
            counts[b] += 1
        for b in matching_bands(be, we):
            counts[b] += 1
    return counts


def _fetch_shard_slice(finfo: dict, budget: int, out_path: Path, pq) -> tuple[object, int, dict | None]:
    """Download initial contiguous row groups of a HuggingFace parquet shard within `budget` HTTP bytes."""
    url = f"{HF_RESOLVE}/{finfo['path']}"
    final_url, total_size = _resolve_head(url)
    tail = _fetch_range(final_url, total_size - 8, total_size - 1)
    flen, magic = struct.unpack("<I4s", tail)
    if magic != b"PAR1" or flen <= 0 or flen > total_size - 12:   # R32: not a parquet footer
        raise ValueError(f"{finfo['path']}: not a parquet file (bad footer)")
    fstart = total_size - 8 - flen
    fbytes = _fetch_range(final_url, fstart, total_size - 1)
    http_this = 8 + len(fbytes)
    data_budget = budget - http_this
    if data_budget <= 100_000:
        return None, http_this, None

    pf_meta = pq.ParquetFile(_PartialParquetFile(total_size, b"PAR1", fstart, fbytes)).metadata
    rgs: list[int] = []
    end_byte = 4
    for rg_i in range(pf_meta.num_row_groups):
        rg = pf_meta.row_group(rg_i)
        rg_end = max(
            (rg.column(c).dictionary_page_offset or rg.column(c).data_page_offset) + rg.column(c).total_compressed_size
            for c in range(rg.num_columns)
        )
        if rg_end <= data_budget:
            rgs.append(rg_i)
            end_byte = rg_end
        else:
            break
    if not rgs:
        return None, http_this, None

    head_bytes = _fetch_range(final_url, 0, end_byte - 1)
    http_this += len(head_bytes)
    pf = pq.ParquetFile(_PartialParquetFile(total_size, head_bytes, fstart, fbytes))
    table = pf.read_row_groups(rgs, columns=NEEDED_COLS)
    pq.write_table(table, out_path, compression="zstd")
    dates = [d for d in table["UTCDate"].to_pylist() if d is not None]
    rec = {
        "source": finfo["path"],
        "local": str(out_path),
        "http_bytes": http_this,
        "row_groups": len(rgs),
        "rows": table.num_rows,
        "date_min": str(min(dates)) if dates else None,
        "date_max": str(max(dates)) if dates else None,
    }
    return table, http_this, rec


def _count_master_quality_sides(table) -> tuple[int, int]:
    """Return (master 10+0 sides, master 10+5/15+10 sides) in a parquet table."""
    n_10_0 = n_inc = 0
    for ev, res, we, be, term, tc in zip(
        table["Event"].to_pylist(), table["Result"].to_pylist(),
        table["WhiteElo"].to_pylist(), table["BlackElo"].to_pylist(),
        table["Termination"].to_pylist(), table["TimeControl"].to_pylist(),
    ):
        if tc != "600+0" and tc not in EXTRA_QUALITY_TCS:
            continue
        if not is_rated_valid({"Event": ev, "Result": res, "WhiteElo": we, "BlackElo": be, "Termination": term}):
            continue
        hits = int("master" in matching_bands(we, be)) + int("master" in matching_bands(be, we))
        if tc == "600+0":
            n_10_0 += hits
        else:
            n_inc += hits
    return n_10_0, n_inc


def _folder_number(path: str) -> int:
    """R29: `data/year=2025` -> 2025, `.../month=9` -> 9, so the newest folder is found by number, padded or not."""
    return int(path.rsplit("=", 1)[1])


def _base_month(dest: Path) -> str:
    man = dest / "manifest.json"
    if man.exists():
        month = json.loads(man.read_text(encoding="utf-8")).get("month")
        if month:
            return month
    return "2025-09"


def ensure_lichess_parquets(dest: Path, max_bytes: int = DEFAULT_MAX_BYTES, target_sides: int = TARGET_SIDES,
                            slices: int = 8, refresh: bool = False) -> tuple[list[Path], dict]:
    """Download newest-month Lichess parquet data (whole files if they fit, else evenly spread row-group slices <= max_bytes)."""
    pq = _require_pyarrow()
    manifest_path = dest / "manifest.json"
    if manifest_path.exists() and not refresh:
        man = json.loads(manifest_path.read_text(encoding="utf-8"))
        paths = [Path(f["local"]) for f in man.get("files", []) if Path(f["local"]).exists()]
        if paths:
            return paths, man

    years = sorted([x["path"] for x in _hf_json(f"{HF_API}/data") if x["type"] == "directory"], key=_folder_number)
    newest_year = years[-1]
    months = sorted([x["path"] for x in _hf_json(f"{HF_API}/{newest_year}") if x["type"] == "directory"], key=_folder_number)
    newest_month = months[-1]
    month_label = newest_month.replace("data/year=", "").replace("/month=", "-")
    files = sorted([x for x in _hf_json(f"{HF_API}/{newest_month}") if x["path"].endswith(".parquet")],
                   key=lambda x: x["path"])

    month_dir = dest / month_label
    month_dir.mkdir(parents=True, exist_ok=True)
    if refresh:
        for old in month_dir.glob("*.parquet"):
            old.unlink()

    bytes_used = 0
    saved_paths: list[Path] = []
    file_records: list[dict] = []
    cum_sides = {b: 0 for b in BANDS}

    smallest = min(f["size"] for f in files)
    if smallest <= max_bytes:
        mode = "whole_files"
        note = f"Whole parquet files spread across {month_label}, stopping at {max_bytes:,} B or {target_sides} sides/band."
        order = _spread_indices(len(files), min(len(files), max(2, max_bytes // smallest + 1)))
        for idx in order:
            finfo = files[idx]
            if bytes_used + finfo["size"] > max_bytes:
                continue
            url = f"{HF_RESOLVE}/{finfo['path']}"
            final_url, _ = _resolve_head(url)
            out_path = month_dir / Path(finfo["path"]).name
            with urllib.request.urlopen(urllib.request.Request(final_url, headers={"User-Agent": USER_AGENT}), timeout=300) as r:
                data = r.read()
            out_path.write_bytes(data)
            bytes_used += len(data)
            table = pq.read_table(out_path, columns=NEEDED_COLS)
            c = _count_10_0_sides(table)
            for b in BANDS:
                cum_sides[b] += c[b]
            saved_paths.append(out_path)
            file_records.append({"source": finfo["path"], "local": str(out_path), "http_bytes": len(data), "rows": table.num_rows})
            print(f"  downloaded {out_path.name} ({len(data) / 1e6:.1f} MB, {table.num_rows:,} rows); 10+0 sides={cum_sides}", flush=True)
            if all(v >= target_sides for v in cum_sides.values()):
                break
    else:
        mode = "row_group_slices"
        note = (f"Each whole parquet file in {month_label} is {smallest / 1e6:.0f}-{max(f['size'] for f in files) / 1e6:.0f} MB "
                f"(above the {max_bytes / 1e6:.0f} MB cap), so contiguous initial row groups were sliced across {slices} evenly "
                f"spaced shards of {month_label} via HTTP Range requests.")
        chosen = _spread_indices(len(files), slices)
        per_slice_budget = max_bytes // len(chosen)
        for pos_i, idx in enumerate(chosen):
            if bytes_used >= max_bytes:
                break
            budget = min(per_slice_budget if pos_i < len(chosen) - 1 else (max_bytes - bytes_used), max_bytes - bytes_used)
            finfo = files[idx]
            out_name = f"slice-{Path(finfo['path']).stem}.parquet"
            out_path = month_dir / out_name
            table, http_this, rec = _fetch_shard_slice(finfo, budget, out_path, pq)
            bytes_used += http_this
            if table is None:
                if budget - http_this <= 100_000:
                    break
                continue
            c = _count_10_0_sides(table)
            for b in BANDS:
                cum_sides[b] += c[b]
            saved_paths.append(out_path)
            file_records.append(rec)
            print(f"  fetched {out_name}: {rec['row_groups']} row groups ({table.num_rows:,} rows, {http_this / 1e6:.1f} MB HTTP, "
                  f"dates {rec['date_min']}..{rec['date_max']}); 10+0 sides={cum_sides}", flush=True)
            if all(v >= target_sides for v in cum_sides.values()):
                break

    manifest = {
        "source": f"huggingface.co/datasets/{HF_DATASET}",
        "licence": "CC0-1.0",
        "month": month_label,
        "download_mode": mode,
        "download_note": note,
        "http_bytes_downloaded": bytes_used,
        "max_bytes": max_bytes,
        "files": file_records,
    }
    manifest_path.write_text(json.dumps(manifest, indent=1), encoding="utf-8")
    return saved_paths, manifest


def ensure_quality_parquets(dest: Path, max_extra_bytes: int = 485_000_000,
                            min_sides: int = MASTER_MIN_SIDES, slices: int = 6) -> tuple[list[Path], dict]:
    """Use the base month's slices (manifest.json's month, 2025-09 if none) and, if 2500 (10+0 + 10+5/15+10) < 500 sides,
    fetch additional row groups of that same month <= cap."""
    pq = _require_pyarrow()
    month = _base_month(dest)   # R30: the extras come from the month the base slices are from
    year_s, month_s = month.split("-")
    base_dir = dest / month
    extra_dir = dest / f"{month}-quality"
    q_manifest_path = dest / "manifest-quality.json"
    base_paths = sorted(base_dir.glob("*.parquet")) if base_dir.exists() else []
    extra_paths = sorted(extra_dir.glob("*.parquet")) if extra_dir.exists() else []
    all_paths = base_paths + extra_paths
    if not all_paths:
        base_paths, _ = ensure_lichess_parquets(dest)
        all_paths = list(base_paths)

    m_10_0 = m_inc = 0
    seen_stems = set()
    for p in all_paths:
        if p.name.startswith("slice-"):
            seen_stems.add(p.name[len("slice-"):])
        tbl = pq.read_table(p, columns=["Event", "Result", "WhiteElo", "BlackElo", "Termination", "TimeControl"])
        c0, cinc = _count_master_quality_sides(tbl)
        m_10_0 += c0
        m_inc += cinc

    extra_records: list[dict] = []
    extra_bytes = 0
    if q_manifest_path.exists():
        old_qm = json.loads(q_manifest_path.read_text(encoding="utf-8"))
        extra_records = list(old_qm.get("extra_files", []))
        extra_bytes = int(old_qm.get("extra_http_bytes_downloaded", 0))

    if (m_10_0 + m_inc) < min_sides and extra_bytes < max_extra_bytes:
        extra_dir.mkdir(parents=True, exist_ok=True)
        files = sorted([x for x in _hf_json(f"{HF_API}/data/year={year_s}/month={month_s}") if x["path"].endswith(".parquet")],
                       key=lambda x: x["path"])
        available = [f for f in files if Path(f["path"]).name not in seen_stems]
        chosen_idx = _spread_indices(len(available), slices)
        budget_rem_total = max_extra_bytes - extra_bytes
        per_slice = budget_rem_total // max(1, len(chosen_idx))
        for pos_i, idx in enumerate(chosen_idx):
            if extra_bytes >= max_extra_bytes or m_10_0 + m_inc >= min_sides:   # R31: both kinds, as the docstring says
                break
            rem = max_extra_bytes - extra_bytes
            budget = min(per_slice if pos_i < len(chosen_idx) - 1 else rem, rem)
            finfo = available[idx]
            out_path = extra_dir / f"slice-{Path(finfo['path']).stem}.parquet"
            print(f"  fetching extra {month} slice from {Path(finfo['path']).name} (budget {budget / 1e6:.1f} MB) ...", flush=True)
            table, http_this, rec = _fetch_shard_slice(finfo, budget, out_path, pq)
            extra_bytes += http_this
            if table is None:
                if budget - http_this <= 100_000:
                    break
                continue
            c0, cinc = _count_master_quality_sides(table)
            m_10_0 += c0
            m_inc += cinc
            all_paths.append(out_path)
            extra_records.append(rec)
            print(f"    fetched {out_path.name}: {rec['row_groups']} RGs ({http_this / 1e6:.1f} MB HTTP); "
                  f"2500 cumulative 10+0={m_10_0}, 10+5/15+10={m_inc}, total={m_10_0 + m_inc}", flush=True)

    base_manifest = json.loads((dest / "manifest.json").read_text(encoding="utf-8")) if (dest / "manifest.json").exists() else {}
    q_manifest = {
        "source": f"huggingface.co/datasets/{HF_DATASET}",
        "licence": "CC0-1.0",
        "month": month,
        "download_mode": "row_group_slices",
        "download_note": (base_manifest.get("download_note", "") + f" Added {len(extra_records)} extra {month} slices "
                          f"({extra_bytes / 1e6:.1f} MB extra HTTP <= {max_extra_bytes / 1e6:.0f} MB cap) for 2500 band."),
        "http_bytes_downloaded": int(base_manifest.get("http_bytes_downloaded", 0)) + extra_bytes,
        "extra_http_bytes_downloaded": extra_bytes,
        "max_extra_bytes": max_extra_bytes,
        "files": base_manifest.get("files", []) + extra_records,
        "extra_files": extra_records,
    }
    q_manifest_path.write_text(json.dumps(q_manifest, indent=1), encoding="utf-8")
    return sorted(all_paths), q_manifest


def iter_parquet_rows(paths: list[Path]):
    pq = _require_pyarrow()
    for p in paths:
        pf = pq.ParquetFile(p)
        for batch in pf.iter_batches(batch_size=8192, columns=NEEDED_COLS):
            cols = batch.to_pydict()
            n = len(cols["Result"])
            for i in range(n):
                yield {k: cols[k][i] for k in NEEDED_COLS}


# ---------------------------------------------------------------------------------------------------- markdown formatting

def _fmt_pct(x: float | None, digits: int = 1) -> str:
    return "n/a" if x is None else f"{100 * x:.{digits}f}%"


def _fmt_ci_pct(ci: list[float] | None, digits: int = 1) -> str:
    if not ci:
        return "n/a"
    return f"{100 * ci[0]:.{digits}f}% to {100 * ci[1]:.{digits}f}%"


def _fmt_num(x: float | None, digits: int = 2) -> str:
    return "n/a" if x is None else f"{x:.{digits}f}"


def _fmt_ci_num(ci: list[float] | None, digits: int = 2) -> str:
    if not ci:
        return "n/a"
    return f"{ci[0]:.{digits}f} to {ci[1]:.{digits}f}"


def _append_game_level_band_md(lines: list[str], heading: str, p: dict) -> None:
    jl = p.get("judged_losses") or {}
    jz = p.get("judged_zeitnot") or {}
    lines += [f"## {heading}", ""]
    if p.get("thin_note"):
        lines.append(f"- *Note:* {p['thin_note']} ({p['sides']:,} sides).")
    lines += [
        f"- Game sides at 10+0: **{p['sides']:,}** (wins {p['wins']:,}, draws {p['draws']:,}, losses {p['losses']:,}).",
        f"- Losses ({p['losses']:,}): mate {p['losses_by_kind']['mate']:,} ({_fmt_pct(p['mate_share_of_losses'])}), "
        f"resignation {p['losses_by_kind']['resignation']:,} ({_fmt_pct(p['resign_share_all_losses'])} of all losses; "
        f"**{_fmt_pct(p['resign_share_not_time'])}** of non-time losses, 95% CI {_fmt_ci_pct(p['resign_share_not_time_ci'])}), "
        f"time {p['losses_by_kind']['time']:,} ({_fmt_pct(p['time_loss_share_of_losses'])}, 95% CI {_fmt_ci_pct(p['time_loss_share_ci'])}).",
        f"- Draws ({p['draws']:,}, **{_fmt_pct(p['draw_share'])}**, 95% CI {_fmt_ci_pct(p['draw_share_ci'])}): "
        + ", ".join(f"{k} {p['draws_by_kind'][k]:,} ({_fmt_pct(p['draw_shares_by_kind'][k])})" for k in DRAW_KINDS) + ".",
        "",
        "| Clock left at end (share of 10 min) | Sides | Mean | 95% CI | Mix |",
        "|---|---:|---:|---:|---:|",
    ]
    cl = p["clock_left"]
    ov = cl["overall"]
    lines.append(f"| Overall | {ov['n']:,} | {_fmt_pct(ov['mean'])} | {_fmt_ci_pct(ov['ci'])} | 100.0% |")
    for r in ("win", "draw", "loss"):
        v = cl["by_result"][r]
        lines.append(f"| Result: {r} | {v['n']:,} | {_fmt_pct(v['mean'])} | {_fmt_ci_pct(v['ci'])} | - |")
    for b in PLY_BINS:
        v = cl["by_plies"][b]
        lines.append(f"| Plies {b} | {v['n']:,} | {_fmt_pct(v['mean'])} | {_fmt_ci_pct(v['ci'])} | {_fmt_pct(v['share_of_sides'])} |")
    lines.append("")
    if jl:
        lines += [
            f"- **Judged lost games ({jl['sample_n']}):** hopeless moves at end = **{_fmt_num(jl['hopeless_moves_mean'])}** "
            f"(95% CI {_fmt_ci_num(jl['hopeless_moves_ci'])}); resigned = {_fmt_num(jl['hopeless_moves_resigned_mean'])} ({jl['resigned_n']}), "
            f"mated = {_fmt_num(jl['hopeless_moves_mated_mean'])} ({jl['mated_n']})"
            + (f", time = {_fmt_num(jl['hopeless_moves_time_mean'])} ({jl['time_n']})" if jl.get("hopeless_moves_time_mean") is not None else "") + ".",
            f"- **Premature resignations (judge >= 10% win):** {jl['resign_10pct_count']} of {jl['resigned_n']} "
            f"(**{_fmt_pct(jl['resign_10pct_share'])}**, 95% CI {_fmt_ci_pct(jl['resign_10pct_ci'])}).",
        ]
    if jz:
        zt, ot = jz["zeitnot"], jz["other"]
        lines.append(
            f"- **Time trouble 150+ cp loss rate ({jz['sides_judged']} sides):** in time trouble (<60 s) "
            f"{zt['big_150_count']}/{zt['moves']:,} (**{_fmt_pct(zt['big_150_rate'])}**, 95% CI {_fmt_ci_pct(zt['big_150_ci'])}) vs "
            f"other moves {ot['big_150_count']}/{ot['moves']:,} (**{_fmt_pct(ot['big_150_rate'])}**, 95% CI {_fmt_ci_pct(ot['big_150_ci'])}); "
            + (f"ratio **{jz['ratio']:.2f}x** (95% CI {_fmt_ci_num(jz['ratio_ci'])})" if jz["ratio"] is not None else "ratio n/a") + "."
        )
    lines.append("")


def _append_z3_table_md(lines: list[str], title: str, rows: list[tuple[str, dict, dict]]) -> None:
    lines += [
        f"## {title}",
        "",
        "| Band | Sides | Moves | 50+ cp | 100+ cp | 150+ cp | 300+ cp | Mean loss | SF Top-1 | Maia mean p | Maia Top-1 | Engine-only (<5%) "
        "| 150+ cp, Side 95% CI | Mean loss, Side 95% CI |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for label, zblock, sub in rows:
        def pct_ci(k: str) -> str:
            st = sub.get(k) or {}
            return f"{_fmt_pct(st.get('share'))} ({_fmt_ci_pct(st.get('ci'))})" if st.get("share") is not None else "n/a"

        ml = sub.get("mean_loss") or {}
        mp = sub.get("maia_mean_chance") or {}
        ml_s = f"{_fmt_num(ml.get('mean'), 1)} ({_fmt_ci_num(ml.get('ci'), 1)})" if ml.get("mean") is not None else "n/a"
        mp_s = f"{_fmt_pct(mp.get('mean'))} ({_fmt_ci_pct(mp.get('ci'))})" if mp.get("mean") is not None else "n/a"
        sb = sub.get("side_bootstrap") or {}
        sb150_s = _fmt_ci_pct((sb.get("loss_150") or {}).get("ci"))
        sbml_s = _fmt_ci_num((sb.get("mean_loss") or {}).get("ci"), 1)
        lines.append(
            f"| {label} | {zblock.get('sides', 0):,} | {sub.get('moves', 0):,} | "
            f"{pct_ci('loss_50')} | {pct_ci('loss_100')} | {pct_ci('loss_150')} | {pct_ci('loss_300')} | "
            f"{ml_s} | {pct_ci('sf_top1')} | {mp_s} | {pct_ci('maia_top1')} | {pct_ci('engine_only')} | "
            f"{sb150_s} | {sbml_s} |"
        )
    lines.append("")


def render_markdown(data: dict) -> str:
    m = data["meta"]
    lines = [
        "# Lichess Human Baseline (Addendum W3-W4)",
        "",
        f"- **Source:** `{m['source']}` ({m['licence']}), month `{m['month']}`, `{m['games_scanned']:,}` games scanned.",
        f"- **Download:** `{m['download_mode']}`, {m['http_bytes_downloaded'] / 1e6:.1f} MB HTTP transferred into `{m['dest']}` (outside git). {m['download_note']}",
        f"- **Filter:** rated games with `Termination` in `{{Normal, Time forfeit}}`; measured side within ±{BAND_HALF} of aim, opponent within ±{OPP_HALF} of measured side.",
        f"- **Judge:** Stockfish depth {m['judge_depth']} (re-judged at depth {m['recheck_depth']} on {m['recheck_loss_cp']}+ cp loss), matching `moodfish.report`.",
        "",
    ]
    for preset in BASELINE_BANDS:
        p = data["presets"][preset]
        _append_game_level_band_md(lines, f"{preset.capitalize()} (aim {p['aim']}, 10+0)", p)

    lines += [
        "## Think times across time controls (share of starting clock)",
        "",
        "| Time control | Slice | Sides | Moves | 99th pct | 99.9th pct | Sides with think > 10% | 95% CI |",
        "|---|---|---:|---:|---:|---:|---:|---:|",
    ]
    for tc in ("10+0", "3+2", "5+0", "15+10"):
        block = data["thinks_by_tc"][tc]
        for label, st in [("All ratings", block["overall"])] + [(f"{b} ({BANDS[b]})", block["by_preset"][b]) for b in BASELINE_BANDS]:
            lines.append(
                f"| {tc} | {label} | {st['sides']:,} | {st['moves']:,} | "
                f"{_fmt_pct(st['p99_share'])} | {_fmt_pct(st['p999_share'])} | "
                f"{_fmt_pct(st['side_over_10pct_share'])} | {_fmt_ci_pct(st['side_over_10pct_ci'])} |"
            )
    lines.append("")
    return "\n".join(lines)


def render_quality_markdown(data: dict) -> str:
    m = data["meta"]
    lines = [
        "# Lichess Human Quality Yardstick (Addendum Z3)",
        "",
        f"- **Source:** `{m['source']}` ({m['licence']}), month `{m['month']}`, `{m['games_scanned']:,}` games scanned.",
        f"- **Download:** `{m['download_mode']}`, {m['http_bytes_downloaded'] / 1e6:.1f} MB HTTP total ({m.get('extra_http_bytes_downloaded', 0) / 1e6:.1f} MB extra beyond W3 baseline). {m['download_note']}",
        f"- **Filter:** rated games with `Termination` in `{{Normal, Time forfeit}}`; side within ±{BAND_HALF} of aim, opponent within ±{OPP_HALF} of side; Z3 moves: `ply >= {QUALITY_MIN_PLY}`, non-forced, judged `|eval| <= {QUALITY_MAX_EVAL_CP}` cp before the move, clock `>= {int(QUALITY_MIN_CLOCK_S)} s` (`< {int(QUALITY_MIN_CLOCK_S)} s` shown apart); loss capped at {QUALITY_LOSS_CAP_CP} cp; Maia-3 at band aim for both sides.",
        f"- **Judge:** Stockfish depth {m['judge_depth']} (re-judged at depth {m['recheck_depth']} on {m['recheck_loss_cp']}+ cp loss).",
        "",
    ]
    bands_list = sorted(data["bands"].values(), key=lambda b: b["aim"])
    _append_z3_table_md(
        lines,
        "Z3 Quality Measures (>= 60 s left)",
        [(f"{b['band']} ({b['aim']})", b["z3"], b["z3"]["calm"]) for b in bands_list if b.get("z3")],
    )
    b2500 = data["bands"].get("2500") or {}
    if b2500.get("z3_inc_extra"):
        extra_rows = []
        if b2500.get("z3_10_0"):
            extra_rows.append(("2500 (10+0 only)", b2500["z3_10_0"], b2500["z3_10_0"]["calm"]))
        extra_rows.append(("2500 (10+5 + 15+10)", b2500["z3_inc_extra"], b2500["z3_inc_extra"]["calm"]))
        extra_rows.append(("2500 (combined)", b2500["z3"], b2500["z3"]["calm"]))
        _append_z3_table_md(lines, "2500 Band Split by Time Control (>= 60 s left)", extra_rows)

    _append_z3_table_md(
        lines,
        "Z3 Time-Trouble Moves (< 60 s left, shown apart)",
        [(f"{b['band']} ({b['aim']})", b["z3"], b["z3"]["zeitnot"]) for b in bands_list if b.get("z3")],
    )
    if "2000" in data["bands"]:
        _append_game_level_band_md(lines, "Band 2000 (aim 2000, 10+0 game-level)", data["bands"]["2000"])
    if "2500" in data["bands"]:
        _append_game_level_band_md(lines, "Band 2500 / Master (aim 2500, 10+0 game-level)", data["bands"]["2500"])
    return "\n".join(lines)


# ---------------------------------------------------------------------------------------------------- CLI

def _keep_awake(on: bool) -> None:
    if sys.platform == "win32":
        import ctypes
        ctypes.windll.kernel32.SetThreadExecutionState(0x80000001 if on else 0x80000000)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--quality", action="store_true", help="compute Z3 quality measures across 1100/1700/2000/2300/2500 -> human-quality.*")
    ap.add_argument("--dest", default=str(default_dest()), help="folder outside git for downloaded Lichess parquet slices")
    ap.add_argument("--max-mb", type=float, default=470.0, help="maximum HTTP download size in MB (1 MB = 1,000,000 B)")
    ap.add_argument("--extra-mb", type=float, default=485.0, help="maximum extra HTTP download size in MB for 2500 quality band")
    ap.add_argument("--target-sides", type=int, default=TARGET_SIDES, help="target 10+0 game sides per band")
    ap.add_argument("--slices", type=int, default=8, help="number of shards evenly spaced across the month when files exceed --max-mb")
    ap.add_argument("--sample", type=int, default=300, help="random lost games & random game sides per band to judge")
    ap.add_argument("--master-sample", type=int, default=MASTER_SAMPLE, help="max 2500 sides / lost games to judge")
    ap.add_argument("--seed", type=int, default=20261210)
    ap.add_argument("--workers", type=int, default=9)
    ap.add_argument("--refresh", action="store_true", help="re-download even if parquet files already exist in --dest")
    ap.add_argument("--no-download", action="store_true", help="only read existing parquet files from --dest")
    ap.add_argument("--no-judge", action="store_true", help="skip Stockfish judging (fast structural aggregate only)")
    ap.add_argument("--out-json", default=None)
    ap.add_argument("--out-md", default=None)
    args = ap.parse_args(argv)

    started = time.time()
    dest = Path(args.dest)
    out_json = Path(args.out_json or (REPO / "reports" / ("human-quality.json" if args.quality else "human-baseline.json")))
    out_md = Path(args.out_md or (REPO / "reports" / ("human-quality.md" if args.quality else "human-baseline.md")))

    if args.no_download:
        paths = sorted(dest.rglob("*.parquet"))
        if not paths:
            raise SystemExit(f"No parquet files found under {dest}")
        mfile = dest / ("manifest-quality.json" if args.quality and (dest / "manifest-quality.json").exists() else "manifest.json")
        manifest = json.loads(mfile.read_text(encoding="utf-8")) if mfile.exists() else {
            "source": f"huggingface.co/datasets/{HF_DATASET}", "licence": "CC0-1.0", "month": "local",
            "download_mode": "local", "download_note": "Read local parquet files.", "http_bytes_downloaded": 0, "files": [],
        }
    elif args.quality:
        print(f"Ensuring Lichess parquet data for quality yardstick in {dest} (extra cap {args.extra_mb:.0f} MB) ...", flush=True)
        paths, manifest = ensure_quality_parquets(dest, int(args.extra_mb * 1_000_000), MASTER_MIN_SIDES)
    else:
        print(f"Fetching Lichess parquet data into {dest} (cap {args.max_mb:.0f} MB) ...", flush=True)
        paths, manifest = ensure_lichess_parquets(dest, int(args.max_mb * 1_000_000), args.target_sides, args.slices, args.refresh)

    print(f"Scanning {len(paths)} parquet file(s) ...", flush=True)
    agg = aggregate_rows(iter_parquet_rows(paths), sample=args.sample, seed=args.seed,
                         target_sides=args.target_sides, master_sample=args.master_sample)
    active_bands = QUALITY_BANDS if args.quality else BASELINE_BANDS
    for b in active_bands:
        p = agg["presets"][b]
        extra = f", {agg['pool_counts']['side_extra_inc']['master']} at 10+5/15+10" if b == "master" else ""
        print(f"  {b} ({p['aim']}): {p['sides']:,} sides at 10+0 (draws {p['draws']:,}, losses {p['losses']:,}{extra})", flush=True)

    if args.quality:
        if not args.no_judge:
            _keep_awake(True)
            try:
                for b in ("2000", "master"):
                    lp = agg["sampled_losses"][b]
                    print(f"Judging {b} lost games: {len(lp)} games ({args.workers} workers) ...", flush=True)
                    agg["presets"][b]["judged_losses"] = summarize_judged_losses(_run_judge_pool(lp, "loss", args.workers))
                q_workers = min(args.workers, 6)
                for b in active_bands:
                    sp = agg["sampled_sides"][b]
                    print(f"Judging {b} ({BANDS[b]}) Z3 quality: {len(sp)} 10+0 sides ({q_workers} workers) ...", flush=True)
                    q_res_0 = _run_judge_pool(sp, "quality", q_workers)
                    q_10_0 = summarize_judged_quality(q_res_0)
                    agg["presets"][b]["z3_10_0"] = q_10_0
                    esp = agg["sampled_extra_sides"].get(b) or []
                    if b == "master" and esp:
                        print(f"Judging master (2500) Z3 extra TCs (10+5/15+10): {len(esp)} sides ({q_workers} workers) ...", flush=True)
                        q_res_inc = _run_judge_pool(esp, "quality", q_workers)
                        agg["presets"][b]["z3_inc_extra"] = summarize_judged_quality(q_res_inc)
                        agg["presets"][b]["z3"] = summarize_judged_quality(q_res_0 + q_res_inc)
                    else:
                        agg["presets"][b]["z3"] = q_10_0
            finally:
                _keep_awake(False)

        bands_by_aim = {}
        for b in active_bands:
            p = dict(agg["presets"][b])
            p["band"] = b
            bands_by_aim[str(p["aim"])] = p
        out = {
            "meta": {
                "source": manifest.get("source", f"huggingface.co/datasets/{HF_DATASET}"),
                "licence": manifest.get("licence", "CC0-1.0"),
                "month": manifest.get("month"),
                "download_mode": manifest.get("download_mode"),
                "download_note": manifest.get("download_note"),
                "http_bytes_downloaded": manifest.get("http_bytes_downloaded", 0),
                "extra_http_bytes_downloaded": manifest.get("extra_http_bytes_downloaded", 0),
                "dest": str(dest),
                "files": manifest.get("files", []),
                "games_scanned": agg["games_scanned"],
                "band_rule": f"measured side within +-{BAND_HALF} of aim, opponent within +-{OPP_HALF} of measured side",
                "sample": args.sample,
                "master_sample": args.master_sample,
                "seed": args.seed,
                "judge_depth": JUDGE_DEPTH,
                "recheck_loss_cp": RECHECK_LOSS_CP,
                "recheck_depth": RECHECK_DEPTH,
                "quality_rules": {
                    "min_ply": QUALITY_MIN_PLY,
                    "forced_excluded": True,
                    "max_eval_cp": QUALITY_MAX_EVAL_CP,
                    "min_clock_s": QUALITY_MIN_CLOCK_S,
                    "loss_cap_cp": QUALITY_LOSS_CAP_CP,
                    "maia_model": "maia3-23m",
                    "maia_both_sides": "band_aim",
                    "engine_only_maia_lt": QUALITY_ENGINE_ONLY_MAIA_PCT,
                },
                "generated_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
                "duration_s": round(time.time() - started, 1),
            },
            "bands": bands_by_aim,
            "presets": {b: agg["presets"][b] for b in active_bands},
        }
        md_text = render_quality_markdown(out)
    else:
        if not args.no_judge:
            _keep_awake(True)
            try:
                for b in active_bands:
                    lp = agg["sampled_losses"][b]
                    sp = agg["sampled_sides"][b]
                    print(f"Judging {b}: {len(lp)} lost games + {len(sp)} game sides ({args.workers} workers) ...", flush=True)
                    lost_res = _run_judge_pool(lp, "loss", args.workers)
                    side_res = _run_judge_pool(sp, "side", args.workers)
                    agg["presets"][b]["judged_losses"] = summarize_judged_losses(lost_res)
                    agg["presets"][b]["judged_zeitnot"] = summarize_judged_zeitnot(side_res)
            finally:
                _keep_awake(False)

        out = {
            "meta": {
                "source": manifest.get("source", f"huggingface.co/datasets/{HF_DATASET}"),
                "licence": manifest.get("licence", "CC0-1.0"),
                "month": manifest.get("month"),
                "download_mode": manifest.get("download_mode"),
                "download_note": manifest.get("download_note"),
                "http_bytes_downloaded": manifest.get("http_bytes_downloaded", 0),
                "dest": str(dest),
                "files": manifest.get("files", []),
                "games_scanned": agg["games_scanned"],
                "target_sides_per_band": args.target_sides,
                "band_rule": f"measured side within +-{BAND_HALF} of aim, opponent within +-{OPP_HALF} of measured side",
                "sample": args.sample,
                "seed": args.seed,
                "judge_depth": JUDGE_DEPTH,
                "recheck_loss_cp": RECHECK_LOSS_CP,
                "recheck_depth": RECHECK_DEPTH,
                "zeitnot_rule": f"clock_before < {_ZEITNOT_SHARE} * (initial + 40 * inc)",
                "generated_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
                "duration_s": round(time.time() - started, 1),
            },
            "presets": {b: agg["presets"][b] for b in active_bands},
            "thinks_by_tc": {
                tc: {
                    "overall": block["overall"],
                    "by_preset": {b: block["by_preset"][b] for b in active_bands},
                }
                for tc, block in agg["thinks_by_tc"].items()
            },
        }
        md_text = render_markdown(out)

    out_json.parent.mkdir(parents=True, exist_ok=True)
    out_json.write_text(json.dumps(out, indent=1), encoding="utf-8")
    out_md.write_text(md_text, encoding="utf-8")
    print(f"Wrote {out_json} and {out_md} in {out['meta']['duration_s']} s", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
