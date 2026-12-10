"""Addendum S: resigning and draw-seeking (S1), blind spots (S2), misclicks (S3) and the human-tells figures (S5)."""

from __future__ import annotations

import time

import chess
import pytest
from chess.engine import Cp, Mate

from conftest import FakeGrader, make_game
from moodfish.decide import (Candidate, blunder_themes, decide, misclick_moves, roll_blind_spot, win_pct)
from moodfish.report import tells
from moodfish.report.metrics import s_checks
from moodfish.report.runner import _finish_result
from moodfish.seeding import game_streams, master_seed
from test_decide import MID, fake_maia


def outcome_cfg(cfg, **kw):
    return dict(cfg, outcome=dict(cfg["outcome"], **kw))


def no_misclick(cfg):
    return dict(cfg, misclick=dict(cfg["misclick"], chance_per_move=0.0))


LOST = {"e1g1": Cp(-1200), "a2a3": Cp(-1250), "h2h3": Cp(-1300)}
MAIA = fake_maia({"e1g1": 0.5, "a2a3": 0.3, "h2h3": 0.1})


# ----- S1: resigning --------------------------------------------------------------------

def test_win_pct_follows_lichess():
    assert abs(win_pct(0) - 50) < 1e-9
    assert win_pct(300) > 75 and win_pct(-300) < 25
    assert 2.4 < win_pct(-1000) < 2.5 and win_pct(-5000) == win_pct(-1000)   # capped at +-1000 as Lichess does


def test_resigns_after_two_hopeless_moves_in_a_row(cfg):
    c = no_misclick(outcome_cfg(cfg, resign_chance=1.0))
    g = make_game(c)
    first = decide(MID.copy(), g, c, FakeGrader(LOST), maia=MAIA)
    assert first.details["low_streak"] == 1 and not first.details.get("resign")
    second = decide(MID.copy(), g, c, FakeGrader(LOST), maia=MAIA)
    assert second.details["resign"] and second.details["low_streak"] == 2 and g.resigned
    assert second.move in MID.legal_moves          # a normal move is still chosen (the GUI may play on)
    third = decide(MID.copy(), g, c, FakeGrader(LOST), maia=MAIA)
    assert not third.details.get("resign")          # once a game


def test_a_failed_resign_roll_plays_the_game_out(cfg):
    c = no_misclick(outcome_cfg(cfg, resign_chance=0.0))
    g = make_game(c)
    for _ in range(4):
        d = decide(MID.copy(), g, c, FakeGrader(LOST), maia=MAIA)
        assert not d.details.get("resign")
    assert g.resign_roll is False


def test_a_level_move_breaks_the_streak(cfg):
    c = no_misclick(outcome_cfg(cfg, resign_chance=1.0))
    g = make_game(c)
    decide(MID.copy(), g, c, FakeGrader(LOST), maia=MAIA)
    level = decide(MID.copy(), g, c, FakeGrader({"e1g1": Cp(0), "a2a3": Cp(-20)}), maia=MAIA)
    assert level.details["low_streak"] == 0
    d = decide(MID.copy(), g, c, FakeGrader(LOST), maia=MAIA)
    assert not d.details.get("resign") and d.details["low_streak"] == 1


def test_never_resigns_while_a_mate_is_on_the_board(cfg):
    c = no_misclick(outcome_cfg(cfg, resign_chance=1.0))
    g = make_game(c)
    mated = {"e1g1": Mate(-3), "a2a3": Mate(-2)}
    for _ in range(3):
        d = decide(MID.copy(), g, c, FakeGrader(mated), maia=MAIA)
        assert not d.details.get("resign")
    assert g.low_streak == 3    # a mate against counts as hopeless, but is played out


def test_never_resigns_before_ply_12(cfg):
    c = no_misclick(outcome_cfg(cfg, resign_chance=1.0))
    c = dict(c, book=dict(c["book"], enabled=False))
    board = chess.Board()
    for u in ("e2e4", "e7e5", "d1h5", "b8c6"):
        board.push_uci(u)
    g = make_game(c)
    for _ in range(3):
        d = decide(board.copy(), g, c, FakeGrader({"h5f7": Cp(-1200), "h5e5": Cp(-1300)}),
                   maia=fake_maia({"h5f7": 0.5, "h5e5": 0.4}))
        assert not d.details.get("resign")


