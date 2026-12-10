"""The milestone 1.5 test report: its maths, its checks, its page, and a short real run."""

from __future__ import annotations

import json
import random

import pytest

from conftest import REPO, requires_stockfish
from test_mate_find import maia_installed
from moodfish.config import load_config
from moodfish.report import metrics, page, summary
from moodfish.report.cli import build_sessions, main
from moodfish.report.runner import check_session, prepare_session_file, set_gap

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


def test_forced_moves_do_not_end_a_tilt():
    # Seen in a real run: a forced move logs no tilt value in the middle of a 5-move tilt.
    ms = [move("blunder"), move(tilt=1.0), move(tilt=0.8), move("only"), move(tilt=0.4), move(tilt=0.2), move()]
    assert metrics.tilt_lengths(ms) == [(5, False)]
    unknown = [move("blunder"), move(tilt=1.0), move("only"), move("only"), move()]
    assert metrics.tilt_lengths(unknown) == [(1, True)]      # could have been 3: not judged
    long_enough = [move("blunder"), move(tilt=1.0), move(tilt=0.67), move(tilt=0.33), move("only"), move()]
    assert metrics.tilt_lengths(long_enough) == [(3, False)]


def test_one_sided_results_do_not_pass_the_strength_check():
    g = [game(i, [move()] * 4, "win", opp=1600) for i in range(1, 4)]
    c = by_id(metrics.analyse(g, CFG, dict(META, games=3)))["strength"]
    assert c["status"] == "na" and "one-sided" in c["headline"]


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
    assert c["counts"]["status"] == "na"            # F3: no blundering game to count
    assert c["clean"]["status"] == "fail" and "chance_per_move" in c["clean"]["fix"]
    assert "target is 50%" in c["clean"]["headline"]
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
    # I5: ordinary mistakes are information, not a target; planned blunders stay out of the count.
    assert c["status"] == "pass" and "of 96 ordinary moves" in c["headline"] and c["title"].startswith("Ordinary mistakes")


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
        return metrics.analyse(gs, CFG, dict(META, games=30))
    neg, pos = batch(-1), batch(+1)
    assert neg["metrics"]["form_r"] < -0.3 and pos["metrics"]["form_r"] > 0.3
    # Y2: form check is information only (pass with 20+ games regardless of sign)
    assert by_id(neg)["form"]["status"] == "pass" and by_id(pos)["form"]["status"] == "pass"
    assert "information only" in by_id(pos)["form"]["headline"] and by_id(pos)["form"]["fix"] is None


def test_book_moves_must_be_in_the_book():
    # The small sample book, whatever book the folder's config.toml uses (an engine version's is the blended one).
    cfg = dict(CFG, book=dict(CFG["book"], path="data/sample_book.json"))
    ok = game(1, [move("book", "opening", 0, uci="e2e4")] + [move()] * 5)
    c = by_id(metrics.analyse([ok], cfg, dict(META, games=1)))["book"]
    assert c["status"] == "pass"
    bad = game(2, [move("book", "opening", 0)] + [move()] * 5)
    bad["moves"][0]["uci"] = "a2a3"  # not in the sample book
    c = by_id(metrics.analyse([bad], cfg, dict(META, games=1)))["book"]
    assert c["status"] == "fail"
    none = game(3, [move()] * 5)
    assert by_id(metrics.analyse([none], cfg, dict(META, games=1)))["book"]["status"] == "warn"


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
    assert page.render(prev, [], None).count("<path class=\"bar\"") == html_text.count("<path class=\"bar\"")  # reloaded from disk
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


def test_plan_groups_games_into_sessions():
    class A:
        games, movetime, opp_movetime, judge_depth, max_plies = 120, 0.1, 0.1, 8, 100
    args = (A, REPO / "reports" / "x", REPO / "config.toml", [1600, 2000, 2400], 5, CFG["session"])
    sessions = build_sessions(*args)
    specs = [g for sess in sessions for g in sess["games"]]
    assert [s["index"] for s in specs] == list(range(1, 121))
    assert [s["opp_elo"] for s in specs[:6]] == [1600, 2000, 2400, 1600, 2000, 2400]
    assert [s["color"] for s in specs[:6]] == ["white"] * 3 + ["black"] * 3
    assert len({s["seed"] for s in specs}) == 120 and all(s["seed"] > 0 for s in specs)
    assert 14 <= len(sessions) <= 28                                  # about 6 games each
    assert len({s["state_file"] for s in sessions}) == len(sessions)
    for k, sess in enumerate(sessions, 1):
        assert sess["session_index"] == k and sess["break_gap_minutes"] == 17.5
        assert [g["game_in_session"] for g in sess["games"]] == list(range(1, len(sess["games"]) + 1))
        assert not sess["games"][0]["break_before"]
    assert any(g["break_before"] for g in specs)
    assert build_sessions(*args) == sessions                          # same seed, same plan


def test_session_file_preparation_and_bookkeeping_check(tmp_path):
    path = tmp_path / "s" / "session.json"
    prepare_session_file(path, 4)
    from moodfish.seeding import master_seed
    from moodfish.session import SessionManager
    info = SessionManager(path, CFG["session"]).start_game(master_seed(1)[0])
    assert (info.session_index, info.game_in_session, info.after_break) == (4, 1, False)
    set_gap(path, 17.5)
    info = SessionManager(path, CFG["session"]).start_game(master_seed(2)[0])
    assert (info.session_index, info.game_in_session, info.after_break) == (4, 2, True)
    set_gap(path, 0)
    info = SessionManager(path, CFG["session"]).start_game(master_seed(3)[0])
    assert (info.game_in_session, info.after_break) == (3, False)

    spec = {"session_index": 4, "game_in_session": 2, "session_length": 5, "break_before": True}
    good = {"event": "game", "session_index": 4, "game_in_session": 2, "after_break": True}
    rec = {"errors": []}
    check_session(rec, spec, good, True)
    assert rec["errors"] == [] and rec["session"]["session_length"] == 5
    rec = {"errors": []}
    check_session(rec, spec, dict(good, game_in_session=1), True)
    assert "game_in_session" in rec["errors"][0]
    rec = {"errors": []}
    check_session(rec, spec, None, False)                             # an older engine: not an error
    assert rec["errors"] == [] and rec["session"] is None


