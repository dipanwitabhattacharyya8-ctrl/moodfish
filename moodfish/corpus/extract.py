"""Stage 1: scan the game sources, keep the games of region players (and a small baseline sample of
general master games), check them, remove duplicates (section 5.2's rule, then
identical move lists of 30+ plies), and write them to `data/` (section 5.1 and 5.2).

Outputs (all git-ignored):
    data/region_games.jsonl    one game per line, with the region of each side when it counts
    data/baseline_games.jsonl  about 1 in 100 master games (both players 2300+), the style baseline
    data/corpus_stats.json     what was read, kept and dropped, per source
"""

from __future__ import annotations

import io
import json
import os
import pickle
import time
import zipfile
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

from moodfish.corpus import pgn
from moodfish.corpus.players import PlayerIndex, build_index, name_key, team_conflict

BASELINE_BUCKETS = 100          # one game in 100 of the eligible master games
BASELINE_MIN_ELO = 2300
TASK_BYTES = 256 * 1024 * 1024  # a task covers about this much of the big PGN
# Section 5.2's rule (same players, date and moves) misses copies with a missing year or names spelled differently
# (about 7% of region games). Games with the same move list of at least this many plies also count as one game.
DUPLICATE_MIN_PLIES = 30

_index: PlayerIndex | None = None


def slim(index: PlayerIndex) -> PlayerIndex:
    """Keep only what matching needs, so each worker's copy is small."""
    from moodfish.corpus.players import REGIONS
    index.by_name = {k: v for k, v in index.by_name.items() if v in REGIONS}
    index.known_ids = set()
    return index


def load_index(data_dir: Path, fide_zip: Path | None, refresh: bool = False) -> PlayerIndex:
    """The player index, cached in data/player_index.pkl (it takes about a minute to build from the FIDE XML)."""
    cache = data_dir / "player_index.pkl"
    hand = [data_dir / n for n in ("players_west_bengal.csv", "players_historical.csv", "players_exceptions.csv")]
    newest_input = max([p.stat().st_mtime for p in hand + ([fide_zip] if fide_zip else []) if p and p.exists()] or [0])
    if cache.exists() and not refresh and cache.stat().st_mtime >= newest_input:
        with open(cache, "rb") as f:
            return pickle.load(f)
    index = slim(build_index(fide_zip, data_dir))
    with open(cache, "wb") as f:
        pickle.dump(index, f, protocol=pickle.HIGHEST_PROTOCOL)
    return index


def _init_worker(cache_path: str) -> None:
    global _index
    with open(cache_path, "rb") as f:
        _index = pickle.load(f)


def process_games(blobs, source: str, index: PlayerIndex, limit: int | None = None):
    """Yield (record, kind) for the games worth keeping; kind is 'region' or 'baseline'. Counts go in `stats`."""
    stats = Counter()
    region_out, baseline_out = [], []
    for blob in blobs:
        stats["games_read"] += 1
        h = pgn.split_header(blob)
        tags = h.tags
        wname, bname = tags.get("White", ""), tags.get("Black", "")
        date = pgn.clean_date(tags.get("Date"))
        wr = index.region_of(tags.get("WhiteFideId"), wname, date)
        br = index.region_of(tags.get("BlackFideId"), bname, date)
        # I6: a team tag naming another country's national team shows the federation at the time of the game.
        if wr and team_conflict(tags.get("WhiteTeam"), wr):
            wr = None
            stats["team_conflict"] += 1
        if br and team_conflict(tags.get("BlackTeam"), br):
            br = None
            stats["team_conflict"] += 1
        we, be = pgn.int_or_none(tags.get("WhiteElo")), pgn.int_or_none(tags.get("BlackElo"))
        is_baseline = (wr is None and br is None and we and be and min(we, be) >= BASELINE_MIN_ELO
                       and pgn.sample_bucket(wname, bname, date, tags.get("Round", ""), BASELINE_BUCKETS) == 0)
        if wr is None and br is None and not is_baseline:
            continue
        if not pgn.standard_game(tags):
            stats["dropped_variant_or_setup"] += 1
            continue
        tokens = pgn.clean_movetext(h.movetext)
        if len(tokens) < pgn.MIN_PLIES:
            stats["dropped_short"] += 1
            continue
        moves = pgn.replay(tokens)
        if moves is None:
            stats["dropped_illegal"] += 1
            continue
        wkey, bkey = name_key(wname), name_key(bname)
        wkey, bkey = index.canonical.get(wkey, wkey), index.canonical.get(bkey, bkey)
        moves_text = " ".join(moves)
        record = {
            "id": pgn.game_key(wkey, bkey, date, moves_text), "src": source, "date": date,
            "white": wname, "black": bname, "wid": tags.get("WhiteFideId", ""), "bid": tags.get("BlackFideId", ""),
            "wr": wr, "br": br, "we": we, "be": be, "res": tags.get("Result", "*"), "eco": tags.get("ECO", ""),
            "event": tags.get("Event", "")[:80], "moves": moves_text,
            "clk": False,   # per-move clock times (`clocks`, seconds left after each move), for 3.5's think times
        }
        if "%clk" in h.movetext:
            clocks = pgn.move_clocks(h.movetext)
            if len(clocks) == len(moves) and any(c is not None for c in clocks):
                record.update(clk=True, clocks=clocks, tc=tags.get("TimeControl", ""))
            else:
                stats["clock_times_not_aligned"] += 1
        if wr or br:
            region_out.append(record)
            stats["region_games"] += 1
        else:
            baseline_out.append(record)
            stats["baseline_games"] += 1
        if limit and stats["games_read"] >= limit:
            break
    return region_out, baseline_out, stats


