"""Addendum U: the think-time cap (U1), the review's timing and findability engines (U2) and the narrator's
retry (U3)."""

from __future__ import annotations

import json
import random

import pytest

from conftest import requires_stockfish
from moodfish.review import judge
from moodfish.review import narrator as nar
from moodfish.review.review import build_review
from moodfish.timing import load_fit, think_cap_share, think_ms_for


# ----- U1 -----------------------------------------------------------------------------------------------

def fit_with_caps(cfg, caps):
    fit = load_fit(cfg, None)
    fit["think_cap"] = caps
    return fit


def test_the_cap_is_the_class_share_and_never_above_max_clock_share(cfg):
    t = cfg["timing"]
    fit = fit_with_caps(cfg, {"rapid-sd": 0.3, "rapid": 0.45, "all": 0.4, "blitz": 0.9})
    assert think_cap_share(t, fit, "rapid", 0) == 0.3            # sudden death first, as for the cells
    assert think_cap_share(t, fit, "rapid", 5000) == 0.45        # with an increment: the class itself
    assert think_cap_share(t, fit, "classical", 0) == 0.4        # no share for the class: all classes
    assert think_cap_share(t, fit, "blitz", 2000) == t["max_clock_share"]   # never above max_clock_share (0.5)
    assert think_cap_share(t, load_fit(cfg, None), "rapid", 0) == t["max_clock_share"]   # no caps in the fit


def test_no_think_goes_over_the_cap_long_thinks_included(cfg):
    c = dict(cfg, timing=dict(cfg["timing"], long_think_probability=1.0))   # every draw from the top decile
    fit = fit_with_caps(c, {"rapid-sd": 0.1})
    clock = 400_000
    thinks = [think_ms_for(c, fit, "middlegame-high", clock, 0, False, random.Random(i), True, "rapid")
              for i in range(500)]
    assert all(t.long_think for t in thinks)
    assert max(t.ms for t in thinks) <= 0.1 * clock + 1
    assert sum(t.ms >= 0.1 * clock - 1 for t in thinks) > 50      # the cap binds often at a 10% cap


def test_the_fit_file_carries_the_cap(cfg, tmp_path):
    data = {"measure": "entropy", "cuts": [1.0, 1.6], "cells": {},
            "think_cap": {"rapid-sd": {"p99_clock_share": 0.31496, "n": 14861}}}
    (tmp_path / "tt.json").write_text(json.dumps(data), encoding="utf-8")
    c = dict(cfg, timing=dict(cfg["timing"], file="tt.json"))
    fit = load_fit(c, tmp_path)
    assert fit["think_cap"] == {"rapid-sd": 0.31496}
    assert think_cap_share(c["timing"], fit, "rapid", 0) == 0.31496