def test_correlation_helpers():
    assert metrics.pearson([(1, 1), (2, 2), (3, 3)]) == pytest.approx(1.0)
    assert metrics.pearson([(1, 5), (2, 5), (3, 5)]) is None
    assert metrics.categorical_autocorr(["a"] * 20) is None           # never changes: N/A
    assert metrics.categorical_autocorr(list("ab") * 30) == pytest.approx(-1.0, abs=0.05)
    assert metrics.categorical_autocorr(list("a" * 30 + "b" * 30)) > 0.9
    assert metrics.near_zero(0.03, 500, 0.05) == "pass"
    assert metrics.near_zero(0.2, 30, 0.05) == "na"                   # within chance for 30 pairs
    assert metrics.near_zero(0.15, 200, 0.1) == "warn"
    assert metrics.near_zero(0.5, 200, 0.1) == "fail"
    assert metrics.near_zero(0.9, 5, 0.1) == "na"
    assert metrics.worst(["pass", "na", "fail"]) == "fail" and metrics.worst(["pass", "na"]) == "na"


def _session_games(form_of, n_sessions=30, length=6):
    games, index = [], 1
    for k in range(1, n_sessions + 1):
        for pos in range(1, length + 1):
            f = form_of(k, pos)
            g = game(index, [move(loss=max(0.0, 60.0 - f / 3))] * 4)   # play follows the form: better form, less loss
            g["session"] = {"session_index": k, "game_in_session": pos, "form_elo": f, "after_break": False}
            games.append(g)
            index += 1
    return games


def test_session_checks_see_shared_form():
    rng = random.Random(3)
    base = {k: rng.gauss(0, 50) for k in range(1, 31)}
    shared = _session_games(lambda k, pos: base[k] + rng.gauss(0, 10))
    res_shared = metrics.analyse(shared, CFG, dict(META, games=len(shared)))
    c = by_id(res_shared)
    assert c["session_in"]["status"] == "pass" and res_shared["metrics"]["sessions"]["within_r"] > 0.2
    assert c["session_out"]["status"] in ("pass", "na") and "95% interval" in c["session_out"]["headline"]
    unshared = _session_games(lambda k, pos: rng.gauss(0, 50))
    res_unshared = metrics.analyse(unshared, CFG, dict(META, games=len(unshared)))
    # Y2: session_in is information only (stays pass even when within_r is near zero)
    assert by_id(res_unshared)["session_in"]["status"] == "pass" and res_unshared["metrics"]["sessions"]["within_r"] < 0.2
    drifting = _session_games(lambda k, pos: k * 10 + rng.gauss(0, 5))   # carries over between sessions
    assert by_id(metrics.analyse(drifting, CFG, dict(META, games=len(drifting))))["session_out"]["status"] == "fail"
    old = [game(i, [move()] * 4) for i in range(1, 5)]
    c = by_id(metrics.analyse(old, CFG, dict(META, games=4)))
    assert c["session_in"]["status"] == "na" and "no sessions" in c["session_in"]["headline"]


def test_autocorrelation_check_catches_alternating_blunders():
    games = []
    for i in range(1, 121):
        blunders = [move("blunder", loss=200, budget=1)] if i % 2 else [move()]
        g = game(i, [move()] * 3 + blunders)
        g["moves"][0]["uci"] = "e2e4" if i % 3 else "d2d4"
        games.append(g)
    c = by_id(metrics.analyse(games, CFG, dict(META, games=120)))["autocorr"]
    assert c["status"] == "fail" and "r = -1.00" in c["headline"]
    short = by_id(metrics.analyse(games[:40], CFG, dict(META, games=40)))["autocorr"]
    assert "C18 asks for 100" in short["headline"]


def spot(kind="mate", kept=True, saw=True, **kw):
    extra = {"mate_find_roll": kind != "mate_miss"} if saw else {}
    return move(kind, "endgame", 0, mate_pos=True, mate_kept=kept, saw_mate=saw, mate_in=3 if saw else None, **extra, **kw)


def test_mate_check_compares_with_the_expected_miss_rate():
    def check(rows):
        return by_id(metrics.analyse([game(1, rows)], CFG, dict(META, games=1)))["mates"]
    on_target = check([spot() for _ in range(85)] + [spot("mate_miss", False, mate_miss_source="maia_top") for _ in range(15)])
    assert on_target["status"] == "pass" and "expected 15.0%" in on_target["headline"]
    assert check([spot() for _ in range(100)])["status"] == "fail"       # never misses: 0 vs 15 expected
    unsafe = check([spot() for _ in range(84)] + [spot("mate_miss", False, allows_mate=True) for _ in range(16)])
    assert unsafe["status"] == "fail" and "never happen" in unsafe["headline"]
    # Blunders raise the expected rate: b + (1 - b) x 0.15 with b = 20 / 100 = 0.32.
    mixed = check([spot() for _ in range(68)] + [spot("blunder", False) for _ in range(20)]
                  + [spot("mate_miss", False) for _ in range(12)])
    assert mixed["status"] == "pass" and "expected 32.0%" in mixed["headline"]
    unseen_only = check([spot() for _ in range(85)] + [spot("mate_miss", False) for _ in range(15)]
                        + [spot("normal", False, False) for _ in range(5)])
    assert unseen_only["status"] == "pass" and "5 more moves where only the judge saw a mate" in unseen_only["details"][0]
    old = check([move("mate", "endgame", 0, mate_pos=True, mate_kept=True, saw_mate=True) for _ in range(30)])
    assert old["status"] == "na" and "not a pass" in old["headline"]
    assert check([spot() for _ in range(5)])["status"] == "na"
    # W5: slips (no find roll, not a blunder) stay out of the base and are listed by kind in the seen-mate table.
    with_slips = ([spot() for _ in range(70)] + [spot("mate_miss", False, mate_miss_source="maia_top") for _ in range(30)]
                  + [move("slip", "endgame", 200, mate_pos=True, mate_kept=False, saw_mate=True, mate_find_roll=None) for _ in range(25)])
    res_w5 = metrics.analyse([game(1, with_slips)], dict(CFG, mate=dict(CFG["mate"], find_mate_probability=0.70)), dict(META, games=1))
    c_w5 = by_id(res_w5)["mates"]
    m_w5 = res_w5["metrics"]["mates"]
    assert c_w5["status"] == "pass" and "100 in W5 base" in c_w5["headline"] and "slip 25" in c_w5["headline"]
    assert m_w5["base"] == 100 and m_w5["roll_miss_rate"] == pytest.approx(0.30) and m_w5["other_seen"] == {"slip": 25}
    assert any(r["kind"] == "slip" and r["roll"] is None and not r["in_base"] and r["count"] == 25 for r in m_w5["table"])
    res_w5["meta"], res_w5["verdict"] = dict(META, games=1), metrics.verdict(res_w5["checks"])
    assert "Forced mates seen by Moodfish (F1)" in page.render(res_w5, [], None)
    assert "FORCED MATES SEEN (F1, W5)" in summary.plain_summary(res_w5)


