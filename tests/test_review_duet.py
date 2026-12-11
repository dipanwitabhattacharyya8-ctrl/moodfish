"""Tests added by the 11 Dec 2026 code review: the Maia client (maia.py) against a stand-in sidecar, and a config
path that cannot be read. None needs Stockfish, Maia or a download."""

from __future__ import annotations

import io
import sys
import textwrap
import threading

import chess
import pytest

from moodfish.maia import MaiaClient, MaiaError
from moodfish.uci import UciEngine

FAKE_SIDECAR = textwrap.dedent('''
    import json, sys, time
    mode = sys.argv[1]
    out = sys.stdout
    def send(m):
        out.write(json.dumps(m) + "\\n"); out.flush()
    if mode == "error":
        send({"event": "error", "error": "no model file"}); sys.exit(1)
    if mode == "die":
        sys.stderr.write("boom at start\\n"); sys.stderr.flush(); sys.exit(3)
    send({"event": "ready", "model": "fake"})
    for line in sys.stdin:
        req = json.loads(line)
        if req.get("quit"):
            if mode == "stubborn":
                time.sleep(60)
            break
        if mode in ("slow", "stubborn"):
            time.sleep(60)
        if mode == "bad":
            send({"id": req["id"], "error": "ValueError: bad fen"}); continue
        send({"id": req["id"] - 1, "probs": {"a2a3": 1.0}})          # a late answer to an earlier question is skipped
        send({"id": req["id"], "probs": {"e7e5": 0.75, "c7c5": 0.25}, "echo": req})
''')


@pytest.fixture
def sidecar(tmp_path):
    path = tmp_path / "fake_sidecar.py"
    path.write_text(FAKE_SIDECAR, encoding="utf-8")
    clients = []

    def start(mode: str, **kw) -> MaiaClient:
        c = MaiaClient([sys.executable, "-I", str(path), mode], **kw)
        clients.append(c)
        return c

    yield start
    for c in clients:
        if c.process.poll() is None:
            c.process.kill()
            c.process.wait(5)


def test_maia_answers_and_sends_the_recent_history(sidecar):
    client = sidecar("ok", startup_timeout=20)
    board = chess.Board()
    for uci in ["e2e4"]:
        board.push_uci(uci)
    probs = client.probabilities(board, 1500, 1600)
    assert probs == {chess.Move.from_uci("e7e5"): 0.75, chess.Move.from_uci("c7c5"): 0.25}
    client.close()
    assert client.process.poll() is not None


def test_maia_history_is_the_last_seven_moves_from_the_position_before_them(sidecar, monkeypatch):
    client = sidecar("ok", startup_timeout=20)
    sent = []
    real = client._wait

    def spy(wanted, timeout, abort):
        reply = real(wanted, timeout, abort)
        sent.append(reply["echo"])
        return reply

    monkeypatch.setattr(client, "_wait", spy)
    board = chess.Board()
    moves = ["e2e4", "e7e5", "g1f3", "b8c6", "f1b5", "a7a6", "b5a4", "g8f6", "e1g1"]
    for uci in moves:
        board.push_uci(uci)
    client.probabilities(board, 1100, 1200)
    req = sent[0]
    assert req["moves"] == moves[-7:]
    start = chess.Board()
    for uci in moves[:2]:
        start.push_uci(uci)
    assert req["fen"] == start.fen() and (req["self_elo"], req["oppo_elo"]) == (1100, 1200)
    client.close()


def test_a_sidecar_that_reports_an_error_at_start_raises_and_is_closed(sidecar):
    with pytest.raises(MaiaError, match="no model file"):
        sidecar("error", startup_timeout=20)


def test_a_sidecar_that_dies_at_start_raises_with_its_last_words(sidecar):
    with pytest.raises(MaiaError, match="stopped.*boom at start"):
        sidecar("die", startup_timeout=20)


def test_an_error_answer_raises(sidecar):
    client = sidecar("bad", startup_timeout=20)
    with pytest.raises(MaiaError, match="bad fen"):
        client.probabilities(chess.Board(), 1500, 1500)
    client.close()


def test_a_slow_answer_times_out(sidecar):
    client = sidecar("slow", startup_timeout=20, move_timeout=0.3)
    with pytest.raises(MaiaError, match="no answer"):
        client.probabilities(chess.Board(), 1500, 1500)
    client.close()
    assert client.process.poll() is not None


def test_abort_returns_none_at_once(sidecar):
    client = sidecar("slow", startup_timeout=20, move_timeout=30)
    abort = threading.Event()
    abort.set()
    assert client.probabilities(chess.Board(), 1500, 1500, abort=abort) is None
    client.close()


def test_close_kills_and_reaps_a_sidecar_that_ignores_quit(sidecar):
    client = sidecar("stubborn", startup_timeout=20)
    client.close()
    # The process must be gone and reaped when close() returns, so no handle or zombie is left behind.
    assert client.process.returncode is not None


def test_a_config_path_that_cannot_be_read_is_reported_not_fatal(tmp_path):
    folder = tmp_path / "a_folder.toml"
    folder.mkdir()
    out = io.StringIO()
    engine = UciEngine(out=out, grader_factory=lambda cfg: None, maia_factory=lambda cfg: None)
    engine.handle(f"setoption name ConfigFile value {folder}")
    assert engine.handle("isready") is True
    lines = out.getvalue().splitlines()
    assert lines[-1] == "readyok"
    assert any(line.startswith("info string error:") and "a_folder.toml" in line for line in lines)


def test_a_style_file_that_cannot_be_read_is_reported_not_fatal(tmp_path):
    (tmp_path / "style_folder").mkdir()
    cfg = tmp_path / "config.toml"
    cfg.write_text('[style]\nfile = "style_folder"\n', encoding="utf-8")
    out = io.StringIO()
    engine = UciEngine(out=out, grader_factory=lambda cfg: None, maia_factory=lambda cfg: None)
    engine.handle(f"setoption name ConfigFile value {cfg}")
    assert engine.handle("isready") is True
    lines = out.getvalue().splitlines()
    assert lines[-1] == "readyok"
    assert any(line.startswith("info string error:") and "style_folder" in line for line in lines)
