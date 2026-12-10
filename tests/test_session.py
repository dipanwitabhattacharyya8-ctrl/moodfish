"""Sessions (Addendum A16 as settled in D1 and D2), driven by a fake clock."""

from __future__ import annotations

import json
import random
import sys
from pathlib import Path

import pytest

from conftest import REPO
from moodfish.config import load_config
from moodfish.seeding import master_seed
from moodfish.session import SessionManager, default_state_path, draw_session_length, session_slip_multiplier

CFG = load_config(REPO / "config.toml", required=True)["session"]
MASTER = master_seed(5)[0]


class Clock:
    def __init__(self):
        self.now = 1_000_000.0

    def __call__(self):
        return self.now

    def minutes(self, m):
        self.now += m * 60


@pytest.fixture
def setup(tmp_path):
    clock = Clock()
    path = tmp_path / "moodfish" / "session.json"

    def start():  # a new manager each time, like a restarted engine: the state lives in the file
        return SessionManager(path, CFG, clock).start_game(MASTER)

    return start, clock, path


def test_first_game_opens_a_session_with_warmup(setup):
    start, _, path = setup
    info = start()
    assert (info.session_index, info.game_in_session, info.new_session) == (1, 1, True)
    assert info.fatigue_cp == 0 and info.warmup_active and info.warmup_cp == CFG["warmup_penalty_cp"]
    assert json.loads(path.read_text())["games"] == 1


def test_games_in_a_session_share_form_and_get_tired(setup):
    start, clock, _ = setup
    a = start()
    clock.minutes(1)
    b = start()
    clock.minutes(1)
    c = start()
    assert a.session_form_elo == b.session_form_elo == c.session_form_elo
    assert (b.game_in_session, c.game_in_session) == (2, 3)
    assert b.fatigue_cp == CFG["fatigue_rate_cp_per_game"]
    assert c.fatigue_cp == 2 * CFG["fatigue_rate_cp_per_game"]
    assert not b.warmup_active and b.warmup_cp == 0 and not b.after_break


def test_a_break_recovers_part_of_the_fatigue(setup):
    start, clock, _ = setup
    for _i in range(4):
        info = start()
        clock.minutes(1)
    before = info.fatigue_cp
    clock.minutes(10)  # 11 minutes since the last activity: a break, not a new session
    rested = start()
    assert rested.after_break and rested.session_index == 1 and rested.game_in_session == 5
    expected = (before + CFG["fatigue_rate_cp_per_game"]) * (1 - CFG["recovery_after_break"])
    assert rested.fatigue_cp == pytest.approx(expected)


def test_a_long_gap_starts_a_new_session(setup):
    start, clock, _ = setup
    a = start()
    clock.minutes(CFG["session_gap_new_minutes"] + 1)
    b = start()
    assert (b.session_index, b.game_in_session, b.fatigue_cp) == (2, 1, 0)
    assert b.new_session and not b.after_break
    assert b.session_form_elo != a.session_form_elo and b.session_seed_hex != a.session_seed_hex


def test_activity_during_a_long_game_is_not_a_gap(setup):
    start, clock, path = setup
    manager = SessionManager(path, CFG, clock)
    manager.start_game(MASTER)
    for _ in range(10):         # a 100-minute game, a move every 10 minutes
        clock.minutes(10)
        manager.touch()
    clock.minutes(2)
    following = start()
    assert following.session_index == 1 and following.game_in_session == 2 and not following.after_break


def test_warmup_fades_over_the_warmup_games(tmp_path):
    cfg = dict(CFG, warmup_games=3, warmup_penalty_cp=30)
    clock = Clock()
    penalties = []
    for _ in range(5):
        penalties.append(SessionManager(tmp_path / "s.json", cfg, clock).start_game(MASTER).warmup_cp)
        clock.minutes(1)
    assert penalties == [pytest.approx(30), pytest.approx(20), pytest.approx(10), 0, 0]


def test_damaged_or_unwritable_state_never_stops_play(tmp_path):
    bad = tmp_path / "session.json"
    bad.write_text("{not json")
    assert SessionManager(bad, CFG, Clock()).start_game(MASTER).session_index == 1
    blocker = tmp_path / "a-file"
    blocker.write_text("x")
    info = SessionManager(blocker / "session.json", CFG, Clock()).start_game(MASTER)  # parent is a file
    assert info.game_in_session == 1


def test_session_form_is_spread_as_configured(tmp_path):
    forms = []
    for i in range(1, 401):
        path = tmp_path / f"{i}.json"
        forms.append(SessionManager(path, CFG, Clock()).start_game(master_seed(i)[0]).session_form_elo)
    mean = sum(forms) / len(forms)
    sd = (sum((f - mean) ** 2 for f in forms) / len(forms)) ** 0.5
    want = CFG["session_form_sd_elo"]  # 100 since L3
    assert abs(mean) < 0.2 * want and 0.8 * want < sd < 1.2 * want


