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


# ----------------------------------------------------------------- R29-R32: tools/lichess_baseline.py (no download, no data file)

def _hf(listing: dict, seen: list):
    def fake(url):
        seen.append(url)
        return listing[url]
    return fake


def test_newest_lichess_month_is_picked_by_number_not_by_text(tmp_path, monkeypatch):
    import tools.lichess_baseline as lb
    api, seen = lb.HF_API, []
    big = [{"path": "x/a.parquet", "size": 10**9, "type": "file"}]
    monkeypatch.setattr(lb, "_hf_json", _hf({
        f"{api}/data": [{"path": "data/year=2025", "type": "directory"}, {"path": "data/year=2024", "type": "directory"}],
        f"{api}/data/year=2025": [{"path": "data/year=2025/month=9", "type": "directory"},
                                  {"path": "data/year=2025/month=10", "type": "directory"}],
        f"{api}/data/year=2025/month=9": big, f"{api}/data/year=2025/month=10": big}, seen))
    monkeypatch.setattr(lb, "_require_pyarrow", lambda: object())
    monkeypatch.setattr(lb, "_fetch_shard_slice", lambda *a: (None, 0, None))
    _, man = lb.ensure_lichess_parquets(tmp_path, max_bytes=50_000)
    assert man["month"] == "2025-10"


def _quality_setup(tmp_path, monkeypatch, month, counts_of_fetched, files=3):
    import tools.lichess_baseline as lb
    (tmp_path / "manifest.json").write_text(json.dumps({"month": month, "files": []}), encoding="utf-8")
    (tmp_path / month).mkdir()
    (tmp_path / month / "slice-base.parquet").write_bytes(b"")
    y, m = month.split("-")
    seen, fetched = [], []
    listing = [{"path": f"data/year={y}/month={m}/f{i}.parquet", "size": 1} for i in range(files)]
    monkeypatch.setattr(lb, "_hf_json", _hf({f"{lb.HF_API}/data/year={y}/month={m}": listing}, seen))
    monkeypatch.setattr(lb, "_require_pyarrow", lambda: type("PQ", (), {"read_table": staticmethod(lambda *a, **k: "base")}))
    monkeypatch.setattr(lb, "_count_master_quality_sides", lambda t: (0, 0) if t == "base" else counts_of_fetched)

    def fetch(finfo, budget, out_path, pq):
        fetched.append(finfo["path"])
        return "t", 1000, {"row_groups": 1}
    monkeypatch.setattr(lb, "_fetch_shard_slice", fetch)
    return lb, seen, fetched


def test_extra_quality_slices_come_from_the_base_month(tmp_path, monkeypatch):
    lb, seen, fetched = _quality_setup(tmp_path, monkeypatch, "2025-10", (300, 300))
    paths, qm = lb.ensure_quality_parquets(tmp_path, max_extra_bytes=10**9, min_sides=500, slices=3)
    assert seen == [f"{lb.HF_API}/data/year=2025/month=10"] and qm["month"] == "2025-10"
    assert all("month=10" in p for p in fetched)
    assert (tmp_path / "2025-10-quality").is_dir() and not (tmp_path / "2025-09-quality").exists()


def test_extra_quality_fetch_stops_once_both_kinds_of_game_reach_the_target(tmp_path, monkeypatch):
    lb, _, fetched = _quality_setup(tmp_path, monkeypatch, "2025-09", (0, 600))
    lb.ensure_quality_parquets(tmp_path, max_extra_bytes=10**9, min_sides=500, slices=3)
    assert len(fetched) == 1


def test_a_parquet_footer_without_its_magic_bytes_is_refused(monkeypatch):
    import tools.lichess_baseline as lb
    monkeypatch.setattr(lb, "_resolve_head", lambda url: (url, 10_000_000))
    monkeypatch.setattr(lb, "_fetch_range", lambda url, a, b: b"\x10\x00\x00\x00JUNK")
    with pytest.raises(ValueError, match="parquet"):
        lb._fetch_shard_slice({"path": "x.parquet"}, 5_000_000, Path("unused"), object())


def test_lichess_baseline_meta_uses_the_constants_and_has_no_always_true_length_check():
    src = _src("tools/lichess_baseline.py")
    assert '"recheck_loss_cp": 100' not in src and '"recheck_depth": 20' not in src
    assert "0.1 * (initial + 40 * inc)" not in src
    assert "len(own) == (plies + 1) // 2" not in src


