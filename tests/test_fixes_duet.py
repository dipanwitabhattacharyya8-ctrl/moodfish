"""Tests for the fixes of 11 Dec 2026 (review round 2, branch duet/fixes-1). Each failed before its fix where
Linux can run it. None needs Stockfish, Maia or a download."""

from __future__ import annotations

import time

from moodfish.maia import MaiaError
from moodfish.uci import UciEngine
from conftest import REPO
from moodfish.config import load_config
from test_uci import AnyPositionGrader, Output

CFG_FULL = load_config(REPO / "config.toml", required=True)


# ----------------------------------------------------------------- R4: Maia is retried once, at the next new game

# Endgames, so the opening book never answers instead of Maia.
G1 = "fen 4k3/8/8/8/8/8/4P3/4K3 w - - 0 1"
G1_ON = G1 + " moves e2e4 e8d7"
G2 = "fen 3k4/8/8/8/8/8/3P4/3K4 w - - 0 1"
G2_ON = G2 + " moves d2d4 d8e7"

class FlakyMaia:
    """A stand-in Maia client. `fail_on` lists the calls (1-based, across all clients) that raise MaiaError."""

    calls = 0

    def __init__(self, fail_on: set[int]):
        self.fail_on = fail_on
        self.closed = False

    def probabilities(self, board, self_elo, oppo_elo, abort=None):
        FlakyMaia.calls += 1
        if FlakyMaia.calls in self.fail_on:
            raise MaiaError("no answer in 10 s")
        moves = list(board.legal_moves)
        return {m: 1.0 / len(moves) for m in moves}

    def close(self):
        self.closed = True


def maia_engine(tmp_path, fail_on, start_fails=()):
    """An engine whose Maia factory counts starts; start number n raises MaiaError if n is in `start_fails`."""
    FlakyMaia.calls = 0
    starts = []

    def factory(cfg):
        starts.append(len(starts) + 1)
        if starts[-1] in start_fails:
            raise MaiaError("sidecar did not start")
        return FlakyMaia(fail_on)

    out = Output()
    e = UciEngine(out, grader_factory=lambda cfg: AnyPositionGrader(), maia_factory=factory)
    e.handle(f"setoption name SessionFile value {tmp_path / 'session.json'}")

    def play(position, new_game=False):
        if new_game:
            e.handle("ucinewgame")
            e.handle("isready")
        e.handle(f"position {position}")
        before = sum(l.startswith("bestmove") for l in out.lines())
        e.handle("go depth 1")
        end = time.time() + 5
        while sum(l.startswith("bestmove") for l in out.lines()) == before:
            assert time.time() < end, out.lines()
            time.sleep(0.005)
        e._wait_init()

    return e, out, starts, play


def test_maia_that_fails_in_play_is_started_again_at_the_next_new_game_not_mid_game(tmp_path):
    e, out, starts, play = maia_engine(tmp_path, fail_on={1})
    play(G1)                                               # Maia's first answer fails: stand-in from here
    assert starts == [1] and e.maia is None
    assert any("Maia stopped working" in l for l in out.lines())
    e.handle("isready")                                    # isready in the same game does not restart it
    play(G1_ON)
    assert starts == [1] and e.maia is None
    play(G2, new_game=True)                                # the next game starts Maia again, once
    assert starts == [1, 2] and e.maia is not None
    play(G2_ON)
    assert starts == [1, 2]


def test_maia_is_retried_at_most_once_per_game_and_a_failed_restart_is_not_repeated(tmp_path):
    e, out, starts, play = maia_engine(tmp_path, fail_on={1}, start_fails={2})
    play(G1)
    play(G2, new_game=True)                                # the restart fails at start
    assert starts == [1, 2] and e.maia is None
    play(G1, new_game=True)                                # a failed start is not retried until the settings change
    assert starts == [1, 2]


def test_a_gui_without_ucinewgame_also_gets_maia_back_at_its_next_game(tmp_path):
    e, out, starts, play = maia_engine(tmp_path, fail_on={1})
    play(G1)
    play(G2)                                               # a different history: a new game without ucinewgame
    assert starts == [1, 2] and e.maia is not None


