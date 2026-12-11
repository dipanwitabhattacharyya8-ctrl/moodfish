"""Stage 3: the blended style (section 5.3).

Habit metrics are measured for each region and for a baseline of general master games. The engine can
apply four per-phase move features (`capture`, `check`, `castle`, `pawn_push`, see decide.style_weight),
so the style weights are built from those: for each feature and phase,

    propensity = (times the feature was played) / (times it would be played if a legal move were picked
                  at random in the same positions)

which removes the effect of what the positions offered. For each region, the log of its propensity divided by
the baseline's is shrunk toward 0 (a weight of 1) by n / (n + 50), n = how often the region played the feature.
The blend is exp of the mean of those shrunk logs over the regions (equal region weights; a region, or a
baseline, that never played the feature is left out), and only that blended weight is limited to [0.6, 1.6].
Other habits (castling timing, queen trades, pawn storms, trades when
ahead or behind, centres, game length) are measured and reported but only describe the games.

Output: data/style.toml (git-ignored, Addendum G).
"""

from __future__ import annotations

import json
import math
import time
import zlib
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import chess

from moodfish.config import app_dir, load_config
from moodfish.corpus.players import REGIONS
from moodfish.phase import detect_phase

FEATURES = ("capture", "check", "castle", "pawn_push")
PHASES = ("opening", "middlegame", "endgame")
PSEUDO = 50.0               # shrinks a region's log-ratio to the baseline by n / (n + PSEUDO)
CLAMP = (0.6, 1.6)
VALUE = {chess.PAWN: 1, chess.KNIGHT: 3, chess.BISHOP: 3, chess.ROOK: 5, chess.QUEEN: 9, chess.KING: 0}
_PHASES_CFG = load_config(app_dir() / "config.toml", required=False)["phases"]   # R45: read, not copied
ENDGAME_MATERIAL, OPENING_LAST_MOVE = _PHASES_CFG["endgame_material"], _PHASES_CFG["opening_last_move"]
MIN_ELO = 2300              # the baseline is 2300+ masters, so only region players rated 2300+ are compared with it


def material(board: chess.Board, color: chess.Color) -> int:
    return sum(VALUE[p.piece_type] for p in board.piece_map().values() if p.color == color)


def classify(board: chess.Board, move: chess.Move) -> set[str]:
    kinds = set()
    if board.is_castling(move):
        kinds.add("castle")
    elif board.is_capture(move):
        kinds.add("capture")
    elif board.piece_type_at(move.from_square) == chess.PAWN:
        kinds.add("pawn_push")
    if board.gives_check(move):
        kinds.add("check")
    return kinds


def analyse_side(moves: list[str], color: chess.Color, acc: dict) -> None:
    """Add one side of one game to the accumulators of its group."""
    board = chess.Board()
    acc["games"] += 1
    castled_at = None
    queen_trade_by_25 = False
    storm = 0
    reached_endgame = False
    plies = len(moves)
    for ply, uci in enumerate(moves):
        move = chess.Move.from_uci(uci)
        if board.turn == color:
            phase = detect_phase(board, ENDGAME_MATERIAL, OPENING_LAST_MOVE)
            if phase == "endgame":
                reached_endgame = True
            legal = list(board.legal_moves)
            n = len(legal)
            expected = Counter()
            equal_trades = 0
            for m in legal:
                for k in classify(board, m):
                    expected[k] += 1
                if board.is_capture(m) and not board.is_en_passant(m):
                    mover, taken = board.piece_type_at(m.from_square), board.piece_type_at(m.to_square)
                    if mover in (chess.KNIGHT, chess.BISHOP, chess.ROOK, chess.QUEEN) and VALUE[mover] == VALUE[taken]:
                        equal_trades += 1
            played = classify(board, move)
            acc["own_moves"] += 1
            for f in FEATURES:
                acc[f"{phase}.{f}.actual"] += 1 if f in played else 0
                acc[f"{phase}.{f}.expected"] += expected[f] / n
            # Trades of equal value when ahead or behind in material (a habit, reported only).
            diff = material(board, color) - material(board, not color)
            state = "ahead" if diff >= 2 else "behind" if diff <= -2 else None
            if state and equal_trades:
                played_trade = (board.is_capture(move) and not board.is_en_passant(move)
                                and board.piece_type_at(move.from_square) in (chess.KNIGHT, chess.BISHOP, chess.ROOK, chess.QUEEN)
                                and VALUE[board.piece_type_at(move.from_square)] == VALUE[board.piece_type_at(move.to_square)])
                acc[f"trade.{state}.actual"] += 1 if played_trade else 0
                acc[f"trade.{state}.expected"] += equal_trades / n
            if board.is_castling(move) and castled_at is None:
                castled_at = board.fullmove_number
            if board.piece_type_at(move.from_square) == chess.PAWN and ply < 60:
                enemy_king = board.king(not color)
                rank = chess.square_rank(move.to_square) if color == chess.WHITE else 7 - chess.square_rank(move.to_square)
                if enemy_king is not None and rank >= 4 and abs(chess.square_file(move.to_square) - chess.square_file(enemy_king)) <= 1:
                    storm += 1
        by_25 = board.fullmove_number <= 25
        board.push(move)
        if by_25 and not board.pieces(chess.QUEEN, chess.WHITE) and not board.pieces(chess.QUEEN, chess.BLACK):
            queen_trade_by_25 = True   # R45: both queens off the board by move 25, not any queen capture
        if ply == 29:   # after move 15: how open is the centre?
            centre = sum(1 for sq, p in board.piece_map().items()
                         if p.piece_type == chess.PAWN and chess.square_file(sq) in (3, 4))
            acc["centre.games"] += 1
            acc["centre.open"] += 1 if centre <= 3 else 0
            acc["centre.closed"] += 1 if centre >= 6 else 0
    acc["plies"] += plies
    acc["castled"] += 1 if castled_at is not None else 0
    if castled_at is not None:
        acc["castle_move_sum"] += castled_at
    acc["castled_by_15"] += 1 if castled_at is not None and castled_at <= 15 else 0
    if plies >= 50:
        acc["q25.games"] += 1
        acc["q25.traded"] += 1 if queen_trade_by_25 else 0
    acc["storm"] += storm
    acc["endgame_games"] += 1 if reached_endgame else 0