def test_draw_seeking_favours_level_moves_in_balanced_positions(cfg):
    deep = {"a2a3": Cp(20), "h2h3": Cp(-50)}
    maia = fake_maia({"a2a3": 0.45, "h2h3": 0.45}, rest=0.0)
    base = dict(no_misclick(cfg), selection=dict(cfg["selection"], candidate_set_size=1))

    def share(c):
        hits = 0
        for s in range(300):
            d = decide(MID.copy(), make_game(c, s), c, FakeGrader(deep), maia=maia)
            hits += d.move.uci() == "a2a3"
        return hits / 300

    off, on = share(outcome_cfg(base, draw_weight=1.0)), share(outcome_cfg(base, draw_weight=3.0))
    assert on > off + 0.15
    d = decide(MID.copy(), make_game(base), base, FakeGrader(deep), maia=maia)
    assert d.details["draw_seek"] == 1     # a2a3 is within 30 cp of level, h2h3 isn't
    winning = decide(MID.copy(), make_game(base), base, FakeGrader({"a2a3": Cp(400), "h2h3": Cp(20)}), maia=maia)
    assert "draw_seek" not in winning.details


# ----- S2: blind spots ------------------------------------------------------------------

def cand(board, *ucis, cp=-300):
    moves = [chess.Move.from_uci(u) for u in ucis]
    return Candidate(moves[0], Cp(cp), 14, moves)


def test_blind_spot_themes_are_read_from_the_move_and_the_reply():
    assert "pawn_greed" in blunder_themes(MID, cand(MID, "d3h7", "g8h7"))
    fork = chess.Board("4k3/8/8/8/3n4/8/7P/R3K3 w - - 0 1")
    themes = blunder_themes(fork, cand(fork, "h2h3", "d4c2"))
    assert "forks" in themes and "king_safety" in themes and "pawn_greed" not in themes
    loose = chess.Board("4k3/8/8/3q4/8/8/8/4K1N1 w - - 0 1")
    assert blunder_themes(loose, cand(loose, "g1f3", "d5f3")) == ["loose_pieces"]
    shelter = chess.Board("6k1/5ppp/8/8/8/8/5PPP/6K1 w - - 0 1")
    assert blunder_themes(shelter, cand(shelter, "g2g4")) == ["king_safety"]
    assert blunder_themes(shelter, cand(shelter, "g1f1")) == []


def test_about_sixty_percent_of_games_get_a_blind_spot(cfg):
    rolls = [roll_blind_spot(cfg, game_streams(master_seed(s + 1)[0], 1)["blind_spot"]) for s in range(2000)]
    themed = [r for r in rolls if r]
    assert 0.55 < len(themed) / len(rolls) < 0.65
    assert set(themed) == set(cfg["blind_spot"]["themes"])


def test_a_fired_blunder_prefers_a_move_that_fits_the_blind_spot(cfg):
    c = no_misclick(dict(cfg, blunders=dict(cfg["blunders"], chance_per_move=1.0, first_move=1)))
    deep = {"e1g1": Cp(40), "h2h3": Cp(10), "a2a3": Cp(-200), "d3h7": Cp(-250)}
    maia = fake_maia({"e1g1": 0.3, "a2a3": 0.4, "h2h3": 0.2, "d3h7": 0.05})
    plain = make_game(c, 3, blunders=1)
    d = decide(MID.copy(), plain, c, FakeGrader(deep), maia=maia)
    assert d.kind == "blunder" and d.move.uci() == "a2a3" and d.details["blunder_fit"] is None
    themed = make_game(c, 3, blunders=1)
    themed.blind_spot = "pawn_greed"
    d = decide(MID.copy(), themed, c, FakeGrader(deep), maia=maia)
    assert d.kind == "blunder" and d.move.uci() == "d3h7" and d.details["blunder_fit"] is True
    assert "pawn_greed" in d.details["blunder_themes"] and d.details["blind_spot"] == "pawn_greed"
    assert themed.mood.blunders_left == 0    # one blunder, as without a theme
    other = make_game(c, 3, blunders=1)
    other.blind_spot = "forks"               # nothing fits: the usual pick
    d = decide(MID.copy(), other, c, FakeGrader(deep), maia=maia)
    assert d.move.uci() == "a2a3" and d.details["blunder_fit"] is False


# ----- S3: misclicks --------------------------------------------------------------------

def test_misclick_neighbours():
    b = chess.Board()
    assert misclick_moves(b, chess.Move.from_uci("e2e4")) == [chess.Move.from_uci("e2e3")]
    assert misclick_moves(b, chess.Move.from_uci("e2e3")) == []
    assert misclick_moves(b, chess.Move.from_uci("g1f3")) == [chess.Move.from_uci("g1h3")]
    rook = chess.Board("4k3/8/8/8/8/8/8/R3K3 w - - 0 1")
    assert {m.uci() for m in misclick_moves(rook, chess.Move.from_uci("a1a5"))} == {"a1a4", "a1a6"}
    assert misclick_moves(rook, chess.Move.from_uci("e1e2")) == []        # kings have none
    assert misclick_moves(rook, chess.Move.from_uci("e1c1")) == []        # nor castling
    assert {m.uci() for m in misclick_moves(MID, chess.Move.from_uci("c3b5"))} == {"c3a4"}