# ----------------------------------------------------------------- R4: the test report marks games played with the stand-in

def test_report_counts_stand_in_moves_and_marks_their_games():
    from test_report import CFG, META, by_id, game, move
    from moodfish.report import metrics, page
    games = [game(1, [move(prior="maia")] * 4),
             game(2, [move(prior="maia")] * 2 + [move(prior="stand_in")] * 2),
             game(3, [move(prior="maia")] * 4)]
    res = metrics.analyse(games, CFG, dict(META, games=3))
    assert res["metrics"]["maia"]["stand_in"] == 2
    assert res["metrics"]["maia"]["stand_in_games"] == [2]
    card = by_id(res)["maia"]
    assert any("game 2" in d for d in card["details"])
    assert {g["index"]: g["stand_in_moves"] for g in res["games"]} == {1: 0, 2: 2, 3: 0}
    res["meta"], res["verdict"] = dict(META, games=3), metrics.verdict(res["checks"])
    html = page.render(res, games, None)
    assert "<td class='num'>2 &dagger;</td>" in html and "<td class='num'>1</td>" in html
    assert "&dagger; = Maia was not used for some of Moodfish's moves" in html


# ----------------------------------------------------------------- R17: a Maia level with no judged Maia moves

def test_yardstick_with_a_maia_level_that_has_no_judged_maia_moves_does_not_crash():
    from test_report import CFG, META, by_id, game, move
    from moodfish.report import metrics
    a = game(1, [move()] * 4, opp=1500)
    b = game(2, [move()] * 4, opp=1700)
    for g in (a, b):
        g["opp_kind"] = "maia"
    a["opp_moves"] = [{"loss": 30}, {"loss": 200}]
    b["opp_moves"] = []                                    # e.g. grading failed for this game
    c = by_id(metrics.analyse([a, b], CFG, dict(META, games=2)))["yardstick"]
    assert "Maia 1500" in c["headline"] and any("Maia 1700: no judged moves" in d for d in c["details"])


# ----------------------------------------------------------------- R7: session file saving

def test_session_temp_file_is_named_per_process(tmp_path, monkeypatch):
    import os
    from moodfish import session as sess
    from test_session import CFG, MASTER, Clock
    seen = []
    real = os.replace
    monkeypatch.setattr(sess.os, "replace", lambda src, dst: (seen.append(str(src)), real(src, dst)))
    sess.SessionManager(tmp_path / "session.json", CFG, Clock()).start_game(MASTER)
    assert seen and all(f".{os.getpid()}." in s for s in seen)
    assert [p.name for p in tmp_path.iterdir()] == ["session.json"]          # no temp file left behind


def test_a_session_file_that_cannot_be_saved_is_reported_once(tmp_path):
    blocker = tmp_path / "not-a-folder"
    blocker.write_text("x", encoding="utf-8")
    out = Output()
    e = UciEngine(out, grader_factory=lambda cfg: AnyPositionGrader(), maia_factory=lambda cfg: None)
    e.handle(f"setoption name SessionFile value {blocker / 'session.json'}")
    for pos in (G1, G2):
        e.handle("ucinewgame")
        e.handle(f"position {pos}")
        e.handle("go depth 1")
        out.wait_for("bestmove")
        e.stop_search()
    warnings = [l for l in out.lines() if "session" in l and l.startswith("info string")]
    assert len(warnings) == 1 and "cannot save the session file" in warnings[0], out.lines()


# ----------------------------------------------------------------- R8: a Grader that fails to start closes what it started

class FakeSF:
    def __init__(self, fail_configure=False):
        self.fail_configure, self.quit_called = fail_configure, False

    def configure(self, options):
        if self.fail_configure:
            raise RuntimeError("bad option")

    def quit(self):
        self.quit_called = True

    def close(self):
        self.quit_called = True


def test_grader_closes_the_first_stockfish_when_the_glancer_cannot_start(monkeypatch):
    import pytest
    from moodfish import grader
    started = []

    def popen(path):
        if started:
            raise FileNotFoundError("stockfish vanished")
        started.append(FakeSF())
        return started[-1]

    monkeypatch.setattr(grader, "_popen", popen)
    with pytest.raises(FileNotFoundError):
        grader.Grader("sf")
    assert started[0].quit_called


