"""Tests for the untested play paths C1-C5 in docs/reviews/2026-12-11-coverage-types.md (tests only, no code change)."""

from __future__ import annotations

import copy
import io
import json

import chess
import pytest

from conftest import FakeGrader
from moodfish import uci as uci_mod
from moodfish.config import ConfigError, load_config, validate
from moodfish.timing import load_fit
from moodfish.uci import UciEngine


def _engine(tmp_path, grader_factory):
    out = io.StringIO()
    e = UciEngine(out, grader_factory=grader_factory, maia_factory=lambda cfg: None)
    cfgfile = tmp_path / "c.toml"
    cfgfile.write_text("[book]\nenabled = false\n[maia]\nenabled = false\n[timing]\nfile = ''\n", encoding="utf-8")
    e.handle(f"setoption name ConfigFile value {cfgfile}")
    e.handle(f"setoption name SessionFile value {tmp_path / 's.json'}")
    e.handle("setoption name SimulateTime value true")
    return e, out


def _bestmove(e, out, cmd="go movetime 50"):
    e.handle(cmd)
    e._thread.join(10)
    return [x for x in out.getvalue().splitlines() if x.startswith("bestmove")][-1].split()[1]


# ----- C1: no Stockfish -> a random legal move and an error line ------------------------------
def test_c1_without_stockfish_go_plays_a_legal_move_and_says_why(tmp_path):
    def no_stockfish(cfg):
        raise FileNotFoundError("stockfish not found")
    e, out = _engine(tmp_path, no_stockfish)
    e.handle("isready")
    assert e.grader is None
    e.handle("position startpos moves e2e4")
    move = _bestmove(e, out)
    board = chess.Board()
    board.push_uci("e2e4")
    assert chess.Move.from_uci(move) in board.legal_moves
    lines = out.getvalue().splitlines()
    assert any("stockfish not found" in x for x in lines)
    assert any("no Stockfish available; playing a random legal move" in x for x in lines)
    e.shutdown()


# ----- C2: an exception inside decide -> the first legal move and the exception's name ---------
def test_c2_an_error_in_decide_answers_the_first_legal_move(tmp_path, monkeypatch):
    def broken(*a, **k):
        raise RuntimeError("boom")
    monkeypatch.setattr(uci_mod, "decide", broken)
    e, out = _engine(tmp_path, lambda cfg: FakeGrader({}))
    e.handle("isready")
    e.handle("ucinewgame")
    e.handle("position startpos moves d2d4")
    board = chess.Board()
    board.push_uci("d2d4")
    assert _bestmove(e, out) == next(iter(board.legal_moves)).uci()
    assert any("RuntimeError: boom" in x for x in out.getvalue().splitlines())
    e.shutdown()


# ----- C3: non-numeric BaseElo and Seed are refused and keep the old value ---------------------
def test_c3_non_numeric_baseelo_and_seed_keep_the_old_value(tmp_path):
    e, out = _engine(tmp_path, lambda cfg: FakeGrader({}))
    e.handle("setoption name BaseElo value 1800")
    e.handle("setoption name BaseElo value strong")
    assert e.options["BaseElo"] == 1800
    assert out.getvalue().splitlines()[-1] == "info string error: BaseElo must be a number, got 'strong'"
    e.handle("setoption name Seed value 42")
    e.handle("setoption name Seed value 4.2")
    assert e.options["Seed"] == 42
    assert out.getvalue().splitlines()[-1] == "info string error: Seed must be a number, got '4.2'"


# ----- C4: a band's own fit: side counts from shift/cap entries, end_fraction, cap forms --------
def test_c4_band_overlay_rules(tmp_path):
    cfg = load_config(None)
    cfg["timing"]["file"] = "tt.json"
    data = {
        "measure": "top", "cuts": [0.4, 0.6],
        "think_cap": {"rapid": {"p999_start_share": 0.1}, "classical": {"p999_start_share": 0.12}},
        "bands": {"1500": {
            "aim": 1500, "measure": "entropy", "cells": {"book": {"mu": -5.0, "sigma": 0.5, "n": 999}},
            "class_sides": {"rapid": 500, "classical": 400},
            # blitz has no class_sides: its side count comes from the class_shift entry (100 < 300: skipped)
            "class_shift": {"blitz": {"mu_shift": -0.4, "sides": 100}},
            # bullet's side count comes from the think_cap entry (50 < 300: skipped)
            "think_cap": {"bullet": {"p99_clock_share": 0.2, "sides": 50},
                          "rapid": {"p99_clock_share": 0.25},     # replaces the region's start-share cap
                          "classical": 0.33},                     # a bare number is a clock share
            "end_fraction": {"rapid": 0.3},
        }},
    }
    (tmp_path / "tt.json").write_text(json.dumps(data), encoding="utf-8")
    fit = load_fit(cfg, tmp_path)
    assert fit["band"] == "1500"
    assert fit["measure"] == "entropy"
    assert fit["cells"]["book"] == {"mu": -5.0, "sigma": 0.5}
    assert "blitz" not in fit["class_shift"] and "bullet" not in fit["think_cap"]
    assert fit["think_cap"] == {"rapid": 0.25, "classical": 0.33}
    assert fit.get("think_cap_start", {}) == {}
    assert fit["end_fraction"] == {"rapid": 0.3}
    assert fit["class_sources"] == {"rapid": "lichess:1500", "classical": "lichess:1500"}


