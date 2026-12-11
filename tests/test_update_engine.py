"""tools/update_engine.py (Addendum V3): versions, the busy check, the test gate, the switch and the pruning."""

from __future__ import annotations

import datetime as dt
import importlib.util
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from conftest import REPO

# These need Windows: case-insensitive paths, a file lock that blocks a rename, powershell or ctypes.windll.
windows_only = pytest.mark.skipif(sys.platform != "win32", reason="Windows only (paths, file locks, powershell, windll)")

_spec = importlib.util.spec_from_file_location("update_engine", REPO / "tools" / "update_engine.py")
ue = importlib.util.module_from_spec(_spec)
sys.modules["update_engine"] = ue
_spec.loader.exec_module(ue)


def commit_config_text() -> str:
    """The config.toml of the project as committed. Inside an engine version the file is already converted, so tests that need the
    original skip there (the main project's run covers them)."""
    text = (REPO / "config.toml").read_text(encoding="utf-8")
    if "frozen copy" in text:
        pytest.skip("this folder's config.toml is already an engine version's")
    return text


# ----------------------------------------------------------------------------------------------- the config and the names
def test_version_name_is_date_and_commit():
    assert ue.version_name(dt.date(2026, 12, 9), "34447d9") == "2026-12-09-34447d9"
    assert ue.VERSION_RE.match("2026-12-09-34447d9")
    assert not ue.VERSION_RE.match("2026-12-09-34447d9-FAILED") and not ue.VERSION_RE.match("logs")


def test_version_config_makes_the_frozen_settings_from_the_commits_config():
    text = commit_config_text()
    folder = Path(r"X:\Moodfish\engine\2026-12-09-abcdef1")
    out = ue.version_config(text, folder, Path(r"X:\main\.venv-maia\Scripts\python.exe"), Path(r"X:\main\models\maia3-23m.pt"))
    assert "python = 'X:/main/.venv-maia/Scripts/python.exe'" in out
    assert "checkpoint = 'X:/main/models/maia3-23m.pt'" in out
    assert "path = 'data/blend_book.json'" in out and "sample_book" not in out.split("[book]")[1].split("[phases]")[0]
    assert "state_file = 'X:/Moodfish/engine/2026-12-09-abcdef1/session.json'" in out
    assert out.rstrip().endswith("file = 'data/think_time.json'   # frozen copy: its own copy of the fitted think times")
    import tomllib
    cfg = tomllib.loads(out)                       # still valid TOML, with the new sections in place
    assert cfg["style"]["file"] == "data/style.toml" and cfg["timing"]["file"] == "data/think_time.json"
    assert "opening" in cfg["style"]               # the per-phase tables survive next to the new key


def test_version_config_refuses_a_config_that_changed_shape():
    with pytest.raises(ue.UpdateError, match="changed shape"):
        ue.version_config("[maia]\nbase_elo = 1\n", Path("X:/v"), Path("p"), Path("c"))


# ----------------------------------------------------------------------------------------------- the test gate
JUNIT = """<testsuites><testsuite tests="4">
<testcase classname="tests.test_a" name="test_ok"/>
<testcase classname="tests.test_a" name="test_known"><failure message="x"/></testcase>
<testcase classname="tests.test_b" name="test_skip"><skipped/></testcase>
<testcase classname="tests.test_b" name="test_bad"><error message="boom"/></testcase>
</testsuite></testsuites>"""


def test_known_failures_are_read_from_the_block():
    text = "intro\nKNOWN-FAILURES (2)\n# why\ntests/test_a.py::test_known  # assumes the small book\ntests\\test_c.py::test_other\n\nmore text\n"
    assert ue.parse_known_failures(text) == ["tests/test_a.py::test_known", "tests/test_c.py::test_other"]
    assert ue.parse_known_failures("KNOWN-FAILURES (none)\n# nothing\n") == []
    assert ue.parse_known_failures("no block at all") == []