def test_grader_closes_both_engines_when_the_glancer_cannot_be_configured(monkeypatch):
    import pytest
    from moodfish import grader
    started = []

    def popen(path):
        started.append(FakeSF(fail_configure=bool(started)))
        return started[-1]

    monkeypatch.setattr(grader, "_popen", popen)
    with pytest.raises(RuntimeError):
        grader.Grader("sf")
    assert [e.quit_called for e in started] == [True, True]


# ----------------------------------------------------------------- R9: other start-ups close what they started

class ClosingFake:
    def __init__(self, *a, **kw):
        self.closed = False

    def close(self):
        self.closed = True


def test_mate_test_closes_its_grader_when_the_judge_cannot_start(monkeypatch):
    import chess.engine
    import pytest
    from moodfish.report import matetest
    made = []
    monkeypatch.setattr(matetest, "find_stockfish", lambda _: "sf")
    monkeypatch.setattr(matetest, "Grader", lambda *a, **kw: made.append(ClosingFake()) or made[-1])

    def no_judge(*a, **kw):
        raise FileNotFoundError("stockfish vanished")

    monkeypatch.setattr(chess.engine.SimpleEngine, "popen_uci", no_judge)
    with pytest.raises(FileNotFoundError):
        matetest.run_mate_test(CFG_FULL, trials=1, use_maia=False)
    assert made and made[0].closed


def test_review_samples_closes_its_reviewer_when_a_step_fails(monkeypatch, tmp_path):
    import pytest
    import tools.review_samples as rs
    made = []
    monkeypatch.setattr(rs, "Reviewer", lambda *a, **kw: made.append(ClosingFake()) or made[-1])

    def broken(*a, **kw):
        raise RuntimeError("bad run folder")

    monkeypatch.setattr(rs, "run_games", broken)
    with pytest.raises(RuntimeError):
        rs.main(["--out", str(tmp_path)])
    assert made and made[0].closed


def test_lichess_baseline_worker_closes_its_judge_when_maia_cannot_start(monkeypatch):
    import pytest
    import tools.lichess_baseline as lb
    from moodfish.maia import MaiaError as ME
    judges = []
    monkeypatch.setattr(lb, "find_stockfish", lambda _: "sf")
    monkeypatch.setattr(lb, "_popen", lambda path: judges.append(FakeSF()) or judges[-1])
    monkeypatch.setattr(lb, "lower_priority", lambda *_: None)

    def no_maia(cfg):
        raise ME("sidecar did not start")

    monkeypatch.setattr(lb, "start_maia", no_maia)
    with pytest.raises(ME):
        lb._judge_chunk_worker(("quality", []))
    assert judges and judges[0].quit_called and lb._JUDGE is None


# ----------------------------------------------------------------- R10, R11: the update tool (tools/update_engine.py)

def _ue():
    import sys
    if "update_engine" not in sys.modules:
        import importlib.util
        spec = importlib.util.spec_from_file_location("update_engine", REPO / "tools" / "update_engine.py")
        mod = importlib.util.module_from_spec(spec)
        sys.modules["update_engine"] = mod
        spec.loader.exec_module(mod)
    return sys.modules["update_engine"]


def _failed_builds(tmp_path):
    root = tmp_path / "engine"
    in_use, spare, new = (root / "2026-12-08-aaaaaaa-FAILED", root / "2026-12-09-bbbbbbb-FAILED", root / "2026-12-10-ccccccc")
    for d in (in_use, spare, new):
        d.mkdir(parents=True)
        (d / "x.txt").write_text("x", encoding="utf-8")
    return root, in_use, spare, new


def test_a_failed_build_keeps_an_older_failed_build_that_a_program_is_using(tmp_path, monkeypatch):
    ue = _ue()
    monkeypatch.setattr(ue, "say", lambda *_: None)
    root, in_use, spare, new = _failed_builds(tmp_path)
    ue._keep_failed(root, new, procs=[{"pid": 7, "path": str(in_use / ".venv" / "python.exe"), "cmd": ""}])
    assert in_use.exists() and not spare.exists() and (root / (new.name + "-FAILED")).exists()


