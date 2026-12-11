"""'Why Moodfish lost' (Dec 11, item 4): the review's optional section built from Moodfish's decision log.
Small synthetic reviews and logs; no Stockfish or Maia needed."""

from __future__ import annotations

import json

import chess
import pytest

from moodfish.review import cli
from moodfish.review.page import render
from moodfish.review.whylost import LogError, add_why_lost, build_why_lost, load_decision_log

SANS = ["e4", "e5", "Nf3", "Nc6", "Bc4", "Bc5", "c3", "Nf6", "d4", "exd4", "cxd4", "Bb4+", "Bd2", "Bxd2+",
        "Nbxd2", "d5", "exd5", "Nxd5", "Qb3", "Nce7", "O-O", "O-O"]
CLASSES = {9: "inaccuracy", 13: "mistake", 15: "blunder", 17: "mistake", 19: "blunder", 21: "inaccuracy"}


def make_review(result="1-0", key_black=(15, 19)):
    board = chess.Board()
    moves, win = [], 50.0
    for ply, san in enumerate(SANS):
        mv = board.parse_san(san)
        cls = CLASSES.get(ply)
        before, after = win, win - (20 if cls == "blunder" else 10 if cls == "mistake" else 5 if cls else 0)
        colour = "white" if board.turn == chess.WHITE else "black"
        moves.append({"ply": ply, "number": board.fullmove_number, "colour": colour, "san": san, "uci": mv.uci(),
                      "fen": board.fen(), "book": ply < 4, "class": "book" if ply < 4 else cls,
                      "win_before": before, "win_after": after, "drop": before - after, "best": "Nf3",
                      "best_uci": "g1f3", "best_line": [], "after_line": [], "eval_before": {}, "eval_after": {},
                      "clock_left_s": None, "clock_spent_s": None, "pattern": None, "patterns": []})
        board.push(mv)
        win = 100 - after
    key = {"white": [], "black": list(key_black)}
    for c in key:
        for p in key[c]:
            m = moves[p]
            m["facts"] = {"player": "P", "move_label": f"{m['number']}... {m['san']}", "san": m["san"],
                          "class": m["class"], "win_before": 50, "win_after": 30, "drop": 20, "best": "Nf3",
                          "best_line": "", "after_line": ""}
            m["plain"] = "A plain sentence."
    player = {"name": "x", "rating": 1500, "scale": "Maia", "source": "test", "pgn_elo": None, "maia_rating": 1500}
    summary = {c: {"accuracy": 80.0, "moves": 11, "book": 2, "inaccuracy": 0, "mistake": 0, "blunder": 0}
               for c in ("white", "black")}
    return {"format": 1, "source": "", "headers": {"Date": "2026.12.11"},
            "players": {"white": dict(player, name="Human"), "black": dict(player, name="Moodfish (Club)")},
            "result": result, "termination": None, "opening": {"eco": None, "name": None}, "book_plies": 4,
            "depth": 12, "findability_depth": None, "summary": summary, "moves": moves, "key_moments": key,
            "findability_bands": {c: {"most": 0, "some": 0, "few": 0, "unknown": 0} for c in ("white", "black")},
            "patterns_fired": {}, "white_wins": [50.0] * (len(moves) + 1), "has_clock": False,
            "timing": {"search_s": 1, "maia_s": 0, "findability_search_s": 0, "total_s": 1},
            "narrator": {"used": False, "reason": "the narrator is off"}}


def rec(rv, ply, kind="normal", game=1, **extra):
    m = rv["moves"][ply]
    return {"time": "2026-12-11T10:00:00", "game": game, "session_index": 1, "game_in_session": game,
            "fen": m["fen"], "move": m["uci"], "kind": kind, "budget": 2, "tilt": 0.0,
            "zeitnot_active": False, "book_exit_ply": None, "book_exit_reason": None, "blind_spot": None, **extra}


def black_log(rv, game=1, blind_spot="forks"):
    """Moodfish is Black: book, left book by a memory slip, a dice blunder fitting the blind spot, a tilted mistake,
    a misclick, a time-trouble mistake and a slip."""
    out = [{"event": "game", "game": game, "budget": 2, "blind_spot": blind_spot}]
    for ply in range(1, len(SANS), 2):
        extra = {"kind": "book"} if ply < 9 else {}
        if ply >= 9:
            extra.update(book_exit_ply=9, book_exit_reason="memory_slip")
        if ply == 13:
            extra.update(kind="blunder", blunder_fit=True, blind_spot=blind_spot)
        if ply == 15:
            extra.update(tilt=0.6)
        if ply == 17:
            extra.update(kind="misclick", misclick_intended=chess.Board(rv["moves"][17]["fen"]).parse_san("Ne4").uci())
        if ply == 19:
            extra.update(zeitnot_active=True)
        if ply == 21:
            extra.update(kind="slip", zeitnot_active=True)
        out.append(rec(rv, ply, game=game, **extra))
    return out