def test_the_gate_passes_only_when_every_failure_is_known():
    r = ue.evaluate_junit(JUNIT, ["tests/test_a.py::test_known"])
    assert r["total"] == 4 and r["failed"] == 2 and r["skipped"] == 1
    assert r["unexpected"] == ["tests/test_b.py::test_bad"] and r["passed"] is False
    r = ue.evaluate_junit(JUNIT, ["tests/test_a.py::test_known", "tests/test_b.py::test_bad"])
    assert r["passed"] is True and r["unexpected"] == []


def test_the_gate_fails_when_nothing_ran():
    assert ue.evaluate_junit("<testsuites><testsuite tests='0'/></testsuites>", [])["passed"] is False


def test_the_known_failures_file_in_the_repo_parses():
    text = (REPO / ue.KNOWN_FAILURES_SOURCE).read_text(encoding="utf-8")
    assert text.startswith("KNOWN-FAILURES")
    assert isinstance(ue.parse_known_failures(text), list)


# ----------------------------------------------------------------------------------------------- the busy check
def proc(pid, name, cmd="", ppid=1, path="", priv=0):
    return {"pid": pid, "ppid": ppid, "name": name, "cmd": cmd, "path": path, "priv": priv}


def test_idle_app_engines_and_unrelated_processes_do_not_block():
    mb = 1024 * 1024
    procs = [
        proc(10, "explorer.exe"),
        proc(11, "python.exe", path=r"X:\Moodfish\engine\2026-12-10-b2a801b\.venv\Scripts\python.exe",
             cmd=r'"X:\Moodfish\engine\2026-12-10-b2a801b\.venv\Scripts\python.exe" -m moodfish.uci --config X:\Moodfish\engine\2026-12-10-b2a801b\config.toml'),
        proc(12, "moodfish.exe", path=r"X:\Moodfish\engine\2026-12-10-b2a801b\.venv\Scripts\moodfish.exe"),
        proc(13, "python.exe", path=r"X:\Moodfish\project\.venv-maia\Scripts\python.exe",
             cmd=r'"X:\Moodfish\project\.venv-maia\Scripts\python.exe" -m moodfish.maia_sidecar'),
        proc(14, "stockfish-windows-x86-64-avx2.exe", path=r"X:\WinGet\Links\stockfish.exe", priv=112 * mb),
        proc(15, "stockfish-windows-x86-64-avx2.exe", path=r"X:\Moodfish\next-move\grader\stockfish.exe", priv=314 * mb),
        proc(16, "python.exe", cmd="python -m http.server"),
    ]
    assert ue.find_busy(procs, own_pid=999) == []


def test_full_power_updates_tests_reports_and_reviews_block_an_update():
    mb = 1024 * 1024
    procs = [
        proc(11, "stockfish-19.exe", path=r"C:\engines\stockfish-19.exe"),
        proc(12, "stockfish-16.exe", path=r"X:\Moodfish\play\stockfish\stockfish-16.exe"),
        proc(13, "stockfish-avx2.exe", path=r"X:\Moodfish\online\engine\stockfish-avx2.exe"),
        proc(14, "stockfish-windows-x86-64-universal.exe", path=r"C:\Temp\sf.exe", priv=800 * mb),
        proc(15, "python.exe", cmd=r"python X:\Moodfish\project\tools\update_engine.py"),
        proc(16, "python.exe", cmd=r"python -m pytest -q"),
        proc(17, "python.exe", cmd=r"python -m moodfish.report --out out"),
        proc(18, "python.exe", cmd=r"python -m moodfish.review game.pgn"),
        proc(19, "python.exe", cmd=r"python X:\Moodfish\project\tools\fit_think_time.py"),
        proc(20, "moodfish-review.exe"),
        proc(21, "moodfish-report.exe"),
        proc(22, "pytest.exe"),
        proc(23, "python.exe", cmd=r"python -m moodfish.uci --config temp\config.toml"),
    ]
    why = ue.find_busy(procs, own_pid=999)
    assert len(why) == 12
    for pid in (11, 12, 13, 14):
        assert any("Full power" in w and f"process {pid}" in w for w in why)
    assert any("another update" in w and "process 15" in w for w in why)
    for pid in range(16, 23):
        assert any(f"process {pid}" in w for w in why)
    assert not any("process 23" in w for w in why)


