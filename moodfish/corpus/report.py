"""Stage 4: data/corpus_report.md (section 5.3): what the corpus holds and how much each region
contributes to the blended book. Show it to the user. Git-ignored (Addendum G: it quotes the games)."""

from __future__ import annotations

import contextlib
import json
import re
import statistics
import time
from collections import Counter, defaultdict
from pathlib import Path

import chess

from moodfish.corpus.players import REGIONS, name_key, year_of

ERAS = [("before 1900", 0, 1899), ("1900-1945", 1900, 1945), ("1946-1969", 1946, 1969),
        ("1970-1999", 1970, 1999), ("2000-2009", 2000, 2009), ("2010-2019", 2010, 2019), ("2020 on", 2020, 9999)]
THIN_GAMES = 5000
SOURCE_NAMES = {"lumbra": "Lumbra's Gigabase", "twic": "TWIC", "lichess": "Lichess broadcasts", "pgnmentor": "PGN Mentor",
                "hand": "the hand-added games"}

CREDITS = """## Credits and terms

The games come from these sources. Their terms apply to everything built from them: the cheat detector and
all derived files are for **non-commercial use only** (Addendum G). Nothing in `data/` is committed to the public repository.

- **Lumbra's Gigabase** (OTB Complete), lumbrasgigabase.com: CC BY-NC 4.0, credit required, no commercial use.
- **The Week in Chess (TWIC)**, theweekinchess.com: free for personal use only.
- **Lichess official broadcasts**, database.lichess.org: CC BY-SA 4.0.
- **PGN Mentor**, pgnmentor.com: free, no licence stated.
- **FIDE player list**, ratings.fide.com: used here to assign federations; not republished.
"""


def era_of(date: str) -> str:
    m = re.match(r"(\d{4})", date or "")
    if not m:
        return "unknown"
    year = int(m.group(1))
    for label, lo, hi in ERAS:
        if lo <= year <= hi:
            return label
    return "unknown"


def scan_games(path: Path) -> dict:
    games = Counter()
    sides = Counter()
    players: dict[str, set] = defaultdict(set)
    eras: dict[str, Counter] = defaultdict(Counter)
    sources: dict[str, Counter] = defaultdict(Counter)
    elos: dict[str, list[int]] = defaultdict(list)
    openings: dict[tuple[str, str], Counter] = defaultdict(Counter)   # (region, colour) -> first six plies
    ecos: dict[tuple[str, str, str], Counter] = defaultdict(Counter)  # (region, colour, line) -> ECO tags seen
    early_bengal: Counter = Counter()                                  # Bengal players' games before 1900
    early_bengal_sources: Counter = Counter()
    lengths: dict[str, list[int]] = defaultdict(list)
    found = path.exists()   # R43: no games file gives empty tables and a note, not a crash
    with (open(path, encoding="utf-8") if found else contextlib.nullcontext(())) as lines:
        for row in lines:
            g = json.loads(row)
            moves = g["moves"].split()
            for colour, region, pid, name, elo in (("white", g.get("wr"), g.get("wid"), g.get("white"), g.get("we")),
                                                   ("black", g.get("br"), g.get("bid"), g.get("black"), g.get("be"))):
                if not region:
                    continue
                sides[region] += 1
                players[region].add(pid or name_key(name or ""))
                eras[region][era_of(g.get("date", ""))] += 1
                sources[region][g.get("src", "?")] += 1
                if elo:
                    elos[region].append(elo)
                opening = " ".join(moves[:6])   # R43: no longer reuses the file loop's name
                openings[(region, colour)][opening] += 1
                if g.get("eco"):
                    ecos[(region, colour, opening)][g["eco"]] += 1
                if region == "BEN" and (year_of(g.get("date", "")) or 9999) < 1900:
                    early_bengal[name or "?"] += 1
                    early_bengal_sources[g.get("src", "?")] += 1
                lengths[region].append(len(moves))
            games["all"] += 1
    return {"games": games, "sides": sides, "players": players, "eras": eras, "sources": sources, "elos": elos,
            "openings": openings, "ecos": ecos, "early_bengal": early_bengal, "early_bengal_sources": early_bengal_sources,
            "lengths": lengths, "found": found}