def tag_completeness(r: dict) -> int:
    """How complete a record's tags are: known date parts, FIDE ids, ratings, names, result, ECO and event."""
    date_parts = sum(1 for part in (r.get("date") or "").split(".") if part and "?" not in part)
    filled = sum(1 for k in ("wid", "bid", "white", "black", "eco", "event") if r.get(k))
    rated = sum(1 for k in ("we", "be") if r.get(k) is not None)
    return date_parts + filled + rated + (r.get("res", "*") != "*")


def dedupe_by_moves(records: dict[str, dict], min_plies: int = DUPLICATE_MIN_PLIES) -> tuple[dict[str, dict], dict]:
    """Treat games with identical move lists of at least `min_plies` plies as one game. Keep the copy with the most
    complete tags (then one with clock times, then the first seen); a side's region missing there is taken from the
    other copies, as section 5.2's merge does, and so are clock times the kept copy lacks. Returns the kept records (in their original order) and counts."""
    groups: dict[str, list[str]] = {}
    for key, r in records.items():
        if len(r["moves"].split()) >= min_plies:
            groups.setdefault(r["moves"], []).append(key)
    drop: set[str] = set()
    by_source: Counter = Counter()
    region_conflicts = 0
    clock_restored = 0   # kept copy has no clock times but a dropped copy had them: the times are copied over
    for keys in groups.values():
        if len(keys) < 2:
            continue
        best = max(keys, key=lambda k: (tag_completeness(records[k]), bool(records[k].get("clk")), -keys.index(k)))
        kept = records[best]
        if not kept.get("clk"):
            timed = next((records[k] for k in keys if records[k].get("clk")), None)
            if timed is not None:   # a dropped copy (usually a Lichess relay) has per-move clock times: keep them
                clock_restored += 1
                kept.update(clk=True, clocks=timed["clocks"], tc=timed.get("tc", ""), clocks_from=timed["src"])
        for k in keys:
            if k == best:
                continue
            other = records[k]
            for side in ("wr", "br"):
                if kept[side] is None:
                    kept[side] = other[side]
                elif other[side] and other[side] != kept[side]:
                    region_conflicts += 1
            drop.add(k)
            by_source[other["src"]] += 1
    out = {k: r for k, r in records.items() if k not in drop}
    return out, {"min_plies": min_plies, "removed": len(drop), "removed_by_source": dict(by_source),
                 "region_conflicts_kept_first": region_conflicts,
                 "clock_times_restored_from_a_dropped_copy": clock_restored}


def _task_big(args):
    path, start, end, source, limit = args
    games = pgn.read_range(Path(path), start, end)
    return process_games(games, source, _index, limit)


def _task_file(args):
    """A small source: one file (a .pgn, a .zip of .pgn files or a .pgn.zst)."""
    path, source, limit = args
    path = Path(path)
    out_r, out_b, stats = [], [], Counter()
    for data in read_pgn_blocks(path):
        r, b, s = process_games(pgn.split_games(data), source, _index, limit)
        out_r += r
        out_b += b
        stats.update(s)
    return out_r, out_b, stats


def read_pgn_blocks(path: Path):
    """The PGN text inside a .pgn, .zip or .zst file (small files: whole)."""
    suffix = path.suffix.lower()
    if suffix == ".zip":
        with zipfile.ZipFile(path) as z:
            for name in z.namelist():
                if name.lower().endswith(".pgn"):
                    yield z.read(name)
    elif suffix == ".zst":
        import zstandard
        with open(path, "rb") as f:
            reader = zstandard.ZstdDecompressor().stream_reader(f, read_across_frames=True)
            buf = io.BytesIO()
            while True:
                chunk = reader.read(1 << 24)
                if not chunk:
                    break
                buf.write(chunk)
            yield buf.getvalue()
    else:
        yield path.read_bytes()


