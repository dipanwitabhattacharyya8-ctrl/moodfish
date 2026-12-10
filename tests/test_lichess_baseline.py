"""Tests for tools/lichess_baseline.py (Addendum W3-W4). Runs without pyarrow."""

from __future__ import annotations

import builtins
import sys

import chess
import pytest

from conftest import REPO, requires_stockfish

sys.path.insert(0, str(REPO))
import tools.lichess_baseline as lb  # noqa: E402


def _pgn_with_clocks(moves: list[tuple[str, str, str]]) -> str:
    """Build Lichess-style movetext from (san, white_clk_or_black_clk) tuples in ply order."""
    out = []
    for ply, (san, clk, extra) in enumerate(moves):
        if ply % 2 == 0:
            out.append(f"{ply // 2 + 1}. {san}")
        else:
            out.append(f"{ply // 2 + 1}... {san}")
        comment = f"{{ {extra} [%clk {clk}] }}".replace("{  ", "{ ")
        out.append(comment)
    return " ".join(out)


def test_parses_clocks_evals_and_nags_from_movetext():
    mt = "1. e4 { [%eval 0.17] [%clk 0:10:00] } 1... e5 { [%clk 0:10:00] } 2. Nf3? { [%clk 0:09:45.5] } 2... Nc6! $1 { [%clk 0:09:50] } 1-0"
    sans, clks = lb.parse_movetext(mt)
    assert sans == ["e4", "e5", "Nf3", "Nc6"]
    assert clks == [600.0, 600.0, 585.5, 590.0]


def test_bands_and_rated_filter():
    assert lb.matching_bands(1100, 1299) == ["beginner"]
    assert lb.matching_bands(1000, 800) == ["beginner"]
    assert lb.matching_bands(1000, 799) == []          # opponent > 200 below measured side
    assert lb.matching_bands(1201, 1100) == []         # measured side > 100 from aim
    assert lb.matching_bands(1750, 1950) == ["default"]
    assert lb.matching_bands(2000, 1850) == ["2000"]
    assert lb.matching_bands(2250, 2050) == ["strong"]
    assert lb.matching_bands(2500, 2350) == ["master"]
    assert lb.matching_bands(2400, 2400) == ["strong", "master"]

    base = {"Event": "Rated Rapid game", "Result": "1-0", "WhiteElo": 1700, "BlackElo": 1680, "Termination": "Normal"}
    assert lb.is_rated_valid(base)
    assert lb.is_rated_valid(dict(base, Event="Rapid swiss https://lichess.org/swiss/x", Termination="Time forfeit"))
    assert not lb.is_rated_valid(dict(base, Termination="Abandoned"))
    assert not lb.is_rated_valid(dict(base, Event="Casual Rapid game"))
    assert not lb.is_rated_valid(dict(base, Result="*"))


def test_draw_classification_from_final_position():
    # Stalemate: 1. e3 a5 2. Qh5 Ra6 3. Qxa5 h5 4. Qxc7 Rah6 5. h4 f6 6. Qxd7+ Kf7 7. Qxb7 Qd3 8. Qxb8 Qh7 9. Qxc8 Kg6 10. Qe6
    st_moves = "e3 a5 Qh5 Ra6 Qxa5 h5 Qxc7 Rah6 h4 f6 Qxd7+ Kf7 Qxb7 Qd3 Qxb8 Qh7 Qxc8 Kg6 Qe6".split()
    b, _ = lb.replay_sans(st_moves)
    assert lb.classify_draw(b) == "stalemate"

    # Repetition (threefold)
    rep_moves = "Nf3 Nf6 Ng1 Ng8 Nf3 Nf6 Ng1 Ng8".split()
    b, _ = lb.replay_sans(rep_moves)
    assert lb.classify_draw(b) == "repetition"

    # Insufficient material
    insuf = chess.Board("8/8/8/8/8/4K3/8/4k3 w - - 0 1")
    assert lb.classify_draw(insuf) == "insufficient_material"

    # 50-move rule
    fifty = chess.Board("8/8/8/8/8/4K3/4R3/4k3 w - - 100 80")
    assert lb.classify_draw(fifty) == "50_moves"

    # Agreement (ordinary early draw)
    agr, _ = lb.replay_sans(["e4", "e5", "Nf3", "Nc6"])
    assert lb.classify_draw(agr) == "agreement"


