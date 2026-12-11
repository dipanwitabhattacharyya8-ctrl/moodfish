"""Research 19 (G2, G3 of research 05): how human think times behave move to move in Lichess 10+0 games.

    python tools/human_tempo.py --parquet FILE [FILE ...] [--stockfish PATH] [--out human_tempo.json]
    python tools/human_tempo.py --hf-month 2026-11 --row-groups 6 [--stockfish PATH] [--out human_tempo.json]

Reads rated 10+0 games with %clk comments (Lichess/standard-chess-games parquet: either local files, such as the
slices tools/lichess_baseline.py already downloaded, or a few row groups read straight from Hugging Face by HTTP range
requests, nothing saved to disk) and measures, per rating band:

(a) Tempo memory (G2): the lag-1 correlation of consecutive log think shares (think / own clock before the move),
    after removing the band's average for the move number. Lags 2-5 too. Own moves 11+ only (past most book moves),
    own clock >= 60 s before the move (outside time trouble), only-legal-move replies left out.
(b) Instant obvious moves (G3): how often a move is played with 0 s or <= 1 s on the clock record, for
    recaptures, only-legal moves, forced check replies and Stockfish "only moves", against all other moves.
    Own moves 6+, own clock >= 60 s.

Uncertainty: 95% intervals from a bootstrap over game sides (each player-in-a-game is one cluster).
Band rule as tools/lichess_baseline.py: own rating within +-100 of the band's aim, opponent within +-200.
Writes only aggregates (a small JSON) and prints a summary. Needs `chess`, `pyarrow`, and optionally Stockfish.
"""

from __future__ import annotations

import argparse
import io
import json
import math
import random
import re
import shutil
import sys
import urllib.request
from collections import defaultdict
from pathlib import Path

import chess
import chess.engine

# Same bands and rules as tools/lichess_baseline.py (copied, not imported: that module pulls in the engine stack).
BANDS = {"1100": 1100, "1400": 1400, "1700": 1700, "2000": 2000, "2300": 2300, "2500": 2500}
BAND_HALF, OPP_HALF = 100, 200
TC = "600+0"
START_S = 600.0
COLS = ["Event", "Result", "WhiteElo", "BlackElo", "Termination", "TimeControl", "movetext"]
HF_DATASET = "Lichess/standard-chess-games"
USER_AGENT = "moodfish-human-tempo/1.0"

MIN_CLOCK_S = 60.0          # outside time trouble (10% of the 10-minute start, as zeitnot_share)
CORR_FIRST_MOVE = 11        # own move number from which (a) is measured
INSTANT_FIRST_MOVE = 6      # own move number from which (b) is measured
MIN_THINK_S = 0.5           # whole-second clocks: a recorded 0 s counts as half a second in log shares
MOVE_BINS = (11, 15, 20, 25, 30, 40, 50)   # (a): own-move-number bins for the band average
SF_DEPTH = 10
ONLY_MOVE_GAP_CP = 200      # best move at least this much better than the second best
CLEAR_GAP_CP = 100          # recapture that is also clearly the best move
DECIDED_CP = 400            # skip positions already decided (|best eval| above this)
BOOT_REPS = 400
SEED = 20261211

_TOK_RE = re.compile(r"\{([^}]*)\}|(\S+)")
_CLK_RE = re.compile(r"\[%clk\s+(\d+):(\d+):(\d+(?:\.\d+)?)\]")
_MOVE_NUM_RE = re.compile(r"^\d+\.+$")
_RESULTS = {"1-0", "0-1", "1/2-1/2", "*"}


# ---------------------------------------------------------------------------------------------------- parsing

def parse_movetext(movetext: str) -> tuple[list[str], list[float | None]]:
    """SAN moves and the clock after each ply, from Lichess movetext (no variations)."""
    sans: list[str] = []
    clocks: list[float | None] = []
    for m in _TOK_RE.finditer(movetext or ""):
        comment, tok = m.group(1), m.group(2)
        if comment is not None:
            c = _CLK_RE.search(comment)
            if c and clocks and clocks[-1] is None:
                clocks[-1] = int(c.group(1)) * 3600 + int(c.group(2)) * 60 + float(c.group(3))
        elif tok and not _MOVE_NUM_RE.match(tok) and tok not in _RESULTS and not tok.startswith("$"):
            sans.append(tok)
            clocks.append(None)
    return sans, clocks