def test_the_updates_own_processes_and_its_parents_do_not_block_it():
    procs = [proc(100, "powershell.exe", cmd="update_engine.ps1", ppid=1),
             proc(101, "python.exe", cmd=r"python X:\Moodfish\project\tools\update_engine.py", ppid=100),
             proc(102, "python.exe", cmd="python -m pytest -q", ppid=101),
             proc(103, "stockfish-19.exe", ppid=102)]
    assert ue.find_busy(procs, own_pid=101) == []


def test_low_memory_blocks_too():
    assert ue.blockers(1, lambda: [], lambda: (12.0, 25.0)) == []
    why = ue.blockers(1, lambda: [], lambda: (2.0, 6.0))
    assert len(why) == 2 and "commit" in why[0] and "RAM" in why[1]


def test_waiting_waits_then_gives_up_with_a_plain_message():
    clock = {"t": 0.0}
    slept = []
    states = iter([["Full power is loaded"], ["Full power is loaded"], []])
    ue.wait_until_clear(10, 1, check=lambda: next(states), sleep=lambda s: (slept.append(s), clock.update(t=clock["t"] + s)),
                        now=lambda: clock["t"], poll_s=30)
    assert slept == [30, 30]
    clock["t"] = 0.0
    with pytest.raises(ue.UpdateError, match="Full power is loaded.*Waited 1 min"):
        ue.wait_until_clear(1, 1, check=lambda: ["Full power is loaded"], sleep=lambda s: clock.update(t=clock["t"] + s),
                            now=lambda: clock["t"], poll_s=30)
    with pytest.raises(ue.UpdateError, match="not started"):
        ue.wait_until_clear(0, 1, check=lambda: ["another update is running"])


# ----------------------------------------------------------------------------------------------- current.txt, listing, pruning
def make_version(root: Path, name: str, built_at: str, status="passed") -> Path:
    d = root / name
    d.mkdir(parents=True)
    (d / ue.STATUS_FILE).write_text(json.dumps({"status": status, "built_at": built_at, "commit": "c" * 40}))
    (d / "marker.txt").write_text("x")
    return d


def test_current_txt_is_written_whole_and_read_back(tmp_path):
    assert ue.current_folder(tmp_path) is None
    ue.write_current(tmp_path, tmp_path / "2026-12-09-abcdef1")
    assert ue.current_folder(tmp_path) == tmp_path / "2026-12-09-abcdef1"
    assert (tmp_path / "current.txt").read_text() == str(tmp_path / "2026-12-09-abcdef1")
    assert not (tmp_path / "current.txt.tmp").exists()


def test_only_finished_versions_are_listed_oldest_first(tmp_path):
    make_version(tmp_path, "2026-12-01-aaaaaaa", "2026-12-01T10:00:00")
    make_version(tmp_path, "2026-12-03-ccccccc", "2026-12-03T10:00:00")
    make_version(tmp_path, "2026-12-02-bbbbbbb", "2026-12-02T10:00:00")
    make_version(tmp_path, "2026-12-04-ddddddd", "2026-12-04T10:00:00", status="building")
    make_version(tmp_path, "2026-12-05-eeeeeee-FAILED", "2026-12-05T10:00:00", status="failed")
    (tmp_path / "logs").mkdir()
    assert [d.name for d in ue.versions(tmp_path)] == ["2026-12-01-aaaaaaa", "2026-12-02-bbbbbbb", "2026-12-03-ccccccc"]


