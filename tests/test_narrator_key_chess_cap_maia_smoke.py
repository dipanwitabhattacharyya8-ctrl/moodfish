"""Item 3 (Dec 11): python-chess capped below 3, the optional [review.narrator] api_key, and a Maia sidecar smoke test."""

from __future__ import annotations

import io
import json
import tomllib

import chess
import pytest

from conftest import REPO
from moodfish.config import load_config
from moodfish.maia import MaiaError, sidecar_command, start_maia
from moodfish.review.narrator import Narrator


# -- python-chess below 3 ----------------------------------------------------------------------------------
def test_pyproject_caps_python_chess_below_3():
    deps = tomllib.loads((REPO / "pyproject.toml").read_text(encoding="utf-8"))["project"]["dependencies"]
    chess_dep = [d for d in deps if d.replace(" ", "").startswith("chess")]
    assert chess_dep and "<3" in chess_dep[0].replace(" ", ""), chess_dep


# -- the narrator's API key --------------------------------------------------------------------------------
class _Reply(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def _capture(monkeypatch):
    seen = []

    def fake_urlopen(req, timeout=None):
        seen.append(req)
        return _Reply(json.dumps({"choices": [{"message": {"content": "ok"}}]}).encode())
    monkeypatch.setattr("moodfish.review.narrator.urllib.request.urlopen", fake_urlopen)
    return seen


def test_narrator_api_key_defaults_to_empty():
    assert load_config(None)["review"]["narrator"]["api_key"] == ""


@pytest.mark.parametrize("key", ["", "   ", None])
def test_narrator_sends_no_authorization_without_a_key(monkeypatch, key):
    seen = _capture(monkeypatch)
    cfg = dict(load_config(None)["review"]["narrator"], api_key=key)
    assert Narrator(cfg)._chat([{"role": "user", "content": "hi"}]) == "ok"
    assert seen[0].get_header("Authorization") is None
    assert seen[0].get_header("Content-type") == "application/json"


def test_narrator_sends_a_bearer_header_with_a_key(monkeypatch):
    seen = _capture(monkeypatch)
    cfg = dict(load_config(None)["review"]["narrator"], api_key="sk-lm-test")
    Narrator(cfg)._chat([{"role": "user", "content": "hi"}])
    assert seen[0].get_header("Authorization") == "Bearer sk-lm-test"


def test_narrator_without_the_key_in_config_still_works(monkeypatch):
    seen = _capture(monkeypatch)
    cfg = {k: v for k, v in load_config(None)["review"]["narrator"].items() if k != "api_key"}
    Narrator(cfg)._chat([{"role": "user", "content": "hi"}])
    assert seen[0].get_header("Authorization") is None


def test_the_key_never_reaches_the_review_record(monkeypatch):
    _capture(monkeypatch)
    n = Narrator(dict(load_config(None)["review"]["narrator"], api_key="sk-lm-secret"))
    assert "sk-lm-secret" not in json.dumps(n.stats)


# -- Maia sidecar smoke test (skips where Maia is not set up) ------------------------------------------------
def _maia_cfg():
    path = REPO / "config.toml"
    return load_config(path if path.exists() else None)


def _maia_ready() -> bool:
    try:
        sidecar_command(_maia_cfg())
        return True
    except MaiaError:
        return False


@pytest.mark.skipif(not _maia_ready(), reason="Maia is not set up (tools/setup_maia.py)")
def test_maia_sidecar_starts_and_answers_one_position():
    client = start_maia(_maia_cfg())
    try:
        board = chess.Board()
        board.push_uci("e2e4")
        probs = client.probabilities(board, 1500, 1500)
        assert probs, "no probabilities"
        assert set(probs) <= set(board.legal_moves)
        assert abs(sum(probs.values()) - 1.0) < 0.05
        assert all(0.0 <= p <= 1.0 for p in probs.values())
    finally:
        client.close()
    assert client.process.poll() is not None, "the sidecar is still running after close()"