def test_a_failed_build_is_still_kept_when_an_older_one_cannot_be_removed(tmp_path, monkeypatch):
    ue = _ue()
    said = []
    monkeypatch.setattr(ue, "say", said.append)

    def locked(path, root):
        raise PermissionError("in use")

    monkeypatch.setattr(ue, "remove_tree", locked)
    root, in_use, spare, new = _failed_builds(tmp_path)
    ue._keep_failed(root, new, procs=[])
    assert in_use.exists() and spare.exists() and (root / (new.name + "-FAILED")).exists()
    assert any("could not remove" in s for s in said)


def test_older_failed_builds_are_kept_when_the_running_programs_cannot_be_listed(tmp_path, monkeypatch):
    ue = _ue()
    monkeypatch.setattr(ue, "say", lambda *_: None)

    def no_list():
        raise ue.UpdateError("could not list the running processes")

    monkeypatch.setattr(ue, "list_processes", no_list)
    root, in_use, spare, new = _failed_builds(tmp_path)
    ue._keep_failed(root, new)
    assert in_use.exists() and spare.exists() and (root / (new.name + "-FAILED")).exists()


def test_update_lock_is_not_taken_while_another_update_is_still_writing_it(tmp_path, monkeypatch):
    import pytest
    ue = _ue()
    monkeypatch.setattr(ue, "_alive", lambda pid: False)
    (tmp_path / "update.lock").write_text("", encoding="utf-8")       # created a moment ago, pid not written yet
    with pytest.raises(ue.UpdateError, match="already running"):
        with ue.Lock(tmp_path):
            pass


def test_update_lock_takes_over_a_stale_lock_and_refuses_a_live_one(tmp_path, monkeypatch):
    import os
    import pytest
    ue = _ue()
    lock = tmp_path / "update.lock"
    lock.write_text("424242", encoding="utf-8")
    monkeypatch.setattr(ue, "_alive", lambda pid: False)                 # its update ended without cleaning up
    with ue.Lock(tmp_path):
        assert lock.read_text(encoding="utf-8") == str(os.getpid())
    assert not lock.exists()
    lock.write_text("424242", encoding="utf-8")
    monkeypatch.setattr(ue, "_alive", lambda pid: True)
    with pytest.raises(ue.UpdateError, match="424242"):
        with ue.Lock(tmp_path):
            pass
    assert lock.read_text(encoding="utf-8") == "424242"                  # the other update's lock is left alone


# --- R12 / R13: every subprocess call has a timeout, and text pipes decode as UTF-8 without crashing ------------------

def _subprocess_calls():
    import ast
    for path in sorted([*(REPO / "moodfish").rglob("*.py"), *(REPO / "tools").rglob("*.py")]):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
                    and isinstance(node.func.value, ast.Name) and node.func.value.id == "subprocess"
                    and node.func.attr in ("run", "Popen", "call", "check_call", "check_output")):
                kw = {k.arg: k.value for k in node.keywords}
                yield f"{path.relative_to(REPO).as_posix()}:{node.lineno}", node.func.attr, kw


def test_every_subprocess_run_has_a_timeout():
    missing = [where for where, kind, kw in _subprocess_calls() if kind != "Popen" and "timeout" not in kw]
    assert missing == []


def test_every_text_mode_pipe_decodes_utf8_and_replaces_bad_bytes():
    import ast
    bad = []
    for where, kind, kw in _subprocess_calls():
        text = isinstance(kw.get("text"), ast.Constant) and kw["text"].value is True
        if text or "encoding" in kw:
            enc = kw.get("encoding")
            err = kw.get("errors")
            if not (isinstance(enc, ast.Constant) and enc.value == "utf-8" and isinstance(err, ast.Constant) and err.value == "replace"):
                bad.append(where)
    assert bad == []


