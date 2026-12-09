"""Moodfish as a real UCI engine (its own process) with the real Stockfish."""

from __future__ import annotations

import queue
import subprocess
import sys
import threading
import time

import chess
import chess.engine
import pytest

from conftest import REPO, requires_stockfish

pytestmark = requires_stockfish

CMD = [sys.executable, "-m", "moodfish"]
FAST = """extends = '{base}'
[phases.depth]
opening = 6
middlegame = 7
endgame = 9
"""


@pytest.fixture
def fast_config(tmp_path):
    p = tmp_path / "fast.toml"
    p.write_text(FAST.format(base=(REPO / "config.toml").as_posix()))
    return p


def open_engine(config, **options):
    eng = chess.engine.SimpleEngine.popen_uci(CMD, cwd=str(REPO), timeout=30)
    eng.configure({"ConfigFile": str(config), **options})
    return eng


def play_selfplay(config, seed, plies, session_file):
    # Reproducing a game needs the same seed AND the same session state, so each run starts fresh.
    eng = open_engine(config, Seed=seed, SessionFile=str(session_file))
    board = chess.Board()
    moves = []
    try:
        while not board.is_game_over() and len(moves) < plies:
            result = eng.play(board, chess.engine.Limit(depth=20), game="g1")
            assert result.move in board.legal_moves
            board.push(result.move)
            moves.append(result.move.uci())
    finally:
        eng.quit()
    return moves


def test_identifies_and_plays_legal_game_against_stockfish(fast_config):
    from conftest import stockfish_path
    me = open_engine(fast_config)
    sf = chess.engine.SimpleEngine.popen_uci(str(stockfish_path()))
    sf.configure({"UCI_LimitStrength": True, "UCI_Elo": 1320})
    try:
        assert me.id["name"].startswith("Moodfish")
        board = chess.Board()
        while not board.is_game_over() and board.ply() < 80:
            player = me if board.turn == chess.WHITE else sf
            result = player.play(board, chess.engine.Limit(time=0.05), game="g")
            assert result.move in board.legal_moves
            board.push(result.move)
        assert board.ply() > 10
    finally:
        me.quit()
        sf.quit()


def test_seeded_games_are_reproducible(fast_config, tmp_path):
    a = play_selfplay(fast_config, seed=1234, plies=24, session_file=tmp_path / "a.json")
    b = play_selfplay(fast_config, seed=1234, plies=24, session_file=tmp_path / "b.json")
    assert a == b


BUSY = """extends = '{base}'
[phases.depth]
opening = 6
middlegame = 7
endgame = 9
[blunders]
clean_game_chance = 0.0
min = 2
max = 2
chance_per_move = 0.5
first_move = 3
[mate]
find_mate_probability = 0.5
"""


def _stable(record: dict) -> dict:
    """A decision-log record without the wall-clock time (the only part that may differ)."""
    return {k: v for k, v in record.items() if k not in ("time", "time_ms", "seconds")}


def test_h4_same_seed_gives_identical_moves_and_decision_logs(tmp_path):
    """H4: same Seed, fresh session state, one Stockfish thread, Maia on the CPU and fixed-depth
    searches: identical moves and identical decision logs, apart from timestamps. The settings make
    blunders fire often, so Maia's and the glance search's choices are covered too."""
    import json
    config = tmp_path / "busy.toml"
    config.write_text(BUSY.format(base=(REPO / "config.toml").as_posix()))

    def run(tag):
        log = tmp_path / f"{tag}.jsonl"
        eng = open_engine(config, Seed=777, SessionFile=str(tmp_path / f"{tag}.json"), LogFile=str(log))
        board, moves = chess.Board(), []
        try:
            while not board.is_game_over() and len(moves) < 40:
                result = eng.play(board, chess.engine.Limit(depth=20), game="g1")
                board.push(result.move)
                moves.append(result.move.uci())
        finally:
            eng.quit()
        rows = [_stable(json.loads(line)) for line in log.read_text(encoding="utf-8").splitlines()]
        return moves, rows

    moves_a, log_a = run("a")
    moves_b, log_b = run("b")
    assert moves_a == moves_b
    assert log_a == log_b
    assert any(r.get("kind") == "blunder" for r in log_a), "the test should exercise the blunder path"
    assert any(r.get("prior") == "maia" for r in log_a), "the test should exercise Maia"


@pytest.fixture
def deep_config(tmp_path):
    """Searches so deep that only `stop` ends them."""
    p = tmp_path / "deep.toml"
    p.write_text(FAST.format(base=(REPO / "config.toml").as_posix())
                 .replace("= 6", "= 60").replace("= 7", "= 60").replace("= 9", "= 60"))
    return p