def test_c4_band_end_fraction_adds_to_the_region_one(tmp_path):
    cfg = load_config(None)
    cfg["timing"]["file"] = "tt.json"
    data = {"measure": "top", "cuts": [0.4, 0.6], "end_fraction": {"blitz": 0.2},
            "bands": {"1500": {"aim": 1500, "class_sides": {"rapid": 900}, "end_fraction": {"rapid": 0.35},
                               "class_shift": {"rapid": 0.1}}}}
    (tmp_path / "tt.json").write_text(json.dumps(data), encoding="utf-8")
    fit = load_fit(cfg, tmp_path)
    assert fit["end_fraction"] == {"blitz": 0.2, "rapid": 0.35}
    assert fit["class_shift"] == {"rapid": 0.1}


# ----- C5: every config.validate message is reachable ------------------------------------------
def _set(path, value):
    def f(c):
        *keys, last = path.split(".")
        d = c
        for k in keys:
            d = d[k]
        d[last] = value
    return f


CASES = [
    (_set("blunders.clean_game_chance", 1.5), "blunders.clean_game_chance"),
    (_set("blunders.min", -1), "blunders.min must be"),
    (_set("blunders.min_loss_cp", 99999), "blunders.min_loss_cp"),
    (_set("blunders.maia_min_prob", -0.1), "blunders.maia_min_prob"),
    (_set("tilt.veto_extra_cp", -1), "tilt.veto_extra_cp"),
    (_set("tilt.min_moves", 0), "tilt.min_moves"),
    (_set("mate.find_mate_probability", 2), "mate.find_mate_probability"),
    (_set("mate.miss_check_depth", 61), "mate.miss_check_depth"),
    (_set("mate.miss_check_time_s", 0), "mate.miss_check_time_s"),
    (_set("repertoire.white_systems", [0, 1]), "repertoire.white_systems"),
    (_set("repertoire.depth_range", [0, 4]), "repertoire.depth_range"),
    (_set("repertoire.in_book_error_rate", 1.1), "repertoire.in_book_error_rate"),
    (_set("clock.zeitnot_slip_chance", -0.5), "clock.zeitnot_slip_chance"),
    (_set("outcome.resign_chance", 3), "outcome.resign_chance"),
    (_set("outcome.resign_moves", 0), "outcome.resign_win_pct"),
    (_set("outcome.draw_weight", 0), "outcome.draw_win_pct"),
    (_set("blind_spot.game_chance", 1.01), "blind_spot.game_chance"),
    (_set("blind_spot.themes", ["nope"]), "blind_spot.themes"),
    (_set("misclick.max_per_game", -1), "misclick.chance_per_move"),
    (_set("timing.complexity_measure", "median"), "timing.complexity_measure"),
    (_set("timing.max_start_share", 0), "timing.max_clock_share"),
    (_set("selection.candidate_set_size", 0), "selection.candidate_set_size"),
    (_set("maia.threads", 0), "maia.threads"),
    (_set("maia.sample_power", 0), "maia.sample_power"),
    (_set("veto.candidates", 0), "veto.candidates"),
    (_set("consult.consult_rate", 1.5), "consult.consult_rate"),
    (_set("session.recovery_after_break", -1), "session.recovery_after_break"),
    (_set("session.session_gap_break_minutes", 10 ** 9), "session.session_gap_break_minutes"),
    (_set("session.session_blunder_scale", 0), "session.session_blunder_scale"),
    (_set("session.warmup_games", -1), "session values must not be negative"),
    (_set("veto.max_loss_cp.middlegame", {"x": 1}), "veto.max_loss_cp.middlegame must map"),
    (_set("veto.max_loss_cp.middlegame", {}), "veto.max_loss_cp.middlegame must map"),
    (_set("veto.max_loss_cp.endgame", "a lot"), "veto.max_loss_cp.endgame must be a number"),
    (lambda c: c["strength"]["ramp"].pop("endgame"), "strength.ramp is missing endgame"),
]


@pytest.mark.parametrize("change,message", CASES, ids=[m for _, m in CASES])
def test_c5_each_validate_message(change, message):
    c = copy.deepcopy(load_config(None))
    validate(c)   # the defaults are valid
    change(c)
    with pytest.raises(ConfigError) as exc:
        validate(c)
    assert message in str(exc.value)