def test_report_test_run_that_hangs_is_reported_not_raised(monkeypatch, tmp_path):
    import subprocess
    from moodfish.report import cli

    def hang(cmd, **kw):
        raise subprocess.TimeoutExpired(cmd, kw.get("timeout"))
    monkeypatch.setattr(cli.subprocess, "run", hang)
    out = cli._run_tests(tmp_path)
    assert out["ok"] is False and "did not finish" in out["summary"]


def test_update_tool_git_that_hangs_raises_an_update_error(monkeypatch, tmp_path):
    import subprocess
    ue = _ue()

    def hang(cmd, **kw):
        raise subprocess.TimeoutExpired(cmd, kw.get("timeout"))
    monkeypatch.setattr(ue, "find_git", lambda: "git")
    monkeypatch.setattr(ue.subprocess, "run", hang)
    for call in (lambda: ue.git(tmp_path, "status"), lambda: ue.read_known_failures_source(tmp_path, "abc")):
        try:
            call()
        except ue.UpdateError as e:
            assert "did not finish" in str(e)
        else:
            raise AssertionError("no UpdateError")


def test_package_check_that_hangs_is_a_problem_not_a_crash(monkeypatch, tmp_path):
    import subprocess
    from tools import fetch_downloads as fd

    def hang(cmd, **kw):
        raise subprocess.TimeoutExpired(cmd, kw.get("timeout"))
    monkeypatch.setattr(fd.subprocess, "run", hang)
    problems = fd.package_check(tmp_path)
    assert len(problems) == 2 and all("did not finish" in p for p in problems)


# --- R16: tests for code that had none ------------------------------------------------------------------------------

def _after(*moves):
    import chess
    b = chess.Board()
    for m in moves:
        b.push_uci(m)
    return b


def test_position_continues_the_game_for_extensions_and_takebacks_but_not_a_return_to_the_start():
    c = UciEngine._continues
    start = _after()
    k = lambda *m: ("startpos", tuple(m))
    assert c(None, start, k("e2e4"), _after("e2e4"))
    assert c(k("e2e4"), _after("e2e4"), k("e2e4", "e7e5"), _after("e2e4", "e7e5"))           # one more move
    assert c(k("e2e4", "e7e5"), _after("e2e4", "e7e5"), k("e2e4"), _after("e2e4"))           # takeback
    assert not c(k("e2e4", "e7e5"), _after("e2e4", "e7e5"), k(), start)                       # back to the start
    assert not c(k("e2e4", "e7e5"), _after("e2e4", "e7e5"), k("d2d4"), _after("d2d4"))        # another game


def test_fen_only_position_continues_the_game_when_reachable_in_two_moves():
    c = UciEngine._continues
    prev = _after("e2e4")
    one, two, three = _after("e2e4", "e7e5"), _after("e2e4", "e7e5", "g1f3"), _after("e2e4", "e7e5", "g1f3", "b8c6")
    fk = lambda b: (b.fen(), ())
    assert c(("startpos", ("e2e4",)), prev, fk(one), one)
    assert c(("startpos", ("e2e4",)), prev, fk(two), two)
    assert not c(("startpos", ("e2e4",)), prev, fk(three), three)


def test_reachable_counts_plies_and_matches_the_position_not_the_move_counters():
    from moodfish.uci import _reachable
    import chess
    prev = _after()
    assert _reachable(prev, prev, 0)
    assert not _reachable(prev, _after("e2e4"), 0)
    assert _reachable(prev, _after("e2e4"), 1)
    later = chess.Board(_after("g1f3", "g8f6", "f3g1", "f6g8").fen())   # same placement, other move counters
    assert _reachable(prev, later, 0)


def test_leftover_removal_folders_are_deleted_unless_a_program_uses_them(tmp_path, monkeypatch):
    ue = _ue()
    said = []
    monkeypatch.setattr(ue, "say", said.append)
    root = tmp_path / "engines"
    used, spare, normal = root / ".removing-2026-12-01-aaaaaaa-11", root / ".removing-2026-12-02-bbbbbbb-12", root / "2026-12-03-ccccccc"
    for d in (used, spare, normal):
        d.mkdir(parents=True)
        (d / "x.txt").write_text("x", encoding="utf-8")
    procs = [{"pid": 9, "path": str(used / ".venv" / "python.exe"), "cmd": ""}]
    assert ue.cleanup_leftover_removals(root, procs) is procs
    assert used.exists() and not spare.exists() and normal.exists()
    assert any("kept leftover" in s for s in said) and any("removed leftover" in s for s in said)


