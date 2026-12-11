"""Stockfish as a move grader, with searches that `stop` can abort at once."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import threading
from pathlib import Path

import chess
import chess.engine

from moodfish.config import app_dir


def find_stockfish(configured: Path | None = None) -> Path | None:
    """The configured path, else MOODFISH_STOCKFISH, engines/, PATH, or a winget install."""
    if configured:
        return configured if configured.exists() else None
    env = os.environ.get("MOODFISH_STOCKFISH")
    if env and Path(env).exists():
        return Path(env)
    engines = app_dir() / "engines"
    if engines.is_dir():
        found = sorted(engines.rglob("stockfish*.exe" if sys.platform == "win32" else "stockfish*"))
        found = [p for p in found if p.is_file()]
        if found:
            return found[0]
    on_path = shutil.which("stockfish")
    if on_path:
        return Path(on_path)
    if sys.platform == "win32":
        local = os.environ.get("LOCALAPPDATA")
        if local:
            packages = Path(local) / "Microsoft" / "WinGet" / "Packages"
            if packages.is_dir():
                for pkg in sorted(packages.glob("Stockfish.Stockfish*")):
                    found = sorted(pkg.rglob("stockfish*.exe"))
                    if found:
                        return found[0]
    return None


def _popen(path: str) -> chess.engine.SimpleEngine:
    popen_args = {}
    if sys.platform == "win32":
        # Otherwise Windows opens a console window for Stockfish (BUILD_BRIEF section 9).
        popen_args["creationflags"] = subprocess.CREATE_NO_WINDOW
    return chess.engine.SimpleEngine.popen_uci(path, timeout=30, **popen_args)


class Grader:
    """Wraps Stockfish. `abort()` may be called from another thread.

    Shallow "glance" searches run in a second, tiny Stockfish whose hash is cleared
    before each glance: in the main process the hash already holds the deep search,
    so a depth-1 search there would see everything the deep one saw.
    """

    def __init__(self, path: Path | str, threads: int = 1, hash_mb: int = 64):
        self.path = str(path)
        self.engine = _popen(self.path)
        self.glancer = None
        try:
            self.configure(threads, hash_mb)
            self.glancer = _popen(self.path)
            self.glancer.configure({"Threads": 1, "Hash": 1})
        except BaseException:   # R8: never leave a Stockfish running behind a failed start
            self.close()
            raise
        self._game = None
        self._lock = threading.Lock()
        self._current: chess.engine.SimpleAnalysisResult | None = None
        self._aborted = threading.Event()

    def configure(self, threads: int, hash_mb: int) -> None:
        self.threads, self.hash_mb = threads, hash_mb
        self.engine.configure({"Threads": threads, "Hash": hash_mb})

    @property
    def aborted(self) -> bool:
        return self._aborted.is_set()

    def reset_abort(self) -> None:
        self._aborted.clear()

    def abort(self) -> None:
        self._aborted.set()
        with self._lock:
            current = self._current
        if current is not None:
            current.stop()

    def new_game(self) -> None:
        # python-chess sends ucinewgame when the `game` key changes.
        self._game = object()

    def analyse(
        self,
        board: chess.Board,
        limit: chess.engine.Limit,
        multipv: int = 1,
        root_moves: list[chess.Move] | None = None,
    ) -> list[dict]:
        """Return Stockfish's info dicts (best first). After an abort, searches are depth 1."""
        return self._analyse(self.engine, board, limit, multipv, root_moves, self._game)

    def glance(self, board: chess.Board, depth: int, multipv: int) -> list[dict]:
        """A shallow search with no memory of earlier searches."""
        self.glancer.configure({"Clear Hash": None})
        return self._analyse(self.glancer, board, chess.engine.Limit(depth=depth), multipv, None, None)

    def _analyse(self, engine, board, limit, multipv, root_moves, game) -> list[dict]:
        if self._aborted.is_set():
            limit = chess.engine.Limit(depth=1)
        with self._lock:
            self._current = engine.analysis(
                board, limit, multipv=multipv, root_moves=root_moves, game=game)
            if self._aborted.is_set():
                self._current.stop()
            current = self._current
        try:
            current.wait()
            infos = [dict(i) for i in current.multipv if i.get("pv") and "score" in i]
        finally:
            with self._lock:
                self._current = None
        if not infos and limit.depth != 1:
            # Stopped before Stockfish reported anything: a depth-1 search takes milliseconds.
            return self._analyse(engine, board, chess.engine.Limit(depth=1), multipv, root_moves, game)
        return infos

    def close(self) -> None:
        for engine in (self.engine, self.glancer):
            if engine is None:
                continue
            try:
                engine.quit()
            except Exception:
                try:
                    engine.close()
                except Exception:
                    pass