def test_aggregates_losses_draws_clocks_and_thinks_without_pyarrow():
    # Build synthetic games at 10+0 (600+0) and 3+2 (180+2).
    # Game 1: Scholar's mate (checkmate loss for Black, White > 10% think on move 2: 600 -> 500 = 100 s > 60 s)
    g1_mt = _pgn_with_clocks([
        ("e4", "0:10:00", ""), ("e5", "0:10:00", ""),
        ("Qh5", "0:08:20", ""), ("Nc6", "0:09:50", ""),
        ("Bc4", "0:08:10", ""), ("Nf6", "0:09:40", ""),
        ("Qxf7#", "0:08:05", ""),
    ])
    # Game 2: Resignation (Normal, not mate; White lost, Black won; both in default band)
    g2_mt = _pgn_with_clocks([
        ("d4", "0:10:00", ""), ("d5", "0:10:00", ""),
        ("c4", "0:09:30", ""), ("e6", "0:09:20", ""),
    ])
    # Game 3: Time forfeit (White lost on time -> clock left 0.0; Black won with 200 s left)
    g3_mt = _pgn_with_clocks([
        ("e4", "0:10:00", ""), ("c5", "0:10:00", ""),
        ("Nf3", "0:00:05", ""), ("d6", "0:03:20", ""),
    ])
    # Game 4: Draw by repetition (1700 band)
    g4_mt = _pgn_with_clocks([
        ("Nf3", "0:10:00", ""), ("Nf6", "0:10:00", ""),
        ("Ng1", "0:09:50", ""), ("Ng8", "0:09:50", ""),
        ("Nf3", "0:09:40", ""), ("Nf6", "0:09:40", ""),
        ("Ng1", "0:09:30", ""), ("Ng8", "0:09:30", ""),
    ])
    # Game 5: 3+2 game with a think > 18s (180 -> 152 + 2 = 30 s think)
    g5_mt = _pgn_with_clocks([
        ("e4", "0:03:00", ""), ("e5", "0:03:00", ""),
        ("Nf3", "0:02:32", ""), ("Nc6", "0:02:59", ""),
    ])
    rows = [
        {"Event": "Rated Rapid game", "Result": "1-0", "WhiteElo": 1700, "BlackElo": 1700, "Termination": "Normal", "TimeControl": "600+0", "movetext": g1_mt},
        {"Event": "Rated Rapid game", "Result": "0-1", "WhiteElo": 1710, "BlackElo": 1690, "Termination": "Normal", "TimeControl": "600+0", "movetext": g2_mt},
        {"Event": "Rated Rapid game", "Result": "0-1", "WhiteElo": 1680, "BlackElo": 1720, "Termination": "Time forfeit", "TimeControl": "600+0", "movetext": g3_mt},
        {"Event": "Rated Rapid game", "Result": "1/2-1/2", "WhiteElo": 1700, "BlackElo": 1700, "Termination": "Normal", "TimeControl": "600+0", "movetext": g4_mt},
        {"Event": "Rated Blitz game", "Result": "1-0", "WhiteElo": 1700, "BlackElo": 1700, "Termination": "Normal", "TimeControl": "180+2", "movetext": g5_mt},
    ]
    agg = lb.aggregate_rows(rows, sample=10, seed=1)
    d = agg["presets"]["default"]
    assert d["sides"] == 8
    assert d["wins"] == 3 and d["losses"] == 3 and d["draws"] == 2
    assert d["losses_by_kind"] == {"mate": 1, "resignation": 1, "time": 1}
    assert d["resign_share_all_losses"] == pytest.approx(1 / 3)
    assert d["resign_share_not_time"] == pytest.approx(1 / 2)
    assert d["draws_by_kind"]["repetition"] == 2
    # Game 3 White flagged -> clock_left = 0.0; Black had 200/600 = 1/3
    assert d["clock_left"]["by_plies"]["<=60"]["n"] == 8
    # Thinks: at 10+0, g1 White (100s), g3 White (595s), g3 Black (400s) thought >60s -> 3 of 8 sides
    assert d["thinks"]["sides"] == 8 and d["thinks"]["sides_over_10pct"] == 3
    assert agg["thinks_by_tc"]["3+2"]["overall"]["sides_over_10pct"] == 1


def test_pyarrow_is_optional_and_only_required_for_parquet_io(monkeypatch):
    real_import = builtins.__import__

    def no_pyarrow(name, *a, **kw):
        if name == "pyarrow" or name.startswith("pyarrow."):
            raise ImportError("blocked for test")
        return real_import(name, *a, **kw)

    monkeypatch.setattr(builtins, "__import__", no_pyarrow)
    with pytest.raises(RuntimeError, match="pyarrow is required"):
        lb._require_pyarrow()
    # Non-parquet functions still work completely without pyarrow.
    assert lb.ply_bin(60) == "<=60" and lb.ply_bin(91) == "91-120"