def test_leftover_removal_that_fails_is_reported_and_tried_again_later(tmp_path, monkeypatch):
    ue = _ue()
    said = []
    monkeypatch.setattr(ue, "say", said.append)
    monkeypatch.setattr(ue, "list_processes", lambda: (_ for _ in ()).throw(AssertionError("must not list")))
    root = tmp_path / "engines"
    root.mkdir()
    assert ue.cleanup_leftover_removals(root) is None          # nothing to clean: the process list is not needed
    stuck = root / ".removing-old-1"
    stuck.mkdir()

    def locked(*a, **k):
        raise PermissionError("in use")
    monkeypatch.setattr(ue.shutil, "rmtree", locked)
    ue.cleanup_leftover_removals(root, [])
    assert stuck.exists() and any("could not finish removing leftover" in s and "still staged" in s for s in said)


# R18: a narrator server that answers oddly is an error for that moment, not a crash of the whole review.

def _moment():
    return {"class": "mistake", "pattern": None, "facts": {"player": "Visitor", "move_label": "13... Qf6", "san": "Qf6",
            "win_before": 60, "win_after": 40, "drop": 20, "best": None, "best_line": "", "after_line": ""}}


def test_narrator_answer_with_no_choices_or_a_cut_off_reply_is_an_error_not_a_crash(monkeypatch):
    import http.client
    import io
    import json
    from moodfish.review import narrator as nar

    n = nar.Narrator({"url": "http://127.0.0.1:9/", "model": "fake"})

    class Reply(io.BytesIO):
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    monkeypatch.setattr(nar.urllib.request, "urlopen", lambda req, timeout: Reply(json.dumps({"choices": []}).encode()))
    text, template, reason = n.narrate_moment(_moment())
    assert text is None and template is None and "no answer" in reason

    def cut(req, timeout):
        raise http.client.IncompleteRead(b"")
    monkeypatch.setattr(nar.urllib.request, "urlopen", cut)
    text, template, reason = n.narrate_moment(_moment())
    assert text is None and "no answer" in reason
    assert n.stats["errors"] == 2 and n.stats["failures"] == 0


def test_narrator_counts_that_cannot_be_saved_do_not_stop_the_review(tmp_path):
    from moodfish.review import narrator as nar

    blocker = tmp_path / "file"
    blocker.write_text("x")
    n = nar.Narrator({"url": "http://127.0.0.1:9/", "model": "fake"}, stats_path=blocker / "sub" / "stats.json")
    n._chat = lambda messages: "{player} played {move}, {class_phrase}."
    rv = {"key_moments": {"white": [], "black": [0]}, "moves": [_moment()]}
    n.narrate_review(rv)
    assert rv["narrator"]["narrated"] == 1


# R19: a classical time control ("40/7200:3600") is not read as a 40-second clock.

def test_clock_facts_do_not_read_a_moves_per_period_control_as_seconds():
    import chess.pgn
    import io
    from moodfish.review.review import _clock_facts

    pgn = '[TimeControl "40/7200:3600"]\n\n1. e4 { [%clk 1:59:50] } e5 { [%clk 1:59:40] } *\n'
    game = chess.pgn.read_game(io.StringIO(pgn))
    facts = _clock_facts(list(game.mainline()), game.headers)
    assert [f["spent_s"] for f in facts] == [None, None]
    pgn = '[TimeControl "300+2"]\n\n1. e4 { [%clk 0:04:57] } e5 { [%clk 0:05:01] } *\n'
    game = chess.pgn.read_game(io.StringIO(pgn))
    facts = _clock_facts(list(game.mainline()), game.headers)
    assert [f["spent_s"] for f in facts] == [5.0, 1.0]