def write_log(tmp_path, records, junk=True):
    path = tmp_path / "moodfish.jsonl"
    lines = [json.dumps(r) for r in records]
    if junk:
        lines[1:1] = ["not json", "", "[1, 2]"]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def by_ply(section):
    out = {}
    for it in section["items"]:
        out.setdefault(it["ply"], []).append(it)
    return out


# -- reading the log ------------------------------------------------------------------------------------------
def test_load_skips_lines_that_are_not_json_objects(tmp_path):
    rv = make_review()
    path = write_log(tmp_path, black_log(rv))
    assert len(load_decision_log(path)) == len(black_log(rv))


def test_load_missing_log_is_a_log_error(tmp_path):
    with pytest.raises(LogError, match="cannot read the decision log"):
        load_decision_log(tmp_path / "nope.jsonl")


# -- the section -------------------------------------------------------------------------------------------
def test_each_human_moment_gets_its_plain_sentence():
    rv = make_review()
    w = build_why_lost(rv, black_log(rv))
    assert w["found"] and w["colour"] == "black" and w["outcome"] == "lost" and w["title"] == "Why Moodfish lost"
    items = by_ply(w)
    exit_item = items[9][-1]
    assert exit_item["reasons"] == ["book_exit", "own"] and "misremembered its prepared line" in exit_item["text"]
    blunder = items[13][0]
    assert blunder["reasons"] == ["dice", "blind_spot"]
    assert "mistake dice came up" in blunder["text"] and "blind spot (forks)" in blunder["text"]
    assert items[15][0]["reasons"] == ["tilt"] and "tilted" in items[15][0]["text"]
    assert items[17][0]["reasons"] == ["misclick"] and "It meant Ne4" in items[17][0]["text"]
    assert items[19][0]["reasons"] == ["time_trouble"] and "a blunder in time trouble" in items[19][0]["text"]
    assert items[21][0]["reasons"] == ["time_trouble"] and "short of time and slipped" in items[21][0]["text"]
    assert all(it["text"].startswith(it["move"]) for it in w["items"])
    assert [it["ply"] for it in w["items"]] == sorted(it["ply"] for it in w["items"])


def test_only_moodfish_moves_and_only_moments_with_a_reason():
    rv = make_review()
    log = black_log(rv) + [rec(rv, p, game=1) for p in (4, 6)]   # two stray White rows in the same game
    w = build_why_lost(rv, log)
    assert w["colour"] == "black"
    assert all(rv["moves"][it["ply"]]["colour"] == "black" for it in w["items"])
    assert 11 not in by_ply(w)    # a plain move with no reason is not listed


def test_key_moments_are_linked():
    rv = make_review(key_black=(13, 19))
    w = build_why_lost(rv, black_log(rv))
    flags = {it["ply"]: it["key_moment"] for it in w["items"] if it["reasons"][0] != "book_exit"}
    assert flags[13] and flags[19] and not flags[15] and not flags[17]


def test_notes_count_the_dice_and_name_the_blind_spot():
    rv = make_review()
    w = build_why_lost(rv, black_log(rv))
    assert w["budget"] == 2 and w["blunders_used"] == 1 and w["blind_spot"] == "forks"
    assert "allowed 2 planned mistakes this game; it used 1" in " ".join(w["notes"])
    assert "blind spot for forks" in " ".join(w["notes"])


def test_tilt_alone_on_a_good_move_is_not_listed():
    rv = make_review()
    log = [rec(rv, 11, tilt=0.9), rec(rv, 13, tilt=0.9)]   # ply 11 unclassed, 13 a mistake
    items = by_ply(build_why_lost(rv, log))
    assert 11 not in items and items[13][0]["reasons"] == ["tilt"]


def test_mate_miss_is_a_dice_moment():
    rv = make_review()
    w = build_why_lost(rv, [rec(rv, 15, kind="mate_miss", mate_in=3)])
    assert w["items"][0]["reasons"] == ["dice"] and "missed a forced mate in 3" in w["items"][0]["text"]


def test_a_won_game_gets_the_other_title():
    rv = make_review(result="0-1")
    w = build_why_lost(rv, black_log(rv))
    assert w["outcome"] == "won" and w["title"] == "Moodfish's human moments"


def test_the_matching_game_is_picked_from_a_log_of_several():
    rv = make_review()
    other = chess.Board("8/8/8/8/8/8/k7/K7 w - - 0 1")
    stranger = {"game": 1, "session_index": 9, "game_in_session": 1, "fen": other.fen(), "move": "a1b1",
                "kind": "blunder", "blunder_fit": True}
    log = [{"event": "game", "game": 1, "budget": 5, "blind_spot": "pawn_greed"}, stranger] * 3 \
        + black_log(rv, game=2, blind_spot="king_safety")
    w = build_why_lost(rv, log)
    assert w["game"] == 2 and w["blind_spot"] == "king_safety" and w["budget"] == 2