def san_line(uci_line: str) -> str:
    board = chess.Board()
    out = []
    for uci in uci_line.split():
        move = chess.Move.from_uci(uci)
        out.append((f"{board.fullmove_number}." if board.turn == chess.WHITE else "") + board.san(move))
        board.push(move)
    return " ".join(out)


def book_contribution(book_path: Path) -> dict | None:
    """How much each region shapes the blended book: nodes it appears in, and its average share of the weight."""
    if not book_path.exists():
        return None
    with open(book_path, encoding="utf-8") as f:
        book = json.load(f)
    smoothing, weights = book.get("smoothing", 5.0), book.get("region_weights", {})
    present, share_sum, shared_nodes = Counter(), Counter(), 0
    sole = Counter()
    for node in book["positions"].values():
        regions = node["regions"]
        shares = {r: weights.get(r, 1.0) * v["games"] / (v["games"] + smoothing) for r, v in regions.items()}
        total = sum(shares.values()) or 1.0
        for r in regions:
            present[r] += 1
        if len(regions) == 1:
            sole[next(iter(regions))] += 1
        else:                       # positions two or more regions cover: how the weight is split between them
            shared_nodes += 1
            for r, s in shares.items():
                share_sum[r] += s / total
    return {"positions": len(book["positions"]), "present": present, "shared_nodes": shared_nodes,
            "share": {r: share_sum[r] / shared_nodes for r in share_sum} if shared_nodes else {},
            "sole": sole, "max_ply": book.get("max_ply"), "min_games": book.get("min_games"), "smoothing": smoothing}