@requires_stockfish
def test_judged_lost_games_and_zeitnot_with_stockfish():
    from conftest import stockfish_path  # noqa: F401
    # Fool's mate (resignation-like? No, mate) and a resignation position where resigner is down a queen vs level
    # Lost game 1: resigned with equal position (10%+ win!)
    # Lost game 2: resigned down a full rook/queen (hopeless)
    lost_items = [
        {"idx": 1, "loser": "white", "loss_kind": "resignation", "sans": ["e4", "e5", "Nf3", "Nc6"]},
        {"idx": 2, "loser": "white", "loss_kind": "resignation", "sans": ["e4", "e5", "Qh5", "Nc6", "Qxf7+", "Kxf7", "d4"]},
    ]
    # Note in game 2, White sacrificed the queen for f7 pawn? Let's make White literally drop the queen:
    lost_items[1]["sans"] = ["e4", "e5", "Qh5", "g6", "Qxe5+", "Qe7", "Qxh8", "Qxe4+", "Be2", "Qxc2", "Qxg8"]
    # Better: White plays e4 e5 Qh5 Nc6 Bc4 Nf6 Qxf7+?? Wait: Black plays Qxf7?! Let's give Black a clean extra Queen:
    lost_items[1]["sans"] = ["e4", "e5", "Qg4", "Nf6", "Qxg7", "Rg8", "Qh6", "Bxh6"]
    res = lb._run_judge_pool(lost_items, "loss", workers=1)
    summary = lb.summarize_judged_losses(res)
    assert summary["sample_n"] == 2 and summary["resigned_n"] == 2
    assert summary["resign_10pct_count"] == 1 and summary["resign_10pct_share"] == pytest.approx(0.5)

    # Side zeitnot test: White plays move 1 (600s, calm), move 2 (30s left -> zeitnot, plays blunder Qh5?? or g4??)
    side_items = [
        {
            "idx": 1, "color": "white", "initial_s": 600.0, "inc_s": 0.0,
            "sans": ["f3", "e5", "g4", "Qh4#"],
            "own_clocks": [30.0, 20.0],   # before move 0: 600s (calm); before move 1 (g4): 30s < 60s (zeitnot!)
        }
    ]
    zres = lb._run_judge_pool(side_items, "side", workers=1)
    zsum = lb.summarize_judged_zeitnot(zres)
    assert zsum["other"]["moves"] == 1 and zsum["zeitnot"]["moves"] == 1
    assert zsum["zeitnot"]["big_150_count"] == 1