def test_blunder_counts_follow_f3():
    ok = [game(i, [move()] * 5 + [move("blunder", loss=200, budget=1)], budget=1) for i in range(1, 11)] \
        + [game(i, [move()] * 6) for i in range(11, 21)]
    c = by_id(metrics.analyse(ok, CFG, dict(META, games=20)))
    assert c["clean"]["status"] == "pass" and c["counts"]["status"] == "pass"
    assert "10 of 20 games (50%) had a blunder" in c["clean"]["headline"]


def test_blunder_roll_diagnostics_follow_f2():
    rows = [move(blunder_roll=True, blunder_fired=False) for _ in range(6)] \
        + [move(blunder_roll=True, blunder_fired=True, blunder_reason="no_move_in_range") for _ in range(2)] \
        + [move(blunder_roll=True, blunder_fired=True, blunder_reason="allows_mate")] \
        + [move("blunder", loss=300, budget=1, blunder_roll=True, blunder_fired=True)]
    res = metrics.analyse([game(1, rows, budget=1)], CFG, dict(META, games=1, config="config.toml"))
    r = res["metrics"]["blunder_rolls"]
    assert (r["eligible"], r["fired"], r["played"], r["execution"]) == (10, 4, 1, 0.25)
    assert r["reasons"] == {"no_move_in_range": 2, "allows_mate": 1}
    res["meta"], res["verdict"] = dict(META, games=1, config="config.toml"), metrics.verdict(res["checks"])
    text = summary.plain_summary(res)
    assert "Preset config.toml: 4 blunder rolls fired" in text and "allows_mate]: 1" in text
    assert "Blunder rolls (F2)" in page.render(res, [], None)
    old = metrics.analyse([game(1, [move()] * 4)], CFG, dict(META, games=1))["metrics"]["blunder_rolls"]
    assert old == {"logged": False}


def test_maia_check_and_strength_on_maia_scale():
    good = [game(i, [move(prior="maia", maia_covered=0.7, maia_top_in_candidates=True)] * 5) for i in range(1, 3)]
    c = by_id(metrics.analyse(good, CFG, dict(META, games=2)))["maia"]
    assert c["status"] == "pass" and "70%" in c["details"][0]
    bad = [game(1, [move(prior="stand_in")] * 3 + [move(prior="maia")] * 3)]
    assert by_id(metrics.analyse(bad, CFG, dict(META, games=1)))["maia"]["status"] == "fail"
    maia_games = [game(i, [move()] * 4, "win" if i % 2 else "loss", opp=1700) for i in range(1, 25)]
    for g in maia_games:
        g["opp_kind"] = "maia"
    sf_games = [game(i, [move()] * 4, "win", opp=1600) for i in range(25, 33)]
    res = metrics.analyse(maia_games + sf_games, CFG, dict(META, games=32))
    s = by_id(res)["strength"]
    assert "Maia's human-rating scale" in s["headline"] and s["status"] == "pass"
    assert {x["label"] for x in res["metrics"]["levels"]} == {"Maia 1700", "Stockfish 1600"}


def test_mate_test_result_is_reported():
    result = {"expected": 0.85, "maia": True, "problems": [], "by_length": {2: {"rate": 0.856, "trials": 800},
                                                                           3: {"rate": 0.849, "trials": 800}}}
    c = by_id(metrics.analyse([game(1, [move()] * 4)], CFG, dict(META, games=1, mate_test=result)))["mate_test"]
    assert c["status"] == "pass" and "85.6%" in c["headline"]
    broken = dict(result, problems=["Qg5: this miss lets the opponent mate"])
    c = by_id(metrics.analyse([game(1, [move()] * 4)], CFG, dict(META, games=1, mate_test=broken)))["mate_test"]
    assert c["status"] == "fail"


def test_across_session_interval_rule():
    assert metrics.interval_status((-0.08, 0.09)) == "pass"
    assert metrics.interval_status((0.07, 0.4)) == "fail"
    assert metrics.interval_status((-0.5, -0.06)) == "fail"
    assert metrics.interval_status((-0.28, 0.41)) == "na"
    assert metrics.interval_status(None) == "na"
    lo, hi = metrics.fisher_interval(0.07, 33)
    assert lo < -0.25 and hi > 0.35


def test_not_built_list_is_reported_and_fix_text_follows_d4():
    res = metrics.analyse([game(i, [move()] * 12, budget=1) for i in range(1, 9)], CFG, dict(META, games=8))
    names = " ".join(x["name"] for x in res["not_built"])
    assert "Seed sweep" in names and "Config consistency" in names and "strict session independence" in names
    assert len(res["not_built"]) >= 8 and all(x["status"] in ("parked (Addenda J2 and P1)", "not built yet") for x in res["not_built"])
    fix = by_id(res)["clean"]["fix"]
    assert "chance_per_move" in fix and "when the game starts" not in fix
    res["meta"], res["verdict"] = dict(META, games=8), metrics.verdict(res["checks"])
    assert "NOT YET BUILT" in summary.plain_summary(res)
    assert "Not yet built, so not tested" in page.render(res, [], None)


# ----------------------------------------------------------------- a real (short) run