def build_report(data_dir: Path, log=print) -> Path:
    started = time.time()
    stats_path = data_dir / "corpus_stats.json"
    stats = json.loads(stats_path.read_text(encoding="utf-8")) if stats_path.exists() else {}
    scan = scan_games(data_dir / "region_games.jsonl")
    contribution = book_contribution(data_dir / "blend_book.json")
    out = ["# Moodfish corpus report", "",
           f"Built {time.strftime('%Y-%m-%d %H:%M')} from `data/region_games.jsonl` ({scan['games']['all']:,} games).",
           "Region players are matched by FIDE federation (FRA, CHN, SGP, MAS, KOR, JPN, BAN) plus the hand-made lists "
           "for West Bengal and for historical players. **This file quotes the games: it stays out of the public repository.**", ""]
    if not scan["found"]:
        out += ["region_games.jsonl was not found, so the tables below are empty. Run the corpus extraction first.", ""]

    out += ["## Games and players per region", "",
            "| Region | Games (sides) | Players | Median Elo | Median plies | Thin? |", "|---|---:|---:|---:|---:|---|"]
    for r, name in REGIONS.items():
        n = scan["sides"][r]
        elo = round(statistics.median(scan["elos"][r])) if scan["elos"][r] else "-"
        plies = round(statistics.median(scan["lengths"][r])) if scan["lengths"][r] else "-"
        out.append(f"| {name} | {n:,} | {len(scan['players'][r]):,} | {elo} | {plies} | {'**thin**' if n < THIN_GAMES else ''} |")
    out += ["", f"Regions under {THIN_GAMES:,} games are marked thin; the brief expected thin data for Japan, South Korea and Malaysia.", ""]

    out += ["## Games per era (sides)", "", "| Region | " + " | ".join(e[0] for e in ERAS) + " | unknown |",
            "|---|" + "---:|" * (len(ERAS) + 1)]
    for r, name in REGIONS.items():
        row = [f"{scan['eras'][r][e[0]]:,}" for e in ERAS] + [f"{scan['eras'][r]['unknown']:,}"]
        out.append(f"| {name} | " + " | ".join(row) + " |")
    out += ["", "No era weighting is applied (H5). If old games need less weight, this table is where to see it.", ""]

    all_sources = sorted({s for c in scan['sources'].values() for s in c})   # R43: built once
    out += ["## Sources", "", "| Region | " + " | ".join(all_sources) + " |", "|---|" + "---:|" * len(all_sources)]
    for r, name in REGIONS.items():
        out.append(f"| {name} | " + " | ".join(f"{scan['sources'][r][s]:,}" for s in all_sources) + " |")
    out.append("")

    out += ["## Top openings per region (the most common first three moves each, as the region player's colour)", "",
            "ECO tags in the sources are unreliable (many games carry none or a catch-all code), so openings are counted by the actual first six plies; "
            "the usual ECO tag is shown when there is one.", ""]
    for r, name in REGIONS.items():
        out.append(f"### {name}")
        for colour in ("white", "black"):
            counter = scan["openings"][(r, colour)]
            total = sum(counter.values())
            if not total:
                continue
            parts = []
            for line, n in counter.most_common(5):
                eco = scan["ecos"][(r, colour, line)].most_common(1)
                parts.append(f"{san_line(line)}{f' [{eco[0][0]}]' if eco else ''} {n / total:.1%}")
            out.append(f"- As {colour}: " + "; ".join(parts))
        out.append("")

    early = scan["early_bengal"]
    early_src = scan["early_bengal_sources"]
    from_text = ", ".join(f"{SOURCE_NAMES.get(s, s)}" + (f" ({c:,})" if len(early_src) > 1 else "") for s, c in early_src.most_common())
    out += ["## Bengal before 1900 (the Calcutta games, Addendum G's check)", "",
            f"{sum(early.values()):,} games of 19th-century Bengal players are in the corpus, from {from_text or 'no source'}: "
            + ", ".join(f"{n} ({c:,})" for n, c in early.most_common(6)) + ". "
            "Moheschunder Bannerjee appears in them as 'Bonnerjee, Mohishunder' and 'Mahescandra' (the same games under two names, merged), "
            "Shyamacharan Ghatak as 'Somacarana' (chessgames.com: aka Somacarana Guttock); their games are against John Cochrane in Calcutta, 1848-1860. "
            "No separate download was needed.", ""]

    out += ["## How much each region shapes the blended book", ""]
    if contribution is None:
        out += ["The book has not been built yet.", ""]
    else:
        out += [f"The book holds {contribution['positions']:,} positions (up to ply {contribution['max_ply']}, at least "
                f"{contribution['min_games']} games each). Every region has the same total weight; a region with few games at a position "
                f"is scaled by n / (n + {contribution['smoothing']:g}).", "",
                "| Region | Positions it appears in | Positions only it covers | Average share of the weight at positions 2+ regions cover |", "|---|---:|---:|---:|"]
        for r, name in REGIONS.items():
            out.append(f"| {name} | {contribution['present'][r]:,} | {contribution['sole'][r]:,} | {contribution['share'].get(r, 0):.1%} |")
        out += ["", f"{contribution['shared_nodes']:,} positions are covered by two or more regions. Where all {len(REGIONS)} have plenty of games each holds {1 / len(REGIONS):.1%}; "
                "the average is lower for regions that are often absent or thin at a position (deep in the book), and a region that is the only "
                "one at a position holds all of it, which the 'only it covers' column counts.", ""]

    out += ["## What was dropped", "", "| Source | Games read | Dropped short (<10 moves) | Dropped variant or set-up | Dropped illegal |", "|---|---:|---:|---:|---:|"]
    for src, s in sorted(stats.get("per_source", {}).items()):
        out.append(f"| {src} | {s.get('games_read', 0):,} | {s.get('dropped_short', 0):,} | {s.get('dropped_variant_or_setup', 0):,} | {s.get('dropped_illegal', 0):,} |")
    out += ["", f"Duplicates removed across sources (same players, year and moves): {stats.get('duplicates_removed', {})}.",
            f"Region players in the FIDE list: {stats.get('region_players_in_fide_list', {})}.", ""]
    out.append(CREDITS)
    path = data_dir / "corpus_report.md"
    path.write_text("\n".join(out), encoding="utf-8")
    log(f"report written to {path} ({time.time() - started:.0f} s)")
    return path
