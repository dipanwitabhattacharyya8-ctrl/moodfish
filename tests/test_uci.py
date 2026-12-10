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
    e = UciEngine(out, grader_factory=lambda cfg: g, maia_factory=lambda cfg: None)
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
    nobook = tmp_path / "nobook.toml"
    nobook.write_text("[book]\nenabled = false\n")   # out of book whichever book the folder's config.toml names
    deep = {"a7a6": Cp(5), "b7b6": Cp(-20)}
    e, out, _ = engine(FakeGrader(deep, multipv_only=None), Debug="true", LogFile=str(log), ConfigFile=str(nobook))
    e.handle("position startpos moves h2h4")
    e.handle("go depth 5")
    out.wait_for("bestmove")
    assert any(l.startswith("info string moodfish") for l in out.lines())
    assert any(l.startswith("info depth") and " pv " in l for l in out.lines())
    rows = [json.loads(l) for l in log.read_text().splitlines()]
    assert rows[0]["event"] == "game" and len(rows[0]["master_seed"]) == 64  # the manifest line (A15/A16)
    rec = rows[1]
    assert rec["consult"] is True and "consult_rate" in rec["consult_reason"]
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


# ----- new games and sessions (Addendum D2) ----------------------------------

class AnyPositionGrader(FakeGrader):
    """Scores whatever moves are legal in the position it is given."""

    def __init__(self):
        super().__init__({})

    def analyse(self, board, limit, multipv=1, root_moves=None, _glance=False):
        self.deep = {m.uci(): Cp(0) for m in board.legal_moves}
        return super().analyse(board, limit, multipv, root_moves)


def session_engine(tmp_path):
    e, out, _ = engine(AnyPositionGrader(), SessionFile=str(tmp_path / "session.json"))

    def play(position):
        e.handle(f"position {position}")
        before = sum(l.startswith("bestmove") for l in out.lines())
        e.handle("go depth 1")
        end = time.time() + 5
        while sum(l.startswith("bestmove") for l in out.lines()) == before:
            assert time.time() < end, out.lines()
            time.sleep(0.005)
        assert not any("error" in l for l in out.lines()), out.lines()
        return e.game_index

    return e, play


def test_continuing_positions_stay_in_one_game(tmp_path):
    e, play = session_engine(tmp_path)
    assert play("startpos") == 1
    assert play("startpos moves e2e4 e7e5") == 1
    assert play("startpos moves e2e4 e7e5 g1f3 b8c6") == 1
    assert play("startpos moves e2e4 e7e5") == 1                      # takeback
    assert play("startpos moves e2e4 e7e5 f1c4 f8c5") == 1            # then a different move
    assert e.session_info.game_in_session == 1


def test_a_position_that_does_not_continue_is_a_new_game(tmp_path):
    e, play = session_engine(tmp_path)
    assert play("startpos moves e2e4 e7e5") == 1
    assert play("startpos moves d2d4 d7d5") == 2                      # different history
    assert play("startpos") == 3                                      # back to the start
    assert e.session_info.game_in_session == 3 and e.session_info.session_index == 1


def test_fen_only_gui_stays_in_one_game(tmp_path):
    e, play = session_engine(tmp_path)
    board = chess.Board()
    for pair in (("e2e4", "e7e5"), ("g1f3", "b8c6"), ("f1b5", "a7a6")):
        assert play(f"fen {board.fen()}") == 1
        for uci in pair:
            board.push_uci(uci)
    assert play(f"fen {board.fen()}") == 1
    assert play("fen 4k3/8/8/8/8/8/4P3/4K3 w - - 0 1") == 2           # unrelated position


def test_ucinewgame_counts_a_game_only_when_a_move_is_asked_for(tmp_path):
    e, play = session_engine(tmp_path)
    e.handle("ucinewgame")
    e.handle("ucinewgame")
    assert e.game is None and e.game_index == 0                        # no phantom games
    assert not (tmp_path / "session.json").exists()
    assert play("startpos") == 1
    e.handle("ucinewgame")
    e.handle("ucinewgame")
    assert play("startpos") == 2
    assert e.session_info.game_in_session == 2


