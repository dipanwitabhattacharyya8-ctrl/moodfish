"""Fixes from review round 4 (docs/reviews/2026-12-11-duet-4.md): R51, R52, R56, R58, R62, R63, R64."""

from __future__ import annotations

import io
import json


from conftest import FakeGrader
from moodfish import timing
from moodfish.config import load_config
from moodfish.session import SessionManager
from moodfish.uci import UciEngine


def _engine(tmp_path, grader=None, **opts):
    out = io.StringIO()
    g = grader or FakeGrader({})
    e = UciEngine(out, grader_factory=lambda cfg: g, maia_factory=lambda cfg: None)
    cfgfile = tmp_path / "c.toml"
    cfgfile.write_text("[maia]\nenabled = false\n[timing]\nfile = ''\n", encoding="utf-8")
    e.handle(f"setoption name ConfigFile value {cfgfile}")
    e.handle(f"setoption name SessionFile value {tmp_path / 'session.json'}")
    e.handle("setoption name SimulateTime value true")
    for k, v in opts.items():
        e.handle(f"setoption name {k} value {v}")
    return e, out


def _lines(out):
    return out.getvalue().splitlines()


def _go(e, out, cmd="go movetime 50"):
    before = len([x for x in _lines(out) if x.startswith("bestmove")])
    e.handle(cmd)
    if e._thread is not None:
        e._thread.join(10)
    best = [x for x in _lines(out) if x.startswith("bestmove")]
    assert len(best) == before + 1
    return best[-1]


# ----- R51: a bad `position` must not leave `go` searching the previous position -----------------
def test_r51_go_after_a_bad_position_answers_0000_with_an_error(tmp_path):
    e, out = _engine(tmp_path)
    e.handle("isready")
    e.handle("position startpos moves e2e4")
    e.handle("position startpos moves e2e4 e7e5 zzzz")
    assert _go(e, out) == "bestmove 0000"
    assert any("error" in x and "position" in x for x in _lines(out)[-3:])
    e.handle("position startpos moves e2e4 e7e5")   # a good position clears it
    assert _go(e, out) != "bestmove 0000"
    e.shutdown()


# ----- R52: BaseElo's default means "use the config's rating" -----------------------------------
def test_r52_baseelo_advertises_0_and_0_means_the_preset_rating(tmp_path):
    e, out = _engine(tmp_path)
    e.handle("uci")
    line = next(x for x in _lines(out) if x.startswith("option name BaseElo"))
    assert line == "option name BaseElo type spin default 0 min 0 max 2600"
    e.handle("setoption name BaseElo value 1800")
    assert e.options["BaseElo"] == 1800
    e.handle("setoption name BaseElo value 0")          # a GUI echoing the advertised default
    assert e.options["BaseElo"] is None                 # None = the config's maia.base_elo
    e.handle("setoption name BaseElo value 100")         # below the playable range still clamps up
    assert e.options["BaseElo"] == 600
    e.handle("setoption name BaseElo value 9999")
    assert e.options["BaseElo"] == 2600


# ----- R56: a malformed book or timing file must not end the engine ----------------------------
def test_r56_book_without_positions_is_reported_and_isready_still_answers(tmp_path):
    book = tmp_path / "book.json"
    book.write_text(json.dumps({"format": 1}), encoding="utf-8")
    out = io.StringIO()
    e = UciEngine(out, grader_factory=lambda cfg: FakeGrader({}), maia_factory=lambda cfg: None)
    cfgfile = tmp_path / "c.toml"
    cfgfile.write_text(f"[book]\npath = '{book.as_posix()}'\n[maia]\nenabled = false\n[timing]\nfile = ''\n", encoding="utf-8")
    e.handle(f"setoption name ConfigFile value {cfgfile}")
    e.handle(f"setoption name SessionFile value {tmp_path / 's.json'}")
    e.handle("isready")
    assert _lines(out)[-1] == "readyok"
    assert any("book:" in x for x in _lines(out))
    assert e.book is None