# ----------------------------------------------------------------- R33-R36: tools/fit_think_time.py

SANS = "e4 e5 Nf3 Nc6 Bc4 Bc5 c3 Nf6 d3 d6 O-O O-O a4 a6 h3 h6 Re1 Re8 Nbd2 Be6 Bb3 Bxb3 Qxb3 Qd7".split()


def _clocks(n):
    w, b, out = 600.0, 600.0, []
    for i in range(n):
        if i % 2 == 0:
            w -= 7 + i % 5
            out.append(w)
        else:
            b -= 6 + i % 3
            out.append(b)
    return out


def test_band_with_no_rows_is_skipped_not_a_crash():
    import tools.fit_think_time as ft
    assert ft._fit_band_from_data("x-1500", 1500, [], {}, CFG, [], {}, {}, 1) is None


def test_maia_cache_key_is_the_position_and_its_history_not_where_the_game_sits_in_the_files():
    import tools.fit_think_time as ft
    from moodfish.book import Book
    book = Book.load(REPO / "data" / "sample_book.json", 30, 3)
    other = SANS[:12] + "Bg5 Bg4 Nbd2 Ne7 h3 Bh5 g4 Bg6 Nh4 Nh5 Nxg6 hxg6".split()
    a = ft._lichess_side_moves(SANS, _clocks(24), "white", 600, 0, False, book, "1700")
    b = ft._lichess_side_moves(other, _clocks(24), "white", 600, 0, False, book, "1700")
    ka, kb = {r["ply"]: r["key"] for r in a[0]}, {r["ply"]: r["key"] for r in b[0]}
    assert all(ka[p] == kb[p] for p in ka if p < 12) and all(ka[p] != kb[p] for p in ka if p >= 14)
    assert ka[10] == ft._maia_cache_key([m.uci() for m in _board(SANS).move_stack], 10)


def _board(sans):
    import chess
    b = chess.Board()
    for s in sans:
        b.push_san(s)
    return b


def test_region_replay_passes_the_starting_clock_like_the_band_replay():
    src = _src("tools/fit_think_time.py")
    calls, at = [], src.find("think_ms_for(")
    while at != -1:
        depth, i = 0, at + len("think_ms_for")
        while True:
            depth += {"(": 1, ")": -1}.get(src[i], 0)
            i += 1
            if depth == 0:
                break
        calls.append(src[at:i])
        at = src.find("think_ms_for(", i)
    assert len(calls) == 2 and all("start_ms=" in c for c in calls)


def test_fit_think_time_reads_the_time_trouble_share_from_config_and_survives_empty_data():
    import tools.fit_think_time as ft
    assert ft.ZEITNOT_SHARE == CFG["clock"]["zeitnot_share"]
    src = _src("tools/fit_think_time.py")
    assert "ZEITNOT_SHARE = 0.1" not in src and "REGS_DIR_GUARD" not in src
    assert ft._end_fraction_summary([]) == {"all": {"mean": None, "n": 0}}
    assert ft._level_share([], lambda v: "low") == {lv: None for lv in ft.LEVELS}


# ----------------------------------------------------------------- R37: tools/fetch_downloads.py

def test_downloads_manifest_keeps_files_from_earlier_runs(tmp_path, monkeypatch):
    from tools import fetch_downloads as fd
    old = {"path": "data/old.bin", "url": "https://a/old", "bytes": 3, "sha256": "0" * 64}
    (tmp_path / "manifest.json").write_text(json.dumps({"fetched": "earlier", "files": [old]}), encoding="utf-8")
    new = fd.Item("static", "data/new.bin", "https://a/new")
    monkeypatch.setattr(fd, "gather", lambda groups: ([new], []))

    class FakeFetcher:
        def __init__(self, dest):
            self.dest, self.received = dest, 0

        def fetch(self, item):
            (self.dest / item.path).parent.mkdir(parents=True, exist_ok=True)
            (self.dest / item.path).write_bytes(b"abc")
            return "downloaded"
    monkeypatch.setattr(fd, "Fetcher", FakeFetcher)
    assert fd.download(tmp_path, {"static"}, 1, False) == 0
    files = json.loads((tmp_path / "manifest.json").read_text(encoding="utf-8"))["files"]
    assert [f["path"] for f in files] == ["data/new.bin", "data/old.bin"] and files[1] == old