@requires_stockfish
def test_end_to_end_run_writes_every_file(tmp_path):
    maia = maia_installed()
    code = main(["--games", "2", "--levels", "1320", "--maia-levels", "1100" if maia else "", "--movetime", "0.05",
                 "--opp-movetime", "0.02", "--judge-depth", "6", "--max-plies", "24", "--workers", "2", "--no-tests",
                 "--no-mate-test", "--label", "e2e", "--seed", "42", "--out", str(tmp_path)])
    assert code == 0
    run = next(tmp_path.iterdir())
    for name in ("report.html", "results.json", "summary.txt", "games.pgn", "moves.jsonl", "manifest.json"):
        assert (run / name).stat().st_size > 0, name
    res = json.loads((run / "results.json").read_text())
    assert res["meta"]["label"] == "e2e" and res["meta"]["seed"] == 42
    assert {c["id"] for c in res["checks"]} >= {"strength", "errors", "dice", "clean", "accuracy", "tilt", "book", "variety"}
    assert res["metrics"]["completed"] == 2 and res["metrics"]["errors"] == 0, res["games"]
    moves = [json.loads(l) for l in (run / "moves.jsonl").read_text().splitlines()]
    assert moves and all(m["kind"] is not None and m["loss"] >= 0 for m in moves)  # every move matched to its decision-log row
    assert (run / "games.pgn").read_text().count("[Event ") == 2
    if maia:
        assert {g["opp_kind"] for g in res["games"]} == {"sf", "maia"}
        assert any(m["prior"] == "maia" for m in moves) and "Maia 1100" in (run / "games.pgn").read_text()
    # Sessions: each game's place was confirmed by the engine itself, from the run's own state files.
    manifest = json.loads((run / "manifest.json").read_text())
    planned = [g for sess in manifest["sessions"] for g in sess["games"]]
    assert len(planned) == 2 and list((run / "sessions").glob("session*.json"))
    for g in planned:
        assert g["engine"]["session_index"] == g["session_index"] and g["engine"]["game_in_session"] == g["game_in_session"]
        assert g["engine"]["seed_option"] == g["engine_seed"] and len(g["engine"]["master_seed"]) == 64
    assert all("mate_pos" in m for m in moves)
    assert str(tmp_path) not in manifest["config"]


# ----- I5 ------------------------------------------------------------------

def test_maia_yardstick_shows_maias_rates_next_to_moodfishs():
    games = []
    for i in range(1, 7):
        g = game(i, [move("normal", loss=10)] * 8 + [move("normal", loss=300)], opp=1500)
        g["opp_kind"] = "maia"
        g["opp_moves"] = [{"ply": n * 2 + 1, "number": n + 1, "phase": "middlegame", "loss": loss, "loss12": loss, "rejudged": False}
                          for n, loss in enumerate([0, 5, 80, 200, 0, 30, 120, 0, 0, 0])]
        games.append(g)
    c = by_id(metrics.analyse(games, CFG, dict(META, games=6)))
    assert c["yardstick"]["status"] == "pass" and "Maia 1500" in c["yardstick"]["headline"]
    y = c["yardstick"]["details"][0]
    assert "50-150 cp on 20.0% of moves, 150+ cp on 10.0%" in y         # of Maia's 10 moves: 80 and 120 are mid, 200 is big
    no_maia = by_id(metrics.analyse([game(1, [move()] * 4)], CFG, dict(META, games=1)))["yardstick"]
    assert no_maia["status"] == "na"


def test_session_checks_use_play_and_show_form_as_a_detail():
    rng = random.Random(5)
    games = _session_games(lambda k, pos: rng.gauss(0, 50))        # form shared by nobody, and loss follows form: no pattern in play
    c = by_id(metrics.analyse(games, CFG, dict(META, games=len(games))))
    assert "In play" in c["session_in"]["headline"] and "form setting" in c["session_in"]["details"][0]


def test_mate_labels_are_counted():
    rows = [spot() for _ in range(8)] + [spot("mate_miss", False, mate_miss_source="maia_top") for _ in range(2)]
    for r in rows:
        r["mate_label"] = "mate_kept" if r["mate_kept"] else "mate_lost"
    c = by_id(metrics.analyse([game(1, rows)], CFG, dict(META, games=1)))["mates"]
    assert "mate_kept 8, mate_lost 2" in " ".join(c["details"])


def test_book_exit_reasons(tmp_path):
    import json
    import chess
    from moodfish.report import runner
    board = chess.Board()
    book = {"format": 1, "positions": {board.epd(): {"games": 9, "moves": {"e2e4": 9}}}}
    board.push_san("e4")
    book["positions"][board.epd()] = {"games": 2, "moves": {"e7e5": 2}}   # below min_games 3
    (tmp_path / "book.json").write_text(json.dumps(book), encoding="utf-8")
    toml = "[book]\npath = '" + (tmp_path / "book.json").as_posix() + "'\nmax_ply = 4\nmin_games = 3\n"
    (tmp_path / "c.toml").write_text(toml, encoding="utf-8")
    spec = {"config": str(tmp_path / "c.toml")}
    start, after_e4 = chess.Board(), board.copy()
    after_e4_e5_nf3 = chess.Board()
    for san in ("e4", "e5", "Nf3", "Nc6"):
        after_e4_e5_nf3.push_san(san)
    odd = chess.Board(); odd.push_san("a3")
    row = lambda b, kind="normal": {"fen": b.fen(), "kind": kind}
    assert runner.book_exit([row(start, "book"), row(odd)], spec) == {"ply": 1, "kind": "normal", "reason": "opponent_not_in_book"}
    assert runner.book_exit([row(start, "book"), row(after_e4)], spec)["reason"] == "below_min_games"
    assert runner.book_exit([row(after_e4_e5_nf3)], spec)["reason"] == "book_ran_out"
    assert runner.book_exit([row(start, "book")], spec) is None


from conftest import requires_stockfish


@requires_stockfish
def test_moves_losing_100_cp_or_more_are_rejudged_deeper():
    import chess
    import chess.engine
    from conftest import stockfish_path
    from moodfish.report import runner
    judge = chess.engine.SimpleEngine.popen_uci(str(stockfish_path()))
    try:
        board = chess.Board("rnbqkbnr/pppp1ppp/8/4p3/6P1/5P2/PPPPP2P/RNBQKBNR b KQkq - 0 2")   # 2...Qh4# is available
        _, _, _, quick, rejudged = runner.judge_move(judge, board, chess.Move.from_uci("a7a6"), chess.BLACK, 12)
        assert rejudged and quick >= 100
        board = chess.Board()
        _, _, _, quick, rejudged = runner.judge_move(judge, board, chess.Move.from_uci("e2e4"), chess.WHITE, 12)
        assert not rejudged and quick < 100
    finally:
        judge.quit()


