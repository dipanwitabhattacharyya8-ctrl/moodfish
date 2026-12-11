"""Yardstick prep: a 1400 band and side-level bootstrap 95% intervals in tools/lichess_baseline.py."""
from __future__ import annotations

import random

import pytest

import tools.lichess_baseline as lb


def _side(losses: list[int]) -> dict:
    return {"calm": [{"loss": x, "sf_top1": False, "maia_p": 0.1, "maia_top1": False, "engine_only": False} for x in losses],
            "zeitnot": [{"loss": x, "sf_top1": False, "maia_p": 0.1, "maia_top1": False, "engine_only": False} for x in losses[:2]]}


# ------------------------------------------------------------------------------------------- the 1400 band

def test_1400_band_exists_between_beginner_and_default():
    assert lb.BANDS["1400"] == 1400
    aims = list(lb.BANDS.values())
    assert aims == sorted(aims)


def test_1400_band_is_measured_in_both_runs():
    assert "1400" in lb.BASELINE_BANDS and "1400" in lb.QUALITY_BANDS
    assert list(lb.BASELINE_BANDS) == sorted(lb.BASELINE_BANDS, key=lb.BANDS.get)
    assert list(lb.QUALITY_BANDS) == sorted(lb.QUALITY_BANDS, key=lb.BANDS.get)


@pytest.mark.parametrize("me,opp,want", [
    (1400, 1400, ["1400"]),
    (1300, 1450, ["1400"]),
    (1500, 1350, ["1400"]),
    (1299, 1299, []),        # between beginner (<=1200) and 1400 (>=1300)
    (1501, 1501, []),        # between 1400 (<=1500) and default (>=1600)
    (1200, 1200, ["beginner"]),
    (1400, 1601, []),        # opponent too far away
])
def test_1400_band_matching(me, opp, want):
    assert lb.matching_bands(me, opp) == want


def test_the_1400_band_overlaps_no_other_band():
    for elo in range(1000, 1801):
        assert len(lb.matching_bands(elo, elo)) <= 1


def test_aggregate_counts_a_1400_side():
    mt = "1. e4 { [%clk 0:10:00] } e5 { [%clk 0:10:00] } 2. Nf3 { [%clk 0:09:50] } Nc6 { [%clk 0:09:50] }"
    rows = [{"Event": "Rated Rapid game", "Result": "1-0", "WhiteElo": 1410, "BlackElo": 1390,
             "Termination": "Normal", "TimeControl": "600+0", "movetext": mt}]
    agg = lb.aggregate_rows(rows, sample=10, seed=1)
    assert agg["presets"]["1400"]["aim"] == 1400
    assert agg["presets"]["1400"]["sides"] == 2
    assert agg["presets"]["beginner"]["sides"] == 0 and agg["presets"]["default"]["sides"] == 0


# ------------------------------------------------------------------------------------------- side bootstrap

def test_bootstrap_point_estimates_match_the_pooled_moves():
    sides = [[{"loss": 0}, {"loss": 200}], [{"loss": 50}, {"loss": 2000}, {"loss": 150}]]
    bs = lb.side_bootstrap(sides, reps=200, seed=7)
    assert bs["sides"] == 2 and bs["moves"] == 5 and bs["reps"] == 200
    assert bs["loss_150"]["share"] == pytest.approx(3 / 5)
    cap = lb.QUALITY_LOSS_CAP_CP
    assert bs["mean_loss"]["mean"] == pytest.approx((0 + 200 + 50 + cap + 150) / 5)


def test_bootstrap_is_deterministic_for_a_seed_and_moves_with_it():
    rng = random.Random(3)
    sides = [[{"loss": rng.choice([0, 0, 30, 160, 400])} for _ in range(rng.randint(5, 30))] for _ in range(40)]
    a = lb.side_bootstrap(sides, reps=300, seed=11)
    b = lb.side_bootstrap(sides, reps=300, seed=11)
    c = lb.side_bootstrap(sides, reps=300, seed=12)
    assert a == b
    assert a["loss_150"]["ci"] != c["loss_150"]["ci"] or a["mean_loss"]["ci"] != c["mean_loss"]["ci"]


