from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

import chess
import chess.engine
import pytest

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))

# Tests (and the engines they start) must never touch the user's real session file.
os.environ["APPDATA"] = tempfile.mkdtemp(prefix="moodfish-test-appdata-")
os.environ["XDG_DATA_HOME"] = os.environ["APPDATA"]

from moodfish.config import load_config  # noqa: E402
from moodfish.decide import Game  # noqa: E402
from moodfish.grader import find_stockfish  # noqa: E402
from moodfish.mood import Mood  # noqa: E402
from moodfish.seeding import game_streams, master_seed  # noqa: E402


class FakeGrader:
    """Canned scores instead of Stockfish.

    `deep` maps UCI move -> Score for full-depth searches; `glance` maps UCI move
    -> centipawns for shallow searches (depth <= glance_depth). Moves missing from
    `deep` are not reported by the full-depth MultiPV, as with a real engine."""

    def __init__(self, deep: dict[str, chess.engine.Score], glance: dict[str, int] | None = None,
                 glance_depth: int = 2, multipv_only: set[str] | None = None,
                 deeper: dict[str, chess.engine.Score] | None = None, deeper_depth: int = 20):
        self.deep = deep
        self.deeper = deeper or {}            # scores that only a search of `deeper_depth` or more sees (Q2's check)
        self.deeper_depth = deeper_depth
        self.glance_table = glance or {}
        self.glance_depth = glance_depth
        self.multipv_only = multipv_only  # moves the MultiPV search reports (others need root_moves)
        self.aborted = False
        self.calls: list[tuple] = []

    def glance(self, board, depth, multipv):
        return self.analyse(board, chess.engine.Limit(depth=depth), multipv, _glance=True)

    def analyse(self, board, limit, multipv=1, root_moves=None, _glance=False):
        self.calls.append((limit.depth, multipv, tuple(m.uci() for m in root_moves or ())))
        if _glance:
            table = {m: chess.engine.Cp(cp) for m, cp in self.glance_table.items()}
        else:
            table = dict(self.deep)
            if limit.depth and limit.depth >= self.deeper_depth:
                table.update(self.deeper)
            if root_moves:
                wanted = {m.uci() for m in root_moves}
                table = {m: s for m, s in table.items() if m in wanted}
            elif self.multipv_only is not None:
                table = {m: s for m, s in table.items() if m in self.multipv_only}
        rows = sorted(table.items(), key=lambda kv: kv[1].score(mate_score=100_000), reverse=True)
        out = []
        for uci, score in rows[:multipv]:
            move = chess.Move.from_uci(uci)
            assert board.is_legal(move), uci
            out.append({"score": chess.engine.PovScore(score, board.turn), "pv": [move],
                        "depth": limit.depth or 1})
        return out


@pytest.fixture
def cfg():
    c = load_config(REPO / "config.toml", required=True)
    # The unit tests of the selection logic use fixed limits; the rating tables have their own tests.
    c["veto"]["max_loss_cp"] = {"opening": 80, "middlegame": 100, "endgame": 40}
    # Unit tests use the config's hand-set think times, never a fitted file (a frozen copy's config names one).
    c["timing"]["file"] = ""
    return c


def make_game(cfg, seed=1, blunders=0, form=0.0):
    streams = game_streams(master_seed(seed + 1)[0], 1)  # +1: Seed 0 would mean "entropy"
    mood = Mood(form_elo=form, blunders_total=blunders, blunders_left=blunders)
    return Game(mood, streams)


def stockfish_path():
    return find_stockfish(None)


requires_stockfish = pytest.mark.skipif(stockfish_path() is None, reason="Stockfish not installed")