def test_the_three_newest_are_kept_and_the_one_in_use_is_never_pruned(tmp_path):
    names = [f"2026-12-0{i}-{c * 7}" for i, c in zip(range(1, 7), "abcdef")]
    for i, n in enumerate(names, 1):
        make_version(tmp_path, n, f"2026-12-0{i}T10:00:00")
    assert [d.name for d in ue.to_prune(tmp_path)] == names[:3]
    ue.write_current(tmp_path, tmp_path / names[1])          # an old one is in use (a rollback)
    assert [d.name for d in ue.to_prune(tmp_path)] == [names[0], names[2]]
    ue.write_current(tmp_path, ue.FALLBACK)                   # frozen-35 in use: nothing of ours is protected, it is never listed
    assert [d.name for d in ue.to_prune(tmp_path)] == names[:3]
    assert ue.to_prune(tmp_path, keep=3, protect=(tmp_path / names[0],))[0].name == names[1]


@windows_only
def test_pruning_skips_versions_used_by_a_running_process(tmp_path):
    names = [f"2026-12-0{i}-{c * 7}" for i, c in zip(range(1, 6), "abcde")]
    for i, n in enumerate(names, 1):
        make_version(tmp_path, n, f"2026-12-0{i}T10:00:00")
    ue.write_current(tmp_path, tmp_path / names[-1])
    procs = [
        proc(50, "python.exe", path=str(tmp_path / names[0] / ".venv" / "Scripts" / "python.exe")),
        proc(51, "python.exe", cmd=f'python -m moodfish.uci --config {(tmp_path / names[1] / "config.toml").as_posix().upper()}'),
    ]
    assert ue.to_prune(tmp_path, procs=procs) == []
    # A -FAILED sibling path does not falsely match the finished folder name.
    unrelated = [proc(52, "python.exe", cmd=str(tmp_path / f"{names[0]}-FAILED" / "config.toml"))]
    assert [d.name for d in ue.to_prune(tmp_path, procs=unrelated)] == names[:2]


@windows_only
def test_locked_or_in_use_old_versions_are_left_whole_and_retried_next_update(tmp_path, monkeypatch, capsys):
    repo = git_repo(tmp_path / "repo")
    root = tmp_path / "engine"
    old1 = make_version(root, "2026-11-01-1111111", "2026-11-01T10:00:00")
    (old1 / "a.txt").write_text("keep")
    (old1 / "sub").mkdir()
    locked_file = old1 / "sub" / "locked.txt"
    locked_file.write_text("busy")
    old2 = make_version(root, "2026-11-02-2222222", "2026-11-02T10:00:00")
    old3 = make_version(root, "2026-11-03-3333333", "2026-11-03T10:00:00")
    old4 = make_version(root, "2026-11-04-4444444", "2026-11-04T10:00:00")
    ue.write_current(root, old4)

    monkeypatch.setattr(ue, "wait_until_clear", lambda *a, **k: None)
    monkeypatch.setattr(ue, "make_venv", fake_venv)
    monkeypatch.setattr(ue, "run_tests", lambda py, folder, log, known: dict(PASS))
    monkeypatch.setattr(ue, "smoke_test", lambda py, folder: "bestmove e7e5")
    monkeypatch.setattr(ue.dt, "date", type("D", (dt.date,), {"today": staticmethod(lambda: dt.date(2026, 12, 9))}))

    running = [proc(77, "python.exe", path=str(old2 / ".venv" / "Scripts" / "python.exe"))]
    monkeypatch.setattr(ue, "list_processes", lambda: list(running))

    args = type("A", (), {"root": str(root), "repo": str(repo), "commit": "", "wait_minutes": 0})()
    with open(locked_file, "rb"):
        assert ue.cmd_update(args) == 0
        out = capsys.readouterr().out
        assert "left it whole" in out and "next update" in out and "process 77" in out
        # Both blocked old folders stay 100% intact; no staging fragments remain.
        assert (old1 / "a.txt").exists() and locked_file.exists() and (old1 / "marker.txt").exists()
        assert (old2 / "marker.txt").exists()
        assert not [p for p in root.iterdir() if p.name.startswith(".removing-")]

    # Once the file lock is closed and the running program finishes, the next update prunes both.
    running.clear()
    assert ue.cmd_update(args) == 0
    assert not old1.exists() and not old2.exists()
    left = sorted(p.name for p in root.iterdir() if p.is_dir() and ue.VERSION_RE.match(p.name))
    new = f"2026-12-09-{ue.head_info(repo)['short']}"
    assert left == sorted([new, old3.name, old4.name])


