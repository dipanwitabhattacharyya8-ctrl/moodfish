"""The review's judge: one depth-20 Stockfish search per position (R5), and Lichess's published formulas
for win% (R1) and accuracy (R2).

Formulas, as Lichess publishes them (lila: WinPercent.scala and AccuracyPercent.scala):
- win% = 50 + 50 * (2 / (1 + exp(-0.00368208 * cp)) - 1), cp clamped to +-1000; a forced mate counts as +-1000.
- move accuracy = 103.1668100711649 * exp(-0.04354415386753951 * drop) - 3.166924740191411, plus 1 (Lichess's
  "uncertainty bonus"), clamped to 0-100; 100 when the win% did not drop.
- game accuracy per player = the mean of (a) the volatility-weighted mean of the move accuracies, weights being the
  standard deviation of win% over a sliding window (size = moves/10, 2 to 8), clamped to 0.5-12, and (b) their
  harmonic mean (each accuracy at least 1).
"""

from __future__ import annotations

import math
import os
import queue
import subprocess
import sys
import threading
import time
from dataclasses import dataclass, field

import chess
import chess.engine

DEPTH = 20
CP_CEILING = 1000


def win_percent(cp: float) -> float:
    """Win% for the side the cp is from (0-100)."""
    cp = max(-CP_CEILING, min(CP_CEILING, cp))
    return 50 + 50 * (2 / (1 + math.exp(-0.00368208 * cp)) - 1)


def move_accuracy(before: float, after: float) -> float:
    if after >= before:
        return 100.0
    raw = 103.1668100711649 * math.exp(-0.04354415386753951 * (before - after)) - 3.166924740191411
    return max(0.0, min(100.0, raw + 1))


def _stdev(xs: list[float]) -> float:
    m = sum(xs) / len(xs)
    return math.sqrt(sum((x - m) ** 2 for x in xs) / len(xs))


