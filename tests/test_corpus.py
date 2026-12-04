"""Milestone 3: player matching, PGN reading and the extraction stage, on small synthetic data."""

from __future__ import annotations

import random

import chess
import pytest

from moodfish.corpus import extract, pgn
from moodfish.corpus.players import PlayerIndex, name_key


def random_game(seed: int, plies: int = 30) -> list[str]:
    rng = random.Random(seed)
    board, san = chess.Board(), []
    while len(san) < plies and not board.is_game_over():
        move = rng.choice(list(board.legal_moves))
        san.append(board.san(move))
        board.push(move)
    return san


def pgn_text(white="A, A", black="B, B", date="2020.01.02", seed=1, plies=30, extra="", san=None) -> str:
    san = san or random_game(seed, plies)
    moves = " ".join((f"{i // 2 + 1}. " if i % 2 == 0 else "") + m for i, m in enumerate(san))
    return (f'[Event "Test {seed}"]\n[Site "?"]\n[Date "{date}"]\n[Round "1"]\n[White "{white}"]\n[Black "{black}"]\n'
            f'[Result "*"]\n{extra}\n{moves} *\n\n')


def test_name_key_ignores_accents_case_punctuation_and_word_order():
    assert name_key("Vachier-Lagrave, Maxime") == name_key("Maxime VACHIER LAGRAVE")
    assert name_key("Bacrot, Étienne") == name_key("Etienne Bacrot")
    assert name_key("Wang, Hao") != name_key("Wang, Hua")


def make_index() -> PlayerIndex:
    idx = PlayerIndex()
    idx.by_id = {"111": "FRA", "222": "CHN", "333": "BEN"}
    idx.by_name = {name_key("Bacrot, Etienne"): "FRA"}
    idx.historical = {name_key("Philidor, Francois-Andre Danican"): ("FRA", "", "1795")}
    idx.exceptions = {"222": [__import__("moodfish.corpus.players", fromlist=["x"]).Exception_("SGP", "2003", "")]}
    return idx


def test_region_of_uses_the_id_then_the_name_and_respects_date_ranges():
    idx = make_index()
    assert idx.region_of("111", "Anybody", "2019.05.01") == "FRA"
    assert idx.region_of(None, "Etienne Bacrot", "2001.01.01") == "FRA"
    assert idx.region_of(None, "Somebody Else", "2001.01.01") is None
    assert idx.region_of("999", "Somebody Else", "2001.01.01") is None
    # A player who changed federation: before the range the current federation (CHN) applies.
    assert idx.region_of("222", "X", "1999.01.01") == "CHN" and idx.region_of("222", "X", "2010.01.01") == "SGP"
    # Historical players count only inside their dates.
    assert idx.region_of(None, "Philidor, Francois-Andre Danican", "1790.01.01") == "FRA"
    assert idx.region_of(None, "Philidor, Francois-Andre Danican", "1900.01.01") is None