def test_session_file_option_is_used_and_survives_a_restart(tmp_path):
    e, play = session_engine(tmp_path)
    play("startpos")
    form = e.session_info.session_form_elo
    e.shutdown()
    again, play_again = session_engine(tmp_path)
    play_again("startpos")
    assert again.session_info.game_in_session == 2
    assert again.session_info.session_form_elo == form
    assert again.session_info.fatigue_cp > 0


def test_move_log_carries_session_and_pending_labels(tmp_path):
    log = tmp_path / "log.jsonl"
    e, play = session_engine(tmp_path)
    e.handle(f"setoption name LogFile value {log}")
    e.handle("setoption name Seed value 77")
    play("startpos moves h2h4")
    event, row = [json.loads(l) for l in log.read_text().splitlines()]
    assert event["event"] == "game" and event["seed_mode"] == "fixed" and event["seed_option"] == 77
    for key in ("session_index", "game_in_session", "session_form_elo", "fatigue_cp", "warmup_active",
                "after_break", "game_seed", "budget"):
        assert key in event, key
    for key in ("in_repertoire", "repertoire_system", "book_exit_reason", "novelty_score", "candidate_set_size",
                "candidate_set", "think_ms", "clock_remaining_ms", "zeitnot_active", "long_think_fired"):
        assert key in row, key                                         # A9's labels, on every move
    assert row["think_ms"] is None and row["zeitnot_active"] is None   # no clock in `go`: no think time
    assert row["session_index"] == 1 and "consult_reason" in row


def test_entropy_seed_is_logged_in_hex(tmp_path):
    log = tmp_path / "log.jsonl"
    e, play = session_engine(tmp_path)
    e.handle(f"setoption name LogFile value {log}")
    play("startpos moves h2h4")
    event = json.loads(log.read_text().splitlines()[0])
    assert event["seed_mode"] == "entropy" and len(bytes.fromhex(event["master_seed"])) == 32


def test_player_option_sets_the_repertoires_player_and_keeps_games_fresh(tmp_path):
    from moodfish.repertoire import player_seed
    log = tmp_path / "log.jsonl"
    e, out, _ = engine(LogFile=str(log))
    e.handle("uci")
    assert any(line.startswith("option name Player type string") for line in out.lines())
    e.handle("isready")
    if e.repertoire is None:
        return   # no book here: nothing to check
    assert e.repertoire.seed == player_seed(e.cfg["repertoire"]["player"])
    e.handle("setoption name Player value Level 3 player")
    e.handle("isready")
    assert e.repertoire.seed == player_seed("Level 3 player")
    e.handle("ucinewgame")
    e.handle("position startpos")
    e.handle("go depth 1")
    out.wait_for("bestmove")
    e.handle("ucinewgame")
    e.handle("position startpos")
    e.handle("go depth 1")
    end = time.time() + 5
    while sum(1 for l in out.lines() if l.startswith("bestmove")) < 2 and time.time() < end:
        time.sleep(0.005)
    games = [json.loads(l) for l in log.read_text().splitlines() if json.loads(l).get("event") == "game"]
    assert [g["player"] for g in games] == ["Level 3 player"] * 2
    # The player fixes only the openings: each game's own seed is still fresh (entropy).
    assert games[0]["seed_mode"] == "entropy" and games[0]["game_seed"] != games[1]["game_seed"]
    e.handle("setoption name Player value <empty>")
    e.handle("isready")
    assert e.repertoire.seed == player_seed(e.cfg["repertoire"]["player"])


# ----- V4: the cold start -------------------------------------------------------------------------------------
class Feed:
    """Runs the engine's real command loop (`run`) on a thread, fed line by line like a GUI's pipe, so a command that
    blocks the reader (as the cold start used to) delays the lines behind it."""

    def __init__(self, e):
        import queue
        self.e, self.q = e, queue.Queue()
        self.thread = threading.Thread(target=e.run, args=(self,), daemon=True)
        self.thread.start()

    def readline(self):
        return self.q.get()

    def send(self, line):
        self.q.put(line + chr(10))

    def close(self):
        self.send("quit")
        self.q.put("")
        self.thread.join(10)


