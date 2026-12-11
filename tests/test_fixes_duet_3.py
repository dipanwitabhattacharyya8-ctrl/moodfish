"""Tests for the fixes of 11 Dec 2026 (review round 3, branch duet/fixes-2). Each failed before its fix where
Linux can run it. None needs Stockfish, Maia, pyarrow or a download, and none changes a data file."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from conftest import REPO
from test_report import CFG, META, by_id, game, move
from moodfish.report import metrics, page, pool


def _src(rel: str) -> str:
    return (REPO / rel).read_text(encoding="utf-8")


def _rendered(games, previous=None):
    res = metrics.analyse(games, CFG, dict(META, games=len(games)))
    res["meta"], res["verdict"] = dict(META, games=len(games)), metrics.verdict(res["checks"])
    return res, page.render(res, previous)


# ----------------------------------------------------------------- R20: a move row with tilt None

def test_move_rows_without_a_tilt_value_are_read_as_no_tilt():
    ms = [move(tilt=None) for _ in range(6)] + [move(tilt=None, loss=400) for _ in range(2)] + [move(tilt=2) for _ in range(3)]
    for m in ms[:2]:
        m.pop("tilt")
    res = metrics.analyse([game(1, ms)], CFG, dict(META, games=1))
    assert res["metrics"]["tilt"]["n"] == 3


# ----------------------------------------------------------------- R21: human preset with no non-time-loss share

def test_resign_check_with_a_human_preset_that_has_no_non_time_share():
    from test_human import _game, _move
    res = [_move(20, -1200, own_win_pct=1.0), _move(22, -1200, own_win_pct=1.0)]
    games = [_game(i, "loss", "resignation", res, resign_eval_cp=-1200) for i in range(1, 4)]
    human = {"aim": 1700, "resign_share_not_time": None, "draw_share": 0.05,
             "judged_losses": {"resign_10pct_share": 0.15, "resign_10pct_ci": [0.10, 0.21], "hopeless_moves_mean": 0.34}}
    cards, _ = metrics.s_checks(games, CFG, human_preset=human)
    s1 = {c["id"]: c for c in cards}["s1_resign"]
    assert "Lichess 1700" in " ".join([s1["headline"], *s1["details"]])


# ----------------------------------------------------------------- R22: the book is loaded once; unreadable rows

def test_book_is_loaded_once_per_run_and_an_unreadable_book_row_gets_its_own_message(monkeypatch):
    from moodfish.book import Book
    cfg = dict(CFG, book=dict(CFG["book"], path="data/sample_book.json"))
    real, calls = Book.load, []
    monkeypatch.setattr(metrics.Book, "load", classmethod(lambda cls, *a, **k: (calls.append(a), real(*a, **k))[1]))
    monkeypatch.setattr(metrics, "_BOOK_CACHE", {}, raising=False)
    ok = game(1, [move("book", "opening", 0, uci="e2e4")] + [move()] * 5)
    metrics.analyse([ok], cfg, dict(META, games=1))
    metrics.analyse([ok], cfg, dict(META, games=1))
    assert len(calls) == 1
    bad = game(2, [move("book", "opening", 0, uci="e2e4")] + [move()] * 5)
    bad["moves"][0]["fen"] = "not a position"
    res = metrics.analyse([ok, bad], cfg, dict(META, games=2))
    c = by_id(res)["book"]
    assert "could not be loaded" not in c["headline"]
    assert "could not be read" in c["headline"] and c["status"] == "warn"
    assert res["metrics"]["book"]["unreadable"] == 1 and res["metrics"]["book"]["bad"] == 0


# ----------------------------------------------------------------- R23: comparing with an older run

def test_comparison_with_an_older_run_that_lacks_newer_numbers_says_so():
    games = [game(i, [move()] * 10) for i in range(1, 4)]
    res, _ = _rendered(games)
    old = json.loads(json.dumps(res))
    for k in ("completed", "blunders_per_game", "observed_clean", "phase_all", "form_r", "tilt"):
        old["metrics"].pop(k)
    html = page.render(res, old)
    assert "Compared with the previous run" in html
    assert html.count("not in the older run") >= 6


# ----------------------------------------------------------------- R24, R25

def test_render_takes_no_unused_game_list():
    import inspect
    assert list(inspect.signature(page.render).parameters) == ["results", "previous"]


def test_columns_with_no_series_draws_nothing_instead_of_crashing():
    assert page.columns(["a", "b"], [], "x") == ""


# ----------------------------------------------------------------- R26, R28: pooling

def _saved_run(tmp_path: Path, name: str, gs: list[dict], drop: tuple[str, ...] = ()) -> Path:
    res = metrics.analyse(gs, CFG, dict(META, games=len(gs), config="config.toml"))
    res["meta"] = dict(META, games=len(gs), config="config.toml")
    for k in drop:
        res["metrics"].pop(k)
    rd = tmp_path / name
    rd.mkdir()
    (rd / "results.json").write_text(json.dumps(res), encoding="utf-8")
    (rd / "moves.jsonl").write_text("".join(json.dumps({"game": g["index"], **m}) + "\n" for g in gs for m in g["moves"]),
                                    encoding="utf-8")
    return rd


def test_pooling_an_older_run_without_the_blunder_free_count(tmp_path):
    rd = _saved_run(tmp_path, "old", [game(i, [move()] * 6) for i in range(1, 4)], drop=("observed_clean",))
    pooled, _ = pool.pool_runs([rd], label="p", cfg=CFG)
    assert pooled["metrics"]["per_run"][0]["f3_share"] == "not in the older run"


def test_pooled_form_interval_counts_the_games_that_have_a_form_value(tmp_path):
    gs = []
    for i in range(1, 31):
        g = game(i, [move(loss=40 + (i % 5) * 7)] * 6)
        g["form_elo"] = None if i > 24 else (i % 7 - 3) * 40
        gs.append(g)
    rd = _saved_run(tmp_path, "run", gs)
    pooled, _ = pool.pool_runs([rd], label="p", cfg=CFG)
    assert pooled["metrics"]["form_pairs"] == 24
    assert pooled["metrics"]["intervals"]["form_r"]["n"] == 24


# ----------------------------------------------------------------- R27: one rule for --out

def test_pool_out_names_go_under_the_runs_folder_unless_absolute(tmp_path, monkeypatch):
    runs = tmp_path / "runs"
    monkeypatch.setattr(pool, "RUNS_DIR", runs)
    monkeypatch.setattr(pool, "resolve_run_dir", lambda r: Path(r))
    fake = ({"meta": {"label": "x"}, "metrics": {}}, [])
    monkeypatch.setattr(pool, "pool_runs", lambda *a, **k: fake)
    monkeypatch.setattr(pool.page, "render", lambda *a, **k: "<html>")
    monkeypatch.setattr(pool.summary, "plain_summary", lambda *a, **k: "summary")
    monkeypatch.setattr(pool, "render_intervals_markdown", lambda *a, **k: "md")
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    monkeypatch.chdir(elsewhere)
    for name in ("reports/x", "./y", "z"):
        assert pool.main(["--out", name, "r1"]) == 0
    assert (runs / "reports" / "x" / "report.html").exists()
    assert (runs / "y" / "report.html").exists() and (runs / "z" / "report.html").exists()
    assert not (elsewhere / "reports").exists() and not (elsewhere / "y").exists()
    assert pool.main(["--out", str(tmp_path / "abs"), "r1"]) == 0
    assert (tmp_path / "abs" / "report.html").exists()