def test_report_has_a_dark_mode_switch(tmp_path):
    """The page follows the system's light or dark setting by default and has a switch (auto, light, dark) that remembers the choice."""
    import json
    run = sorted((REPO / "reports" / "baseline-before-3.5").glob("results.json"))[0]
    res = json.loads(run.read_text(encoding="utf-8"))
    html_text = page.render(res, [], None)
    assert "id='theme'" in html_text and "moodfish-theme" in html_text
    assert 'prefers-color-scheme:dark' in html_text and ':root[data-theme="dark"] .rep' in html_text
    # the saved choice is applied in the head, before the body is drawn
    assert html_text.index("moodfish-theme") < html_text.index("<body")


def test_q1_slips_are_counted_apart_from_the_per_game_blunders():
    games = []
    for i in range(1, 41):
        ms = [move(zeitnot_active=False, think_ms=1000) for _ in range(20)]
        ms += [move(zeitnot_active=True, think_ms=200) for _ in range(5)]
        if i % 4 == 0:
            ms[-1] = move("slip", phase="endgame", loss=300, zeitnot_active=True, think_ms=200, slip_fired=True)
        if i % 10 == 0:
            ms[3] = move("blunder", loss=300, zeitnot_active=False, think_ms=1000, budget=1)
        games.append(game(i, ms, budget=1 if i % 10 == 0 else 0))
    res = metrics.analyse(games, CFG, dict(META, games=40, clock={"initial_ms": 600000, "inc_ms": 0, "label": "10+0", "class": "rapid"}))
    assert res["metrics"]["blunders_total"] == 4               # F3 counts only the per-game blunders
    z = res["metrics"]["rt"]["zeitnot"]
    assert z["slips"] == 10 and z["blunder_rate"] == pytest.approx(10 / 200)
    card = by_id(res)["a11_zeitnot"]
    assert card["status"] == "pass" and "slips" in card["headline"]


def test_w3_w4_clock_reweighting_long_think_card_and_pooling(tmp_path):
    from moodfish.report import pool
    # Build two 10+0 runs with different game lengths and long thinks (> 60s) + zeitnot 150+ cp moves
    human_base = {
        "presets": {
            "default": {
                "aim": 1700, "tc": "10+0", "resign_share_not_time": 0.72, "draw_share": 0.05,
                "time_loss_share_of_losses": 0.11,
                "clock_left": {
                    "sides": 1000,
                    "overall": {"n": 1000, "mean": 0.50},
                    "by_plies": {
                        "<=60": {"n": 500, "share_of_sides": 0.5, "mean": 0.70},
                        "61-90": {"n": 500, "share_of_sides": 0.5, "mean": 0.30},
                        "91-120": {"n": 0, "share_of_sides": 0.0, "mean": None},
                        ">120": {"n": 0, "share_of_sides": 0.0, "mean": None},
                    },
                },
                "judged_losses": {"resign_10pct_share": 0.16, "resign_10pct_ci": [0.11, 0.22], "hopeless_moves_mean": 0.34},
                "judged_zeitnot": {"zeitnot": {"moves": 100, "big_150_count": 10, "big_150_rate": 0.10},
                                   "other": {"moves": 1000, "big_150_count": 120, "big_150_rate": 0.12}, "ratio": 0.83},
            }
        },
        "thinks_by_tc": {
            "10+0": {"overall": {"sides": 1000, "side_over_10pct_share": 0.16, "side_over_10pct_ci": [0.14, 0.19],
                                 "p99_share": 0.085, "p999_share": 0.17}}
        },
    }
    clock_spec = {"initial_ms": 600_000.0, "inc_ms": 0.0, "label": "10+0", "class": "rapid"}
    run_dirs = []
    for r_i, seed in enumerate((20261210, 20261211), 1):
        gs = []
        # 2 short games (plies 40, clock end 70% = 420s) + 6 longer games (plies 80, clock end 30% = 180s) -> raw 40%, reweighted 50%!
        for i in range(1, 9):
            short = i <= 2
            ms = [move(zeitnot_active=False, think_ms=70_000 if i == 1 else 5_000, loss=200 if (i == 1 and m_i == 0) else 10)
                  for m_i in range(18)]
            ms += [move(zeitnot_active=True, think_ms=2_000, loss=200 if i % 2 == 0 else 10) for _ in range(2)]
            g = game(i, ms, result="win", opp=1700)
            g["plies"] = 40 if short else 80
            g["clock"] = {"initial_ms": 600_000.0, "inc_ms": 0.0, "end_ms": 420_000.0 if short else 180_000.0, "flagged": False}
            g["session"] = {"session_index": 1, "game_in_session": i, "form_elo": 0, "after_break": False}
            gs.append(g)
        res = metrics.analyse(gs, CFG, dict(META, games=8, seed=seed, clock=clock_spec, config="config.toml"), human_baseline=human_base)
        res["meta"] = dict(META, games=8, seed=seed, clock=clock_spec, config="config.toml")
        res["verdict"] = metrics.verdict(res["checks"])
        c = by_id(res)
        assert c["a11_clock"]["status"] == "pass"
        assert res["metrics"]["rt"]["clock"]["reweighted_fraction"] == pytest.approx(0.50)
        assert res["metrics"]["rt"]["clock"]["fraction"] == pytest.approx(0.40)
        assert c["w6_long_think"]["status"] == "pass"   # 1/8 = 12.5% near 16%
        assert res["metrics"]["rt"]["zeitnot"]["judged_150"]["ratio"] is not None

        rd = tmp_path / f"run{r_i}"
        rd.mkdir()
        (rd / "results.json").write_text(json.dumps(res), encoding="utf-8")
        with open(rd / "moves.jsonl", "w", encoding="utf-8") as fh:
            for g in gs:
                for mv in g["moves"]:
                    fh.write(json.dumps({"game": g["index"], **mv}) + "\n")
        run_dirs.append(rd)

    pooled, pgames = pool.pool_runs(run_dirs, label="pooled-test", cfg=CFG, human_baseline=human_base)
    assert len(pgames) == 16 and len({g["index"] for g in pgames}) == 16
    assert len({g["session"]["session_index"] for g in pgames}) == 2   # sessions from run 1 & run 2 kept distinct!
    ivs = pooled["metrics"]["intervals"]
    assert ivs["clock_left_reweighted"]["est"] == pytest.approx(0.50)
    assert ivs["thinks_over_10pct_sides"]["est"] == pytest.approx(2 / 16)
    # X3: short games (<=60 plies, n=4 total, 2 long thinks -> 50%) weighted 0.5 + longer games (0%) weighted 0.5 -> 25%
    assert ivs["thinks_over_10pct_reweighted"]["est"] == pytest.approx(0.25)
    assert ivs["q1_judged_150_ratio"]["lo"] is not None
    assert "Pooled Report: pooled-test" in pool.render_intervals_markdown(pooled)