def test_a_misclick_plays_a_neighbouring_move_once_a_game(cfg):
    c = dict(cfg, misclick=dict(cfg["misclick"], chance_per_move=1.0))
    deep = {"c3b5": Cp(30), "c3a4": Cp(-40), "e1g1": Cp(20)}
    maia = fake_maia({"c3b5": 0.9, "e1g1": 0.05}, rest=0.0)
    g = make_game(c, 1)
    d = decide(MID.copy(), g, c, FakeGrader(deep), maia=maia)
    assert d.kind == "misclick" and d.move.uci() == "c3a4" and d.details["misclick_intended"] == "c3b5"
    assert d.details["misclick_roll"] is True and d.details["misclick_loss_cp"] == 70
    again = decide(MID.copy(), g, c, FakeGrader(deep), maia=maia)
    assert again.kind != "misclick" and again.details["misclick_roll"] is None


def test_no_misclick_before_ply_4_or_on_a_mate(cfg):
    c = dict(cfg, misclick=dict(cfg["misclick"], chance_per_move=1.0), book=dict(cfg["book"], enabled=False))
    board = chess.Board()
    board.push_uci("e2e4")
    d = decide(board.copy(), make_game(c), c, FakeGrader({"g8f6": Cp(0), "d7d5": Cp(-10)}),
               maia=fake_maia({"g8f6": 0.6, "d7d5": 0.3}))
    assert d.details["misclick_roll"] is None and d.kind != "misclick"
    mate = {"e1g1": Mate(2), "a2a3": Cp(10)}
    d = decide(MID.copy(), make_game(c), c, FakeGrader(mate), maia=MAIA)
    assert d.kind == "mate" and d.details["misclick_roll"] is None


def test_misclick_chance_triples_on_quick_moves(cfg):
    from moodfish.decide import Clock
    from moodfish.timing import load_fit
    c = dict(cfg, misclick=dict(cfg["misclick"], chance_per_move=0.2, fast_think_ms=10**9))
    slow = dict(cfg, misclick=dict(cfg["misclick"], chance_per_move=0.2, fast_think_ms=0))
    deep = {"c3b5": Cp(30), "c3a4": Cp(-40), "e1g1": Cp(20)}
    maia = fake_maia({"c3b5": 0.9, "e1g1": 0.05}, rest=0.0)

    def rate(conf):
        n = 0
        for s in range(300):
            d = decide(MID.copy(), make_game(conf, s), conf, FakeGrader(deep), maia=maia,
                       clock=Clock(300_000, 0), fit=load_fit(conf, None))
            n += bool(d.details["misclick_roll"])
        return n / 300

    fast, normal = rate(c), rate(slow)
    assert 0.5 < fast < 0.7 and 0.13 < normal < 0.27


# ----- UCI and the report ---------------------------------------------------------------

class LostGrader(FakeGrader):
    def __init__(self):
        super().__init__({})

    def analyse(self, board, limit, multipv=1, root_moves=None, _glance=False):
        self.deep = {m.uci(): Cp(-1200 - i) for i, m in enumerate(sorted(board.legal_moves, key=lambda m: m.uci()))}
        return super().analyse(board, limit, multipv, root_moves)


def test_uci_sends_info_string_resign_just_before_bestmove(tmp_path):
    from test_uci import engine
    conf = tmp_path / "c.toml"
    conf.write_text("[book]\nenabled = false\n[repertoire]\nenabled = false\n[outcome]\nresign_chance = 1.0\n"
                    "[misclick]\nchance_per_move = 0.0\n", encoding="utf-8")
    e, out, _ = engine(LostGrader(), ConfigFile=str(conf), SessionFile=str(tmp_path / "s.json"))
    opening = "e2e4 e7e5 g1f3 b8c6 f1c4 f8c5 b1c3 g8f6 d2d3 d7d6 c1g5 h7h6"
    board = chess.Board()
    for u in opening.split():
        board.push_uci(u)
    moves = opening

    def go():
        before = sum(l.startswith("bestmove") for l in out.lines())
        e.handle(f"position startpos moves {moves}")
        e.handle("go depth 1")
        end = time.time() + 5
        while sum(l.startswith("bestmove") for l in out.lines()) == before:
            assert time.time() < end, out.lines()
            time.sleep(0.005)
        return out.lines()

    e.handle("ucinewgame")
    lines = go()
    assert "info string resign" not in lines
    played = lines[-1].split()[1]
    board.push_uci(played)
    reply = sorted(board.legal_moves, key=lambda m: m.uci())[0].uci()
    board.push_uci(reply)
    moves = f"{opening} {played} {reply}"
    lines = go()
    assert lines[-2] == "info string resign" and lines[-1].startswith("bestmove ")
    assert lines.count("info string resign") == 1