def test_partial_rmtree_failure_logs_what_happened_and_leftovers_clean_on_next_update(tmp_path, monkeypatch, capsys):
    repo = git_repo(tmp_path / "repo")
    root = tmp_path / "engine"
    old1 = make_version(root, "2026-11-01-1111111", "2026-11-01T10:00:00")
    (old1 / "a.txt").write_text("gone")
    (old1 / "b.txt").write_text("stuck")
    for i, c in ((2, "2"), (3, "3"), (4, "4")):
        make_version(root, f"2026-11-0{i}-{c * 7}", f"2026-11-0{i}T10:00:00")
    ue.write_current(root, root / "2026-11-04-4444444")

    stale = make_version(root, ".removing-2026-10-01-0000000-999", "2026-10-01T10:00:00")
    busy_leftover = make_version(root, ".removing-2026-10-02-0000000-888", "2026-10-02T10:00:00")
    running = [proc(88, "python.exe", path=str(busy_leftover / ".venv" / "Scripts" / "python.exe"))]

    monkeypatch.setattr(ue, "wait_until_clear", lambda *a, **k: None)
    monkeypatch.setattr(ue, "make_venv", fake_venv)
    monkeypatch.setattr(ue, "run_tests", lambda py, folder, log, known: dict(PASS))
    monkeypatch.setattr(ue, "smoke_test", lambda py, folder: "bestmove e7e5")
    monkeypatch.setattr(ue.dt, "date", type("D", (dt.date,), {"today": staticmethod(lambda: dt.date(2026, 12, 9))}))
    monkeypatch.setattr(ue, "list_processes", lambda: list(running))

    real_rmtree = ue.shutil.rmtree

    def partial_fail(path, *a, **kw):
        if Path(path).name.startswith(".removing-2026-11-01-"):
            (Path(path) / "a.txt").unlink()
            raise PermissionError("b.txt is locked")
        return real_rmtree(path, *a, **kw)

    monkeypatch.setattr(ue.shutil, "rmtree", partial_fail)
    args = type("A", (), {"root": str(root), "repo": str(repo), "commit": "", "wait_minutes": 0})()
    assert ue.cmd_update(args) == 0
    out = capsys.readouterr().out
    # Leftover cleanup runs first: unused stale .removing-* is gone, in-use one is kept.
    assert not stale.exists() and busy_leftover.exists()
    assert "removed leftover .removing-2026-10-01-0000000-999" in out
    assert "process 88" in out
    # Partial rmtree failure leaves old1 as .removing-* and never falsely says "left it whole".
    assert not old1.exists()
    staged = [p for p in root.iterdir() if p.name.startswith(".removing-2026-11-01-")]
    assert len(staged) == 1 and not (staged[0] / "a.txt").exists() and (staged[0] / "b.txt").exists()
    assert "left it whole" not in out and staged[0].name in out

    # Next update (even on the same commit) first deletes all unused .removing-* folders.
    monkeypatch.setattr(ue.shutil, "rmtree", real_rmtree)
    running.clear()
    assert ue.cmd_update(args) == 0
    out2 = capsys.readouterr().out
    assert not staged[0].exists() and not busy_leftover.exists()
    assert f"removed leftover {staged[0].name}" in out2
    assert f"removed leftover {busy_leftover.name}" in out2


