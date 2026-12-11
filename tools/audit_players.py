"""I6: audit player attribution. Output goes to the screen and to data/player_audit.md (git-ignored: it quotes the corpus).

FIDE IDs are issued in blocks by the federation where a player first registered. A region player whose ID block
belongs to another federation has probably transferred in, so their games from before the move may be wrongly
counted for the region. This tool:

  1. builds the ID-block -> federation map from the FIDE list itself;
  2. lists the busiest players of each region and flags those whose ID block differs from the region's federation;
  3. samples random games (default 200 France, 50 each Singapore, Japan and South Korea) and reports, per region, the
     share of labelled players who are flagged and not covered by an exception, with a 95% Wilson interval. This is
     an UPPER bound on the error (a flagged player's games after the move are right); players checked by hand
     are recorded in data/players_exceptions.csv or in AUDITED below.

    python tools\\audit_players.py [--downloads X:\\Moodfish\\downloads] [--data data]
"""

from __future__ import annotations

import argparse
import json
import math
import random
import sys
import xml.etree.ElementTree as ET
import zipfile
from collections import Counter, defaultdict
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))
from moodfish.corpus.players import FED_TO_REGION, REGIONS, name_key  # noqa: E402

# FIDE federation(s) that belong to each region.
from moodfish.corpus.players import REGION_FEDS  # noqa: E402
# Checked by hand (web or knowledge) as always or mostly having represented the region's federation, so the block mismatch
# is not a transfer in the years the games cover. Add a name here with the reason.
AUDITED: dict[str, str] = {}


def block_key(fide_id: str) -> tuple:
    return (len(fide_id), fide_id[:3])


def load_fide(zip_path: Path):
    country: dict[str, str] = {}
    names: dict[str, str] = {}
    with zipfile.ZipFile(zip_path) as z:
        with z.open(next(n for n in z.namelist() if n.lower().endswith(".xml"))) as f:
            rec = {}
            for _, el in ET.iterparse(f, events=("end",)):
                if el.tag in ("fideid", "name", "country"):
                    rec[el.tag] = (el.text or "").strip()
                elif el.tag == "player":
                    if rec.get("fideid"):
                        country[rec["fideid"]] = rec.get("country", "")
                        names[rec["fideid"]] = rec.get("name", "")
                    rec = {}
                    el.clear()
    return country, names


def block_map(country: dict[str, str], minimum: int = 30, share: float = 0.9) -> dict[tuple, str]:
    counts: dict[tuple, Counter] = defaultdict(Counter)
    for fid, c in country.items():
        counts[block_key(fid)][c] += 1
    out = {}
    for key, c in counts.items():
        top, n = c.most_common(1)[0]
        if sum(c.values()) >= minimum and n / sum(c.values()) >= share:
            out[key] = top
    return out