def test_n3_blunder_error_range_clusters_over_sessions():
    # 10 sessions x 6 games = 60 games, exact 50% blundering, completely clustered by session (0% vs 100%)
    gs = []
    for s_idx in range(10):
        dirty = s_idx < 5
        for g_in in range(1, 7):
            ms = [move(kind="blunder" if (dirty and j == 0) else "normal", loss=200 if (dirty and j == 0) else 10) for j in range(4)]
            g = game(s_idx * 6 + g_in, ms, budget=1 if dirty else 0)
            g["session"] = {"session_index": s_idx + 1, "game_in_session": g_in, "form_elo": -100 if dirty else 100,
                            "slip_multiplier": 1.4 if dirty else 0.6, "after_break": False}
            gs.append(g)
    res = metrics.analyse(gs, CFG, META, human_baseline=None)
    f3_card = by_id(res)["clean"]
    assert "10 sessions" in " ".join(f3_card["details"])
    _, se_sess, ci_sess, n_sess = metrics.session_share_stats(gs, lambda g: g["blunders"] > 0)
    assert n_sess == 10 and se_sess > 0.12   # naive binomial SE would be ~0.065; cluster SE over 10 sessions is ~0.167
    assert ci_sess[0] < 0.25 and ci_sess[1] > 0.75


def test_y2_mood_check_measures_bad_vs_good_day_blunder_rate():
    # No logged slip multipliers -> na
    assert by_id(metrics.analyse([game(1, [move()] * 4)], CFG, dict(META, games=1)))["mood"]["status"] == "na"

    # Strict > 1.2 and < 0.8 boundaries: games at 1.2 and 0.8 are excluded from both buckets
    def make_batch(bad_hits, bad_n, good_hits, good_n):
        gs = []
        idx = 1
        for i in range(bad_n):
            bl = [move("blunder", loss=200, budget=1)] if i < bad_hits else [move()]
            g = game(idx, [move()] * 3 + bl, budget=1 if i < bad_hits else 0)
            g["session"] = {"session_index": 1 + i // 4, "game_in_session": (i % 4) + 1, "form_elo": -100,
                            "slip_multiplier": 1.35, "after_break": False}
            g["slip_multiplier"] = 1.35
            gs.append(g)
            idx += 1
        for i in range(good_n):
            bl = [move("blunder", loss=200, budget=1)] if i < good_hits else [move()]
            g = game(idx, [move()] * 3 + bl, budget=1 if i < good_hits else 0)
            g["session"] = {"session_index": 100 + i // 4, "game_in_session": (i % 4) + 1, "form_elo": 100,
                            "slip_multiplier": 0.65, "after_break": False}
            g["slip_multiplier"] = 0.65
            gs.append(g)
            idx += 1
        # Boundary games right on 1.2 and 0.8 must not enter bad or good buckets
        for mult in (1.2, 0.8):
            g = game(idx, [move()] * 4)
            g["slip_multiplier"] = mult
            gs.append(g)
            idx += 1
        return metrics.analyse(gs, CFG, dict(META, games=len(gs)))

    few = make_batch(4, 8, 2, 12)
    assert by_id(few)["mood"]["status"] == "na"
    good_res = make_batch(14, 20, 4, 20)   # 70% vs 20% = 3.5x >= 1.5x
    mood_card = by_id(good_res)["mood"]
    assert mood_card["status"] == "pass" and "3.50x" in mood_card["headline"]
    assert good_res["metrics"]["mood"]["bad_games"] == 20 and good_res["metrics"]["mood"]["good_games"] == 20
    from moodfish.report import pool
    good_res["meta"] = dict(META, games=42, run_dirs=["r1"], seeds=[1])
    good_res["verdict"] = metrics.verdict(good_res["checks"])
    ivs = pool.compute_pooled_intervals(good_res["games"], good_res, CFG)
    assert ivs["mood_ratio"]["est"] == pytest.approx(3.5) and ivs["mood_ratio"]["lo"] is not None
    assert "N3 mood: bad/good blunder ratio" in pool.render_intervals_markdown({**good_res, "metrics": {**good_res["metrics"], "intervals": ivs}})
    flat_res = make_batch(6, 20, 5, 20)    # 30% vs 25% = 1.2x < 1.5x
    assert by_id(flat_res)["mood"]["status"] == "fail"


def test_y3_autocorr_counts_only_across_session_boundaries():
    # Sessions of 6 games: strong within-session N3 clustering (100% blundering in even sessions, 0% in odd, except
    # balanced across boundaries) produces high all-games autocorr, while cross-session pairs stay near 0.
    gs = []
    idx = 1
    # Cycle session types across 40 sessions so consecutive sessions follow (0,0,1,1) -> 0 boundary corr
    sess_types = [0, 0, 1, 1] * 10
    for s_idx, is_bad in enumerate(sess_types, 1):
        for g_in in range(1, 7):
            ms = [move()] * 3 + ([move("blunder", loss=200, budget=1)] if is_bad else [move()])
            g = game(idx, ms, budget=1 if is_bad else 0)
            g["session"] = {"session_index": s_idx, "game_in_session": g_in, "form_elo": -100 if is_bad else 100,
                            "after_break": False}
            gs.append(g)
            idx += 1
    res_with_sess = metrics.analyse(gs, CFG, dict(META, games=len(gs)))
    c_with = by_id(res_with_sess)["autocorr"]
    had_row = res_with_sess["metrics"]["autocorr"]["series"][0]
    assert had_row["pairs"] == 39 and abs(had_row["r1"]) < 0.1 and c_with["status"] == "pass"
    # Without session labels, all 239 adjacent pairs count and strong within-session links trigger fail
    no_sess = [{k: v for k, v in g.items() if k != "session"} for g in gs]
    assert by_id(metrics.analyse(no_sess, CFG, dict(META, games=len(no_sess))))["autocorr"]["status"] == "fail"