def test_remove_tree_only_removes_a_folder_directly_under_the_root(tmp_path):
    d = make_version(tmp_path / "root", "2026-12-01-aaaaaaa", "2026-12-01T10:00:00")
    (d / "ro.txt").write_text("x")
    os.chmod(d / "ro.txt", 0o444)
    ue.remove_tree(d, tmp_path / "root")
    assert not d.exists()
    inner = make_version(tmp_path / "root", "2026-12-02-bbbbbbb", "t")
    with pytest.raises(ue.UpdateError):
        ue.remove_tree(inner / "marker.txt", tmp_path / "root")
    with pytest.raises(ue.UpdateError):
        ue.remove_tree(tmp_path / "root", tmp_path / "root")
    with pytest.raises(ue.UpdateError):
        ue.remove_tree(tmp_path, tmp_path / "root")
    assert inner.exists()


def test_use_switches_only_to_a_tested_version(tmp_path, monkeypatch):
    d = make_version(tmp_path, "2026-12-01-aaaaaaa", "2026-12-01T10:00:00")
    bad = make_version(tmp_path, "2026-12-02-bbbbbbb", "2026-12-02T10:00:00", status="failed")
    for v in (d, bad):
        (v / ".venv" / "Scripts").mkdir(parents=True)
        (v / ".venv" / "Scripts" / "moodfish.exe").write_text("x")
    assert ue.cmd_use(tmp_path, d.name) == 0 and ue.current_folder(tmp_path) == d
    with pytest.raises(ue.UpdateError, match="not a finished"):
        ue.cmd_use(tmp_path, bad.name)
    with pytest.raises(ue.UpdateError):
        ue.cmd_use(tmp_path, "nonexistent")
    assert ue.current_folder(tmp_path) == d


# ----------------------------------------------------------------------------------------------- building from a commit
def git_repo(path: Path) -> Path:
    path.mkdir()
    run = lambda *a: subprocess.run([ue.find_git(), "-C", str(path), *a], check=True, capture_output=True)  # noqa: E731
    run("init", "-q")
    run("config", "user.name", "t")
    run("config", "user.email", "t@example.invalid")
    (path / "config.toml").write_text(commit_config_text(), encoding="utf-8")
    (path / "pkg.py").write_text("x = 1\n")
    (path / "tools").mkdir()
    (path / "tools" / "engine_known_failures.txt").write_text("KNOWN-FAILURES (1)\ntests/test_a.py::test_known  # reason\n")
    (path / "data").mkdir()
    for f in ue.DATA_FILES:
        (path / "data" / f).write_text("{}")
    (path / "ignored.txt").write_text("never in the commit")
    run("add", "config.toml", "pkg.py", "tools")
    run("commit", "-q", "-m", "first")
    return path


def fake_venv(folder, repo, log):
    (folder / ".venv" / "Scripts").mkdir(parents=True)
    py = folder / ".venv" / "Scripts" / "python.exe"
    py.write_text("x")
    return py


def build(tmp_path, repo, tests_fn, smoke_fn=lambda py, folder: "bestmove e7e5", prev=None):
    root = tmp_path / "engine"
    if prev:
        root.mkdir(exist_ok=True)
        ue.write_current(root, prev)
    info = ue.head_info(repo)
    return root, ue.build_version(repo, root, info, dt.date(2026, 12, 9), maia_python=Path("X:/m/python.exe"),
                                  maia_checkpoint=Path("X:/m/m.pt"), venv_fn=fake_venv, tests_fn=tests_fn, smoke_fn=smoke_fn)


PASS = {"total": 3, "failed": 0, "skipped": 0, "failed_tests": [], "unexpected": [], "passed": True}


