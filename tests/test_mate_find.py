"""F1's test: mate-in-2 and mate-in-3 positions, hundreds of trials each, blunders off (real Stockfish)."""

from __future__ import annotations

import pytest

from conftest import REPO, requires_stockfish
from moodfish.config import load_config
from moodfish.maia import MaiaError, sidecar_command
from moodfish.report.matetest import POSITIONS, describe, run_mate_test

pytestmark = requires_stockfish
CFG = load_config(REPO / "config.toml", required=True)
TRIALS = 400


def maia_installed() -> bool:
    try:
        sidecar_command(CFG)
        return True
    except MaiaError:
        return False


@pytest.mark.skipif(not maia_installed(), reason="Maia is not set up (tools/setup_maia.py)")
def test_find_rate_misses_and_safety_with_maia():
    result = run_mate_test(CFG, TRIALS)
    assert result["maia"], "Maia did not start"
    assert result["problems"] == [], describe(result)          # every miss has its source; none lets them mate
    for length, v in result["by_length"].items():
        assert v["trials"] >= 200
        assert abs(v["rate"] - result["expected"]) <= 0.05, describe(result)
    assert any(r["sources"].get("maia_top") for r in result["positions"])


def test_misses_are_safe_without_maia():
    result = run_mate_test(CFG, TRIALS, use_maia=False)
    assert not result["maia"] and result["problems"] == [], describe(result)
    assert any(r["sources"].get("glance") for r in result["positions"])
    for r in result["positions"]:
        assert r["found"] >= TRIALS * (result["expected"] - 0.05)  # blocked misses play the mate, so only a floor
    assert len(POSITIONS) == 4 and {m for m, _ in POSITIONS} == {2, 3}