def game_accuracy(white_wins: list[float], first_white: bool = True) -> dict[str, float | None]:
    """Lichess's game accuracy. `white_wins` is White's win% before the first move and after each move
    (len = moves + 1). Returns {'white': ..., 'black': ...} (None for a side with no moves)."""
    n = len(white_wins) - 1
    if n < 1:
        return {"white": None, "black": None}
    size = max(2, min(8, n // 10))
    windows = [white_wins[:size]] * max(0, min(size, len(white_wins)) - 2)
    windows += [white_wins[i:i + size] for i in range(0, len(white_wins) - size + 1)]
    weights = [max(0.5, min(12.0, _stdev(w))) for w in windows]
    per = {"white": [], "black": []}
    for i in range(n):
        white_moves = (i % 2 == 0) == first_white
        prev, nxt = white_wins[i], white_wins[i + 1]
        if white_moves:
            acc = move_accuracy(prev, nxt)
        else:
            acc = move_accuracy(100 - prev, 100 - nxt)
        per["white" if white_moves else "black"].append((acc, weights[min(i, len(weights) - 1)]))
    out = {}
    for colour, pairs in per.items():
        if not pairs:
            out[colour] = None
            continue
        weighted = sum(a * w for a, w in pairs) / sum(w for _, w in pairs)
        harmonic = len(pairs) / sum(1 / max(1.0, a) for a, _ in pairs)
        out[colour] = (weighted + harmonic) / 2
    return out


@dataclass
class Eval:
    """A search of one position, from the side to move's point of view."""
    cp: int | None = None          # centipawns, None when mate
    mate: int | None = None        # mate in n (positive: the side to move mates), None when cp
    pv: list[chess.Move] = field(default_factory=list)
    depth: int = 0
    terminal: str | None = None    # "checkmate", "stalemate", "draw" for positions with no search

    def score_cp(self) -> float:
        """For win%: a mate counts as +-CP_CEILING (Lichess)."""
        if self.mate is not None:
            return CP_CEILING if self.mate > 0 else -CP_CEILING
        return float(self.cp)

    def sort_key(self) -> float:
        """For ordering moves: mates beyond any cp, faster mates first."""
        if self.mate is not None:
            return (100000 - abs(self.mate)) * (1 if self.mate > 0 else -1)
        return float(self.cp)

    def as_json(self) -> dict:
        return {"cp": self.cp, "mate": self.mate, "pv": [m.uci() for m in self.pv], "depth": self.depth,
                "terminal": self.terminal}


def _from_info(info: dict, turn: chess.Color) -> Eval:
    score = info["score"].pov(turn)
    if score.is_mate():
        return Eval(mate=score.mate(), pv=list(info.get("pv", [])), depth=info.get("depth", 0))
    return Eval(cp=score.score(), pv=list(info.get("pv", [])), depth=info.get("depth", 0))


def terminal_eval(board: chess.Board) -> Eval | None:
    if board.is_checkmate():
        return Eval(mate=0, terminal="checkmate")  # the side to move is mated
    if board.is_stalemate() or board.is_insufficient_material() or board.can_claim_fifty_moves() \
            or board.is_repetition(3):
        return Eval(cp=0, terminal="draw")
    return None


def _popen(stockfish: str, retries: int = 2) -> chess.engine.SimpleEngine:
    """A Stockfish at below-normal priority on Windows, so a review never makes other apps wait. A start that fails
    (for example when memory is short while many engines start at once) is tried again after a pause."""
    kwargs = {}
    if sys.platform == "win32":
        kwargs["creationflags"] = subprocess.BELOW_NORMAL_PRIORITY_CLASS | subprocess.CREATE_NO_WINDOW
    for attempt in range(retries + 1):
        try:
            return chess.engine.SimpleEngine.popen_uci(stockfish, **kwargs)
        except chess.engine.EngineTerminatedError:
            if attempt == retries:
                raise
            time.sleep(1.0 + attempt)


ENGINE_COMMIT_MB = 250   # about what one Stockfish (network, tables, 32 MB hash) asks Windows to reserve


def free_commit_mb() -> float | None:
    """Memory Windows can still promise to programs (commit), in MB; None elsewhere."""
    if sys.platform != "win32":
        return None
    import ctypes

    class MEMORYSTATUSEX(ctypes.Structure):
        _fields_ = [("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong),
                    ("ullTotalPhys", ctypes.c_ulonglong), ("ullAvailPhys", ctypes.c_ulonglong),
                    ("ullTotalPageFile", ctypes.c_ulonglong), ("ullAvailPageFile", ctypes.c_ulonglong),
                    ("ullTotalVirtual", ctypes.c_ulonglong), ("ullAvailVirtual", ctypes.c_ulonglong),
                    ("ullAvailExtendedVirtual", ctypes.c_ulonglong)]
    st = MEMORYSTATUSEX()
    st.dwLength = ctypes.sizeof(MEMORYSTATUSEX)
    if not ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(st)):
        return None
    return st.ullAvailPageFile / 2**20


def default_workers(hash_mb: int = 32) -> int:
    """K2: one engine per CPU core, but no more than half the free commit allows, so a review never runs Windows
    out of memory (with a local narrator model loaded, commit can be short). A bigger hash than 32 MB costs that
    much more per engine (U2's findability engines use 64 MB)."""
    n = max(1, os.cpu_count() or 2)
    commit = free_commit_mb()
    if commit is not None:
        n = min(n, max(2, int(commit * 0.5 / (ENGINE_COMMIT_MB + max(0, hash_mb - 32)))))
    return n


def analyse_positions(stockfish: str, boards: list[chess.Board], depth: int = DEPTH, workers: int | None = None,
                      hash_mb: int = 32, progress=None) -> list[Eval]:
    """One search per board, spread over `workers` single-threaded engines (K2: all cores). Each search starts
    from a cleared hash (ucinewgame), so a review is the same whatever the order or number of workers."""
    results: list[Eval | None] = [None] * len(boards)
    todo: queue.Queue = queue.Queue()
    for i, b in enumerate(boards):
        t = terminal_eval(b)
        if t is not None:
            results[i] = t
        else:
            todo.put(i)
    n_work = min(workers or default_workers(hash_mb), max(1, todo.qsize()))   # R49: sized for this hash
    errors: list[BaseException] = []
    done = [0]
    lock = threading.Lock()

    def run():
        engine = None
        try:
            engine = _popen(stockfish)
            engine.configure({"Threads": 1, "Hash": hash_mb})
            while True:
                try:
                    i = todo.get_nowait()
                except queue.Empty:
                    return
                board = boards[i]
                info = engine.analyse(board, chess.engine.Limit(depth=depth), game=object())
                results[i] = _from_info(info, board.turn)
                with lock:
                    done[0] += 1
                    if progress:
                        progress(done[0], len(boards))
        except BaseException as e:  # noqa: BLE001 - reported below
            errors.append(e)
        finally:
            if engine is not None:
                try:
                    engine.quit()
                except Exception:  # noqa: BLE001
                    pass

    threads = [threading.Thread(target=run, daemon=True) for _ in range(n_work)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    if errors:
        raise errors[0]
    return results  # type: ignore[return-value]


def analyse_moves(stockfish: str, jobs: list[tuple[chess.Board, list[chess.Move]]], depth: int = DEPTH,
                  workers: int = 4, hash_mb: int = 16) -> list[dict[chess.Move, Eval]]:
    """For each (board, moves) job, each listed move's score (from the side to move's view) by one MultiPV search
    restricted to them. Used only for findability (R6) at key moments; U2: as many engines as the main search."""
    results: list[dict[chess.Move, Eval]] = [{} for _ in jobs]
    todo: queue.Queue = queue.Queue()
    for i, (_, moves) in enumerate(jobs):
        if moves:
            todo.put(i)
    errors: list[BaseException] = []

    def run():
        engine = None
        try:
            engine = _popen(stockfish)
            engine.configure({"Threads": 1, "Hash": hash_mb})
            while True:
                try:
                    i = todo.get_nowait()
                except queue.Empty:
                    return
                board, moves = jobs[i]
                infos = engine.analyse(board, chess.engine.Limit(depth=depth), multipv=len(moves), root_moves=moves,
                                       game=object())
                for info in infos:
                    if info.get("pv"):
                        results[i][info["pv"][0]] = _from_info(info, board.turn)
        except BaseException as e:  # noqa: BLE001 - reported below
            errors.append(e)
        finally:
            if engine is not None:
                try:
                    engine.quit()
                except Exception:  # noqa: BLE001
                    pass

    threads = [threading.Thread(target=run, daemon=True) for _ in range(max(1, min(workers, todo.qsize())))]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    if errors:
        raise errors[0]
    return results