def test_a_passing_build_is_a_complete_frozen_copy(tmp_path):
    repo = git_repo(tmp_path / "repo")
    seen = {}

    def tests(py, folder, log, known):
        seen["known"] = known
        assert (folder / "data" / "blend_book.json").exists()      # the data was copied in before the tests
        (folder / "session.json").write_text("left by the tests")
        return dict(PASS)

    root, (folder, result) = build(tmp_path, repo, tests)
    assert result["passed"] and folder.name == f"2026-12-09-{ue.head_info(repo)['short']}"
    assert seen["known"] == ["tests/test_a.py::test_known"]
    assert (folder / "pkg.py").exists() and not (folder / "ignored.txt").exists()       # the commit, not the working tree
    assert all((folder / "data" / f).exists() for f in ue.DATA_FILES)
    assert "blend_book.json" in (folder / "config.toml").read_text()
    frozen = (folder / "FROZEN.txt").read_text()
    assert ue.head_info(repo)["commit"][:12] in frozen and "KNOWN-FAILURES (1)" in frozen and "current.txt" in frozen
    assert ue.read_status(folder)["status"] == "passed"
    assert not (folder / "session.json").exists()                  # what the tests wrote is not kept
    assert ue.versions(root) == [folder]
    assert ue.current_folder(root) is None                        # building never switches


def test_the_session_file_in_use_is_carried_over(tmp_path):
    repo = git_repo(tmp_path / "repo")
    prev = tmp_path / "engine" / "2026-12-01-aaaaaaa"
    prev.mkdir(parents=True)
    (prev / "session.json").write_text('{"games": 11}')
    root, (folder, _) = build(tmp_path, repo, lambda *a: dict(PASS), prev=prev)
    assert (folder / "session.json").read_text() == '{"games": 11}'
    assert "session.json" in (folder / "FROZEN.txt").read_text()


def test_a_failing_build_is_kept_as_failed_and_never_listed(tmp_path):
    repo = git_repo(tmp_path / "repo")
    bad = dict(PASS, passed=False, failed=1, failed_tests=["tests/test_x.py::test_new"], unexpected=["tests/test_x.py::test_new"])
    root, (folder, result) = build(tmp_path, repo, lambda *a: bad)
    assert result["passed"] is False
    assert not folder.exists() and (root / (folder.name + "-FAILED")).is_dir()
    assert ue.versions(root) == [] and ue.current_folder(root) is None


def test_a_crash_while_building_leaves_a_failed_folder_and_raises(tmp_path):
    repo = git_repo(tmp_path / "repo")

    def broken(py, folder, log, known):
        raise ue.UpdateError("pytest crashed")

    root = tmp_path / "engine"
    with pytest.raises(ue.UpdateError, match="pytest crashed"):
        ue.build_version(repo, root, ue.head_info(repo), dt.date(2026, 12, 9), maia_python=Path("p"), maia_checkpoint=Path("c"),
                         venv_fn=fake_venv, tests_fn=broken)
    assert ue.versions(root) == [] and len(list(root.glob("*-FAILED"))) == 1


def test_a_missing_data_file_stops_the_build_with_a_plain_message(tmp_path):
    repo = git_repo(tmp_path / "repo")
    (repo / "data" / "think_time.json").unlink()
    with pytest.raises(ue.UpdateError, match="think_time.json is missing"):
        build(tmp_path, repo, lambda *a: dict(PASS))


