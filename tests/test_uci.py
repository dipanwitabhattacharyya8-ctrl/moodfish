"""The UCI front end, driven in-process with a fake Stockfish."""

from __future__ import annotations

import io
import json
import threading
import time

import chess
from chess.engine import Cp

from conftest import FakeGrader
from moodfish.uci import UciEngine


class SlowGrader(FakeGrader):
    """Blocks in analyse() until aborted, like a long Stockfish search."""

    def __init__(self):
        super().__init__({})
        self._abort = threading.Event()

    def reset_abort(self):
        self._abort.clear()

    def abort(self):
        self._abort.set()

    def analyse(self, board, limit, multipv=1, root_moves=None):
        self._abort.wait(10)
        moves = list(board.legal_moves)[:multipv]
        self.deep = {m.uci(): Cp(10 - i) for i, m in enumerate(moves)}
        return super().analyse(board, limit, multipv, root_moves)


class Output(io.StringIO):
    def lines(self):
        return self.getvalue().splitlines()

    def wait_for(self, prefix, timeout=5.0):
        end = time.time() + timeout
        while time.time() < end:
            for line in self.lines():
                if line.startswith(prefix):
                    return line
            time.sleep(0.005)
        raise AssertionError(f"no {prefix!r} in {self.lines()}")


def engine(grader=None, **opts):
    out = Output()
    g = grader or FakeGrader({})
    e = UciEngine(out, grader_factory=lambda cfg: g)
    for k, v in opts.items():
        e.handle(f"setoption name {k} value {v}")
    return e, out, g


def test_uci_handshake():
    e, out, _ = engine()
    e.handle("uci")
    lines = out.lines()
    assert lines[0].startswith("id name Moodfish") and lines[-1] == "uciok"
    for name in ("ConfigFile", "BaseElo", "Seed", "Debug", "LogFile"):
        assert any(f"option name {name} " in line for line in lines)
    e.handle("isready")
    assert out.lines()[-1] == "readyok"


def test_setoption_parsing():
    e, out, _ = engine(BaseElo=5000, Seed=7, Debug="true")
    assert e.options["BaseElo"] == 2600 and e.options["Seed"] == 7 and e.options["Debug"] is True
    e.handle("setoption name LogFile value C:\\My Logs\\moodfish.jsonl")
    assert e.options["LogFile"] == "C:\\My Logs\\moodfish.jsonl"
    e.handle("setoption name Nonsense value 1")
    assert "unknown option" in out.lines()[-1]


def test_position_without_ucinewgame_and_bad_positions():
    e, out, _ = engine()
    e.handle("position startpos moves e2e4 e7e5 g1f3")
    assert e.board.fen() == chess.Board("rnbqkbnr/pppp1ppp/8/4p3/4P3/5N2/PPPP1PPP/RNBQKB1R b KQkq - 1 2").fen()
    e.handle("position fen 8/8/8/8/8/8/8/K6k w - - 0 1 moves a1a2")
    assert e.board.king(chess.WHITE) == chess.A2
    e.handle("position startpos moves e2e5")
    assert "error" in out.lines()[-1]
    assert e.board.king(chess.WHITE) == chess.A2  # unchanged


def test_go_uses_book_then_stockfish():
    e, out, _ = engine()
    e.handle("position startpos")
    e.handle("go movetime 100")
    move = out.wait_for("bestmove").split()[1]
    assert move in {"e2e4", "d2d4", "c2c4", "g1f3"}
    e.handle("quit")


def test_isready_while_thinking_and_prompt_stop():
    e, out, g = engine(SlowGrader())
    e.handle("position startpos moves h2h4")  # out of book
    e.handle("go infinite")
    time.sleep(0.05)
    e.handle("isready")
    assert out.lines()[-1] == "readyok" and not any(l.startswith("bestmove") for l in out.lines())
    t0 = time.perf_counter()
    e.handle("stop")
    assert time.perf_counter() - t0 < 0.1
    move = out.wait_for("bestmove").split()[1]
    assert chess.Move.from_uci(move) in chess.Board("rnbqkbnr/pppppppp/8/8/7P/8/PPPPPPP1/RNBQKBNR b KQkq - 0 1").legal_moves


def test_go_infinite_waits_for_stop():
    e, out, _ = engine()
    e.handle("position startpos")
    e.handle("go infinite")
    time.sleep(0.2)
    assert not any(l.startswith("bestmove") for l in out.lines())
    e.handle("stop")
    out.wait_for("bestmove")


def test_game_over_gives_null_move():
    e, out, _ = engine()
    e.handle("position startpos moves f2f3 e7e5 g2g4 d8h4")  # fool's mate, White is mated
    e.handle("go movetime 50")
    assert out.wait_for("bestmove") == "bestmove 0000"


def test_debug_and_log_file(tmp_path):
    log = tmp_path / "decisions.jsonl"
    deep = {"a7a6": Cp(5), "b7b6": Cp(-20)}
    e, out, _ = engine(FakeGrader(deep, multipv_only=None), Debug="true", LogFile=str(log))
    e.handle("position startpos moves h2h4")
    e.handle("go depth 5")
    out.wait_for("bestmove")
    assert any(l.startswith("info string moodfish") for l in out.lines())
    assert any(l.startswith("info depth") and " pv " in l for l in out.lines())
    rec = json.loads(log.read_text().splitlines()[0])
    assert rec["kind"] in {"normal", "fallback"} and rec["move"] in deep


def test_debug_off_hides_decision_kind():
    deep = {"a7a6": Cp(5), "b7b6": Cp(-20)}
    e, out, _ = engine(FakeGrader(deep))
    e.handle("position startpos moves h2h4")
    e.handle("go depth 5")
    out.wait_for("bestmove")
    assert not any("moodfish" in l for l in out.lines() if l.startswith("info string"))


def test_config_file_option_and_reload(tmp_path):
    cfgfile = tmp_path / "my.toml"
    cfgfile.write_text("[maia]\nbase_elo = 900\n[book]\nenabled = false\n")
    e, out, _ = engine(ConfigFile=str(cfgfile))
    e.handle("ucinewgame")
    assert e.cfg["maia"]["base_elo"] == 900 and e.book is None
    time.sleep(0.05)
    cfgfile.write_text("[maia]\nbase_elo = 1100\n[book]\nenabled = false\n")
    import os
    os.utime(cfgfile, (time.time() + 5, time.time() + 5))
    e.handle("ucinewgame")
    assert e.cfg["maia"]["base_elo"] == 1100


def test_missing_config_file_reports_error(tmp_path):
    e, out, _ = engine(ConfigFile=str(tmp_path / "missing.toml"))
    e.handle("isready")
    assert any("config file not found" in l for l in out.lines())
    assert out.lines()[-1] == "readyok"