def test_a_broadcast_file_with_no_published_checksum_is_logged(capsys):
    from tools import fetch_downloads as fd
    texts = {fd.LICHESS + "list.txt": "lichess_db_broadcast_2025-01.pgn.zst\nlichess_db_broadcast_2025-02.pgn.zst\n",
             fd.LICHESS + "sha256sums.txt": "a" * 64 + "  lichess_db_broadcast_2025-01.pgn.zst\n"}
    items = fd.lichess_items(read_text=texts.__getitem__)
    assert [i.sha256 is None for i in items] == [False, True]
    out = capsys.readouterr().out
    assert "lichess_db_broadcast_2025-02.pgn.zst" in out and "no published checksum" in out
    assert "2025-01" not in out


# ----------------------------------------------------------------- R40-R42: moodfish/corpus/players.py

def test_exception_ranges_compare_full_dates_when_both_sides_have_them():
    from moodfish.corpus.players import in_range
    assert not in_range("2010.07.01", "", "2010.06.30") and in_range("2010.06.30", "", "2010.06.30")
    assert not in_range("2010.06.30", "2010.07.01", "") and in_range("2010.07.01", "2010.07.01", "")
    assert in_range("2010.??.??", "", "2010.06.30") and in_range("2010.07.01", "", "2010")   # year-only: by year
    assert in_range("2010.05.??", "2010.05.20", "") and not in_range("2010.04.??", "2010.05.20", "")


def test_an_exception_row_with_neither_id_nor_name_is_skipped(tmp_path):
    from moodfish.corpus.players import PlayerIndex, load_hand_lists
    (tmp_path / "players_exceptions.csv").write_text("fide_id,name,region,from,to\n,,FRA,2000,2020\n", encoding="utf-8")
    idx = PlayerIndex()
    load_hand_lists(idx, tmp_path)
    assert idx.exception_names == {} and idx.region_of(None, "", "2010.01.01") is None


def test_national_team_list_has_no_duplicate_and_one_letter_suffixes_still_drop():
    from moodfish.corpus import players
    src = _src("moodfish/corpus/players.py")
    assert src.count('("philippines", "PHI")') == 1 and "**{name: code" not in src
    assert '"a", "b", "w", "m"' not in src
    for team, fed in (("France 1", "FRA"), ("Japan II", "JPN"), ("India B", "IND"), ("China W", "CHN"),
                      ("Philippines", "PHI"), ("Korea women", "KOR"), ("Nowhere", None)):
        assert players.national_team_federation(team) == fed


# ----------------------------------------------------------------- R43: moodfish/corpus/report.py

def test_corpus_report_without_the_games_file_says_so_instead_of_crashing(tmp_path):
    from moodfish.corpus import report
    text = report.build_report(tmp_path, log=lambda *_: None).read_text(encoding="utf-8")
    assert "region_games.jsonl was not found" in text


def test_corpus_report_counts_sources_and_regions_instead_of_stating_them():
    src = _src("moodfish/corpus/report.py")
    assert "all from Lumbra's Gigabase" not in src and "14.3%" not in src and "all seven" not in src
    assert src.count("{s for c in scan['sources'].values() for s in c}") + src.count('{s for c in scan["sources"].values() for s in c}') == 1
    assert "line = \" \".join(moves[:6])" not in src


def test_corpus_report_names_the_sources_of_the_early_bengal_games(tmp_path):
    from moodfish.corpus import report
    g = {"id": "g", "src": "twic", "date": "1850.01.01", "white": "Ghatak", "black": "Cochrane", "wid": "", "bid": "",
         "wr": "BEN", "br": None, "we": None, "be": None, "res": "1-0", "eco": "", "event": "t", "moves": "e2e4 e7e5"}
    (tmp_path / "region_games.jsonl").write_text(json.dumps(g) + "\n", encoding="utf-8")
    text = report.build_report(tmp_path, log=lambda *_: None).read_text(encoding="utf-8")
    assert "from TWIC" in text and "Lumbra's Gigabase:" not in text


# ----------------------------------------------------------------- R45: moodfish/corpus/style.py