def test_y4_f3_judged_on_95pct_interval():
    # 140 sessions x 5 games = 700 games; beginner clean_game_chance=0.2 (target 80%, +/-10pp -> [70%, 90%]).
    # Observed 485/700 = 69.3% (outside 10pp point estimate), while clustered 95% CI reaches above 70% -> pass!
    beg_cfg = dict(CFG, blunders=dict(CFG["blunders"], clean_game_chance=0.2, max=4))
    gs = []
    idx = 1
    for s_idx in range(1, 141):
        k_bl = 5 if s_idx <= 70 else 2 if s_idx <= 115 else 3 if s_idx <= 130 else 0
        for g_in in range(1, 6):
            has_bl = g_in <= k_bl
            ms = [move()] * 3 + ([move("blunder", loss=200, budget=1)] if has_bl else [move()])
            g = game(idx, ms, budget=1 if has_bl else 0)
            g["session"] = {"session_index": s_idx, "game_in_session": g_in, "form_elo": 0, "after_break": False}
            gs.append(g)
            idx += 1
    res = metrics.analyse(gs, beg_cfg, dict(META, games=len(gs)))
    assert by_id(res)["clean"]["status"] == "pass"
    # Far below target even with 95% CI (200/700 = 28.6%) -> fail
    far = []
    for idx_f, g in enumerate(gs, 1):
        gf = dict(g, moves=[move()] * 4 if idx_f > 200 else g["moves"])
        far.append(gf)
    assert by_id(metrics.analyse(far, beg_cfg, dict(META, games=len(far))))["clean"]["status"] == "fail"


def test_z3_quality_measures_interpolation_and_pool_intervals(tmp_path):
    from moodfish.report import pool, quality

    hq = {
        "bands": {
            "1100": {"band": "beginner", "aim": 1100, "z3": {"calm": {"moves": 100, "loss_150": {"share": 0.20}, "mean_loss": {"mean": 90.0}}}},
            "1700": {"band": "default", "aim": 1700, "z3": {"calm": {"moves": 100, "loss_150": {"share": 0.14}, "mean_loss": {"mean": 60.0}}}},
            "2000": {"band": "2000", "aim": 2000, "z3": {"calm": {"moves": 100, "loss_150": {"share": 0.10}, "mean_loss": {"mean": 45.0}}}},
            "2300": {"band": "strong", "aim": 2300, "z3": {"calm": {"moves": 100, "loss_150": {"share": 0.06}, "mean_loss": {"mean": 30.0}}}},
            "2500": {"band": "master", "aim": 2500, "z3": {"calm": {"moves": 100, "loss_150": {"share": 0.04}, "mean_loss": {"mean": 20.0}}}},
        }
    }
    # Inside 1700..2000 midpoint -> rating 1850, extrapolated=False
    r_mid = quality.interpolate_quality_rating(0.12, [(1100, 0.20), (1700, 0.14), (2000, 0.10), (2300, 0.06), (2500, 0.04)])
    assert r_mid["rating"] == pytest.approx(1850.0) and not r_mid["extrapolated"]
    # Better than 2500 (0.02 vs 0.04, end segment 2300->2500 drops 0.02 per 200 Elo) -> 2700 extrapolated
    r_hi = quality.interpolate_quality_rating(0.02, [(1100, 0.20), (1700, 0.14), (2000, 0.10), (2300, 0.06), (2500, 0.04)])
    assert r_hi["rating"] == pytest.approx(2700.0) and r_hi["extrapolated"]
    # Worse than 1100 -> extrapolated below 1100
    r_lo = quality.interpolate_quality_rating(0.26, [(1100, 0.20), (1700, 0.14), (2000, 0.10), (2300, 0.06), (2500, 0.04)])
    assert r_lo["rating"] == pytest.approx(500.0) and r_lo["extrapolated"]

    # Build moves testing Z3 filters: ply < 17 ignored, only ignored, |best_cp| > 400 ignored, < 60s -> zeitnot, loss capped at 1000
    import chess
    ms = [
        move(ply=16, loss=200, judge_best="e2e4", clock_before_ms=300_000, band_maia={"aim": 1700, "p": 0.1, "is_top1": False}),  # ply < 17
        {"ply": 18, "number": 10, "san": "a4", "uci": "a2a4", "fen": chess.Board().fen(), "best_cp": 20, "played_cp": 20,
         "loss": 0, "judge_best": None, "kind": "only", "phase": "middlegame", "tilt": 0.0, "clock_before_ms": 300_000},          # forced
        {"ply": 20, "number": 11, "san": "b4", "uci": "b2b4", "fen": chess.Board().fen(), "best_cp": 450, "played_cp": 450,
         "loss": 0, "judge_best": "b2b4", "kind": "normal", "phase": "middlegame", "tilt": 0.0, "clock_before_ms": 300_000},        # decided
        {"ply": 22, "number": 12, "san": "c4", "uci": "c2c4", "fen": chess.Board().fen(), "best_cp": 0, "played_cp": -1000,
         "loss": 1200, "judge_best": "d2d4", "kind": "normal", "phase": "middlegame", "tilt": 0.0, "clock_before_ms": 120_000,
         "selection_fallback": "maia_list", "band_maia": {"aim": 1700, "p": 0.40, "is_top1": True}},                              # calm #1 (cap 1000)
        {"ply": 24, "number": 13, "san": "Nf3", "uci": "g1f3", "fen": chess.Board().fen(), "best_cp": 100, "played_cp": 100,
         "loss": 0, "judge_best": "g1f3", "kind": "fallback", "phase": "middlegame", "tilt": 0.0, "clock_before_ms": 120_000,
         "selection_fallback": "stockfish_best", "band_maia": {"aim": 1700, "p": 0.02, "is_top1": False}},                          # calm #2 (SF top1 + engine-only)
        {"ply": 26, "number": 14, "san": "g4", "uci": "g2g4", "fen": chess.Board().fen(), "best_cp": 50, "played_cp": -150,
         "loss": 200, "judge_best": "e2e4", "kind": "normal", "phase": "middlegame", "tilt": 0.0, "clock_before_ms": 30_000,
         "band_maia": {"aim": 1700, "p": 0.10, "is_top1": False}},                                                                # zeitnot
    ]
    z3 = quality.summarize_z3_moves(ms, band_aim=1700)
    assert z3["calm"]["moves"] == 2 and z3["zeitnot"]["moves"] == 1
    assert z3["calm"]["loss_150"]["share"] == pytest.approx(0.5)
    assert z3["calm"]["mean_loss"]["mean"] == pytest.approx(500.0)
    assert z3["calm"]["sf_top1"]["share"] == pytest.approx(0.5)
    assert z3["calm"]["maia_top1"]["share"] == pytest.approx(0.5)
    assert z3["calm"]["engine_only"]["share"] == pytest.approx(0.5)
    assert z3["fallbacks"]["maia_list"]["count"] == 1 and z3["fallbacks"]["stockfish_best"]["count"] == 1

    # Full analyse + pool integration check (override plies directly without game() overwriting ply=n*2)
    g1 = {"index": 1, "color": "white", "opp_kind": "sf", "opp_elo": 1700, "result": "win", "termination": "checkmate",
          "errors": [], "slow_moves": 0, "max_move_s": 0.3, "moves": ms * 10, "plies": 60, "budget": 0, "form_elo": 0, "pgn": ""}
    res = metrics.analyse([g1], CFG, dict(META, games=1, config="config.toml"), human_quality=hq)
    res["meta"] = dict(META, games=1, config="config.toml")
    res["verdict"] = metrics.verdict(res["checks"])
    c = by_id(res)["z3_quality"]
    assert c["status"] == "pass" and "Quality rating:" in c["headline"]
    assert res["metrics"]["quality"]["ratings"]["loss_150"]["rating"] < 1100
    assert res["metrics"]["quality"]["ratings"]["loss_150"]["extrapolated"]

    rd = tmp_path / "run_q"
    rd.mkdir()
    (rd / "results.json").write_text(json.dumps(res), encoding="utf-8")
    (rd / "moves.jsonl").write_text("\n".join(json.dumps({"game": 1, **m}) for m in g1["moves"]) + "\n", encoding="utf-8")
    pooled, _ = pool.pool_runs([rd], label="pq", cfg=CFG, human_quality=hq)
    assert pooled["metrics"]["intervals"]["z3_engine_only"]["est"] == pytest.approx(0.5)
    assert pooled["metrics"]["intervals"]["fallback_stockfish_best"]["k"] == 10
    assert "Quality rating (150+ share)" in pool.render_intervals_markdown(pooled)