def is_rated_valid(row: dict) -> bool:
    we, be = row.get("WhiteElo"), row.get("BlackElo")
    ev = str(row.get("Event") or "").lower()
    return (row.get("Termination") in ("Normal", "Time forfeit") and row.get("Result") in ("1-0", "0-1", "1/2-1/2")
            and isinstance(we, int) and isinstance(be, int) and we > 0 and be > 0
            and "rated" in ev and "casual" not in ev and "unrated" not in ev)


def band_of(me: int, opp: int) -> str | None:
    if abs(opp - me) > OPP_HALF:
        return None
    for name, aim in BANDS.items():
        if abs(me - aim) <= BAND_HALF:
            return name
    return None


def game_moves(row: dict) -> dict | None:
    """Per-ply facts for one valid 10+0 game, or None. Each ply: fen, move, think_s, clock_before, flags."""
    if row.get("TimeControl") != TC or not is_rated_valid(row):
        return None
    bw = band_of(row["WhiteElo"], row["BlackElo"])
    bb = band_of(row["BlackElo"], row["WhiteElo"])
    if bw is None and bb is None:
        return None
    sans, clocks = parse_movetext(row["movetext"])
    if len(sans) < 12 or any(c is None for c in clocks):
        return None
    # Berserk (arena): a side's first clock well below the start.
    if clocks[0] < 0.75 * START_S or clocks[1] < 0.75 * START_S:
        return None
    board = chess.Board()
    plies = []
    last_capture_sq = None
    try:
        for i, san in enumerate(sans):
            mv = board.parse_san(san)
            own = i // 2 + 1                      # own move number (1-based)
            prev_clock = clocks[i - 2] if i >= 2 else START_S
            think = prev_clock - clocks[i] if i >= 2 else None    # first move of each side: no think recorded
            if think is not None and (think < -1.0 or think > prev_clock + 1.0):
                return None
            n_legal = board.legal_moves.count()
            is_capture = board.is_capture(mv)
            plies.append({
                "white": board.turn == chess.WHITE, "own": own, "fen": board.fen(), "uci": mv.uci(),
                "think": None if think is None else max(0.0, think), "clock_before": prev_clock,
                "only_legal": n_legal == 1,
                "check_forced": board.is_check() and 2 <= n_legal <= 3,
                "recapture": is_capture and last_capture_sq is not None and mv.to_square == last_capture_sq,
            })
            last_capture_sq = mv.to_square if is_capture else None
            board.push(mv)
    except ValueError:
        return None
    return {"bands": {True: bw, False: bb}, "plies": plies, "frac_clock": any(c % 1 for c in clocks)}


# ---------------------------------------------------------------------------------------------------- input

class _HttpRangeFile(io.RawIOBase):
    """Read-only seekable view of a remote file, fetched in HTTP range requests as pyarrow asks for bytes."""

    def __init__(self, url: str):
        req = urllib.request.Request(url, method="HEAD", headers={"User-Agent": USER_AGENT})
        with urllib.request.urlopen(req, timeout=60) as r:
            self.url, self.size = r.geturl(), int(r.headers["Content-Length"])
        self.pos = 0
        self.http_bytes = 0

    def readable(self):
        return True

    def seekable(self):
        return True

    def seek(self, offset, whence=io.SEEK_SET):
        self.pos = {io.SEEK_SET: 0, io.SEEK_CUR: self.pos, io.SEEK_END: self.size}[whence] + offset
        return self.pos

    def tell(self):
        return self.pos

    def read(self, n=-1):
        end = self.size if n is None or n < 0 else min(self.size, self.pos + n)
        if self.pos >= end:
            return b""
        req = urllib.request.Request(self.url, headers={"Range": f"bytes={self.pos}-{end - 1}", "User-Agent": USER_AGENT})
        with urllib.request.urlopen(req, timeout=300) as r:
            data = r.read()
        self.http_bytes += len(data)
        self.pos += len(data)
        return data

    def readinto(self, b):
        data = self.read(len(b))
        b[:len(data)] = data
        return len(data)


