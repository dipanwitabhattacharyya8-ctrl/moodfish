"""tools/think_overrun.py (Dec 11 queue, item 2, R55): overrun past the planned think time, read from the clock
in Moodfish's decision log. Small synthetic logs."""

from __future__ import annotations

import json

import chess
import pytest

import tools.think_overrun as to

LINE = "e2e4 e7e5 g1f3 b8c6 f1c4 f8c5 c2c3 g8f6 d2d4 e5d4 c3d4 c5b4 b1c3 f6e4 e1g1 b4c3".split()


def game_log(moves, colour=chess.WHITE, start_ms=60_000, inc_ms=1_000, game=1, session=1, cell="mid"):
    """moves: (kind, planned think_ms, real ms) for Moodfish's own moves in order."""
    board, recs, clock, it = chess.Board(), [], start_ms, iter(moves)
    for uci in LINE:
        if board.turn == colour:
            try:
                kind, plan, real = next(it)
            except StopIteration:
                break
            recs.append({"game": game, "session_index": session, "game_in_session": game, "fen": board.fen(),
                         "move": uci, "kind": kind, "think_cell": cell, "think_ms": plan, "clock_before_ms": clock,
                         "clock_remaining_ms": clock - plan + inc_ms})
            clock = clock - real + inc_ms
        board.push_uci(uci)
    return recs


def write(tmp_path, recs, name="m.jsonl", junk=True):
    p = tmp_path / name
    lines = [json.dumps(r) for r in recs]
    if junk:
        lines.insert(1, "not json")
        lines.insert(2, json.dumps({"event": "game", "game": 1}))
    p.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return p


def test_overrun_is_read_from_the_next_clock(tmp_path):
    recs = game_log([("book", 500, 520), ("normal", 2000, 2000), ("mate_miss", 1000, 2600), ("normal", 1500, 1400)])
    rows = to.overruns(to.read_log([write(tmp_path, recs)]))
    assert [(r["kind"], r["overrun_ms"]) for r in rows] == [("book", 20), ("normal", 0), ("mate_miss", 1600)]


def test_black_games_and_the_last_move_is_skipped(tmp_path):
    recs = game_log([("normal", 1000, 1300), ("blunder", 1000, 1000), ("normal", 900, 4000)], colour=chess.BLACK)
    rows = to.overruns(to.read_log([write(tmp_path, recs)]))
    assert [r["overrun_ms"] for r in rows] == [300, 0]


def test_moves_across_games_or_with_a_gap_are_not_paired(tmp_path):
    g1 = game_log([("normal", 1000, 1000), ("normal", 1000, 9000)], game=1)
    g2 = game_log([("normal", 1000, 1000), ("normal", 1000, 1000)], game=2, start_ms=1_000)
    gap = game_log([("normal", 1000, 1000), ("normal", 1000, 1000), ("normal", 1000, 1000)], game=3)
    del gap[1]   # a missing own move: the first and third are not consecutive
    rows = to.overruns(to.read_log([write(tmp_path, g1 + g2 + gap, junk=False)]))
    assert [(r["game"], r["overrun_ms"]) for r in rows] == [(1, 0), (2, 0)]


def test_untimed_moves_are_skipped(tmp_path):
    recs = game_log([("normal", 1000, 1000), ("normal", 1000, 1000), ("normal", 1000, 1000)])
    recs[0].update(think_ms=None, clock_remaining_ms=None)
    recs[2]["clock_before_ms"] = None
    assert to.overruns(to.read_log([write(tmp_path, recs)])) == []


def test_same_game_numbers_in_two_files_stay_apart(tmp_path):
    a = write(tmp_path, game_log([("normal", 1000, 1000)]), "a.jsonl")
    b = write(tmp_path, game_log([("normal", 1000, 1000)], start_ms=5_000), "b.jsonl")
    assert to.overruns(to.read_log([a, b])) == []


def test_summary_by_kind_counts_share_and_sizes():
    rows = ([{"kind": "normal", "think_ms": 1000, "overrun_ms": o} for o in (0, 20, -30, 50, 400)]
            + [{"kind": "mate_miss", "think_ms": 1000, "overrun_ms": o} for o in (1500, 800)])
    s = to.summarise(rows, tolerance_ms=100)
    assert list(s["groups"]) == ["normal", "mate_miss"]
    n, m = s["groups"]["normal"], s["groups"]["mate_miss"]
    assert (n["moves"], n["over"], n["over_share"], n["median_ms"], n["max_ms"], n["mean_over_ms"]) == (5, 1, 0.2, 20, 400, 400)
    assert (m["over"], m["over_share"], m["mean_over_ms"], m["max_ratio"]) == (2, 1.0, 1150, 2.5)
    assert s["all"]["moves"] == 7 and s["all"]["over"] == 3


def test_tolerance_and_grouping_field():
    rows = [{"kind": "normal", "think_cell": c, "think_ms": 1000, "overrun_ms": o}
            for c, o in (("opening", 150), ("endgame", 150), ("endgame", 50))]
    s = to.summarise(rows, by="think_cell", tolerance_ms=200)
    assert set(s["groups"]) == {"opening", "endgame"} and s["all"]["over"] == 0
    assert to.summarise(rows, tolerance_ms=100)["all"]["over"] == 2


def test_cli_prints_a_table_and_writes_json(tmp_path, capsys):
    recs = game_log([("book", 500, 500), ("normal", 2000, 2050), ("mate_miss", 1000, 2600), ("normal", 900, 900)])
    out = tmp_path / "s.json"
    assert to.main([str(write(tmp_path, recs)), "--json", str(out)]) == 0
    text = capsys.readouterr().out
    assert "mate_miss" in text and "100.0%" in text and "3 timed moves" in text
    s = json.loads(out.read_text())
    assert s["groups"]["mate_miss"]["max_ms"] == 1600 and s["moves"] == 3


def test_cli_with_nothing_measurable_says_so(tmp_path, capsys):
    p = write(tmp_path, [{"fen": chess.STARTING_FEN, "move": "e2e4", "think_ms": None}], junk=False)
    assert to.main([str(p)]) == 0
    assert "No measurable moves" in capsys.readouterr().out


def test_cli_missing_file(tmp_path, capsys):
    assert to.main([str(tmp_path / "nope.jsonl")]) == 2
    assert "think_overrun" in capsys.readouterr().err


@pytest.mark.parametrize("q,expected", [(0.0, 1), (0.5, 3), (1.0, 5), (0.9, 4.6)])
def test_quantile(q, expected):
    assert to.quantile([5, 1, 3, 2, 4], q) == pytest.approx(expected)