def test_the_report_counts_a_resignation_as_a_loss():
    rec = {"termination": "resignation"}
    _finish_result(rec, chess.Board(), chess.WHITE, {}, None)
    assert rec["result"] == "loss" and rec["adjudicated"] is False


def _game(index, result, termination, moves, **kw):
    return {"index": index, "result": result, "termination": termination, "opp_kind": "maia", "moves": moves, **kw}


def _move(ply, best_cp, kind="normal", number=None, uci="a2a3", judge_best="a2a3", **kw):
    return {"ply": ply, "number": number if number is not None else ply // 2 + 1, "best_cp": best_cp, "kind": kind,
            "uci": uci, "judge_best": judge_best, "loss": 0, **kw}


def test_tells_figures():
    lost = [_move(30, 0), _move(32, -900), _move(34, -1000), _move(36, -1000)]
    games = [
        _game(1, "loss", "resignation", lost, resign_eval_cp=-1200),
        _game(2, "draw", "threefold repetition", [_move(30, 0), _move(32, 10, kind="misclick")]),
        _game(3, "win", "checkmate", [_move(30, 100, uci="b2b3"), _move(32, 300)]),
        _game(4, "loss", "checkmate", [_move(30, -1000), _move(32, -1000)]),
    ]
    f = tells.compute(games, {g["index"]: g["moves"] for g in games})
    assert f["resign_share"] == 0.5 and f["resigned"] == 1 and f["losses"] == 2
    assert f["hopeless_moves_resigned_mean"] == 2 and f["hopeless_moves_mated_mean"] == 2
    assert f["draw_share"] == 0.25 and f["repetition_share"] == 0.25
    assert f["misclicks"] == 1 and abs(f["misclicks_per_1000"] - 100) < 1e-9
    assert f["top1_agreement"] == 9 / 10 and f["top1_how"] == "judge's first choice"
    assert f["curve_steps"] == 6 and f["curve_swing_share"] > 0
    assert f["resign_judge_win_pct_max"] < 3


def test_blind_spot_fit_and_s_checks(cfg):
    themed = [_move(30 + 2 * i, 0, kind="blunder", blind_spot="forks", blunder_themes=["forks"] if i % 2 else []) for i in range(30)]
    plain = [_move(30 + 2 * i, 0, kind="blunder", blind_spot=None, blunder_themes=["forks"] if i == 0 else [],
                   own_win_pct=50.0, misclick_roll=False) for i in range(20)]
    games = [_game(1, "draw", "move limit (judged)", themed), _game(2, "draw", "stalemate", plain)]
    f = tells.compute(games, {1: themed, 2: plain})
    assert f["themed_fit_share"] == 0.5 and abs(f["unthemed_chance_fit_share"] - 1 / 80) < 1e-9
    cards, figures = s_checks(games, cfg, human_preset=None)
    status = {c["id"]: c for c in cards}
    assert status["s2_blind_spot"]["status"] == "pass" and status["s1_resign"]["status"] == "na" and status["s3_misclick"]["status"] == "warn"


