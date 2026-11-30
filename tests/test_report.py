"""The milestone 1.5 test report: its maths, its checks, its page, and a short real run."""

from __future__ import annotations

import json

import pytest

from conftest import REPO, requires_stockfish
from moodfish.config import load_config
from moodfish.report import metrics, page, summary
from moodfish.report.cli import build_specs, main

CFG = load_config(REPO / "config.toml", required=True)
META = {"label": "unit", "started": "2026-01-01T00:00:00", "duration_s": 60.0, "games": 0, "levels": [1600],
        "movetime": 0.25, "opp_movetime": 0.1, "judge_depth": 12, "workers": 1, "seed": 1,
        "commit": "abc", "dirty": False, "tests": {"ok": True, "summary": "5 passed"}}


def move(kind="normal", phase="middlegame", loss=10, tilt=0.0, ply=0, uci="e2e4", budget=0, **kw):
    return {"ply": ply, "number": ply // 2 + 1, "san": "e4", "uci": uci, "fen": "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1",
            "best_cp": 20, "played_cp": 20 - loss, "loss": loss, "kind": kind, "phase": phase,
            "tilt": tilt, "elo": 1600, "window": 100, "budget": budget, "form_elo": 0, **kw}


def game(i, moves, result="win", opp=1600, budget=0, color="white"):
    for n, m in enumerate(moves):
        m["ply"] = n * 2
        if m["kind"] != "book":                 # book moves keep their real UCI so they can be checked
            m["uci"] = f"g{i}m{n}"              # a different move list for every game
    return {"index": i, "color": color, "opp_elo": opp, "result": result, "termination": "checkmate",
            "errors": [], "slow_moves": 0, "max_move_s": 0.3, "moves": moves, "plies": len(moves) * 2,
            "budget": budget, "form_elo": 0, "pgn": ""}


# ----------------------------------------------------------------- strength

def test_strength_estimate_matches_the_scores():
    even = metrics.estimate_strength([(1600, 1.0), (1600, 0.0)] * 10)
    assert even["kind"] == "range" and abs(even["est"] - 1600) < 5
    assert even["lo"] < even["est"] < even["hi"]
    stronger = metrics.estimate_strength([(1600, 1.0)] * 15 + [(1600, 0.0)] * 5)
    assert stronger["est"] > 1600 + 150


def test_perfect_and_hopeless_scores_give_one_sided_bounds():
    win = metrics.estimate_strength([(2000, 1.0)] * 10)
    assert win["kind"] == "at_least" and win["lo"] > 2000
    assert "at least" in metrics.strength_text(win)
    loss = metrics.estimate_strength([(2000, 0.0)] * 10)
    assert loss["kind"] == "at_most" and loss["hi"] < 2000
    assert metrics.estimate_strength([]) is None


def test_share_status_allows_for_luck_in_small_batches():
    assert metrics.share_status(0.55, 0.5, 40) == "pass"
    assert metrics.share_status(0.65, 0.5, 40) == "warn"   # outside 10 points, within luck for 40 games
    assert metrics.share_status(0.9, 0.5, 40) == "fail"
    assert metrics.share_status(0.65, 0.5, 400) == "fail"  # the same gap is not luck over 400 games


def test_tilt_lengths_and_cut_short_runs():
    ms = [move("normal"), move("blunder"), move(tilt=1.0), move(tilt=0.7), move(tilt=0.4), move(tilt=0.1), move()]
    assert metrics.tilt_lengths(ms) == [(4, False)]
    ended = [move("blunder"), move(tilt=1.0)]
    assert metrics.tilt_lengths(ended) == [(1, True)]  # game ended while tilted: not judged
    double = [move("blunder"), move(tilt=1.0), move("blunder", tilt=0.5), move(tilt=1.0), move()]
    assert metrics.tilt_lengths(double)[0] == (1, True)


# ----------------------------------------------------------------- checks

def by_id(res):
    return {c["id"]: c for c in res["checks"]}


def test_clean_run_passes_the_basic_checks():
    games = []
    for i in range(1, 21):
        ms = ([move("book", "opening", 0)] * 3 + [move("normal", "opening", 15)] * 5
              + [move("normal", "middlegame", 40)] * 14 + [move("normal", "endgame", 5)] * 10)
        games.append(game(i, ms, "win" if i % 4 else "draw", opp=[1600, 2000][i % 2], budget=0 if i % 2 else 1))
    # Half the games plan one blunder and make it.
    for g in games:
        if g["budget"]:
            g["moves"][10] = move("blunder", "middlegame", 200, budget=1)
            g["moves"][10]["engine"] = {"glance_cp": 30, "glance_best_cp": 40}
            g["moves"][10]["why"] = {"san": "Bd7", "best_san": "Be6", "reply_san": "Nxe5", "captured": "knight", "material_swing": -3}
    res = metrics.analyse(games, CFG, dict(META, games=20))
    c = by_id(res)
    assert c["errors"]["status"] == "pass" and c["tests"]["status"] == "pass"
    assert c["dice"]["status"] == "pass" and c["clean"]["status"] == "pass" and c["counts"]["status"] == "pass"
    assert c["accuracy"]["status"] == "pass"       # endgame (5) beats middlegame (40+)
    assert c["phase"]["status"] == "pass"          # no endgame blunders
    assert c["variety"]["status"] == "pass"
    assert res["metrics"]["blunders_total"] == 10