def _ucis(sans):
    import chess
    b, out = chess.Board(), []
    for s in sans:
        out.append(b.push_san(s).uci())
    return out


def test_queen_trade_by_move_25_means_both_queens_are_off_the_board():
    from collections import Counter
    import chess
    from moodfish.corpus import style
    pad = ["Nf6", "Ng1", "Ng8", "Nf3"] * 12
    one_queen = _ucis(["e4", "e5", "Qh5", "Nc6", "Qxf7+", "Kxf7", "Nf3"] + pad)[:60]
    both = _ucis(["e4", "d5", "exd5", "Qxd5", "Qf3", "Qxf3", "Nxf3"] + pad)[:60]
    for moves, traded in ((one_queen, 0), (both, 1)):
        acc = Counter()
        style.analyse_side(moves, chess.WHITE, acc)
        assert acc["q25.games"] == 1 and acc["q25.traded"] == traded


def test_style_reads_the_phase_limits_from_config_and_closes_the_baseline_file():
    from moodfish.corpus import style
    assert (style.ENDGAME_MATERIAL, style.OPENING_LAST_MOVE) == (CFG["phases"]["endgame_material"], CFG["phases"]["opening_last_move"])
    src = _src("moodfish/corpus/style.py")
    assert "= 8, 12" not in src and "sum(1 for _ in open(" not in src


# ----------------------------------------------------------------- R46, R50: review findability and page header (no Stockfish)

REVIEW_PGN = """[White "Moodfish (Default: about 1700)"]
[Black "Visitor"]
[Date "{date}"]
[ECO "?"]
[Opening "Italian Game"]
[TimeControl "{tc}"]
[Result "1-0"]

1. e4 e5 2. Nf3 Nc6 3. Bc4 Nf6 1-0
"""


class _OneMaia:
    """Maia stub: Nf3 0.4, Bc4 0.2, the rest share 0.4; Qh5 gets nothing, so it is never a candidate."""

    def probabilities(self, board, a, b):
        import chess
        moves = [m for m in board.legal_moves if board.san(m) != "Qh5"]
        fixed = {"Nf3": 0.4, "Bc4": 0.2}
        rest = [m for m in moves if board.san(m) not in fixed]
        out = {m: fixed.get(board.san(m), 0.4 / len(rest)) for m in moves}
        return out

    def close(self):
        pass


def _fake_review(monkeypatch, date="2024.??.??", tc="-"):
    import chess
    from moodfish.review import review as rr
    from moodfish.review.judge import Eval
    asked = []

    def positions(stockfish, boards, depth=0, workers=None, hash_mb=32, progress=None):
        out = []
        for i, b in enumerate(boards):
            pv = [next(iter(b.legal_moves))] if not b.is_game_over() else []
            if i == 2:   # before 2.Nf3 the main search sees a forced mate, best 2.Qh5
                out.append(Eval(mate=3, pv=[chess.Move.from_uci("d1h5")], depth=20))
            else:
                out.append(Eval(cp=0, pv=pv, depth=20))
        return out

    table = {"d1h5": 600, "g1f3": 600, "f1c4": 500}

    def moves(stockfish, jobs, depth=0, workers=4, hash_mb=16):
        asked.extend([sorted(m.uci() for m in mv) for _, mv in jobs])
        return [{m: Eval(cp=table.get(m.uci(), -300), pv=[m], depth=depth) for m in mv} for _, mv in jobs]

    monkeypatch.setattr(rr, "analyse_positions", positions)
    monkeypatch.setattr(rr, "analyse_moves", moves)
    rv = rr.build_review(REVIEW_PGN.format(date=date, tc=tc), "sf", maia=_OneMaia(), openings={}, depth=12, workers=1)
    return rv, asked


def test_findability_compares_candidates_with_the_best_move_on_one_scale_from_one_search(monkeypatch):
    rv, asked = _fake_review(monkeypatch)
    m = rv["moves"][2]
    assert m["class"] == "blunder" and 2 in rv["key_moments"]["white"]
    assert any("d1h5" in a for a in asked)                       # the best move is in the same restricted search
    assert set(m["find"]["good_moves"]) == {"Nf3", "Bc4"}        # judged against 2.Qh5's 90% there, not the main search's mate
    assert m["find"]["findability"] == pytest.approx(0.6, abs=0.001)
    assert m["find"]["judged_moves"] == len(asked[0]) - 1         # Qh5 was added for the reference only