def slow_engine(delay: float, grader=None):
    """An engine whose first load (Stockfish, Maia, book) takes `delay` seconds, as with the real files."""
    out = Output()
    g = grader or FakeGrader({})
    loads = []

    def slow_factory(cfg):
        loads.append(time.perf_counter())
        time.sleep(delay)
        return g

    return UciEngine(out, grader_factory=slow_factory, maia_factory=lambda cfg: None), out, loads


START = chess.Board("rnbqkbnr/pppppppp/8/8/7P/8/PPPPPPP1/RNBQKBNR b KQkq - 0 1")


def test_v4_stop_after_a_cold_go_answers_within_half_a_second():
    e, out, loads = slow_engine(1.5)
    f = Feed(e)
    f.send("position startpos moves h2h4")
    f.send("go infinite")             # no isready: the load starts now and takes 1.5 s
    time.sleep(0.2)
    t0 = time.perf_counter()
    f.send("stop")
    line = out.wait_for("bestmove", timeout=2)
    assert time.perf_counter() - t0 < 0.5
    assert chess.Move.from_uci(line.split()[1]) in START.legal_moves
    f.close()


def test_v4_the_load_carries_on_after_an_early_stop_and_is_not_repeated():
    e, out, loads = slow_engine(0.6)
    f = Feed(e)
    f.send("position startpos")
    f.send("go infinite")
    time.sleep(0.1)
    f.send("stop")
    out.wait_for("bestmove", timeout=0.5)
    f.send("isready")                  # waits for the load that is still running
    out.wait_for("readyok", timeout=5)
    assert e.grader is not None and len(loads) == 1
    f.send("position startpos")
    f.send("go movetime 100")
    end = time.time() + 5
    while len([l for l in out.lines() if l.startswith("bestmove")]) < 2 and time.time() < end:
        time.sleep(0.01)
    assert len([l for l in out.lines() if l.startswith("bestmove")]) == 2
    assert len(loads) == 1
    f.close()


def test_v4_a_timed_cold_go_with_no_stop_still_plays_its_move():
    e, out, loads = slow_engine(0.5)
    f = Feed(e)
    f.send("setoption name SimulateTime value true")
    f.send("position startpos")
    t0 = time.perf_counter()
    f.send("go wtime 60000 btime 60000")
    line = out.wait_for("bestmove", timeout=10)
    assert time.perf_counter() - t0 >= 0.5       # it waited for the load, it did not give up
    assert line.split()[1] in {"e2e4", "d2d4", "c2c4", "g1f3"}
    assert e.game is not None
    f.close()


def test_v4_quit_during_the_load_waits_for_it_and_closes_what_it_started():
    closed = []

    class Closing(FakeGrader):
        def close(self):
            closed.append(True)

    e, out, loads = slow_engine(0.4, Closing({}))
    f = Feed(e)
    f.send("position startpos")
    f.send("go infinite")
    f.send("stop")
    f.close()
    assert closed == [True] and e.grader is None


def test_v4_stop_is_answered_even_when_the_search_is_stuck_and_the_late_answer_is_dropped(monkeypatch):
    import moodfish.uci as uci
    monkeypatch.setattr(uci, "STOP_DEADLINE_S", 0.2)
    release = threading.Event()

    class Stuck(FakeGrader):
        def analyse(self, board, limit, multipv=1, root_moves=None):
            release.wait(5)               # work that `stop` (abort) can't interrupt
            return super().analyse(board, limit, multipv, root_moves)

    e, out, _ = engine(Stuck({}))
    f = Feed(e)
    f.send("isready")
    out.wait_for("readyok", timeout=10)   # load blend_book.json before starting the stuck search (its 84 MB json.load holds the GIL)
    f.send("position startpos moves h2h4")
    f.send("go infinite")
    time.sleep(0.2)
    t0 = time.perf_counter()
    f.send("stop")
    line = out.wait_for("bestmove", timeout=1)
    assert time.perf_counter() - t0 < 0.5
    assert chess.Move.from_uci(line.split()[1]) in START.legal_moves
    release.set()                          # the stuck search finishes; its own answer must not be a second bestmove
    f.send("isready")
    out.wait_for("readyok", timeout=5)
    time.sleep(0.2)
    assert len([l for l in out.lines() if l.startswith("bestmove")]) == 1
    f.close()