def test_moodfish_h2h_build_sessions_and_metrics():
    class A:
        games, movetime, opp_movetime, judge_depth, max_plies = 6, 0.25, 0.1, 12, 100
        opp_config = str(REPO / "config-blended-strong.toml")
        opp_label = "Moodfish strong"
        clock_spec = {"initial_ms": 600_000.0, "inc_ms": 0.0, "label": "10+0", "class": "rapid"}

    sessions = build_sessions(A, REPO / "reports" / "x", REPO / "config-blended-master.toml",
                              [("moodfish", 2300)], 20261221, CFG["session"])
    specs = [g for s in sessions for g in s["games"]]
    assert len(specs) == 6
    assert [g["color"] for g in specs] == ["white", "black", "white", "black", "white", "black"]
    assert all(g["opp_kind"] == "moodfish" and g["opp_moodfish_movetime"] == 0.25 for g in specs)
    assert all(g["opp_seed"] != g["seed"] and g["opp_session_file"] != g["session_file"] for g in specs)

    gs = [
        {"index": i + 1, "color": "white" if i % 2 == 0 else "black", "opp_kind": "moodfish", "opp_elo": 2300,
         "result": "win" if i < 15 else ("draw" if i < 17 else "loss"), "termination": "checkmate",
         "errors": [], "slow_moves": 0, "max_move_s": 0.2, "moves": [move()], "plies": 40, "budget": 0, "form_elo": 0, "pgn": ""}
        for i in range(20)
    ]
    res = metrics.analyse(gs, CFG, dict(META, games=20, opp_config="config-blended-strong.toml"))
    h2h = res["metrics"]["head_to_head"]
    assert h2h["score"] == pytest.approx((15 + 1.0) / 20)   # 0.80 -> +240.8 Elo -> ~2476 anchored at 2235
    assert h2h["anchored_elo"] == pytest.approx(2235.0 - 400.0 * (2.0 * 0.3010299956639812 * -1), abs=2.0)
    assert by_id(res)["strength"]["status"] == "pass" and "2235" in by_id(res)["strength"]["headline"]


@requires_stockfish
def test_moodfish_vs_moodfish_end_to_end(tmp_path):
    code = main(["--games", "2", "--config", str(REPO / "config.toml"), "--opp-config", str(REPO / "config.toml"),
                 "--movetime", "0.03", "--judge-depth", "6", "--max-plies", "10", "--workers", "2",
                 "--no-tests", "--no-mate-test", "--no-quality-maia", "--label", "h2h-e2e", "--seed", "77", "--out", str(tmp_path)])
    assert code == 0
    run = next(tmp_path.iterdir())
    res = json.loads((run / "results.json").read_text(encoding="utf-8"))
    assert res["meta"]["clock"]["label"] == "10+0" and res["meta"]["opp_config"] == "config.toml"
    assert res["metrics"]["completed"] == 2 and res["metrics"]["errors"] == 0
    assert [g["color"] for g in res["games"]] == ["white", "black"]
    assert all(g["opp_kind"] == "moodfish" for g in res["games"])
    assert res["metrics"]["head_to_head"] is not None