def test_review_header_drops_only_unknown_values(monkeypatch):
    from moodfish.review.page import render
    rv, _ = _fake_review(monkeypatch)
    def sub(html):
        start = html.index('<p class="sub">')
        return html[start:html.index("</p>", start)]
    head = sub(render(rv))
    assert "Italian Game" in head and "2024.??.??" in head and "Time control -" not in head
    head2 = sub(render(_fake_review(monkeypatch, date="????.??.??", tc="180+2")[0]))
    assert "????" not in head2 and "Time control 180+2" in head2


# ----------------------------------------------------------------- R47: narrator retry with no answer

def test_a_retry_that_gets_no_answer_is_an_error_not_a_fact_check_failure():
    import urllib.error
    from moodfish.review import narrator as nar
    m = {"class": "mistake", "pattern": None, "facts": {"player": "Visitor", "move_label": "13... Qf6", "san": "Qf6",
         "win_before": 60, "win_after": 40, "drop": 20, "best": None, "best_line": "", "after_line": ""}}
    n = nar.Narrator({"url": "http://127.0.0.1:9/", "model": "fake"})
    answers = iter(["{player} played {nonsense_slot}."])

    def chat(messages):
        for a in answers:
            return a
        raise urllib.error.URLError("server error")
    n._chat = chat
    rv = {"key_moments": {"white": [], "black": [0]}, "moves": [m]}
    n.narrate_review(rv)
    assert n.stats["failures"] == 0 and n.stats["errors"] == 1
    assert rv["narrator"]["errors"] == 1 and rv["narrator"]["failed_check"] == 0


# ----------------------------------------------------------------- R48: review command line

def test_review_command_reports_a_missing_pgn_or_a_bad_config_instead_of_a_traceback(tmp_path, capsys):
    from moodfish.review import cli
    assert cli.main([str(tmp_path / "missing.pgn")]) == 2
    assert "moodfish-review:" in capsys.readouterr().err
    pgn = tmp_path / "g.pgn"
    pgn.write_text("1. e4 *\n", encoding="utf-8")
    bad = tmp_path / "bad.toml"
    bad.write_text("[review\nnot toml", encoding="utf-8")
    assert cli.main([str(pgn), "--config", str(bad)]) == 2
    assert cli.main([str(pgn), "--config", str(tmp_path / "none.toml")]) == 2


def test_reviewer_closes_maia_when_the_narrator_cannot_start(monkeypatch):
    from moodfish.review import cli
    import moodfish.maia as maia_mod
    import moodfish.review.narrator as nar

    class FakeMaia:
        closed = False

        def close(self):
            FakeMaia.closed = True

    monkeypatch.setattr(cli, "find_stockfish", lambda p: "sf")
    monkeypatch.setattr(maia_mod, "start_maia", lambda cfg: FakeMaia())

    def broken(*a, **k):
        raise RuntimeError("narrator settings are wrong")
    monkeypatch.setattr(nar, "Narrator", broken)
    with pytest.raises(RuntimeError):
        cli.Reviewer(CFG, use_maia=True, narrator=True, log=lambda *_: None)
    assert FakeMaia.closed


# ----------------------------------------------------------------- R49: judge workers use the search's own hash

def test_position_search_sizes_its_workers_for_its_own_hash(monkeypatch):
    import chess
    from moodfish.review import judge
    seen = []

    class Stop(Exception):
        pass

    def spy(hash_mb=32):
        seen.append(hash_mb)
        raise Stop
    monkeypatch.setattr(judge, "default_workers", spy)
    with pytest.raises(Stop):
        judge.analyse_positions("sf", [chess.Board()], hash_mb=256)
    assert seen == [256]


# ----------------------------------------------------------------- KNOWN_ISSUES.md

def test_known_issues_lists_what_was_left_and_why():
    text = _src("docs/KNOWN_ISSUES.md")
    for rid in ("R5", "R6", "R38", "R39", "R50"):
        lines = [ln for ln in text.splitlines() if ln.startswith(f"- {rid} ")]
        assert len(lines) == 1 and "left" in lines[0].lower()