def analyse_chunk(args) -> dict[str, Counter]:
    lines, groups_wanted = args
    groups: dict[str, Counter] = defaultdict(Counter)
    for line in lines:
        g = json.loads(line)
        moves = g["moves"].split()
        for color, side, region in ((chess.WHITE, "wr", g.get("wr")), (chess.BLACK, "br", g.get("br"))):
            key = region if region else ("BASE" if g.get("baseline") else None)
            if key and key in groups_wanted and g["_pick"].get(side):
                analyse_side(moves, color, groups[key])
    return groups


def _iter_marked(path: Path, baseline: bool, rates: dict[str, float]):
    """Yield (line) for sides picked by the sampling rates; the pick is a stable hash of the game id."""
    with open(path, encoding="utf-8") as f:
        for line in f:
            g = json.loads(line)
            pick = {}
            h = zlib.crc32(g["id"].encode()) % 10000 / 10000.0
            for side, elo_tag in (("wr", "we"), ("br", "be")):
                key = g.get(side) if not baseline else "BASE"
                if key and (baseline or (g.get(elo_tag) or 0) >= MIN_ELO):
                    pick[side] = h < rates.get(key, 1.0)
            if any(pick.values()):
                g["_pick"], g["baseline"] = pick, baseline
                yield json.dumps(g, ensure_ascii=False)


def count_games(path: Path) -> Counter:
    n: Counter = Counter()
    if not path.exists():
        return n
    with open(path, encoding="utf-8") as f:
        for line in f:
            g = json.loads(line)
            for side, elo_tag in (("wr", "we"), ("br", "be")):
                if g.get(side) and (g.get(elo_tag) or 0) >= MIN_ELO:
                    n[g[side]] += 1
    return n


def propensity(acc: Counter, phase: str, feature: str) -> tuple[float, float]:
    """(played / expected at random, times played)."""
    a, e = acc[f"{phase}.{feature}.actual"], acc[f"{phase}.{feature}.expected"]
    return (a / e if e > 0 else 1.0), a


def build_weights(groups: dict[str, Counter]) -> dict[str, dict[str, float]]:
    """A region's weight is its propensity relative to the baseline's, with the log of that ratio shrunk by
    n / (n + 50), n = how often the region played the feature, so a thin sample stays near 1."""
    base = groups.get("BASE", Counter())
    weights = {p: {f: 1.0 for f in FEATURES} for p in PHASES}
    regions = [r for r in REGIONS if r in groups]
    for p in PHASES:
        for f in FEATURES:
            b, b_n = propensity(base, p, f)
            logs = []
            for r in regions:
                raw, n = propensity(groups[r], p, f)
                if base and b > 0 and raw > 0:
                    logs.append(math.log(raw / b) * n / (n + PSEUDO))
            if logs:
                weights[p][f] = round(min(CLAMP[1], max(CLAMP[0], math.exp(sum(logs) / len(logs)))), 3)
    return weights