def test_z3_master_extra_tc_pool_and_quality_judging(monkeypatch):
    # Game with 10+5 time control in master band populates sampled_extra_sides['master'] when 10+0 < 500
    g1_mt = _pgn_with_clocks([
        ("e4", "0:10:00", ""), ("e5", "0:10:00", ""),
        ("Nf3", "0:09:50", ""), ("Nc6", "0:09:50", ""),
    ])
    rows = [
        {"Event": "Rated Rapid game", "Result": "1-0", "WhiteElo": 2500, "BlackElo": 2480,
         "Termination": "Normal", "TimeControl": "600+5", "movetext": g1_mt},
    ]
    agg = lb.aggregate_rows(rows, sample=10, seed=1, master_min_sides=500)
    assert agg["presets"]["master"]["sides"] == 0   # 10+5 does not count into 10+0 game-level sides
    assert len(agg["sampled_extra_sides"]["master"]) == 2
    assert agg["sampled_extra_sides"]["master"][0]["tc_label"] == "10+5"

    # Unit-test Z3 quality judging filters: ply >= 17, non-forced, |eval| <= 400, clock >= 60s vs < 60s, cap 1000, engine-only
    class _FakeMaia:
        def probabilities(self, board, self_elo, oppo_elo):
            moves = list(board.legal_moves)
            return {m: (0.80 if m.uci() == "a2a3" else 0.02 if m.uci() == "h2h3" else 0.01) for m in moves}

    b = chess.Board()
    sans = []
    # Play 16 plies (8 moves each): balanced opening a3/a6 repetitions or legal quiet moves
    opening = ["e4", "e5", "Nf3", "Nc6", "Bb5", "a6", "Ba4", "Nf6",
               "O-O", "Be7", "d3", "b5", "Bb3", "d6", "c3", "O-O"]
    for s in opening:
        b.push_san(s)
        sans.append(s)
    # Ply 16 = White move 9 ('h3'), ply 17 = Black move 9 ('Na5'), ply 18 = White ('a3'), ply 19 = Black ('c5'), ply 20 = White ('Re1')
    more = ["h3", "Na5", "a3", "c5", "Re1"]
    sans.extend(more)
    own_clocks = [500.0] * len(sans[::2])
    # In own_clocks for White (plies 0,2,...,16,18,20 -> own indices 0..10):
    # ply 18 is index 9 (clock_before = own_clocks[8] -> 500s calm); ply 20 is index 10 (clock_before = own_clocks[9] -> make 30s zeitnot!)
    own_clocks[9] = 30.0

    calls = iter([
        (20, -100, {"pv": [chess.Move.from_uci("a2a3")]}, 120, True),    # ply 18 ('a2a3' -> matches both SF & Maia, loss=120 -> calm)
        (50, 50, {"pv": [chess.Move.from_uci("h2h3")]}, 0, False),       # would be ply 20 ('h3' -> zeitnot? Note 'Re1' -> 'e1f1'? Wait let's match SF top-1 to f1e1? No! Use a fake board judge!)
    ])
    fake_moves = list(chess.Board().legal_moves)
    monkeypatch.setattr(lb, "_JUDGE", object())
    monkeypatch.setattr(lb, "_MAIA", _FakeMaia())
    re1_mv = chess.Move.from_uci("f1e1")
    a3_mv = chess.Move.from_uci("a2a3")

    def fake_judge(judge, board, mv, color, depth):
        if board.ply() == 18:
            return (100, -1100, {"pv": [re1_mv]}, 1200, True)  # loss=1200 -> capped 1000, not SF best ('f1e1' vs 'a2a3'), Maia p('a2a3')=0.80 -> Maia Top-1!
        return (50, 50, {"pv": [mv]}, 0, False)                 # ply 20 ('Re1'): SF best == mv, Maia gives 0.01 < 0.05 -> engine-only in zeitnot!

    monkeypatch.setattr(lb, "judge_move", fake_judge)
    monkeypatch.setattr(_FakeMaia, "probabilities", lambda self, board, s, o: {a3_mv: 0.80, re1_mv: 0.01})
    item = {"color": "white", "aim": 2500, "initial_s": 600.0, "sans": sans, "own_clocks": own_clocks}
    res = lb._judge_quality_side(item)
    assert len(res["calm"]) == 1 and len(res["zeitnot"]) == 1   # ply 16 skipped cleanly!
    qsum = lb.summarize_judged_quality([res])
    assert qsum["calm"]["mean_loss"]["mean"] == pytest.approx(1000.0)
    assert qsum["calm"]["loss_300"]["count"] == 1
    assert qsum["calm"]["maia_top1"]["count"] == 1
    assert qsum["zeitnot"]["sf_top1"]["count"] == 1 and qsum["zeitnot"]["engine_only"]["count"] == 1
    md = lb.render_quality_markdown({
        "meta": {"source": "hf", "licence": "CC0", "month": "2025-09", "games_scanned": 1,
                 "download_mode": "local", "http_bytes_downloaded": 0, "extra_http_bytes_downloaded": 0,
                 "dest": "d", "download_note": "", "judge_depth": 12, "recheck_depth": 20, "recheck_loss_cp": 100},
        "bands": {"2500": {"band": "master", "aim": 2500, "z3": qsum, "z3_10_0": qsum, "z3_inc_extra": qsum,
                           "sides": 1, "wins": 1, "draws": 0, "losses": 0,
                           "losses_by_kind": {"mate": 0, "resignation": 0, "time": 0},
                           "mate_share_of_losses": None, "resign_share_all_losses": None,
                           "resign_share_not_time": None, "resign_share_not_time_ci": None,
                           "time_loss_share_of_losses": None, "time_loss_share_ci": None,
                           "draw_share": 0.0, "draw_share_ci": [0.0, 0.8],
                           "draws_by_kind": {k: 0 for k in lb.DRAW_KINDS},
                           "draw_shares_by_kind": {k: None for k in lb.DRAW_KINDS},
                           "clock_left": {"overall": {"n": 0, "mean": None, "ci": None},
                                          "by_result": {r: {"n": 0, "mean": None, "ci": None} for r in ("win", "draw", "loss")},
                                          "by_plies": {p: {"n": 0, "mean": None, "ci": None, "share_of_sides": None} for p in lb.PLY_BINS}}}},
    })
    assert "Z3 Quality Measures" in md and "2500 (10+5 + 15+10)" in md
