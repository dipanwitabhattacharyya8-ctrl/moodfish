"""The UCI front end that the chess GUI talks to."""

from __future__ import annotations

import json
import random
import sys
import threading
import time
from pathlib import Path
from typing import Callable, TextIO

import chess
import chess.engine

from moodfish import __version__, seeding
from moodfish.book import Book
from moodfish.config import ConfigError, default_config_path, load_config, resolve_path
from moodfish.decide import ELO_MAX, ELO_MIN, Clock, Decision, Game, decide, roll_blind_spot
from moodfish.grader import Grader, find_stockfish
from moodfish.maia import MaiaError, start_maia
from moodfish.mood import Mood
from moodfish.repertoire import Repertoire
from moodfish.session import SessionInfo, SessionManager, default_state_path
from moodfish.timeman import GoParams, parse_go, think_time
from moodfish.timing import load_fit

ENGINE_NAME = f"Moodfish {__version__}"

GraderFactory = Callable[[dict], object]

# Addendum A9's per-move labels. decide() fills them in; they are listed here so every row has them.
PENDING_LABELS = ("in_repertoire", "repertoire_system", "book_exit_reason", "novelty_score",
                  "candidate_set_size", "candidate_set", "think_ms", "clock_remaining_ms",
                  "zeitnot_active", "long_think_fired")


def default_maia_factory(cfg: dict):
    """The Maia sidecar, or None when it is switched off. Raises MaiaError if it cannot start."""
    return start_maia(cfg) if cfg["maia"]["enabled"] else None


def default_grader_factory(cfg: dict) -> Grader:
    e = cfg["engine"]
    path = find_stockfish(resolve_path(cfg, e["stockfish_path"]))
    if path is None:
        where = e["stockfish_path"] or "engines/, PATH or a winget install"
        raise FileNotFoundError(f"Stockfish not found ({where}); set [engine] stockfish_path in config.toml")
    return Grader(path, e["threads"], e["hash_mb"])


SEED_MAX = 2147483647   # R62: the Seed option's advertised maximum
STOP_DEADLINE_S = 0.4   # V4: `stop` is answered within this, whatever the search is doing



def _why(exc: Exception) -> str:
    """An error's text; with its type when the text alone says little (R56: KeyError 'positions')."""
    return str(exc) if isinstance(exc, (OSError, ValueError)) else f"{type(exc).__name__}: {exc}"