def test_bootstrap_interval_contains_the_estimate_and_is_ordered():
    rng = random.Random(5)
    sides = [[{"loss": rng.choice([0, 10, 80, 170, 600])} for _ in range(20)] for _ in range(60)]
    bs = lb.side_bootstrap(sides, reps=500, seed=1)
    for key, pt in (("loss_150", "share"), ("mean_loss", "mean")):
        lo, hi = bs[key]["ci"]
        assert lo <= bs[key][pt] <= hi and lo < hi


def test_clustered_sides_give_a_wider_interval_than_independent_moves():
    # Same 2000 moves and same 15% share of 150+ losses: spread evenly, or all inside a few sides.
    even = [[{"loss": 200 if i < 3 else 0} for i in range(20)] for _ in range(100)]
    clustered = [[{"loss": 200}] * 20 if s < 15 else [{"loss": 0}] * 20 for s in range(100)]
    e = lb.side_bootstrap(even, reps=1000, seed=2)
    k = lb.side_bootstrap(clustered, reps=1000, seed=2)
    assert e["loss_150"]["share"] == pytest.approx(k["loss_150"]["share"]) == pytest.approx(0.15)
    width = lambda b: b["loss_150"]["ci"][1] - b["loss_150"]["ci"][0]
    assert width(e) == pytest.approx(0.0)          # every resample has exactly 15%
    assert width(k) > 0.08                          # side-to-side spread shows up
    # The move-level Wilson interval (moves treated as independent) is narrower than the side bootstrap.
    lo, hi = lb.summarize_judged_quality([{"calm": c, "zeitnot": []} for c in clustered])["calm"]["loss_150"]["ci"]
    assert hi - lo < width(k)


def test_bootstrap_handles_empty_and_moveless_sides():
    assert lb.side_bootstrap([], reps=50, seed=1) == {"sides": 0, "moves": 0, "reps": 50,
                                                      "loss_150": {"share": None, "ci": None},
                                                      "mean_loss": {"mean": None, "ci": None}}
    bs = lb.side_bootstrap([[], [{"loss": 300}]], reps=50, seed=1)
    assert bs["sides"] == 2 and bs["moves"] == 1
    assert bs["loss_150"]["share"] == 1.0 and bs["loss_150"]["ci"] == [1.0, 1.0]


def test_bootstrap_rejects_too_few_reps():
    with pytest.raises(ValueError):
        lb.side_bootstrap([[{"loss": 0}]], reps=0)


# ------------------------------------------------------------------------------------------- wiring

def test_summarize_judged_quality_carries_side_intervals_for_calm_and_time_trouble():
    results = [_side([0, 0, 200, 40]), _side([500, 10, 0]), _side([0, 0, 0, 0, 160])]
    q = lb.summarize_judged_quality(results)
    for part in ("calm", "zeitnot"):
        sb = q[part]["side_bootstrap"]
        assert sb["sides"] == 3 and sb["reps"] == lb.BOOTSTRAP_REPS
        assert sb["moves"] == q[part]["moves"]
        assert sb["loss_150"]["share"] == pytest.approx(q[part]["loss_150"]["share"])
        assert sb["mean_loss"]["mean"] == pytest.approx(q[part]["mean_loss"]["mean"])
    # Deterministic: the PC re-run and a check here give the same numbers.
    assert lb.summarize_judged_quality(results) == q


def test_markdown_shows_the_side_intervals():
    results = [_side([0, 0, 200, 40]), _side([500, 10, 0]), _side([0, 0, 0, 0, 160])]
    z3 = lb.summarize_judged_quality(results)
    lines: list[str] = []
    lb._append_z3_table_md(lines, "T", [("1400 (1400)", z3, z3["calm"])])
    text = "\n".join(lines)
    assert "Side 95% CI" in text
    head = [ln for ln in lines if ln.startswith("| Band")][0]
    row = [ln for ln in lines if ln.startswith("| 1400")][0]
    assert head.count("|") == row.count("|")


def test_markdown_without_side_intervals_still_renders():
    lines: list[str] = []
    lb._append_z3_table_md(lines, "T", [("old", {"sides": 1}, {"moves": 3})])
    row = [ln for ln in lines if ln.startswith("| old")][0]
    head = [ln for ln in lines if ln.startswith("| Band")][0]
    assert head.count("|") == row.count("|") and "n/a" in row
