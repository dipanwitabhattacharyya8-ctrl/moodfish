"""Engine-side client for the Maia sidecar."""

from __future__ import annotations

import json
import os
import queue
import subprocess
import sys
import threading
import time
from collections import deque
from pathlib import Path

import chess

from moodfish.config import resolve_path

SIDECAR = Path(__file__).resolve().parent / "maia_sidecar.py"
HISTORY_MOVES = 7  # Maia-3 sees the current position and up to seven before it


class MaiaError(Exception):
    pass


class MaiaClient:
    """One sidecar process. Not thread-safe: one search asks at a time."""

    def __init__(self, command: list[str], startup_timeout: float = 60.0, move_timeout: float = 10.0):
        self.move_timeout = move_timeout
        kwargs = {}
        if sys.platform == "win32":
            kwargs["creationflags"] = subprocess.CREATE_NO_WINDOW  # no console window (section 9)
        try:
            self.process = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                            stderr=subprocess.PIPE, text=True, encoding="utf-8", errors="replace", bufsize=1, **kwargs)
        except OSError as e:
            raise MaiaError(f"cannot start the Maia sidecar: {e}") from None
        self._replies: queue.Queue = queue.Queue()
        self._stderr: deque[str] = deque(maxlen=20)
        self._next_id = 0
        threading.Thread(target=self._read_stdout, daemon=True).start()
        threading.Thread(target=self._read_stderr, daemon=True).start()
        try:
            self.info = self._wait(lambda m: m.get("event") in ("ready", "error"), startup_timeout, None)
        except MaiaError:
            self.close()
            raise
        if self.info.get("event") != "ready":
            self.close()
            raise MaiaError(self.info.get("error", "the sidecar failed to start"))

    def _read_stdout(self) -> None:
        for line in self.process.stdout:
            try:
                self._replies.put(json.loads(line))
            except ValueError:
                pass
        self._replies.put(None)  # the process is gone

    def _read_stderr(self) -> None:
        for line in self.process.stderr:
            self._stderr.append(line.rstrip())

    def _wait(self, wanted, timeout: float, abort: threading.Event | None):
        end = time.monotonic() + timeout
        while True:
            if abort is not None and abort.is_set():
                return None
            try:
                message = self._replies.get(timeout=0.01)
            except queue.Empty:
                if time.monotonic() > end:
                    raise MaiaError(f"no answer from the Maia sidecar within {timeout:.0f} s") from None
                continue
            if message is None:
                self._replies.put(None)
                tail = " | ".join(list(self._stderr)[-3:])
                raise MaiaError(f"the Maia sidecar stopped{': ' + tail if tail else ''}")
            if wanted(message):
                return message  # anything else is a late answer to an abandoned question

    def probabilities(self, board: chess.Board, self_elo: int, oppo_elo: int,
                      abort: threading.Event | None = None) -> dict[chess.Move, float] | None:
        """How likely a human of `self_elo` is to play each legal move. None if aborted."""
        earlier = board.copy()
        moves = []
        while earlier.move_stack and len(moves) < HISTORY_MOVES:
            moves.append(earlier.pop().uci())
        self._next_id += 1
        request = {"id": self._next_id, "fen": earlier.fen(), "moves": moves[::-1],
                   "self_elo": int(self_elo), "oppo_elo": int(oppo_elo)}
        try:
            self.process.stdin.write(json.dumps(request) + "\n")
            self.process.stdin.flush()
        except (OSError, ValueError) as e:
            raise MaiaError(f"cannot reach the Maia sidecar: {e}") from None
        reply = self._wait(lambda m: m.get("id") == request["id"], self.move_timeout, abort)
        if reply is None:
            return None
        if "error" in reply:
            raise MaiaError(reply["error"])
        return {chess.Move.from_uci(u): p for u, p in reply["probs"].items()}

    def close(self) -> None:
        if self.process.poll() is None:
            try:
                self.process.stdin.write('{"quit": true}\n')
                self.process.stdin.flush()
                self.process.wait(timeout=3)
            except (OSError, ValueError, subprocess.TimeoutExpired):
                self.process.kill()
                try:
                    self.process.wait(timeout=5)   # reap it, so no process handle (Windows) or zombie (Linux) is left
                except subprocess.TimeoutExpired:
                    pass


def sidecar_command(cfg: dict) -> list[str]:
    """The command line for the configured model. Raises MaiaError if something is missing."""
    m = cfg["maia"]
    python = resolve_path(cfg, m["python"])
    if python is not None and not python.exists() and os.name != "nt":
        alternative = python.parent.parent / "bin" / "python"  # the same venv layout on Linux
        python = alternative if alternative.exists() else python
    checkpoint = resolve_path(cfg, m["checkpoint"] or f"models/{m['model']}.pt")
    if python is None or not python.exists():
        raise MaiaError(f"Maia's Python was not found ({python}); run tools/setup_maia.py")
    if checkpoint is None or not checkpoint.exists():
        raise MaiaError(f"Maia model file not found ({checkpoint}); run tools/setup_maia.py")
    return [str(python), "-I", str(SIDECAR), "--checkpoint", str(checkpoint), "--model", m["model"],
            "--device", m["device"], "--threads", str(m["threads"])]


def start_maia(cfg: dict) -> MaiaClient:
    m = cfg["maia"]
    return MaiaClient(sidecar_command(cfg), m["startup_timeout_s"], m["move_timeout_s"])