def wilson(k: int, n: int, z: float = 1.96) -> tuple[float, float]:
    if n == 0:
        return (0.0, 0.0)
    p = k / n
    d = 1 + z * z / n
    centre = (p + z * z / (2 * n)) / d
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return (max(0.0, centre - half), min(1.0, centre + half))


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--downloads", type=Path, default=Path(REPO.anchor) / "Moodfish" / "downloads")
    ap.add_argument("--data", type=Path, default=REPO / "data")
    ap.add_argument("--seed", type=int, default=11)
    ap.add_argument("--top", type=int, default=20)
    args = ap.parse_args()

    country, fide_names = load_fide(args.downloads / "data" / "fide" / "players_list_xml.zip")
    blocks = block_map(country)
    ids_by_name: dict[str, set] = defaultdict(set)
    for fid_, nm in fide_names.items():
        ids_by_name[name_key(nm)].add(fid_)

    def resolve(fid: str, name: str) -> str:
        """The player's FIDE ID: the one in the game, else the only FIDE player with that name ('' if none or several)."""
        if fid and fid.isdigit():
            return fid
        found = ids_by_name.get(name_key(name), set())
        return next(iter(found)) if len(found) == 1 else ""
    ex_ids, ex_names = set(), set()
    exc = args.data / "players_exceptions.csv"
    if exc.exists():
        import csv
        for r in csv.DictReader([ln for ln in exc.read_text(encoding="utf-8-sig").splitlines() if ln.strip() and not ln.startswith("#")]):
            if r.get("fide_id"):
                ex_ids.add(r["fide_id"].strip())
            else:
                ex_names.add(name_key(r.get("name", "")))

    games = []
    with open(args.data / "region_games.jsonl", encoding="utf-8") as f:
        for line in f:
            g = json.loads(line)
            if g["wr"] or g["br"]:
                games.append(g)

    def sides(g):
        for region, fid, name, tag in ((g["wr"], g["wid"], g["white"], "white"), (g["br"], g["bid"], g["black"], "black")):
            if region:
                yield region, fid, name, tag

    def status(region: str, fid: str, name: str) -> str:
        """ok | flagged (ID block of another federation) | covered (exception or audited) | hand-list | unknown-id | historic"""
        key = name_key(name)
        fid = resolve(fid, name)
        if (fid and fid in ex_ids) or key in ex_names:
            return "covered"
        if key in AUDITED:
            return "covered"
        if not fid:
            return "no-id"
        b = blocks.get(block_key(fid))
        if b is None:
            return "unknown-block"
        return "ok" if b in REGION_FEDS[region] else "flagged"

    per_player: dict[tuple, dict] = defaultdict(lambda: {"games": 0, "min": 9999, "max": 0})
    for g in games:
        year = int(g["date"][:4]) if g["date"][:4].isdigit() else None
        for region, fid, name, _ in sides(g):
            rid = resolve(fid, name)
            k = (region, rid or name_key(name), fide_names.get(rid) or name)
            d = per_player[k]
            d["games"] += 1
            if year:
                d["min"], d["max"] = min(d["min"], year), max(d["max"], year)

    out = ["# Player attribution audit (I6)", "", "ID-block federation of each region player against the region's federation (FIDE IDs are issued by the federation of first registration).", ""]
    for region in REGIONS:
        rows = sorted(((k, v) for k, v in per_player.items() if k[0] == region), key=lambda kv: -kv[1]["games"])[:args.top]
        out.append(f"## {REGIONS[region]}: the {args.top} busiest players")
        out.append("")
        out.append("| Player | Games | Years | ID block federation | Status |")
        out.append("|---|---:|---|---|---|")
        for (r, fid, name), v in rows:
            b = blocks.get(block_key(fid)) if fid.isdigit() else None
            st = status(r, fid if fid.isdigit() else "", name)
            out.append(f"| {name} | {v['games']:,} | {v['min']}-{v['max']} | {b or '-'} | {st} |")
        out.append("")

    rng = random.Random(args.seed)
    plan = {"FRA": 200, "SGP": 50, "JPN": 50, "KOR": 50}
    out += ["## Sampled games: how many labelled players are flagged and not covered", "",
            "Each sampled game contributes its region-labelled side(s). 'Flagged' = the player's FIDE ID block belongs to another federation and no exception covers them: "
            "a possible transfer, so an upper bound on the error (games after the move are right).", "",
            "| Region | Sampled games | Labelled players | Flagged, not covered | Rate (upper bound) | 95% interval | No ID in the game |", "|---|---:|---:|---:|---:|---|---:|"]
    flagged_players: dict[str, Counter] = defaultdict(Counter)
    flagged_games: dict[str, list] = defaultdict(list)
    for region, n in plan.items():
        pool = [g for g in games if (g["wr"] == region or g["br"] == region)]
        sample = rng.sample(pool, min(n, len(pool)))
        total = flagged = noid = 0
        for g in sample:
            for r, fid, name, _ in sides(g):
                if r != region:
                    continue
                total += 1
                st = status(r, fid, name)
                if st == "flagged":
                    flagged += 1
                    flagged_players[region][name] += 1
                    flagged_games[region].append((name, g["date"][:4] or "?", blocks.get(block_key(resolve(fid, name)))))
                elif st == "no-id":
                    noid += 1
        lo, hi = wilson(flagged, total)
        out.append(f"| {REGIONS[region]} | {len(sample)} | {total} | {flagged} | {flagged / max(total, 1):.1%} | {lo:.1%} to {hi:.1%} | {noid} |")
    out += ["", "Flagged players in the samples (name: sampled games):", ""]
    for region, c in flagged_players.items():
        out.append(f"- {REGIONS[region]}: " + "; ".join(f"{n} {k}" for n, k in c.most_common(25)))

    out += ["", "Flagged sampled games, to check by hand (player, year of the game, ID block federation):", ""]
    for region, rows in flagged_games.items():
        out.append(f"- {REGIONS[region]}: " + "; ".join(f"{n} {y} ({b})" for n, y, b in sorted(rows)))

    # Who is flagged and busy overall (candidates for the exceptions list).
    out += ["", "## The busiest flagged players overall (check these first)", ""]
    flagged_all = sorted(((k, v) for k, v in per_player.items() if k[1].isdigit() and status(k[0], k[1], k[2]) == "flagged"),
                         key=lambda kv: -kv[1]["games"])[:60]
    for (r, fid, name), v in flagged_all:
        out.append(f"- {name} ({r}, ID block {blocks.get(block_key(fid))}, {v['games']:,} games, {v['min']}-{v['max']})")
    text = "\n".join(out) + "\n"
    (args.data / "player_audit.md").write_text(text, encoding="utf-8")
    print(text)


if __name__ == "__main__":
    main()