def test_x1_x2_banded_fit_region_fallback_and_p999_start_cap(cfg, tmp_path):
    from moodfish.timing import think_cap_ms
    data = {
        "measure": "entropy",
        "cuts": [1.0, 1.6],
        "cells": {"book": {"mu": -5.5, "sigma": 1.0}, "middlegame-mid": {"mu": -3.2, "sigma": 1.2}},
        "cells_by_class": {
            "classical": {"middlegame-mid": {"mu": -3.0, "sigma": 1.0, "n": 500}},
            "rapid-sd": {"middlegame-mid": {"mu": -3.4, "sigma": 1.1, "n": 500}},
        },
        "class_shift": {"classical": {"mu_shift": -0.1}, "rapid-sd": {"mu_shift": -0.2}},
        "think_cap": {
            "classical": {"p99_clock_share": 0.45, "n": 1000},
            "rapid-sd": {"p99_clock_share": 0.31, "n": 1000},
        },
        "bands": {
            "1100": {
                "aim": 1100,
                "class_sides": {"rapid-sd": 14000, "classical": 87},   # classical < 300 falls back to region!
                "cells": {"middlegame-mid": {"mu": -4.1, "sigma": 1.2}},
                "cells_by_class": {
                    "rapid-sd": {"middlegame-mid": {"mu": -4.2, "sigma": 1.2, "n": 800}},
                    "classical": {"middlegame-mid": {"mu": -9.9, "sigma": 0.1, "n": 500}},
                },
                "class_shift": {"rapid-sd": {"mu_shift": 0.05}, "classical": {"mu_shift": -9.0}},
                "think_cap": {
                    "rapid-sd": {"p999_start_share": 0.17, "n": 5000, "sides": 14000},
                    "classical": {"p999_start_share": 0.99, "n": 5000, "sides": 87},
                },
            },
            "2300": {
                "aim": 2300,
                "class_sides": {"rapid-sd": 1600},
                "cells_by_class": {"rapid-sd": {"middlegame-mid": {"mu": -3.7, "sigma": 1.2, "n": 600}}},
                "class_shift": {"rapid-sd": {"mu_shift": 0.0}},
                "think_cap": {"rapid-sd": {"p999_start_share": 0.24, "n": 2000, "sides": 1600}},
            },
        },
    }
    (tmp_path / "tt.json").write_text(json.dumps(data), encoding="utf-8")
    beg = dict(cfg, maia=dict(cfg["maia"], base_elo=1000), timing=dict(cfg["timing"], file="tt.json", long_think_probability=1.0))
    fit = load_fit(beg, tmp_path)
    assert fit["band"] == "1100"
    assert fit["class_sources"]["rapid-sd"] == "lichess:1100"
    assert fit["class_sources"]["classical"] == "region"
    assert fit["cells_by_class"]["classical"]["middlegame-mid"]["mu"] == -3.0   # ignored <300 band entry, kept region!
    # X2 cap at full clock vs low clock: 0.17 * 600s = 102s vs 0.5 * 100s = 50s
    assert think_cap_ms(beg["timing"], fit, 600_000, 600_000, "rapid", 0) == pytest.approx(102_000)
    assert think_cap_ms(beg["timing"], fit, 100_000, 600_000, "rapid", 0) == pytest.approx(50_000)
    # Classical fell back to region U1 cap (0.45 * clock_ms)
    assert think_cap_ms(beg["timing"], fit, 200_000, 600_000, "classical", 5000) == pytest.approx(90_000)
    # No think exceeds start_ms * 0.17 in rapid-sd
    ts = [think_ms_for(beg, fit, "middlegame-mid", 550_000, 0, False, random.Random(i), True, "rapid", start_ms=600_000)
          for i in range(100)]
    assert max(t.ms for t in ts) <= 102_000 + 1
    # sigma_scale in class_shift tightens per-move variance without touching cells
    data["bands"]["1100"]["class_shift"]["rapid-sd"]["sigma_scale"] = 0.5
    (tmp_path / "tt.json").write_text(json.dumps(data), encoding="utf-8")
    fit_sc = load_fit(beg, tmp_path)
    assert fit_sc["class_sigma_scale"]["rapid-sd"] == pytest.approx(0.5)
    ts_full = [think_ms_for(dict(beg, timing=dict(beg["timing"], long_think_probability=0.0)), fit,
                            "middlegame-mid", 550_000, 0, False, random.Random(i), False, "rapid", start_ms=600_000).ms
               for i in range(200)]
    ts_half = [think_ms_for(dict(beg, timing=dict(beg["timing"], long_think_probability=0.0)), fit_sc,
                            "middlegame-mid", 550_000, 0, False, random.Random(i), False, "rapid", start_ms=600_000).ms
               for i in range(200)]
    import statistics
    assert statistics.pstdev(ts_half) < statistics.pstdev(ts_full) * 0.7