def iter_rows_local(paths: list[Path]):
    import pyarrow.parquet as pq
    for p in paths:
        pf = pq.ParquetFile(p)
        cols = [c for c in COLS if c in pf.schema_arrow.names]
        for rg in range(pf.num_row_groups):
            yield from pf.read_row_group(rg, columns=cols).to_pylist()


def iter_rows_hf(month: str, row_groups: int, info: dict):
    """A few row groups, spread over the month's shards, read by range requests (nothing written to disk)."""
    import pyarrow.parquet as pq
    year, mon = month.split("-")
    api = f"https://huggingface.co/api/datasets/{HF_DATASET}/tree/main/data/year={year}/month={mon}"
    with urllib.request.urlopen(urllib.request.Request(api, headers={"User-Agent": USER_AGENT}), timeout=60) as r:
        files = sorted(f["path"] for f in json.loads(r.read()) if f["path"].endswith(".parquet"))
    if not files:
        raise SystemExit(f"no parquet files for {month}")
    step = max(1, len(files) // row_groups)
    picks = files[::step][:row_groups]
    info["source"] = {"month": month, "files": picks, "row_group_per_file": "middle"}
    info["http_bytes"] = 0
    for path in picks:
        f = _HttpRangeFile(f"https://huggingface.co/datasets/{HF_DATASET}/resolve/main/{path}")
        pf = pq.ParquetFile(f)
        rg = pf.num_row_groups // 2
        rows = pf.read_row_group(rg, columns=COLS).to_pylist()
        info["http_bytes"] += f.http_bytes
        print(f"  {path} row group {rg}: {len(rows)} games, {f.http_bytes / 1e6:.0f} MB", file=sys.stderr)
        yield from rows


# ---------------------------------------------------------------------------------------------------- stockfish

def find_stockfish(arg: str | None) -> str | None:
    for cand in (arg, shutil.which("stockfish"), "/usr/games/stockfish"):
        if cand and Path(cand).exists():
            return cand
    return None


def sf_label(engine: chess.engine.SimpleEngine, fen: str, played: str) -> dict | None:
    """Gap between the best and second-best move (side to move's view) and whether the played move was the best."""
    board = chess.Board(fen)
    infos = engine.analyse(board, chess.engine.Limit(depth=SF_DEPTH), multipv=2)
    if len(infos) < 2 or "pv" not in infos[0] or "pv" not in infos[1]:
        return None
    best = infos[0]["score"].pov(board.turn).score(mate_score=10000)
    second = infos[1]["score"].pov(board.turn).score(mate_score=10000)
    return {"gap": best - second, "best_cp": best, "played_best": infos[0]["pv"][0].uci() == played}


# ---------------------------------------------------------------------------------------------------- measures

def move_bin(own: int) -> int:
    b = 0
    for i, lo in enumerate(MOVE_BINS):
        if own >= lo:
            b = i
    return b


def log_share(p: dict) -> float:
    return math.log(max(p["think"], MIN_THINK_S) / p["clock_before"])


def corr_sequences(games: list[dict]) -> dict[str, list[list[float | None]]]:
    """Per band, per side: log think shares for own moves >= CORR_FIRST_MOVE, None where a move is left out."""
    out: dict[str, list[list[float | None]]] = defaultdict(list)
    for g in games:
        for is_white in (True, False):
            band = g["bands"][is_white]
            if band is None:
                continue
            seq = []
            for p in g["plies"]:
                if p["white"] != is_white or p["own"] < CORR_FIRST_MOVE:
                    continue
                ok = p["think"] is not None and p["clock_before"] >= MIN_CLOCK_S and not p["only_legal"]
                seq.append((p["own"], log_share(p)) if ok else (p["own"], None))
            if sum(1 for _, x in seq if x is not None) >= 6:
                out[band].append(seq)
    return out


def side_moments(seq, means, lag: int, mode: str) -> tuple[float, ...]:
    """(n, sx, sy, sxx, syy, sxy) of pairs lag apart. mode: raw | binned (minus band x move-bin mean) | within."""
    vals = [None if x is None else (x - means[move_bin(own)] if mode == "binned" else x) for own, x in seq]
    if mode == "within":
        kept = [v for v in vals if v is not None]
        mu = sum(kept) / len(kept)
        vals = [None if v is None else v - mu for v in vals]
    n = sx = sy = sxx = syy = sxy = 0.0
    for i in range(len(vals) - lag):
        a, b = vals[i], vals[i + lag]
        if a is None or b is None:
            continue
        n += 1; sx += a; sy += b; sxx += a * a; syy += b * b; sxy += a * b
    return n, sx, sy, sxx, syy, sxy


def pearson(m) -> float | None:
    n, sx, sy, sxx, syy, sxy = m
    if n < 3:
        return None
    vx, vy = sxx - sx * sx / n, syy - sy * sy / n
    return (sxy - sx * sy / n) / math.sqrt(vx * vy) if vx > 0 and vy > 0 else None


def boot_ci(per_side: list, stat, rng: random.Random, reps: int = BOOT_REPS) -> list[float] | None:
    """95% percentile interval of stat(sum of resampled per-side tuples)."""
    if len(per_side) < 20:
        return None
    k = len(per_side[0])
    vals = []
    for _ in range(reps):
        acc = [0.0] * k
        for _ in range(len(per_side)):
            s = per_side[rng.randrange(len(per_side))]
            for j in range(k):
                acc[j] += s[j]
        v = stat(acc)
        if v is not None:
            vals.append(v)
    if len(vals) < reps // 2:
        return None
    vals.sort()
    return [round(vals[int(0.025 * len(vals))], 3), round(vals[int(0.975 * len(vals)) - 1], 3)]


def measure_correlation(games: list[dict], rng: random.Random) -> dict:
    res = {}
    for band, seqs in sorted(corr_sequences(games).items(), key=lambda kv: BANDS[kv[0]]):
        sums, counts = defaultdict(float), defaultdict(int)
        for seq in seqs:
            for own, x in seq:
                if x is not None:
                    sums[move_bin(own)] += x; counts[move_bin(own)] += 1
        means = {b: sums[b] / counts[b] for b in counts}
        for b in range(len(MOVE_BINS)):
            means.setdefault(b, 0.0)
        r = {"sides": len(seqs)}
        for mode in ("raw", "binned", "within"):
            per = [side_moments(s, means, 1, mode) for s in seqs]
            tot = [sum(col) for col in zip(*per)]
            r[f"lag1_{mode}"] = round(pearson(tot), 3) if pearson(tot) is not None else None
            r[f"lag1_{mode}_ci"] = boot_ci(per, pearson, rng)
            if mode == "binned":
                r["pairs"] = int(tot[0])
        for lag in (2, 3, 4, 5):
            per = [side_moments(s, means, lag, "binned") for s in seqs]
            tot = [sum(col) for col in zip(*per)]
            r[f"lag{lag}_binned"] = None if pearson(tot) is None else round(pearson(tot), 3)
        res[band] = r
    return res


CATS = ("only_legal", "check_forced", "recapture", "recapture_clear_best", "only_move", "other", "other_open")


def instant_records(games: list[dict], engine, sf_cap: int, rng: random.Random) -> dict:
    """Per band: per side, per category counts (n, instant0, instant1, sum of log think)."""
    per_band: dict[str, list[dict]] = defaultdict(list)
    sf_quota: dict[str, int] = defaultdict(int)
    for g in games:
        for is_white in (True, False):
            band = g["bands"][is_white]
            if band is None:
                continue
            side = defaultdict(lambda: [0, 0, 0])
            for p in g["plies"]:
                if p["white"] != is_white or p["own"] < INSTANT_FIRST_MOVE or p["think"] is None:
                    continue
                if p["clock_before"] < MIN_CLOCK_S:
                    continue
                cats = []
                if p["only_legal"]:
                    cats.append("only_legal")
                elif p["check_forced"]:
                    cats.append("check_forced")
                if p["recapture"] and not p["only_legal"]:
                    cats.append("recapture")
                if not cats:
                    cats.append("other")
                if engine is not None and not p["only_legal"] and sf_quota[band] < sf_cap and rng.random() < 0.35:
                    sf_quota[band] += 1
                    lab = sf_label(engine, p["fen"], p["uci"])
                    if lab and abs(lab["best_cp"]) <= DECIDED_CP:
                        if p["recapture"] and lab["played_best"] and lab["gap"] >= CLEAR_GAP_CP:
                            cats.append("recapture_clear_best")
                        elif not p["recapture"] and lab["played_best"] and lab["gap"] >= ONLY_MOVE_GAP_CP:
                            cats.append("only_move")
                        elif not p["recapture"] and lab["gap"] < 30:
                            cats.append("other_open")     # several moves about as good: a real choice
                for c in cats:
                    s = side[c]
                    s[0] += 1
                    s[1] += p["think"] < 0.5        # clock unchanged (whole-second clocks)
                    s[2] += p["think"] <= 1.0
            if side:
                per_band[band].append(dict(side))
    return per_band


def measure_instant(per_band: dict, rng: random.Random) -> dict:
    res = {}
    for band in sorted(per_band, key=lambda b: BANDS[b]):
        sides = per_band[band]
        r = {}
        for c in CATS:
            per = [tuple(s[c]) for s in sides if c in s]
            n = sum(p[0] for p in per)
            if n == 0:
                continue
            r[c] = {
                "moves": n, "sides": len(per),
                "zero_s": round(sum(p[1] for p in per) / n, 3),
                "le_1s": round(sum(p[2] for p in per) / n, 3),
                "le_1s_ci": boot_ci(per, lambda a: a[2] / a[0] if a[0] else None, rng),
            }
        res[band] = r
    return res


# ---------------------------------------------------------------------------------------------------- main

def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    src = ap.add_mutually_exclusive_group(required=True)
    src.add_argument("--parquet", nargs="+", type=Path, help="local Lichess parquet files")
    src.add_argument("--hf-month", help="read row groups from Hugging Face, e.g. 2026-11")
    ap.add_argument("--row-groups", type=int, default=6, help="with --hf-month: row groups to read (one per shard)")
    ap.add_argument("--max-games", type=int, default=0, help="stop after this many valid 10+0 games (0: all)")
    ap.add_argument("--stockfish", help="Stockfish binary for the only-move categories (default: on PATH)")
    ap.add_argument("--sf-cap", type=int, default=3000, help="positions analysed per band")
    ap.add_argument("--out", type=Path, default=Path("human_tempo.json"))
    ap.add_argument("--seed", type=int, default=SEED)
    args = ap.parse_args(argv)

    rng = random.Random(args.seed)
    info: dict = {}
    rows = iter_rows_local(args.parquet) if args.parquet else iter_rows_hf(args.hf_month, args.row_groups, info)
    games, seen = [], 0
    for row in rows:
        seen += 1
        g = game_moves(row)
        if g:
            games.append(g)
            if args.max_games and len(games) >= args.max_games:
                break
    print(f"{seen} rows read, {len(games)} valid rated 10+0 games in a band", file=sys.stderr)

    sf_path = find_stockfish(args.stockfish)
    engine = chess.engine.SimpleEngine.popen_uci(sf_path) if sf_path else None
    try:
        if engine:
            engine.configure({"Threads": 1, "Hash": 64})
        out = {
            "settings": {"tc": TC, "bands": BANDS, "band_half": BAND_HALF, "opp_half": OPP_HALF,
                         "min_clock_s": MIN_CLOCK_S, "corr_first_move": CORR_FIRST_MOVE,
                         "instant_first_move": INSTANT_FIRST_MOVE, "sf_depth": SF_DEPTH if engine else None,
                         "only_move_gap_cp": ONLY_MOVE_GAP_CP, "clear_gap_cp": CLEAR_GAP_CP, "decided_cp": DECIDED_CP,
                         "boot_reps": BOOT_REPS, "seed": args.seed},
            "input": {**info, "rows_read": seen, "games": len(games),
                      "games_with_fractional_clocks": sum(g["frac_clock"] for g in games),
                      "engine": None if not engine else engine.id.get("name")},
            "games_per_band": {b: sum(1 for g in games for w in (True, False) if g["bands"][w] == b) for b in BANDS},
            "tempo_correlation": measure_correlation(games, rng),
            "instant": measure_instant(instant_records(games, engine, args.sf_cap, rng), rng),
        }
    finally:
        if engine:
            engine.quit()
    args.out.write_text(json.dumps(out, indent=1))
    print(json.dumps({"games_per_band": out["games_per_band"], "tempo_correlation": out["tempo_correlation"]}, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