def habit_table(groups: dict[str, Counter]) -> dict[str, dict[str, float | None]]:
    out = {}
    for key, c in groups.items():
        games = c["games"] or 1
        div = lambda a, b: (a / b) if b else None
        out[key] = {
            "games_sides": c["games"],
            "castled_share": div(c["castled"], games),
            "castle_move_mean": div(c["castle_move_sum"], c["castled"]),
            "castled_by_15": div(c["castled_by_15"], games),
            "queen_trade_by_25": div(c["q25.traded"], c["q25.games"]),
            "pawn_storm_pushes_per_game": div(c["storm"], games),
            "capture_share": div(sum(c[f"{p}.capture.actual"] for p in PHASES), c["own_moves"]),
            "check_share": div(sum(c[f"{p}.check.actual"] for p in PHASES), c["own_moves"]),
            "trade_when_ahead": div(c["trade.ahead.actual"], c["trade.ahead.expected"]),
            "trade_when_behind": div(c["trade.behind.actual"], c["trade.behind.expected"]),
            "open_centre": div(c["centre.open"], c["centre.games"]),
            "closed_centre": div(c["centre.closed"], c["centre.games"]),
            "plies_per_game": div(c["plies"], games),
            "reaches_endgame": div(c["endgame_games"], games),
        }
    return out


def write_style_toml(path: Path, weights: dict, habits: dict, notes: list[str]) -> None:
    lines = ["# Style weights built from the 7-region games (Addendum G: built from downloaded data, so git-ignored).",
             "# Read by config.toml's [style] file setting. 1.0 = neutral.", ""]
    lines += [f"# {n}" for n in notes] + [""]
    for p in PHASES:
        lines.append(f"[style.{p}]")
        lines += [f"{f} = {weights[p][f]}" for f in FEATURES]
        lines.append("")
    path.write_text("\n".join(lines), encoding="utf-8")
    path.with_suffix(".habits.json").write_text(json.dumps(habits, indent=1), encoding="utf-8")


def build_style(data_dir: Path, workers: int = 12, games_per_group: int = 4000, log=print) -> dict:
    started = time.time()
    region_path, base_path = data_dir / "region_games.jsonl", data_dir / "baseline_games.jsonl"
    totals = count_games(region_path)
    rates = {r: min(1.0, games_per_group / n) for r, n in totals.items() if n}
    base_n = 0
    if base_path.exists():
        with open(base_path, encoding="utf-8") as f:   # R45: closed after counting
            base_n = sum(1 for _ in f)
    rates["BASE"] = min(1.0, games_per_group * 2 / base_n) if base_n else 1.0
    log(f"sampling: {', '.join(f'{r} {rates[r]:.0%} of {totals[r]:,}' for r in rates if r in totals)}; baseline {rates['BASE']:.0%} of {base_n:,}")
    wanted = set(REGIONS) | {"BASE"}

    def chunks():
        for path, base in ((region_path, False), (base_path, True)):
            if not path.exists():
                continue
            buf = []
            for line in _iter_marked(path, base, rates):
                buf.append(line)
                if len(buf) >= 500:
                    yield (buf, wanted)
                    buf = []
            if buf:
                yield (buf, wanted)

    groups: dict[str, Counter] = defaultdict(Counter)
    with ProcessPoolExecutor(workers) as pool:
        for part in pool.map(analyse_chunk, chunks()):
            for k, c in part.items():
                groups[k].update(c)
    weights = build_weights(groups)
    habits = habit_table(groups)
    notes = [f"only region players rated {MIN_ELO}+ are measured, to match the {MIN_ELO}+ baseline (their weaker and older games would measure skill, not style)",
             f"sampled up to {games_per_group} games per region; baseline = {int(groups['BASE']['games'] / 2) if 'BASE' in groups else 0} master games",
             "weights: region propensity / baseline propensity, log-ratio shrunk by n / (n + 50), clamped to 0.6-1.6, geometric mean over regions"]
    write_style_toml(data_dir / "style.toml", weights, habits, notes)
    log(f"style: weights {weights} ({time.time() - started:.0f} s)")
    return {"weights": weights, "habits": habits, "sampled": {k: v["games"] for k, v in groups.items()}}