def discover(downloads: Path, extra_dir: Path | None) -> list[tuple[str, Path, str]]:
    """(kind, path, source name) for everything that can be scanned. kind: 'big' or 'file'."""
    found: list[tuple[str, Path, str]] = []
    d = downloads / "data"
    for p in sorted((d / "lumbra").glob("*.pgn")):
        found.append(("big", p, "lumbra"))
    for p in sorted((d / "twic").glob("*.zip")) + sorted((d / "twic").glob("*.pgn")):
        found.append(("file", p, "twic"))
    for p in sorted((d / "lichess-broadcasts").glob("*.pgn.zst")):
        found.append(("file", p, "lichess"))
    for p in sorted((d / "pgnmentor").glob("*.zip")) + sorted((d / "pgnmentor").glob("*.pgn")):
        found.append(("file", p, "pgnmentor"))
    if extra_dir is not None and extra_dir.is_dir():
        for p in sorted(extra_dir.glob("*.pgn")):
            found.append(("file", p, "hand"))
    return found


SOURCE_ORDER = {"hand": 0, "pgnmentor": 1, "twic": 2, "lichess": 3, "lumbra": 4}


def extract(downloads: Path, data_dir: Path, workers: int = 12, limit: int | None = None,
            only: set[str] | None = None, log=print) -> dict:
    fide_zip = downloads / "data" / "fide" / "players_list_xml.zip"
    started = time.time()
    index = load_index(data_dir, fide_zip if fide_zip.exists() else None)
    log(f"player index: {len(index.by_id):,} region players by FIDE ID, {len(index.by_name):,} unambiguous names "
        f"({time.time() - started:.0f} s)")
    cache = str(data_dir / "player_index.pkl")
    sources = [s for s in discover(downloads, data_dir / "hand_games") if not only or s[2] in only]
    tasks_big, tasks_file = [], []
    for kind, path, source in sources:
        if kind == "big":
            size = path.stat().st_size
            tasks_big += [(str(path), a, b, source, limit) for a, b in pgn.byte_ranges(size, TASK_BYTES)]
        else:
            tasks_file.append((str(path), source, limit))
    log(f"{len(sources)} source files: {len(tasks_big)} big-file tasks, {len(tasks_file)} small files")

    seen: dict[str, dict] = {}
    totals: dict[str, Counter] = {}
    dups: Counter = Counter()
    baseline: dict[str, dict] = {}
    done = 0
    total_tasks = len(tasks_big) + len(tasks_file)

    def merge(source: str, region, base, stats) -> None:
        nonlocal done
        totals.setdefault(source, Counter()).update(stats)
        for r in region:
            old = seen.get(r["id"])
            if old is None:
                seen[r["id"]] = r
            else:
                dups[r["src"]] += 1
                old["wr"], old["br"] = old["wr"] or r["wr"], old["br"] or r["br"]
        for r in base:
            if r["id"] not in baseline and r["id"] not in seen:
                baseline[r["id"]] = r
        done += 1
        if done % 5 == 0 or done == total_tasks:
            log(f"  {done}/{total_tasks} tasks, {len(seen):,} region games so far ({time.time() - started:.0f} s)")

    with ProcessPoolExecutor(workers, initializer=_init_worker, initargs=(cache,)) as pool:
        futures = []
        for t in sorted(tasks_file, key=lambda t: SOURCE_ORDER.get(t[1], 9)):
            futures.append((t[1], pool.submit(_task_file, t)))
        for t in tasks_big:
            futures.append((t[3], pool.submit(_task_big, t)))
        for source, fut in futures:
            region, base, stats = fut.result()
            merge(source, region, base, stats)

    before = len(seen)
    seen, move_dups = dedupe_by_moves(seen)
    log(f"same move list ({move_dups['min_plies']}+ plies): removed {move_dups['removed']:,} of {before:,} region games")
    data_dir.mkdir(parents=True, exist_ok=True)
    for path, records in (("region_games.jsonl", seen), ("baseline_games.jsonl", baseline)):
        with open(data_dir / path, "w", encoding="utf-8") as f:
            for r in records.values():
                f.write(json.dumps(r, ensure_ascii=False) + "\n")
    summary = {
        "built": time.strftime("%Y-%m-%d %H:%M:%S"), "seconds": round(time.time() - started),
        "region_games": len(seen), "baseline_games": len(baseline), "duplicates_removed": dict(dups),
        "region_games_before_move_list_dedupe": before, "move_list_duplicates": move_dups,
        "per_source": {k: dict(v) for k, v in totals.items()},
        "region_players_in_fide_list": dict(index.counts), "limit": limit,
    }
    (data_dir / "corpus_stats.json").write_text(json.dumps(summary, indent=1), encoding="utf-8")
    log(f"kept {len(seen):,} region games and {len(baseline):,} baseline games in {time.time() - started:.0f} s")
    return summary