@windows_only
def test_update_switches_only_after_a_pass_and_prunes(tmp_path, monkeypatch):
    """The whole command with the heavy steps stubbed: it switches, keeps the newest three, never deletes the one in use."""
    repo = git_repo(tmp_path / "repo")
    root = tmp_path / "engine"
    for i in range(1, 5):
        make_version(root, f"2026-11-0{i}-{str(i) * 7}", f"2026-11-0{i}T10:00:00")
    ue.write_current(root, root / "2026-11-01-1111111")     # the oldest is in use
    monkeypatch.setattr(ue, "wait_until_clear", lambda *a, **k: None)
    monkeypatch.setattr(ue, "make_venv", fake_venv)
    monkeypatch.setattr(ue, "run_tests", lambda py, folder, log, known: dict(PASS))
    monkeypatch.setattr(ue, "smoke_test", lambda py, folder: "bestmove e7e5")
    monkeypatch.setattr(ue.dt, "date", type("D", (dt.date,), {"today": staticmethod(lambda: dt.date(2026, 12, 9))}))
    args = type("A", (), {"root": str(root), "repo": str(repo), "commit": "", "wait_minutes": 0})()
    assert ue.cmd_update(args) == 0
    new = f"2026-12-09-{ue.head_info(repo)['short']}"
    assert ue.current_folder(root) == root / new
    left = sorted(p.name for p in root.iterdir() if p.is_dir() and ue.VERSION_RE.match(p.name))
    assert left == sorted([new, "2026-11-04-4444444", "2026-11-03-3333333"])   # the three newest; the old one in use was replaced
    # and the same commit again is a no-op that just names it
    assert ue.cmd_update(args) == 0 and ue.current_folder(root) == root / new


def test_update_keeps_the_old_current_when_the_tests_fail(tmp_path, monkeypatch):
    repo = git_repo(tmp_path / "repo")
    root = tmp_path / "engine"
    old = make_version(root, "2026-11-01-1111111", "2026-11-01T10:00:00")
    ue.write_current(root, old)
    monkeypatch.setattr(ue, "wait_until_clear", lambda *a, **k: None)
    monkeypatch.setattr(ue, "make_venv", fake_venv)
    monkeypatch.setattr(ue, "run_tests", lambda py, folder, log, known: dict(PASS, passed=False, unexpected=["tests/test_x.py::t"], failed=1,
                                                                            failed_tests=["tests/test_x.py::t"]))
    args = type("A", (), {"root": str(root), "repo": str(repo), "commit": "", "wait_minutes": 0})()
    assert ue.cmd_update(args) == 2
    assert ue.current_folder(root) == old and old.exists()


@windows_only
def test_a_second_update_cannot_start_while_one_runs(tmp_path):
    with ue.Lock(tmp_path):
        assert (tmp_path / "update.lock").read_text() == str(os.getpid())
    assert not (tmp_path / "update.lock").exists()
    (tmp_path / "update.lock").write_text("not a number")
    with ue.Lock(tmp_path):
        pass                                                      # a stale or broken lock is replaced
    child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(20)"])
    try:
        (tmp_path / "update.lock").write_text(str(child.pid))
        with pytest.raises(ue.UpdateError, match="already running"):
            with ue.Lock(tmp_path):
                pass
    finally:
        child.kill()
        child.wait()


def test_the_powershell_launcher_parses_and_lists_its_switches():
    if sys.platform != "win32":
        pytest.skip("Windows only")
    text = (REPO / "tools" / "update_engine.ps1").read_text(encoding="utf-8")
    for word in ("-InstallShortcut", "-List", "-Use", "update_engine.py", "Update Moodfish.lnk"):
        assert word in text or word.lstrip("-") in text
    r = subprocess.run(["powershell", "-NoProfile", "-Command",
                        f"$e=$null; [void][System.Management.Automation.Language.Parser]::ParseFile('{REPO / 'tools' / 'update_engine.ps1'}', [ref]$null, [ref]$e); $e.Count"],
                       capture_output=True, text=True, timeout=60)
    assert r.stdout.strip() == "0", r.stdout + r.stderr


def test_listing_names_the_one_in_use(tmp_path, capsys):
    d = make_version(tmp_path, "2026-12-01-aaaaaaa", "2026-12-01T10:00:00")
    ue.write_current(tmp_path, d)
    ue.cmd_list(tmp_path)
    out = capsys.readouterr().out
    assert "2026-12-01-aaaaaaa" in out and "in use" in out