def test_glance_does_not_see_the_deep_search():
    """Regression: glances used to share Stockfish's hash with the deep search,
    so a depth-1 glance saw the deep results and no glance blunder was ever found."""
    from conftest import stockfish_path
    from moodfish.grader import Grader
    board = chess.Board("r1b2k1r/p3qp2/P1p2np1/1p1pN2p/3P4/2P1P3/1P1QB1PP/R3K2R b KQ - 1 17")
    g = Grader(stockfish_path())
    try:
        deep = {i["pv"][0]: i["score"].relative.score()
                for i in g.analyse(board, chess.engine.Limit(depth=14), multipv=20)}
        glance = {i["pv"][0]: i["score"].relative.score() for i in g.glance(board, 1, 20)}
        same = sum(deep.get(m) == s for m, s in glance.items())
        assert same < len(glance) // 2, "glance scores match the deep search"
    finally:
        g.close()


class RawEngine:
    """Speaks UCI over raw pipes so we can time individual replies."""

    def __init__(self):
        self.p = subprocess.Popen(CMD, cwd=str(REPO), stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                  text=True, bufsize=1,
                                  creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        self.q: queue.Queue[str] = queue.Queue()
        threading.Thread(target=self._read, daemon=True).start()

    def _read(self):
        for line in self.p.stdout:
            self.q.put(line.strip())

    def send(self, line):
        self.p.stdin.write(line + "\n")
        self.p.stdin.flush()

    def expect(self, prefix, timeout=30):
        end = time.perf_counter() + timeout
        while True:
            line = self.q.get(timeout=max(0.001, end - time.perf_counter()))
            if line.startswith(prefix):
                return line

    def close(self):
        self.send("quit")
        self.p.wait(10)


def test_isready_while_thinking_and_fast_stop(deep_config):
    e = RawEngine()
    try:
        e.send("uci")
        e.expect("uciok")
        e.send(f"setoption name ConfigFile value {deep_config}")
        e.send("isready")
        e.expect("readyok")  # Stockfish started
        # No ucinewgame on purpose. Out of book; a depth-60 search runs until stopped.
        e.send("position startpos moves h2h4 a7a5 g2g4 b7b5 f2f4")
        e.send("go wtime 600000 btime 600000")
        time.sleep(0.5)
        t0 = time.perf_counter()
        e.send("isready")
        e.expect("readyok", timeout=2)
        assert time.perf_counter() - t0 < 0.1
        t0 = time.perf_counter()
        e.send("stop")
        line = e.expect("bestmove", timeout=2)
        elapsed = time.perf_counter() - t0
        board = chess.Board()
        for u in "h2h4 a7a5 g2g4 b7b5 f2f4".split():
            board.push_uci(u)
        assert chess.Move.from_uci(line.split()[1]) in board.legal_moves
        # V4: within 0.5 s whatever the search is doing (an engine version's blended book keeps it busy for a moment; `stop` then
        # answers for it after 0.4 s). With nothing in the way it is much faster.
        assert elapsed < 0.5, f"bestmove took {elapsed * 1000:.0f} ms after stop"
    finally:
        e.close()


def test_go_infinite_waits_for_stop():
    e = RawEngine()
    try:
        e.send("uci")
        e.expect("uciok")
        e.send("position startpos moves a2a3 h7h6")
        e.send("go infinite")   # no isready: a cold start (V4)
        with pytest.raises(queue.Empty):
            e.expect("bestmove", timeout=1.0)
        t0 = time.perf_counter()
        e.send("stop")
        e.expect("bestmove", timeout=2)
        assert time.perf_counter() - t0 < 0.5, "V4: stop after a cold go must be answered within 0.5 s"
    finally:
        e.close()


def test_v4_stop_right_after_a_cold_go_is_answered_within_half_a_second():
    """Nothing is loaded yet when `stop` arrives (Maia, Stockfish and the book are still starting)."""
    e = RawEngine()
    try:
        e.send("uci")
        e.expect("uciok")
        e.send("position startpos moves a2a3 h7h6")
        e.send("go infinite")
        e.send("stop")
        t0 = time.perf_counter()
        line = e.expect("bestmove", timeout=2)
        assert time.perf_counter() - t0 < 0.5
        board = chess.Board()
        for u in "a2a3 h7h6".split():
            board.push_uci(u)
        assert chess.Move.from_uci(line.split()[1]) in board.legal_moves
        e.send("isready")                # the load carries on; readyok comes when it is done
        e.expect("readyok", timeout=60)
    finally:
        e.close()