def test_unspent_blunder_plans_and_endgame_blunders_are_caught():
    games = []
    for i in range(1, 11):
        ms = [move("normal", "middlegame", 30)] * 40 + [move("normal", "endgame", 60)] * 40
        games.append(game(i, ms, budget=1))        # every game plans a blunder, none makes one
    res = metrics.analyse(games, CFG, dict(META, games=10))
    c = by_id(res)
    assert c["counts"]["status"] == "fail"
    assert c["clean"]["status"] == "fail" and "when the game starts" in c["clean"]["fix"]
    assert c["accuracy"]["status"] == "fail"       # the endgame is worse here
    games[0]["moves"][50] = move("blunder", "endgame", 300, budget=1)
    c = by_id(metrics.analyse(games, CFG, dict(META, games=10)))
    assert c["phase"]["status"] == "fail"          # 1 of 1 blunders is in the endgame


def test_too_many_blunders_and_errors_fail():
    g = game(1, [move("normal")] * 5 + [move("blunder", budget=1) for _ in range(4)] + [move()] * 3, budget=1)
    c = by_id(metrics.analyse([g], CFG, dict(META, games=1)))
    assert c["counts"]["status"] == "fail" and "more than the maximum" in c["counts"]["headline"]
    bad = game(2, [move()] * 12)
    bad["errors"] = ["ply 4: illegal or missing move"]
    c = by_id(metrics.analyse([bad], CFG, dict(META, games=1)))
    assert c["errors"]["status"] == "fail"


def test_tilt_needs_enough_data_then_detects_an_effect():
    few = by_id(metrics.analyse([game(1, [move()] * 20)], CFG, dict(META, games=1)))
    assert few["tilt"]["status"] == "na"
    games = []
    for i in range(1, 9):
        ms = ([move("normal", "middlegame", 20)] * 6 + [move("blunder", "middlegame", 200, budget=1)]
              + [move("normal", "middlegame", 90, tilt=t) for t in (1.0, 0.8, 0.6, 0.4, 0.2)] + [move("normal", "middlegame", 20)] * 6)
        games.append(game(i, ms, budget=1))
    c = by_id(metrics.analyse(games, CFG, dict(META, games=8)))["tilt"]
    assert c["status"] == "pass", c["headline"]
    flat = []
    for i in range(1, 9):
        ms = ([move("normal", "middlegame", 20)] * 6 + [move("blunder", "middlegame", 200, budget=1)]
              + [move("normal", "middlegame", 20, tilt=t) for t in (1.0, 0.8, 0.6, 0.4, 0.2)] + [move("normal", "middlegame", 20)] * 6)
        flat.append(game(i, ms, budget=1))
    assert by_id(metrics.analyse(flat, CFG, dict(META, games=8)))["tilt"]["status"] == "warn"


def test_unplanned_mistakes_are_counted_apart_from_planned_blunders():
    clean = [game(i, [move("normal", loss=10)] * 40) for i in range(1, 4)]
    assert by_id(metrics.analyse(clean, CFG, dict(META, games=3)))["unplanned"]["status"] == "pass"
    sloppy = [game(i, [move("normal", loss=10)] * 30 + [move("normal", loss=400)] * 2 + [move("blunder", loss=300, budget=1)])
              for i in range(1, 4)]
    c = by_id(metrics.analyse(sloppy, CFG, dict(META, games=3)))["unplanned"]
    assert c["status"] == "fail" and "6 of 96" in c["headline"] and "--movetime 1" in c["fix"]