def test_read_range_gives_every_game_exactly_once_whatever_the_split(tmp_path):
    games = [pgn_text(seed=i, plies=20 + i % 7) for i in range(40)]
    path = tmp_path / "big.pgn"
    path.write_bytes("".join(games).encode("utf-8"))
    size = path.stat().st_size
    for task in (size, size // 3, 777, 4096):
        seen = []
        for a, b in pgn.byte_ranges(size, task):
            seen += [g.decode() for g in pgn.read_range(path, a, b, block=1500)]
        assert len(seen) == 40, task
        assert "".join(seen) == "".join(games), task


def test_movetext_cleaning_and_replay():
    body = "1. e4 {best by test} e5 $1 2. Nf3 (2. f4 exf4) Nc6 3. Bb5! a6?! 4. Ba4 *"
    assert pgn.clean_movetext(body) == ["e4", "e5", "Nf3", "Nc6", "Bb5", "a6", "Ba4"]
    assert pgn.replay(["e4", "e5", "Nf3"]) == ["e2e4", "e7e5", "g1f3"]
    assert pgn.replay(["e4", "e5", "Ke3"]) is None      # illegal
    assert pgn.replay(["e4", "--"]) is None


def run_process(texts, index):
    blobs = [t.encode() for t in texts]
    return extract.process_games(blobs, "test", index)


def test_extraction_keeps_region_games_and_drops_bad_ones():
    idx = make_index()
    ok = pgn_text(white="Bacrot, Etienne", black="Nobody, N", seed=1)
    short = pgn_text(white="Bacrot, Etienne", black="Nobody, N", seed=2, plies=10)
    variant = pgn_text(white="Bacrot, Etienne", black="Nobody, N", seed=3, extra='[Variant "Atomic"]\n')
    fen = pgn_text(white="Bacrot, Etienne", black="Nobody, N", seed=4, extra='[SetUp "1"]\n[FEN "8/8/8/8/8/8/8/K6k w - - 0 1"]\n')
    illegal = pgn_text(white="Bacrot, Etienne", black="Nobody, N", san=["e4", "e5", "Ke3"] + ["a3"] * 20)
    stranger = pgn_text(white="Nobody, N", black="Other, O", seed=5)
    region, baseline, stats = run_process([ok, short, variant, fen, illegal, stranger], idx)
    assert len(region) == 1 and region[0]["wr"] == "FRA" and region[0]["br"] is None
    assert stats["dropped_short"] == 1 and stats["dropped_variant_or_setup"] == 2 and stats["dropped_illegal"] == 1
    assert baseline == []


def test_baseline_sample_takes_only_strong_non_region_games():
    idx = make_index()
    rows = []
    for i in range(400):
        rows.append(pgn_text(white=f"P{i}, X", black=f"Q{i}, Y", seed=i % 30, extra='[WhiteElo "2500"]\n[BlackElo "2450"]\n'))
        rows.append(pgn_text(white=f"R{i}, X", black=f"S{i}, Y", seed=i % 30, extra='[WhiteElo "1500"]\n[BlackElo "1450"]\n'))
    region, baseline, stats = run_process(rows, idx)
    assert region == [] and 0 < len(baseline) < 40            # about 1 in 100 of the 400 strong games
    assert all(b["we"] >= 2300 and b["be"] >= 2300 for b in baseline)


def test_duplicate_games_get_the_same_id_across_sources():
    a = pgn_text(white="Bacrot, Etienne", black="Nobody, N", seed=7, date="2020.05.06")
    b = pgn_text(white="Etienne Bacrot", black="N Nobody", seed=7, date="2020.??.??")
    idx = make_index()
    (ra,), _, _ = run_process([a], idx)
    (rb,), _, _ = run_process([b], idx)
    assert ra["id"] == rb["id"]


def test_same_move_list_copies_become_one_game_keeping_the_most_complete_tags():
    idx = make_index()
    full = pgn_text(white="Bacrot, Etienne", black="Nobody, N", seed=8, plies=40, date="2019.03.04",
                    extra='[WhiteElo "2700"]\n[ECO "C42"]\n')
    sparse = pgn_text(white="Bacrot, Etienne", black="Nobodi, Nn", seed=8, plies=40, date="2019.??.??")   # spelling missed by 5.2
    short_a = pgn_text(white="Bacrot, Etienne", black="Nobody, N", seed=9, plies=24, date="2019.01.01")
    short_b = pgn_text(white="Bacrot, Etienne", black="Else, E", seed=9, plies=24, date="2018.01.01")
    region, _, _ = run_process([sparse, full, short_a, short_b], idx)
    records = {r["id"]: r for r in region}
    assert len(records) == 4                                   # 5.2's rule keeps them apart
    kept, stats = extract.dedupe_by_moves(records)
    assert stats["removed"] == 1                               # the 24-ply pair is under the 30-ply floor
    long_ones = [r for r in kept.values() if len(r["moves"].split()) == 40]
    assert len(long_ones) == 1 and long_ones[0]["eco"] == "C42" and long_ones[0]["we"] == 2700


def test_clock_comments_are_flagged():
    idx = make_index()
    plain = pgn_text(white="Bacrot, Etienne", black="Nobody, N", seed=10)
    (r,), _, _ = run_process([plain], idx)
    assert r["clk"] is False and "clocks" not in r
    timed = plain.replace(" 1-0", " { [%clk 0:01:00] } 1-0") if " 1-0" in plain else plain + " { [%clk 0:01:00] }"
    (r2,), _, _ = run_process([timed], idx)
    assert r2["clk"] is True
    assert len(r2["clocks"]) == len(r2["moves"].split()) and r2["clocks"][-1] == 60 and r2["clocks"][0] is None


def test_move_clocks_follow_the_main_line():
    body = "1. e4 {[%clk 0:59:30]} e5 {[%clk 1:00:00]} (1... c5 {[%clk 0:00:01]}) 2. Nf3 $1 {x} 2... Nc6 {[%clk 0:58:00.5]} 1-0"
    assert pgn.move_clocks(body) == [3570.0, 3600.0, None, 3480.5]
    assert len(pgn.clean_movetext(body)) == 4


def test_clock_times_of_a_dropped_copy_are_kept():
    idx = make_index()
    full = pgn_text(white="Bacrot, Etienne", black="Nobody, N", seed=8, plies=40, date="2019.03.04",
                    extra='[WhiteElo "2700"]\n[ECO "C42"]\n')
    relay = pgn_text(white="Bacrot, Etienne", black="Nobodi, Nn", seed=8, plies=40, date="2019.??.??",
                     extra='[TimeControl "5400+30"]\n')
    relay = relay.replace(" 1-0", " { [%clk 0:10:00] } 1-0") if " 1-0" in relay else relay + " { [%clk 0:10:00] }"
    region, _, _ = run_process([full, relay], idx)
    kept, stats = extract.dedupe_by_moves({r["id"]: r for r in region})
    (r,) = kept.values()
    assert r["eco"] == "C42" and r["clk"] is True and r["clocks"][-1] == 600 and r["tc"] == "5400+30"
    assert stats["clock_times_restored_from_a_dropped_copy"] == 1


# ----- blended book, style weights, report ------------------------------------

import json
from collections import Counter

from moodfish.book import Book
from moodfish.corpus import blend, report, style
from moodfish.config import load_config


def write_games(path, specs):
    """specs: (region_of_white, region_of_black, [san...]) -> jsonl in the extraction format."""
    with open(path, "w", encoding="utf-8") as f:
        for i, (wr, br, san) in enumerate(specs):
            board, ucis = chess.Board(), []
            for s in san:
                move = board.parse_san(s)
                ucis.append(move.uci())
                board.push(move)
            f.write(json.dumps({"id": f"g{i}", "src": "test", "date": "2020.01.01", "white": f"W{i}", "black": f"B{i}",
                                "wid": "", "bid": "", "wr": wr, "br": br, "we": 2000, "be": 2000, "res": "1-0",
                                "eco": "C50", "event": "t", "moves": " ".join(ucis)}) + "\n")


def test_blend_node_gives_equal_regions_equal_voice_and_smooths_thin_data():
    # France played e4 in 900 games, China d4 in 100: equal weights, so about 50/50, not 90/10.
    w = blend.blend_node({"FRA": {"e2e4": 900}, "CHN": {"d2d4": 100}}, {"FRA": 1.0, "CHN": 1.0}, 5.0)
    assert abs(w["e2e4"] - 50) < 2 and abs(w["d2d4"] - 50) < 2
    # A region with only 3 games counts for 3 / 8 of a full voice.
    thin = blend.blend_node({"FRA": {"e2e4": 900}, "MAS": {"c2c4": 3}}, {"FRA": 1.0, "MAS": 1.0}, 5.0)
    assert 20 < thin["c2c4"] < 30 and thin["e2e4"] > 70
    assert sum(thin.values()) == pytest.approx(100, abs=0.1)
    # Configurable region weights.
    heavy = blend.blend_node({"FRA": {"e2e4": 10}, "CHN": {"d2d4": 10}}, {"FRA": 3.0, "CHN": 1.0}, 0.0)
    assert heavy["e2e4"] == pytest.approx(75, abs=0.1)


def test_book_builder_keeps_region_moves_and_per_region_counts(tmp_path):
    italian = ["e4", "e5", "Nf3", "Nc6", "Bc4", "Bc5"] + ["Bb3", "Bb6", "Bc4", "Bc5"] * 4
    sicilian = ["e4", "c5", "Nf3", "d6"] + ["Nc3", "Nc6", "Nb1", "Nb8"] * 4
    specs = [("FRA", None, italian)] * 4 + [("CHN", None, sicilian)] * 3 + [(None, "JPN", italian)] * 3 + [("SGP", None, italian)]
    write_games(tmp_path / "region_games.jsonl", specs)
    info = blend.build_book(tmp_path, workers=2, max_ply=10, min_games=3, log=lambda *_: None)
    book = json.loads((tmp_path / "blend_book.json").read_text(encoding="utf-8"))
    start = chess.Board().epd()
    node = book["positions"][start]
    # White's first move: FRA 4 + CHN 3 + SGP 1 games of e4 (JPN played Black, so it is not here).
    assert node["games"] == 8 and set(node["regions"]) == {"FRA", "CHN", "SGP"}
    assert node["regions"]["FRA"] == {"games": 4, "moves": {"e2e4": 4}}
    # After 1.e4 the Black player is the region: JPN (3 games, e5) only; below min_games it is dropped.
    after_e4 = chess.Board(); after_e4.push_san("e4")
    assert book["positions"][after_e4.epd()]["games"] == 3 and set(book["positions"][after_e4.epd()]["regions"]) == {"JPN"}
    assert info["positions"] == len(book["positions"]) and book["max_ply"] == 10
    # No position beyond max_ply is recorded, and the engine's own Book class reads the file.
    assert all(Book.key(chess.Board(p + " 0 1")).count("/") == 7 for p in book["positions"])
    loaded = Book.load(tmp_path / "blend_book.json", max_ply=10, min_games=3)
    assert loaded.moves(chess.Board())[0][0].uci() == "e2e4"


def test_style_weights_compare_region_with_baseline(tmp_path):
    base = Counter({"middlegame.capture.actual": 400, "middlegame.capture.expected": 400,
                    "middlegame.check.actual": 100, "middlegame.check.expected": 100})
    keen = Counter({"middlegame.capture.actual": 600, "middlegame.capture.expected": 400,
                    "middlegame.check.actual": 100, "middlegame.check.expected": 100})
    w = style.build_weights({"BASE": base, "FRA": keen, "CHN": keen})
    assert w["middlegame"]["capture"] > 1.2 and abs(w["middlegame"]["check"] - 1.0) < 0.01
    assert w["opening"]["castle"] == 1.0
    # Tiny samples are pulled to neutral and everything stays inside the clamp.
    tiny = Counter({"middlegame.capture.actual": 5, "middlegame.capture.expected": 1})
    assert style.build_weights({"BASE": base, "FRA": tiny})["middlegame"]["capture"] <= style.CLAMP[1]


def test_style_features_use_what_the_position_offered():
    acc = Counter()
    style.analyse_side(["e2e4", "e7e5", "g1f3", "b8c6", "f1c4", "g8f6", "e1g1"], chess.WHITE, acc)
    assert acc["own_moves"] == 4 and acc["castled"] == 1 and acc["castled_by_15"] == 1
    assert acc["opening.castle.actual"] == 1 and acc["opening.castle.expected"] > 0
    assert acc["opening.pawn_push.actual"] == 1


def test_style_file_replaces_the_phase_multipliers(tmp_path):
    (tmp_path / "style.toml").write_text("[style.middlegame]\ncapture = 1.25\ncheck = 0.8\n", encoding="utf-8")
    (tmp_path / "c.toml").write_text("[style]\nfile = 'style.toml'\n", encoding="utf-8")
    cfg = load_config(tmp_path / "c.toml", required=True)
    assert cfg["style"]["middlegame"]["capture"] == 1.25 and cfg["style"]["middlegame"]["castle"] == 1.0
    assert "file" not in cfg["style"]
    (tmp_path / "d.toml").write_text("[style]\nfile = 'missing.toml'\n", encoding="utf-8")
    assert load_config(tmp_path / "d.toml", required=True)["style"]["middlegame"]["capture"] == 1.0


def test_report_reads_a_small_corpus(tmp_path):
    write_games(tmp_path / "region_games.jsonl", [("FRA", None, ["e4", "e5"] + ["Nf3", "Nc6", "Ng1", "Nb8"] * 5)] * 3)
    blend.build_book(tmp_path, workers=1, max_ply=6, min_games=3, log=lambda *_: None)
    path = report.build_report(tmp_path, log=lambda *_: None)
    text = path.read_text(encoding="utf-8")
    assert "France" in text and "thin" in text and "non-commercial" in text and "Lumbra" in text
    assert "1.e4" in text or "C50" in text


def test_historical_aliases_make_one_game_under_two_spellings(tmp_path):
    from moodfish.corpus.players import load_hand_lists
    (tmp_path / "players_historical.csv").write_text(
        "name,region,from,to,aliases,source\n"
        '"Bannerjee, Moheschunder",BEN,,,"Bonnerjee, Mohishunder|Mahescandra",test\n', encoding="utf-8")
    idx = PlayerIndex()
    load_hand_lists(idx, tmp_path)
    a = pgn_text(white="Cochrane, John", black="Bonnerjee, Mohishunder", seed=9, date="1851.??.??")
    b = pgn_text(white="Cochrane, John", black="Mahescandra", seed=9, date="1851.??.??")
    (ra,), _, _ = run_process([a], idx)
    (rb,), _, _ = run_process([b], idx)
    assert ra["br"] == rb["br"] == "BEN" and ra["id"] == rb["id"]
    assert idx.region_of(None, "Mahescandra", "1851.01.01") == "BEN"


def test_style_weight_is_not_distorted_by_sample_size():
    # Same propensity (11x a random pick) in a big baseline and a small region: the weight must stay 1.
    base = Counter({"opening.castle.actual": 4280, "opening.castle.expected": 386.0})
    small = Counter({"opening.castle.actual": 428, "opening.castle.expected": 38.6})
    assert style.build_weights({"BASE": base, "FRA": small})["opening"]["castle"] == pytest.approx(1.0, abs=0.01)
    keen = Counter({"opening.castle.actual": 642, "opening.castle.expected": 38.6})   # 1.5x the baseline's habit
    assert 1.3 < style.build_weights({"BASE": base, "FRA": keen})["opening"]["castle"] <= style.CLAMP[1]


def test_one_word_names_need_an_id_and_exceptions_cut_off_earlier_games():
    from moodfish.corpus.players import Exception_
    idx = PlayerIndex()
    idx.by_name = {"michael": "SGP", name_key("Skripchenko, Almira"): "FRA"}
    idx.by_id = {"5810361": "SGP", "2000024": "FRA"}
    idx.exception_names = {name_key("Skripchenko, Almira"): [Exception_(None, "", "2000")]}
    idx.exceptions = {"2000024": [Exception_(None, "", "2024")]}
    assert idx.region_of(None, "Michael", "2010.01.01") is None          # name only: too thin
    assert idx.region_of("5810361", "Michael", "2010.01.01") == "SGP"    # with an ID it counts
    assert idx.region_of(None, "Skripchenko, Almira", "1995.01.01") is None and idx.region_of(None, "Skripchenko, Almira", "2005.01.01") == "FRA"
    assert idx.region_of("2000024", "Kamsky, Gata", "2010.05.05") is None and idx.region_of("2000024", "Kamsky, Gata", "2026.01.01") == "FRA"


def test_a_team_tag_naming_another_national_team_drops_the_region_label():
    from moodfish.corpus.players import national_team_federation, team_conflict
    assert national_team_federation("France 1") == "FRA" and national_team_federation("Japan II") == "JPN"
    assert national_team_federation("Cannes Echecs") is None and national_team_federation(None) is None
    assert team_conflict("United States", "FRA") and not team_conflict("France", "FRA") and not team_conflict("Cannes Echecs", "FRA")
    assert not team_conflict("Bangladesh", "BEN") and not team_conflict("India", "BEN")      # both belong to the Bengal region
    idx = make_index()
    kamsky_like = pgn_text(white="Bacrot, Etienne", black="Nobody, N", seed=21, extra='[WhiteTeam "United States"]\n[BlackTeam "Cannes Echecs"]\n')
    region, _, stats = run_process([kamsky_like], idx)
    assert region == [] and stats["team_conflict"] == 1
    fine = pgn_text(white="Bacrot, Etienne", black="Nobody, N", seed=22, extra='[WhiteTeam "France"]\n')
    (kept,), _, _ = run_process([fine], idx)
    assert kept["wr"] == "FRA"