def test_r56_book_that_is_a_json_list_is_reported(tmp_path):
    book = tmp_path / "book.json"
    book.write_text("[1, 2]", encoding="utf-8")
    out = io.StringIO()
    e = UciEngine(out, grader_factory=lambda cfg: FakeGrader({}), maia_factory=lambda cfg: None)
    cfgfile = tmp_path / "c.toml"
    cfgfile.write_text(f"[book]\npath = '{book.as_posix()}'\n[maia]\nenabled = false\n[timing]\nfile = ''\n", encoding="utf-8")
    e.handle(f"setoption name ConfigFile value {cfgfile}")
    e.handle(f"setoption name SessionFile value {tmp_path / 's.json'}")
    e.handle("isready")
    assert _lines(out)[-1] == "readyok" and e.book is None


def test_r56_timing_file_with_wrong_types_falls_back_to_the_config(tmp_path):
    (tmp_path / "tt.json").write_text(json.dumps({"cells": {"book": 3}}), encoding="utf-8")
    out = io.StringIO()
    e = UciEngine(out, grader_factory=lambda cfg: FakeGrader({}), maia_factory=lambda cfg: None)
    cfgfile = tmp_path / "c.toml"
    cfgfile.write_text("[maia]\nenabled = false\n[timing]\nfile = 'tt.json'\n", encoding="utf-8")
    e.handle(f"setoption name ConfigFile value {cfgfile}")
    e.handle(f"setoption name SessionFile value {tmp_path / 's.json'}")
    e.handle("isready")
    assert _lines(out)[-1] == "readyok"
    assert any("timing:" in x for x in _lines(out))
    assert e.fit is not None and e.fit["source"] == "config"


# ----- R58: no "None-sd" key is looked up when the clock has no class -------------------------
def test_r58_no_class_never_reads_a_none_sd_entry():
    cfg = load_config(None)
    t = cfg["timing"]
    assert timing.think_cap_share(t, {"think_cap": {"None-sd": 0.01}}, None, 0) == t["max_clock_share"]
    assert timing.think_cap_ms(t, {"think_cap_start": {"None-sd": 0.01}}, 60000, 60000, None, 0) == \
        timing.think_cap_ms(t, {}, 60000, 60000, None, 0)


# ----- R62: Seed is clamped to the advertised maximum ------------------------------------------
def test_r62_seed_is_clamped_to_the_advertised_max(tmp_path):
    e, _ = _engine(tmp_path)
    e.handle("setoption name Seed value 99999999999")
    assert e.options["Seed"] == 2147483647
    e.handle("setoption name Seed value -5")
    assert e.options["Seed"] == 0


# ----- R63: the timing docstring says forced moves use the book cell ---------------------------
def test_r63_timing_docstring_names_the_forced_move_cell():
    doc = timing.__doc__
    assert "only legal move" in doc and "book" in doc


# ----- R64: a session file with wrong value types counts as missing ----------------------------
def _session(tmp_path, body):
    p = tmp_path / "session.json"
    p.write_text(json.dumps(body), encoding="utf-8")
    cfg = load_config(None)
    return SessionManager(p, cfg["session"], clock=lambda: 1_000_000.0)


GOOD = {"index": 3, "last_activity": 999_990.0, "games": 2, "session_form_elo": 10.0, "fatigue_cp": 4.0,
        "session_seed_hex": "00" * 32}


def test_r64_good_session_file_is_kept(tmp_path):
    info = _session(tmp_path, GOOD).start_game(b"\x01" * 32)
    assert info.session_index == 3 and info.game_in_session == 3


def test_r64_wrong_value_types_start_a_fresh_session(tmp_path):
    for field, bad in (("last_activity", "x"), ("index", "3"), ("games", 1.5), ("session_form_elo", None),
                       ("fatigue_cp", [1]), ("session_seed_hex", 7), ("index", True)):
        info = _session(tmp_path, dict(GOOD, **{field: bad})).start_game(b"\x01" * 32)
        assert info.session_index == 1 and info.game_in_session == 1, field


def test_r64_damaged_session_file_still_lets_the_engine_play(tmp_path):
    e, out = _engine(tmp_path)
    (tmp_path / "session.json").write_text(json.dumps(dict(GOOD, last_activity="x")), encoding="utf-8")
    e.handle("isready")
    e.handle("ucinewgame")
    e.handle("position startpos")
    _go(e, out)
    assert e.game is not None
    assert not any("TypeError" in x for x in _lines(out))
    e.shutdown()