def test_form_check_needs_data_and_reads_the_correlation():
    few = by_id(metrics.analyse([game(1, [move()] * 10)], CFG, dict(META, games=1)))["form"]
    assert few["status"] == "na"
    def batch(sign):
        gs = []
        for i in range(1, 31):
            form = (i % 7 - 3) * 40
            g = game(i, [move("normal", loss=50 + sign * form // 4)] * 20)
            g["form_elo"] = form
            gs.append(g)
        return by_id(metrics.analyse(gs, CFG, dict(META, games=30)))["form"]
    assert batch(-1)["status"] == "pass"    # good form, less loss
    assert batch(+1)["status"] == "fail"    # good form, more loss


def test_book_moves_must_be_in_the_book():
    ok = game(1, [move("book", "opening", 0, uci="e2e4")] + [move()] * 5)
    c = by_id(metrics.analyse([ok], CFG, dict(META, games=1)))["book"]
    assert c["status"] == "pass"
    bad = game(2, [move("book", "opening", 0)] + [move()] * 5)
    bad["moves"][0]["uci"] = "a2a3"  # not in the sample book
    c = by_id(metrics.analyse([bad], CFG, dict(META, games=1)))["book"]
    assert c["status"] == "fail"
    none = game(3, [move()] * 5)
    assert by_id(metrics.analyse([none], CFG, dict(META, games=1)))["book"]["status"] == "warn"


# ----------------------------------------------------------------- page and wording

def test_page_and_summary_render_without_network_or_errors():
    games = [game(i, [move("book", "opening", 0, uci="e2e4")] + [move("normal", "middlegame", 30)] * 30
                  + [move("blunder", "middlegame", 250, budget=1, engine={"glance_cp": 20, "glance_best_cp": 35},
                          why={"san": "Qb7", "best_san": "Nc4", "reply_san": "h4", "captured": None, "material_swing": 0})]
                  + [move("normal", "endgame", 5)] * 30, budget=1) for i in range(1, 7)]
    res = metrics.analyse(games, CFG, dict(META, games=6))
    res["meta"] = dict(META, games=6)
    res["verdict"] = metrics.verdict(res["checks"])
    html_text = page.render(res, games, None)
    assert "<!doctype html>" in html_text and "Moodfish test report" in html_text
    assert "http://" not in html_text and "https://" not in html_text   # fully self-contained
    assert "Every blunder, in plain words" in html_text and "looked fine" in html_text
    prev = json.loads(json.dumps(res))
    again = page.render(res, games, prev)
    assert "Compared with the previous run" in again and "Before" in again
    text = summary.plain_summary(res, prev)
    assert "WHAT PASSED" in text and "WHAT DID NOT PASS" in text and "VERSUS PREVIOUS RUN" in text


def test_blunder_story_explains_why_it_looked_fine():
    m = move("blunder", loss=290, best_cp=40, played_cp=-250,
             engine={"glance_cp": 25, "glance_best_cp": 40},
             why={"san": "Bd7", "best_san": "Be6", "reply_san": "Nxe5", "captured": "knight", "material_swing": -3, "mate_against": False})
    m["best_cp"], m["played_cp"] = 40, -250
    s = summary.blunder_story(m, None)
    assert "Bd7" in s and "Be6" in s and "2.9 pawns" in s
    assert "looked fine" in s and "Nxe5" in s and "3 points" in s
    mate = dict(m, why={"san": "Qh5", "reply_san": "Qxh7#", "mate_against": True})
    assert "forced checkmate" in summary.blunder_story(mate, None)


def test_specs_alternate_colours_and_cycle_levels():
    class A:
        games, movetime, opp_movetime, judge_depth, max_plies = 12, 0.1, 0.1, 8, 100
    specs = build_specs(A, REPO / "reports" / "x", REPO / "config.toml", [1600, 2000, 2400], 5)
    assert [s["opp_elo"] for s in specs[:6]] == [1600, 2000, 2400, 1600, 2000, 2400]
    assert [s["color"] for s in specs[:6]] == ["white"] * 3 + ["black"] * 3
    assert len({s["seed"] for s in specs}) == 12 and all(s["seed"] > 0 for s in specs)


# ----------------------------------------------------------------- a real (short) run

@requires_stockfish
def test_end_to_end_run_writes_every_file(tmp_path):
    code = main(["--games", "2", "--levels", "1320", "--movetime", "0.05", "--opp-movetime", "0.02",
                 "--judge-depth", "6", "--max-plies", "24", "--workers", "2", "--no-tests",
                 "--label", "e2e", "--seed", "42", "--out", str(tmp_path)])
    assert code == 0
    run = next(tmp_path.iterdir())
    for name in ("report.html", "results.json", "summary.txt", "games.pgn", "moves.jsonl"):
        assert (run / name).stat().st_size > 0, name
    res = json.loads((run / "results.json").read_text())
    assert res["meta"]["label"] == "e2e" and res["meta"]["seed"] == 42
    assert {c["id"] for c in res["checks"]} >= {"strength", "errors", "dice", "clean", "accuracy", "tilt", "book", "variety"}
    assert res["metrics"]["completed"] == 2 and res["metrics"]["errors"] == 0, res["games"]
    moves = [json.loads(l) for l in (run / "moves.jsonl").read_text().splitlines()]
    assert moves and all(m["kind"] is not None and m["loss"] >= 0 for m in moves)  # every move matched to its decision-log row
    assert (run / "games.pgn").read_text().count("[Event ") == 2