def test_y5_no_think_exceeds_40pct_of_starting_clock_in_any_class(cfg, tmp_path):
    from moodfish.timing import think_cap_ms
    data = {
        "measure": "entropy",
        "cuts": [1.0, 1.6],
        "cells": {"middlegame-mid": {"mu": -1.0, "sigma": 1.2}},
        "cells_by_class": {"classical": {"middlegame-mid": {"mu": -0.5, "sigma": 1.2, "n": 500}}},
        "class_shift": {"classical": {"mu_shift": 0.0}},
        "think_cap": {"classical": {"p99_clock_share": 0.58569, "n": 5000}},
        "bands": {
            "1700": {
                "aim": 1700,
                "class_sides": {"classical": 447},
                "cells_by_class": {"classical": {"middlegame-mid": {"mu": -0.5, "sigma": 1.2, "n": 500}}},
                "class_shift": {"classical": {"mu_shift": 0.0}},
                "think_cap": {"classical": {"p999_start_share": 0.82573, "n": 14308, "sides": 447}},
            },
            "1100": {
                "aim": 1100,
                "class_sides": {"classical": 72},   # < 300 sides -> falls back to region p99_clock_share 0.58569
                "think_cap": {"classical": {"p999_start_share": 0.90, "n": 500, "sides": 72}},
            },
        },
    }
    (tmp_path / "tt.json").write_text(json.dumps(data), encoding="utf-8")
    start_ms = 5_400_000   # 90+30 classical
    cap_40 = 0.40 * start_ms

    # 1700 classical (fitted 82.6%) capped at 40% of start_ms even when clock_ms >= start_ms
    d_cfg = dict(cfg, maia=dict(cfg["maia"], base_elo=1600), timing=dict(cfg["timing"], file="tt.json", long_think_probability=1.0))
    d_fit = load_fit(d_cfg, tmp_path)
    assert think_cap_ms(d_cfg["timing"], d_fit, start_ms, start_ms, "classical", 30_000) == pytest.approx(cap_40)
    assert think_cap_ms(d_cfg["timing"], d_fit, start_ms + 300_000, start_ms, "classical", 30_000) == pytest.approx(cap_40)
    thinks = [think_ms_for(d_cfg, d_fit, "middlegame-mid", start_ms, 30_000, False, random.Random(i), True, "classical", start_ms=start_ms)
              for i in range(200)]
    assert max(t.ms for t in thinks) <= cap_40 + 1

    # 1100 classical (region fallback p99_clock_share=0.58569) also capped at 40% of start_ms
    b_cfg = dict(cfg, maia=dict(cfg["maia"], base_elo=1000), timing=dict(cfg["timing"], file="tt.json"))
    b_fit = load_fit(b_cfg, tmp_path)
    assert think_cap_ms(b_cfg["timing"], b_fit, start_ms, start_ms, "classical", 30_000) == pytest.approx(cap_40)

    # No fit at all also capped at 40% of start_ms (not 50% max_clock_share)
    assert think_cap_ms(cfg["timing"], load_fit(cfg, None), 600_000, 600_000, "rapid", 0) == pytest.approx(240_000)


# ----- U2 -----------------------------------------------------------------------------------------------

def test_findability_engines_follow_the_main_search_and_free_memory(monkeypatch):
    monkeypatch.setattr(judge.os, "cpu_count", lambda: 16)
    monkeypatch.setattr(judge, "free_commit_mb", lambda: 100_000)
    assert judge.default_workers() == 16 and judge.default_workers(64) == 16
    monkeypatch.setattr(judge, "free_commit_mb", lambda: 2_820)    # room for 5 engines at 32 MB, 5 at 64 MB
    assert judge.default_workers() == 5 and judge.default_workers(64) == 5
    monkeypatch.setattr(judge, "free_commit_mb", lambda: 2_500)
    assert judge.default_workers() == 5 and judge.default_workers(64) == 4   # the bigger hash costs memory


class StubMaia:
    def probabilities(self, board, self_elo, oppo_elo):
        moves = list(board.legal_moves)
        return {m: 1 / len(moves) for m in moves}


PGN = """[White "Moodfish (Default: about 1700)"]
[Black "Visitor"]
[Result "0-1"]
[TimeControl "60+0"]

1. f3 { [%clk 0:00:59] } e5 { [%clk 0:00:58] } 2. g4 { [%clk 0:00:58.6] } Qh4# { [%clk 0:00:57] } 0-1
"""