class UciEngine:
    def __init__(self, out: TextIO | None = None, grader_factory: GraderFactory = default_grader_factory,
                 maia_factory=default_maia_factory):
        self.out = out or sys.stdout
        self._out_lock = threading.Lock()
        self.grader_factory = grader_factory
        self.maia_factory = maia_factory
        self.maia = None
        self._maia_key: tuple | None = None
        self._session_save_warned = False   # R7: the session file could not be saved (reported once)
        self._maia_retry = False   # R4: Maia failed during play; start it again once, at the next new game
        # SimulateTime (P4): in a timed game Moodfish really takes its think time unless this is on (the test report).
        # Player (Q4): the repertoire's player; empty means the config's `repertoire.player`.
        self.options = {"ConfigFile": "", "BaseElo": None, "Seed": 0, "Debug": False, "LogFile": "",
                        "SessionFile": "", "SimulateTime": False, "Player": ""}
        self._master: bytes | None = None           # A15: 32 bytes, fixed per process and Seed value
        self._master_for: int | None = None
        self._seed_mode = "entropy"
        self.session: SessionManager | None = None
        self.session_info: SessionInfo | None = None
        self._pos_key: tuple | None = None          # (start, moves) of the last position command
        self.cfg: dict | None = None
        self._cfg_key: tuple | None = None
        self.grader = None
        self._grader_key: tuple | None = None
        self.book: Book | None = None
        self._book_key: tuple | None = None
        self.repertoire: Repertoire | None = None
        self._rep_key: tuple | None = None
        self.fit: dict | None = None
        self._fit_key: tuple | None = None
        self.board = chess.Board()
        self._bad_position: str | None = None   # R51: set when the last `position` command could not be read
        self.game: Game | None = None
        self.game_index = 0
        self._thread: threading.Thread | None = None
        self._stop = threading.Event()
        # V4: a cold start (the first `go` with no `isready` before it) loads the config, Stockfish, Maia and the book on this
        # worker thread, so `stop` is answered at once; the lock keeps two loads from running together.
        self._init_lock = threading.RLock()
        self._init_worker: threading.Thread | None = None
        # V4: a search that is stuck in work `stop` can't interrupt (the repertoire's pure-Python warm-up takes about 2 s with the
        # blended book) is answered by `stop` itself after STOP_DEADLINE_S with a legal move; the late answer is then dropped.
        self._answer_lock = threading.Lock()
        self._answered: dict[threading.Event, bool] = {}
        self._board_for_stop = chess.Board()

    # ----- output -------------------------------------------------------
    def send(self, line: str) -> None:
        with self._out_lock:
            self.out.write(line + "\n")
            self.out.flush()

    def error(self, msg: str) -> None:
        self.send(f"info string error: {msg}")

    @property
    def debug(self) -> bool:
        return bool(self.options["Debug"] or (self.cfg and self.cfg["output"]["debug"]))

    # ----- setup ----------------------------------------------------------
    def _config_path(self) -> tuple[Path, bool]:
        if self.options["ConfigFile"]:
            return Path(self.options["ConfigFile"]), True
        return default_config_path(), False

    def ensure_ready(self) -> None:
        """Load or reload the config if its file changed; start Stockfish and the book."""
        with self._init_lock:
            self._ensure_ready()

    def _ensure_ready(self) -> None:
        path, required = self._config_path()
        try:
            mtime = path.stat().st_mtime if path.exists() else None
        except OSError:
            mtime = None
        key = (str(path), mtime)
        if self.cfg is None or key != self._cfg_key:
            try:
                self.cfg = load_config(path, required=required)
            except ConfigError as e:
                self.error(str(e))
                if self.cfg is None:
                    self.cfg = load_config(None)
            self._cfg_key = key
        cfg = self.cfg
        e = cfg["engine"]
        gkey = (e["stockfish_path"], cfg["_base_dir"])
        if self.grader is None or gkey != self._grader_key:
            if self.grader is not None:
                self._close_grader()
            try:
                self.grader = self.grader_factory(cfg)
                self._grader_key = gkey
            except Exception as exc:
                self.grader = None
                self.error(str(exc))
        elif hasattr(self.grader, "configure") and (
                getattr(self.grader, "threads", None), getattr(self.grader, "hash_mb", None)) != (
                e["threads"], e["hash_mb"]):
            self.grader.configure(e["threads"], e["hash_mb"])
        m = cfg["maia"]
        mkey = (m["enabled"], m["python"], m["model"], m["checkpoint"], m["device"], m["threads"], cfg["_base_dir"])
        if mkey != self._maia_key:  # a failed start is not retried until the settings change (R4: see _retry_maia)
            self._close_maia()
            self._maia_key = mkey
            try:
                self.maia = self.maia_factory(cfg)
            except MaiaError as exc:
                self.error(f"Maia: {exc} (playing with the stand-in instead)")
        b = cfg["book"]
        bpath = resolve_path(cfg, b["path"]) if b["enabled"] else None
        bkey = (str(bpath), b["max_ply"], b["min_games"])
        if bkey != self._book_key:
            self.book = None
            if bpath is not None:
                try:
                    self.book = Book.load(bpath, b["max_ply"], b["min_games"])
                except Exception as exc:   # R56: a malformed book (KeyError, AttributeError, ...) must not end the engine
                    self.error(f"book: {_why(exc)}")
            self._book_key = bkey
        r = dict(cfg["repertoire"], player=self.player_name())
        rkey = (bkey, r["enabled"], r["player"], tuple(r["white_systems"]), tuple(r["black_defenses"]),
                r["consistent"], tuple(r["depth_range"]), r["novelty_scale"])
        if rkey != self._rep_key:
            self.repertoire = Repertoire(self.book, r) if (self.book is not None and r["enabled"]) else None
            if self.repertoire is not None:
                self.repertoire.warm()
            self._rep_key = rkey
        t = cfg["timing"]
        tpath = resolve_path(cfg, t["file"]) if t["file"] else None
        try:
            tmtime = tpath.stat().st_mtime if tpath is not None and tpath.exists() else None
        except OSError:
            tmtime = None
        fkey = (json.dumps(t, sort_keys=True), str(tpath), tmtime)
        if fkey != self._fit_key:
            try:
                self.fit = load_fit(cfg, Path(cfg["_base_dir"]))
            except Exception as exc:   # R56: wrong value types (TypeError, AttributeError) too
                self.error(f"timing: {_why(exc)} (using the config's think times)")
                self.fit = load_fit(dict(cfg, timing=dict(t, file="")), None)
            self._fit_key = fkey

    def player_name(self) -> str:
        """Q4: the `Player` option names the repertoire's player; without it, the config's."""
        return self.options["Player"].strip() or (self.cfg["repertoire"]["player"] if self.cfg else "moodfish")

    def _master_seed(self) -> bytes:
        seed = int(self.options["Seed"])
        if self._master is None or self._master_for != seed:
            self._master, self._seed_mode = seeding.master_seed(seed)
            self._master_for = seed
        return self._master

    def _session_path(self) -> Path:
        if self.options["SessionFile"]:
            return Path(self.options["SessionFile"])
        configured = resolve_path(self.cfg, self.cfg["session"]["state_file"])
        return configured or default_state_path()

    def _retry_maia(self) -> None:
        """R4: Maia that stopped working during play is started again at the next new game, never mid-game,
        and at most once per game. If that start fails, it is not tried again until the settings change."""
        if self._maia_retry:
            self._maia_retry = False
            self._maia_key = None   # ensure_ready starts it again

    def new_game(self) -> None:
        self._retry_maia()          # a GUI that sends no ucinewgame
        self.ensure_ready()
        self.game_index += 1
        master = self._master_seed()
        streams = seeding.game_streams(master, self.game_index)
        self.session = SessionManager(self._session_path(), self.cfg["session"], on_save_error=self._session_save_failed)
        self.session_info = self.session.start_game(master)
        self.game = Game(Mood.roll(self.cfg, streams, self.session_info), streams)
        self.game.blind_spot = roll_blind_spot(self.cfg, streams["blind_spot"])   # S2
        self._write_manifest(master)
        if self.grader is not None and hasattr(self.grader, "new_game"):
            self.grader.new_game()

    def _session_save_failed(self, exc: OSError) -> None:
        """R7: say once per engine run that the session file cannot be saved; play goes on without it."""
        if not self._session_save_warned:
            self._session_save_warned = True
            self.error(f"cannot save the session file {self._session_path()}: {exc} (fatigue and game counts will not carry over)")

    def _write_manifest(self, master: bytes) -> None:
        """One 'game' record per game: what is needed to replay it (A15) and its session labels (A16)."""
        mood, info = self.game.mood, self.session_info
        record = {
            "event": "game", "time": time.strftime("%Y-%m-%dT%H:%M:%S"), "game": self.game_index,
            "engine": ENGINE_NAME, "seed_mode": self._seed_mode, "seed_option": int(self.options["Seed"]),
            "master_seed": master.hex(), "game_seed": seeding.game_seed(master, self.game_index).hex(),
            "config": str(self._cfg_key[0]) if self._cfg_key else None,
            "maia": self.cfg["maia"]["model"] if self.maia is not None else None,
            "player": self.player_name() if self.repertoire is not None else None,
            "budget": mood.blunders_total, "form_elo": round(mood.form_elo, 1),
            "blind_spot": self.game.blind_spot,
            **info.labels(),
        }
        self._write_log(record)
        if self.debug:
            self.send(f"info string moodfish game {self.game_index}: session {info.session_index} game {info.game_in_session}, "
                      f"form {mood.form_elo:+.0f} Elo, fatigue {info.fatigue_cp:.0f} cp, "
                      f"blunders planned {mood.blunders_total}, seed {self._seed_mode}")

    def end_game(self) -> None:
        """The game is over. The next one is only counted (session, fatigue, dice) when a move
        is actually asked for, so a GUI that sends `ucinewgame` twice adds no phantom game."""
        self._retry_maia()          # R4: before the next game's clock starts
        self.ensure_ready()  # picks up config edits
        self.game = None
        self._pos_key = None

    def _close_maia(self) -> None:
        if self.maia is not None and hasattr(self.maia, "close"):
            self.maia.close()
        self.maia = None

    def _human_model(self, stop: threading.Event):
        """What decide() calls for Maia's probabilities; None when there is no Maia."""
        if self.maia is None:
            return None

        def ask(board, self_elo, oppo_elo):
            if self.maia is None:
                return None
            try:
                return self.maia.probabilities(board, self_elo, oppo_elo, abort=stop)
            except MaiaError as exc:
                self.error(f"Maia stopped working: {exc} (playing with the stand-in until the next game)")
                self._close_maia()
                self._maia_retry = True
                return None

        return ask

    def _close_grader(self) -> None:
        if self.grader is not None and hasattr(self.grader, "close"):
            self.grader.close()
        self.grader = None

    # ----- command loop -----------------------------------------------------
    def run(self, stream: TextIO) -> None:
        for line in iter(stream.readline, ""):
            if not self.handle(line):
                break
        self.shutdown()

    def handle(self, line: str) -> bool:
        """Process one command line; False means quit."""
        tokens = line.replace("﻿", "").strip().split()
        if not tokens:
            return True
        cmd, args = tokens[0], tokens[1:]
        if cmd == "uci":
            self.cmd_uci()
        elif cmd == "isready":
            self._wait_init()               # a cold start's load is part of being ready
            if not self.thinking:
                self.ensure_ready()
            self.send("readyok")
        elif cmd == "setoption":
            self.cmd_setoption(args)
        elif cmd == "ucinewgame":
            self.stop_search()
            self.end_game()
        elif cmd == "position":
            self.stop_search()
            self.cmd_position(args)
        elif cmd == "go":
            self.cmd_go(args)
        elif cmd == "stop":
            self.stop_search()
        elif cmd == "quit":
            return False
        elif cmd in ("debug", "ponderhit", "register"):
            if cmd == "ponderhit":
                self.stop_search()
        else:
            self.send(f"info string unknown command: {cmd}")
        return True

    def shutdown(self) -> None:
        self.stop_search()
        self._wait_init(timeout=30)
        self._close_grader()
        self._close_maia()

    def cmd_uci(self) -> None:
        self.send(f"id name {ENGINE_NAME}")
        self.send("id author Moodfish contributors")
        self.send("option name ConfigFile type string default <empty>")
        # R52: 0 (the default) means "the config's rating", so a GUI that echoes defaults never overrides a preset.
        self.send(f"option name BaseElo type spin default 0 min 0 max {ELO_MAX}")
        self.send(f"option name Seed type spin default 0 min 0 max {SEED_MAX}")
        self.send("option name Debug type check default false")
        self.send("option name LogFile type string default <empty>")
        self.send("option name SessionFile type string default <empty>")
        self.send("option name SimulateTime type check default false")
        self.send("option name Player type string default <empty>")
        self.send("uciok")

    def cmd_setoption(self, args: list[str]) -> None:
        if not args or args[0] != "name":
            return
        if "value" in args:
            i = args.index("value")
            name, value = " ".join(args[1:i]), " ".join(args[i + 1:])
        else:
            name, value = " ".join(args[1:]), ""
        key = next((k for k in self.options if k.lower() == name.lower()), None)
        if key is None:
            self.send(f"info string unknown option: {name}")
            return
        if value == "<empty>":
            value = ""
        if key == "BaseElo":
            try:
                elo = int(value)
                self.options[key] = None if elo <= 0 else min(ELO_MAX, max(ELO_MIN, elo))
            except ValueError:
                self.error(f"BaseElo must be a number, got {value!r}")
        elif key == "Seed":
            try:
                self.options[key] = min(SEED_MAX, max(0, int(value)))
            except ValueError:
                self.error(f"Seed must be a number, got {value!r}")
        elif key in ("Debug", "SimulateTime"):
            self.options[key] = value.lower() == "true"
        else:
            self.options[key] = value
        if key == "ConfigFile":
            self.cfg = None  # reload on next isready / ucinewgame / go

    def cmd_position(self, args: list[str]) -> None:
        try:
            if not args:
                raise ValueError("empty position command")
            if args[0] == "startpos":
                board, rest, start = chess.Board(), args[1:], "startpos"
            elif args[0] == "fen":
                end = args.index("moves") if "moves" in args else len(args)
                board, rest = chess.Board(" ".join(args[1:end])), args[end:]
                start = board.fen()
            else:
                raise ValueError(f"bad position command: {' '.join(args)}")
            moves = rest[1:] if rest and rest[0] == "moves" else []
            for uci in moves:
                board.push_uci(uci)
        except ValueError as e:
            self.error(str(e))
            self._bad_position = str(e)   # R51: `go` must not search the previous position
            return
        self._bad_position = None
        key = (start, tuple(moves))
        # D2: a position that doesn't continue the previous one is a new game (never a time gap).
        if self.game is not None and not self._continues(self._pos_key, self.board, key, board):
            self.game = None
        self._pos_key = key
        self.board = board

    @staticmethod
    def _continues(prev_key: tuple | None, prev: chess.Board, key: tuple, board: chess.Board) -> bool:
        if prev_key is None:
            return True
        if prev_key[0] == key[0]:
            a, b = prev_key[1], key[1]
            if not b and a:
                return False  # back to the start position: a new game, not a takeback
            return a[:len(b)] == b or b[:len(a)] == a  # same game, or a takeback
        # Some GUIs send only the current position as a FEN. It continues the game if it can be
        # reached from the previous position in at most two moves.
        return _reachable(prev, board, 2)

    # ----- searching ----------------------------------------------------------
    @property
    def thinking(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    def cmd_go(self, args: list[str]) -> None:
        self.stop_search()
        if self._bad_position is not None:   # R51: the GUI's position is unknown, so no move can be trusted
            self.error(f"no valid position ({self._bad_position}); answering 0000")
            self.send("bestmove 0000")
            return
        params = parse_go(args)
        if self.cfg is None or self.grader is None or self.game is None:
            self._start_init()   # V4: the load runs on a worker; the search thread waits for it, and `stop` can cut the wait short
        elif self.session is not None:
            self.session.touch()  # a long game must never look like a gap between games
        self._stop = threading.Event()
        if self.grader is not None and hasattr(self.grader, "reset_abort"):
            self.grader.reset_abort()
        self._thread = threading.Thread(
            target=self._search, args=(self.board.copy(), params, self._stop), daemon=True)
        self._board_for_stop = self.board.copy()
        self._thread.start()

    def _start_init(self) -> None:
        if self._init_worker is not None and self._init_worker.is_alive():
            return
        self._init_worker = threading.Thread(target=self._init_for_go, daemon=True)
        self._init_worker.start()

    def _init_for_go(self) -> None:
        try:
            with self._init_lock:
                if self.cfg is None or self.grader is None:
                    self._ensure_ready()
                if self.game is None:
                    self.new_game()   # GUI sent position/go without ucinewgame
                if self.session is not None:
                    self.session.touch()
        except Exception as exc:
            self.error(f"start-up: {type(exc).__name__}: {exc}")

    def _wait_init(self, timeout: float | None = None) -> None:
        worker = self._init_worker
        if worker is not None and worker.is_alive():
            worker.join(timeout)

    def _await_init(self, stop: threading.Event) -> bool:
        """Wait for a cold start's load; False if `stop` came first (the load carries on in the background)."""
        worker = self._init_worker
        while worker is not None and worker.is_alive():
            if stop.is_set():
                return False
            worker.join(0.02)
        if stop.is_set():
            return False
        if self.grader is not None and hasattr(self.grader, "reset_abort"):
            self.grader.reset_abort()
            if stop.is_set() and hasattr(self.grader, "abort"):   # `stop` landed between the two lines
                self.grader.abort()
        return True

    def stop_search(self) -> None:
        if not self.thinking:
            return
        stop, thread, board = self._stop, self._thread, self._board_for_stop
        stop.set()
        if self.grader is not None and hasattr(self.grader, "abort"):
            self.grader.abort()
        thread.join(STOP_DEADLINE_S)
        if thread.is_alive():
            legal = list(board.legal_moves)
            self._reply(stop, f"bestmove {legal[0].uci() if legal else '0000'}")
            self.error("stop: the search was busy; answered with a legal move")
            thread.join()

    def _reply(self, token: threading.Event, *lines: str) -> None:
        """Send a search's answer lines unless `stop` already answered for it (one bestmove per go)."""
        with self._answer_lock:
            if self._answered.get(token):
                return
            if any(l.startswith("bestmove") for l in lines):
                self._answered[token] = True
                if len(self._answered) > 8:
                    self._answered.pop(next(iter(self._answered)))
            for line in lines:
                self.send(line)

    def _search(self, board: chess.Board, params: GoParams, stop: threading.Event) -> None:
        move = None
        resign = False
        try:
            if board.is_game_over(claim_draw=False) or not any(board.legal_moves):
                self._reply(stop, "bestmove 0000")
                return
            if not self._await_init(stop):   # V4: `stop` before the cold start finished; any legal move will do
                legal = list(board.legal_moves)
                self._reply(stop, f"bestmove {legal[0].uci()}")
                return
            if self.grader is None:
                self.error("no Stockfish available; playing a random legal move")
                move = random.choice(list(board.legal_moves))
            else:
                cfg = self.cfg
                tt = think_time(params, board.turn, cfg["engine"]["move_overhead_ms"])
                started = time.perf_counter()
                clock = self._clock(params, board.turn)
                d = decide(board, self.game, cfg, self.grader, self.book,
                           base_elo=self.options["BaseElo"], think_time=tt,
                           go_depth=params.depth, go_nodes=params.nodes, maia=self._human_model(stop),
                           repertoire=self.repertoire, clock=clock, fit=self.fit if clock else None)
                move = d.move
                resign = bool(d.details.get("resign"))
                # P4: in a real timed game the move is sent only when the think time is up (`stop` sends it at once).
                want = d.details.get("think_ms")
                if want and not self.options["SimulateTime"] and not (params.infinite or params.ponder):
                    stop.wait(max(0.0, want / 1000 - (time.perf_counter() - started) - cfg["engine"]["move_overhead_ms"] / 1000))
                self._report(board, d, time.perf_counter() - started)
        except Exception as e:  # never leave the GUI without a bestmove
            self.error(f"{type(e).__name__}: {e}")
            if move is None:
                legal = list(board.legal_moves)
                move = legal[0] if legal else None
        if params.infinite or params.ponder:
            stop.wait()
        lines = ["info string resign"] if resign else []   # S1: UCI has no resign command; a GUI that doesn't know it just plays on
        self._reply(stop, *lines, f"bestmove {move.uci() if move else '0000'}")

    @staticmethod
    def _clock(params: GoParams, turn: chess.Color) -> Clock | None:
        """Our clock from `go wtime/btime winc/binc` (A3), or None when the GUI gave no clock."""
        remaining = params.wtime if turn == chess.WHITE else params.btime
        if remaining is None or params.infinite:
            return None
        return Clock(float(max(0, remaining)), float(params.winc if turn == chess.WHITE else params.binc))

    def _report(self, board: chess.Board, d: Decision, seconds: float) -> None:
        c = d.candidate
        if c is not None:
            score = f"mate {c.score.mate()}" if c.score.is_mate() else f"cp {c.score.score()}"
            pv = " ".join(m.uci() for m in c.pv) or d.move.uci()
            self.send(f"info depth {max(1, c.depth)} score {score} time {int(seconds * 1000)} pv {pv}")
        if self.debug:
            extra = f" elo {d.elo:.0f} window {d.window:.0f}" if d.elo is not None else ""
            self.send(f"info string moodfish {d.kind} phase {d.phase}{extra} "
                      f"blunders_left {self.game.mood.blunders_left} tilt {self.game.mood.tilt_left}")
        self._log(board, d)

    def _write_log(self, record: dict) -> None:
        path = self.options["LogFile"] or (self.cfg and self.cfg["output"]["log_file"])
        if not path:
            return
        path = resolve_path(self.cfg, path) if self.cfg else Path(path)
        try:
            with open(path, "a", encoding="utf-8") as f:
                f.write(json.dumps(record) + "\n")
        except OSError as e:
            self.error(f"log: {e}")

    def _log(self, board: chess.Board, d: Decision) -> None:
        info = self.session_info
        record = {
            "time": time.strftime("%Y-%m-%dT%H:%M:%S"),
            "game": self.game_index,
            "session_index": info.session_index if info else None,
            "game_in_session": info.game_in_session if info else None,
            "fen": board.fen(),
            "move": d.move.uci(),
            "kind": d.kind,
            "phase": d.phase,
            "elo": None if d.elo is None else round(d.elo),
            "window": None if d.window is None else round(d.window),
            "score_cp": None if d.candidate is None else d.candidate.cp,
            # This game's dice, on every row, so the test report can compare plan and outcome.
            "budget": self.game.mood.blunders_total,
            "form_elo": round(self.game.mood.form_elo),
            "slip_multiplier": round(info.slip_multiplier, 4) if info else 1.0,
            "blunder_prob": round(self.game.mood.blunder_prob, 4),
            **dict.fromkeys(PENDING_LABELS),
            **d.details,
        }
        self._write_log(record)


def _reachable(prev: chess.Board, target: chess.Board, plies: int) -> bool:
    goal = target.epd()
    board = prev.copy(stack=False)

    def walk(depth: int) -> bool:
        if board.epd() == goal:
            return True
        if depth == 0:
            return False
        for move in list(board.legal_moves):
            board.push(move)
            found = walk(depth - 1)
            board.pop()
            if found:
                return True
        return False

    return walk(plies)


def main() -> None:
    try:
        sys.stdout.reconfigure(line_buffering=True)
    except AttributeError:
        pass
    # V4: a background thread doing pure-Python work (the repertoire's warm-up) makes every other thread wait for the GIL up to this
    # long at each file read or write, which stretched a cold start's load and `isready` to 0.5 s. A short interval keeps the
    # command thread prompt; the cost is a few percent of the background work's speed.
    sys.setswitchinterval(0.0005)
    UciEngine().run(sys.stdin)


if __name__ == "__main__":
    main()