def test_session_length_draws():
    rng = random.Random(1)
    lengths = [draw_session_length(CFG, rng) for _ in range(2000)]
    assert min(lengths) >= 1 and all(isinstance(n, int) for n in lengths)
    assert abs(sum(lengths) / len(lengths) - CFG["session_length_games_mean"]) < 0.3


def test_default_state_path_per_platform(monkeypatch, tmp_path):
    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setenv("APPDATA", str(tmp_path))
    assert default_state_path() == tmp_path / "moodfish" / "session.json"
    monkeypatch.setattr(sys, "platform", "linux")
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "xdg"))
    assert default_state_path() == tmp_path / "xdg" / "moodfish" / "session.json"
    monkeypatch.delenv("XDG_DATA_HOME")
    assert default_state_path() == Path.home() / ".local" / "share" / "moodfish" / "session.json"


def test_no_state_carries_over_from_one_sitting_to_the_next(tmp_path):
    """E4: a new session depends only on the seed and its number, never on what happened before."""
    def sitting_two(first_sitting):
        clock = Clock()
        path = tmp_path / f"{len(list(tmp_path.iterdir()))}.json"
        first_sitting(lambda: SessionManager(path, CFG, clock).start_game(MASTER), clock)
        clock.minutes(CFG["session_gap_new_minutes"] + 1)
        return SessionManager(path, CFG, clock).start_game(MASTER)

    def short(start, clock):
        start()

    def long_and_tiring(start, clock):
        for _ in range(12):
            start()
            clock.minutes(1)
        clock.minutes(10)           # a break inside the first sitting
        start()

    a, b = sitting_two(short), sitting_two(long_and_tiring)
    assert a == b                                    # form, fatigue, warm-up, seed: all identical
    assert a.session_index == 2 and a.game_in_session == 1 and a.fatigue_cp == 0 and a.warmup_active
    forms = [SessionManager(tmp_path / f"form{i}.json", CFG, Clock()).start_game(master_seed(i)[0]).session_form_elo
             for i in range(1, 600)]
    pairs = list(zip(forms, forms[1:]))
    mx = sum(x for x, _ in pairs) / len(pairs)
    my = sum(y for _, y in pairs) / len(pairs)
    r = sum((x - mx) * (y - my) for x, y in pairs) / (
        (sum((x - mx) ** 2 for x, _ in pairs) * sum((y - my) ** 2 for _, y in pairs)) ** 0.5)
    assert abs(r) < 0.1                              # independent draws from independent seeds


def test_n3_session_slip_multiplier_is_normalised_and_aligned_with_form(tmp_path):
    sd = CFG["session_form_sd_elo"]
    scale = CFG["session_blunder_scale"]
    bad = session_slip_multiplier(-sd, sd, scale)
    good = session_slip_multiplier(+sd, sd, scale)
    assert bad > 1.3 and 0.55 < good < 0.70 and abs((bad / good) - (scale ** 2)) < 1e-9
    mults = [
        SessionManager(tmp_path / f"n3_{i}.json", CFG, Clock()).start_game(master_seed(i)[0]).slip_multiplier
        for i in range(1, 1001)
    ]
    assert abs(sum(mults) / len(mults) - 1.0) < 0.05


def test_n3_clean_game_chance_bounds_hold_regardless_of_session_form():
    from moodfish.mood import Mood
    from moodfish.seeding import game_streams
    from moodfish.session import SessionInfo

    cfg = load_config(REPO / "config.toml", required=True)
    info_good = SessionInfo(session_index=1, game_in_session=1, session_form_elo=250.0,
                            fatigue_cp=0.0, warmup_cp=0.0, warmup_active=False,
                            after_break=False, new_session=True, session_seed_hex="aa", slip_multiplier=0.5)
    info_bad = SessionInfo(session_index=2, game_in_session=1, session_form_elo=-250.0,
                           fatigue_cp=0.0, warmup_cp=0.0, warmup_active=False,
                           after_break=False, new_session=True, session_seed_hex="bb", slip_multiplier=1.8)
    c0 = dict(cfg, blunders=dict(cfg["blunders"], clean_game_chance=0.0, min=2, max=2))
    c1 = dict(cfg, blunders=dict(cfg["blunders"], clean_game_chance=1.0, min=2, max=2))
    m0 = Mood.roll(c0, game_streams(master_seed(1)[0], 1), info_good)
    m1 = Mood.roll(c1, game_streams(master_seed(1)[0], 2), info_bad)
    assert m0.blunder_prob == 1.0 and m0.blunders_total == 2
    assert m1.blunder_prob == 0.0 and m1.blunders_total == 0