@requires_stockfish
def test_the_review_records_its_timing_split_and_findability_depth(monkeypatch):
    from conftest import stockfish_path
    seen = {}
    real = judge.analyse_moves

    def spy(stockfish, jobs, depth=20, workers=4, hash_mb=16):
        seen.update(depth=depth, workers=workers, hash_mb=hash_mb)
        return real(stockfish, jobs, depth=depth, workers=workers, hash_mb=hash_mb)

    import moodfish.review.review as rr
    monkeypatch.setattr(rr, "analyse_moves", spy)
    rv = build_review(PGN, str(stockfish_path()), maia=StubMaia(), openings={}, depth=10, workers=3, find_depth=8)
    assert set(rv["timing"]) >= {"search_s", "maia_s", "findability_search_s", "total_s"}
    assert rv["findability_depth"] == 8 and seen["depth"] == 8 and seen["hash_mb"] == 64
    jobs = sum(len(v) for v in rv["key_moments"].values())
    assert seen["workers"] == min(3, jobs)   # as many engines as the main search (3), but no more than the jobs


# ----- U3 -----------------------------------------------------------------------------------------------

class FakeNarrator(nar.Narrator):
    def __init__(self, replies, stats_path=None):
        super().__init__({"url": "http://127.0.0.1:9/", "model": "fake"}, stats_path=stats_path)
        self.replies = list(replies)
        self.sent = []

    def _chat(self, messages):
        self.sent.append(messages)
        return self.replies.pop(0)


def moment():
    return {"class": "mistake", "pattern": None, "find": None, "clock_text": None,
            "facts": {"player": "Visitor", "move_label": "13... Qf6", "san": "Qf6", "win_before": 20, "win_after": 4,
                      "drop": 16, "best": "Nxe5", "best_line": "", "after_line": ""}}


def test_a_failed_narration_is_retried_once_with_the_exact_failure():
    n = FakeNarrator(["{player} played {move}, which was a mistake.", "{player} played {move}, {class_phrase}."])
    m = moment()
    text, template, reason = n.narrate_moment(m)
    assert reason is None and text == "Visitor played 13... Qf6, a mistake."
    retry = n.sent[1][-1]["content"]
    assert "'mistake'" in retry and "{class_phrase}" in retry and "{better}" in retry and "{clock}" not in retry
    assert n.sent[1][-2] == {"role": "assistant", "content": "{player} played {move}, which was a mistake."}
    assert m["narrator_first_fail"].startswith("class outside the placeholders")
    assert n.stats["attempts"] == 1 and n.stats["first_try_failures"] == 1 and n.stats["failures"] == 0
    assert n.stats["retries_passed"] == 1


def test_a_placeholder_not_given_is_named_in_the_retry():
    n = FakeNarrator(["{move} by {player}. {clock}", "{move} by {player}. {clock}"])
    text, template, reason = n.narrate_moment(moment())
    assert text is None and reason == "placeholder not given: clock"
    assert "{clock}, which you were not given" in n.sent[1][-1]["content"]
    assert n.stats["attempts"] == 1 and n.stats["failures"] == 1 and n.stats["first_try_failures"] == 1


def test_only_double_failures_count_toward_the_5_percent():
    replies = []
    for i in range(100):
        replies += (["{move} was a blunder.", "{move} was a blunder."] if i < 4 else
                    ["{move} was a blunder.", "{player} played {move}."] if i < 50 else ["{player} played {move}."])
    n = FakeNarrator(replies)
    for _ in range(100):
        n.narrate_moment(moment())
    assert n.stats["attempts"] == 100 and n.stats["first_try_failures"] == 50 and n.stats["failures"] == 4
    assert n.switched_off() is None                                # 4% of 100: still on


def test_counts_from_before_u3_start_again(tmp_path):
    p = tmp_path / "stats.json"
    p.write_text(json.dumps({"attempts": 102, "failures": 16, "errors": 0}), encoding="utf-8")
    n = FakeNarrator([], stats_path=p)
    assert n.stats["attempts"] == 0 and n.stats["failures"] == 0
    assert n.stats["before_U3"] == {"attempts": 102, "failures": 16, "errors": 0}
    n._save()
    again = FakeNarrator([], stats_path=p)
    assert again.stats["rule"] == "U3" and again.stats["before_U3"]["failures"] == 16


@pytest.mark.parametrize("text", ["{player} picked this one: {move}.", "One could forgive {player} for {move}.",
                                  "No one would blame {player} for {move}."])
def test_the_plain_word_one_is_allowed(text):
    assert nar.fact_check(text, {"player", "move"}) is None
    assert nar.fact_check("{player} lost two points with {move}.", {"player", "move"}) is not None