def test_missing_moves_are_counted():
    rv = make_review()
    log = [r for r in black_log(rv) if r.get("fen") != rv["moves"][15]["fen"]]
    assert "1 of its moves are not in the log." in build_why_lost(rv, log)["notes"]


def test_a_log_from_another_game_says_so():
    rv = make_review()
    w = build_why_lost(rv, [{"fen": chess.STARTING_FEN, "move": "a2a3", "game": 1}])
    assert w == {"found": False, "note": "The decision log has no moves from this game."}


def test_add_why_lost_reads_the_file(tmp_path):
    rv = make_review()
    add_why_lost(rv, write_log(tmp_path, black_log(rv)))
    assert rv["why_lost"]["found"]


# -- the page ------------------------------------------------------------------------------------------------
def test_page_has_no_section_without_a_log():
    html = render(make_review())
    assert "Why Moodfish lost" not in html and "human moments" not in html


def test_page_shows_the_section_with_links_to_key_moments():
    rv = make_review(key_black=(13, 19))
    rv["why_lost"] = build_why_lost(rv, black_log(rv))
    html = render(rv)
    assert "<h2>Why Moodfish lost</h2>" in html
    assert html.index("Why Moodfish lost") < html.index("<h2>Key moments</h2>")
    assert "href='#ply-13'" in html and "href='#ply-19'" in html and "href='#ply-15'" not in html
    assert "id='ply-13'" in html and "id='ply-19'" in html
    assert "mistake dice came up" in html


def test_page_says_when_the_log_does_not_match():
    rv = make_review()
    rv["why_lost"] = {"found": False, "note": "The decision log has no moves from this game."}
    assert "The decision log has no moves from this game." in render(rv)


def test_section_text_is_escaped():
    rv = make_review(key_black=())
    rv["why_lost"] = build_why_lost(rv, [rec(rv, 13, kind="blunder", blunder_fit=True)])
    rv["why_lost"]["blind_spot"] = None
    rv["why_lost"]["items"][0]["text"] = "<script>x</script>"
    html = render(rv)
    assert "<script>x</script>" not in html and "&lt;script&gt;" in html


# -- the command line ---------------------------------------------------------------------------------------
class _FakeReviewer(cli.Reviewer):
    def __init__(self, *a, **k):
        self.cfg = {"review": {"depth": 12, "workers": 0, "opponent_rating": 0, "findability_mass": 0.95,
                               "findability_max_moves": 10}}
        self.maia = self.narrator = None
        self.stockfish, self.book, self.openings = "stockfish", None, {}
        self.init_s, self._first = 0.0, True


def test_cli_log_option_adds_the_section(tmp_path, monkeypatch):
    rv = make_review()
    monkeypatch.setattr(cli, "Reviewer", _FakeReviewer)
    monkeypatch.setattr(cli, "build_review", lambda *a, **k: make_review())
    pgn = tmp_path / "g.pgn"
    pgn.write_text("1. e4 e5 1-0\n", encoding="utf-8")
    log = write_log(tmp_path, black_log(rv))
    assert cli.main([str(pgn), "--no-maia", "--log", str(log), "--out", str(tmp_path)]) == 0
    out = json.loads((tmp_path / "g-review.json").read_text(encoding="utf-8"))
    assert out["why_lost"]["found"] and out["why_lost"]["title"] == "Why Moodfish lost"
    assert "Why Moodfish lost" in (tmp_path / "g-review.html").read_text(encoding="utf-8")


def test_cli_without_log_has_no_section(tmp_path, monkeypatch):
    monkeypatch.setattr(cli, "Reviewer", _FakeReviewer)
    monkeypatch.setattr(cli, "build_review", lambda *a, **k: make_review())
    pgn = tmp_path / "g.pgn"
    pgn.write_text("1. e4 e5 1-0\n", encoding="utf-8")
    assert cli.main([str(pgn), "--no-maia", "--out", str(tmp_path)]) == 0
    assert "why_lost" not in json.loads((tmp_path / "g-review.json").read_text(encoding="utf-8"))


def test_cli_bad_log_fails_before_the_search(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(cli, "Reviewer", _FakeReviewer)

    def no_search(*a, **k):
        raise AssertionError("the search ran before the log was read")
    monkeypatch.setattr(cli, "build_review", no_search)
    pgn = tmp_path / "g.pgn"
    pgn.write_text("1. e4 e5 1-0\n", encoding="utf-8")
    assert cli.main([str(pgn), "--no-maia", "--log", str(tmp_path / "missing.jsonl")]) == 2
    assert "cannot read the decision log" in capsys.readouterr().err