def test_w4_resign_not_time_premature_and_maia_s1_draw_adjustment(cfg):
    # Game 1: draw vs Maia where Maia had two consecutive moves at <= 3% win% (no mate) at ply >= 12 -> 0.85 resignation -> 0.15 draw.
    opp_lost = [
        {"ply": 11, "best_cp": -980, "is_mate": False},
        {"ply": 13, "best_cp": -990, "is_mate": False},
    ]
    # Game 2: draw vs Maia where opponent had forced mate (not resigned under S1!) -> stays 1.0 draw.
    opp_mated = [
        {"ply": 12, "best_cp": -1000, "is_mate": True},
        {"ply": 14, "best_cp": -1000, "is_mate": True},
    ]
    # Game 3: resigned loss at -1200 cp (not premature) + Game 4: resigned loss at -100 cp (premature: >=10% win!) + Game 5: time forfeit loss
    res_ok = [_move(20, -1200, own_win_pct=1.0), _move(22, -1200, own_win_pct=1.0)]
    res_prem = [_move(20, -100, own_win_pct=40.0), _move(22, -100, own_win_pct=40.0)]
    games = [
        _game(1, "draw", "stalemate", [_move(10, 980)], opp_moves=opp_lost),
        _game(2, "draw", "threefold repetition", [_move(10, 1000)], opp_moves=opp_mated),
        _game(3, "loss", "resignation", res_ok, resign_eval_cp=-1200),
        _game(4, "loss", "resignation", res_prem, resign_eval_cp=-100),
        _game(5, "loss", "time forfeit", [_move(20, 0, own_win_pct=50.0)]),
    ]
    f = tells.compute(games, {g["index"]: g["moves"] for g in games})
    assert f["losses"] == 3 and f["losses_not_time"] == 2 and f["time_losses"] == 1
    assert f["resign_share_not_time"] == pytest.approx(1.0) and f["resign_share"] == pytest.approx(2 / 3)
    assert f["resign_10pct_count"] == 1 and f["resign_10pct_share"] == pytest.approx(0.5)
    assert f["maia_draws"] == 2 and f["maia_opp_resign_draws"] == 1
    assert f["maia_draws_adj"] == pytest.approx(1.15)
    assert f["maia_draw_share_adj"] == pytest.approx(1.15 / 5)

    # S1 check compares 10%+ share against human share instead of single highest figure.
    human = {"aim": 1700, "resign_share_not_time": 0.72, "draw_share": 0.05,
             "judged_losses": {"resign_10pct_share": 0.15, "resign_10pct_ci": [0.10, 0.21], "hopeless_moves_mean": 0.34}}
    cards, _ = s_checks(games, cfg, human_preset=human)
    s1 = {c["id"]: c for c in cards}["s1_resign"]
    assert s1["status"] == "pass"
    many = games + [_game(10 + i, "loss", "resignation", res_prem, resign_eval_cp=-100) for i in range(40)]
    cards2, _ = s_checks(many, cfg, human_preset=human)
    assert {c["id"]: c for c in cards2}["s1_resign"]["status"] == "fail"


def test_human_tells_adds_lichess_column(tmp_path):
    import json
    import sys
    from conftest import REPO
    sys.path.insert(0, str(REPO))
    import tools.human_tells as ht

    res = {
        "meta": {"label": "smoke"},
        "metrics": {
            "strength_maia": {"est": 1705},
            "rt": {
                "clock": {"fraction": 0.45, "reweighted_fraction": 0.52},
                "zeitnot": {"judged_150": {"ratio": 1.4, "zeitnot": {"big_150_rate": 0.14}, "other": {"big_150_rate": 0.10}}},
                "think_over_10pct": {"share": 0.30},
            },
        },
        "games": [_game(1, "loss", "resignation", [_move(20, -1200)], resign_eval_cp=-1200)],
    }
    run_dir = tmp_path / "run_default"
    run_dir.mkdir()
    (run_dir / "results.json").write_text(json.dumps(res), encoding="utf-8")
    (run_dir / "moves.jsonl").write_text(json.dumps({"game": 1, **_move(20, -1200)}) + "\n", encoding="utf-8")
    lich_path = tmp_path / "lich.json"
    lich_path.write_text(json.dumps({
        "presets": {
            "default": {
                "aim": 1700, "tc": "10+0", "sides": 24510,
                "resign_share_not_time": 0.724, "resign_share_all_losses": 0.644, "time_loss_share_of_losses": 0.11,
                "draw_share": 0.045, "draws_by_kind": {"repetition": 494},
                "clock_left": {"overall": {"mean": 0.542}},
                "thinks": {"side_over_10pct_share": 0.164},
                "judged_losses": {"sample_n": 300, "hopeless_moves_mean": 0.34, "hopeless_moves_resigned_mean": 0.33,
                                  "hopeless_moves_mated_mean": 0.57, "resign_10pct_share": 0.162},
                "judged_zeitnot": {"sides_judged": 300, "ratio": 0.71, "zeitnot": {"big_150_rate": 0.083}, "other": {"big_150_rate": 0.117}},
            }
        }
    }), encoding="utf-8")
    out_md = tmp_path / "ht.md"
    assert ht.main(["--run", f"default={run_dir}", "--lichess", str(lich_path), "--region", str(tmp_path / "none.json"), "--out", str(out_md)]) == 0
    md = out_md.read_text(encoding="utf-8")
    assert "Lichess (10+0)" in md and "72.4%" in md and "Draws vs Maia with S1 opponent resigning (W4)" in md
