"""Polish 3.1 (11 Dec 2026): pool.py names and the report's memory cap (R6, code only)."""

from pathlib import Path

from moodfish.report import cli, pool


def test_pool_usage_example_names_a_folder_under_the_runs_folder():
    doc = pool.__doc__
    assert "--out pooled-default" in doc
    assert "reports/runs/" not in doc and "reports\\runs\\" not in doc


def test_pool_run_names_follow_the_same_rule_as_out(tmp_path, monkeypatch):
    runs = tmp_path / "runs"
    (runs / "a").mkdir(parents=True)
    monkeypatch.setattr(pool, "RUNS_DIR", runs)
    elsewhere = tmp_path / "elsewhere"
    (elsewhere / "b").mkdir(parents=True)
    monkeypatch.chdir(elsewhere)
    assert pool.resolve_run_dir("a") == runs / "a"
    assert pool.resolve_run_dir(str(runs / "a")) == runs / "a"   # absolute stays as it is
    try:   # a relative name is never looked up in the current folder
        pool.resolve_run_dir("b")
        raise AssertionError("b resolved from the current folder")
    except FileNotFoundError:
        pass
    assert pool.under_runs("pooled-default") == runs / "pooled-default"
    assert pool.under_runs(str(tmp_path / "x")) == tmp_path / "x"


def test_report_workers_are_capped_by_free_memory(monkeypatch):
    per = cli.REPORT_WORKER_COMMIT_MB
    assert isinstance(per, int) and per > 0
    monkeypatch.setattr(cli.os, "cpu_count", lambda: 32)
    monkeypatch.setattr(cli, "free_commit_mb", lambda: None)
    assert cli.default_workers(200) == 12            # no memory figure: the old 3-per-8-threads rule
    assert cli.default_workers(5) == 5               # never more than the games
    monkeypatch.setattr(cli, "free_commit_mb", lambda: 8 * per)
    assert cli.default_workers(200) == 4             # half the free commit / memory per worker
    monkeypatch.setattr(cli, "free_commit_mb", lambda: 0.1)
    assert cli.default_workers(200) == 1             # at least one


def test_report_uses_the_memory_cap_only_when_workers_is_not_given():
    src = Path(cli.__file__).read_text(encoding="utf-8")
    assert "workers = args.workers or default_workers(args.games)" in src
