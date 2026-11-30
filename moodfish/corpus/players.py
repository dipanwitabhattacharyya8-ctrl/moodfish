"""Who counts as a region player (section 5.1).

Regions and how a player is assigned:

* FRA, CHN, SGP, MAS, KOR, JPN: FIDE federation of the same code. BAN (Bangladesh) is one half of Bengal.
* BEN (Bengal): FIDE federation BAN, plus the players in `data/players_west_bengal.csv` (FIDE lists West
  Bengal players under IND), plus the 19th-century players in `data/players_historical.csv`.
* Historical players (before FIDE lists): `data/players_historical.csv`, matched by name.
* Players who changed federation: `data/players_exceptions.csv` gives a region (or none) for a date range;
  outside any listed range the player's current federation applies.

A game is matched by FIDE ID when the PGN carries one, else by name. A name counts only if it is
unambiguous: the same normalised name under another federation (or under two regions) is skipped.
"""

from __future__ import annotations

import csv
import html
import re
import unicodedata
import xml.etree.ElementTree as ET
import zipfile
from dataclasses import dataclass, field
from pathlib import Path

# Region codes used throughout: the FIDE code, except Bengal.
REGIONS = {
    "FRA": "France",
    "BEN": "Bengal (West Bengal + Bangladesh)",
    "SGP": "Singapore",
    "MAS": "Malaysia",
    "CHN": "China",
    "KOR": "South Korea",
    "JPN": "Japan",
}
FED_TO_REGION = {"FRA": "FRA", "CHN": "CHN", "SGP": "SGP", "MAS": "MAS", "KOR": "KOR", "JPN": "JPN", "BAN": "BEN"}
OTHER = "-"          # a player of some other federation
AMBIGUOUS = "?"      # the same name belongs to players of different regions or federations


def name_key(name: str) -> str:
    """A name with accents, case, punctuation and word order removed, so that
    'Vachier-Lagrave, Maxime' and 'Maxime Vachier Lagrave' meet."""
    text = unicodedata.normalize("NFKD", html.unescape(name))
    text = "".join(c for c in text if not unicodedata.combining(c)).lower()
    words = re.findall(r"[a-z0-9]+", text)
    return " ".join(sorted(words))


@dataclass
class Exception_:
    region: str | None       # None = the games in this range do not count for any region
    start: str               # "YYYY" or "YYYY.MM.DD" (inclusive); "" = from the beginning
    end: str                 # inclusive; "" = no end


@dataclass
class PlayerIndex:
    """Lookup from FIDE ID or name to a region."""
    by_id: dict[str, str] = field(default_factory=dict)          # FIDE ID -> region
    by_name: dict[str, str] = field(default_factory=dict)        # name_key -> region, OTHER or AMBIGUOUS
    historical: dict[str, tuple[str, str, str]] = field(default_factory=dict)  # name_key -> (region, from, to)
    exceptions: dict[str, list[Exception_]] = field(default_factory=dict)      # FIDE ID -> ranges
    exception_names: dict[str, list[Exception_]] = field(default_factory=dict)  # name_key -> ranges
    counts: dict[str, int] = field(default_factory=dict)         # players per region
    canonical: dict[str, str] = field(default_factory=dict)      # historical alias name_key -> the player's main name_key

    def region_of(self, fide_id: str | None, name: str, date: str = "") -> str | None:
        """The region this player counts for in a game on `date` ('YYYY.MM.DD', maybe with ?s), or None."""
        key = name_key(name) if name else ""
        ranges = (self.exceptions.get(fide_id or "") or self.exception_names.get(key))
        if ranges:
            for r in ranges:
                if in_range(date, r.start, r.end):
                    return r.region
        region = None
        if fide_id and fide_id != "0":
            region = self.by_id.get(fide_id)
            if region is not None:
                return region
            if self.by_id_known(fide_id):
                return None
        if key in self.historical:
            region, start, end = self.historical[key]
            return region if in_range(date, start, end) else None
        if len(key.split()) < 2:   # a one-word name ("Michael") says too little to match without an ID
            return None
        found = self.by_name.get(key)
        return found if found in REGIONS else None

    def by_id_known(self, fide_id: str) -> bool:
        return fide_id in self.known_ids

    known_ids: set[str] = field(default_factory=set)             # every FIDE ID in the list (so a known non-region ID is not name-matched)


def year_of(date: str) -> int | None:
    m = re.match(r"(\d{4})", date or "")
    return int(m.group(1)) if m else None


def in_range(date: str, start: str, end: str) -> bool:
    """Is a PGN date ('1999.05.??') inside [start, end]? Compared on the year when either side is just a year;
    an unknown date counts as inside only when the range is open on both sides."""
    if not start and not end:
        return True
    y = year_of(date)
    if y is None:
        return False
    lo = year_of(start) if start else -10**6
    hi = year_of(end) if end else 10**6
    return lo <= y <= hi


def _read_csv(path: Path) -> list[dict]:
    if not path.exists():
        return []
    with open(path, encoding="utf-8-sig", newline="") as f:
        lines = [ln for ln in f if ln.strip() and not ln.lstrip().startswith("#")]
    return list(csv.DictReader(lines))


def load_fide(zip_path: Path, index: PlayerIndex) -> None:
    """Stream the FIDE XML list: every player's federation fills `by_id` (region players) and `by_name`."""
    with zipfile.ZipFile(zip_path) as z:
        name = next(n for n in z.namelist() if n.lower().endswith(".xml"))
        with z.open(name) as f:
            fide_id = player_name = country = None
            for _, el in ET.iterparse(f, events=("end",)):
                tag = el.tag
                if tag == "fideid":
                    fide_id = (el.text or "").strip()
                elif tag == "name":
                    player_name = el.text or ""
                elif tag == "country":
                    country = (el.text or "").strip()
                elif tag == "player":
                    if fide_id:
                        index.known_ids.add(fide_id)
                        region = FED_TO_REGION.get(country)
                        if region:
                            index.by_id[fide_id] = region
                            index.counts[region] = index.counts.get(region, 0) + 1
                        key = name_key(player_name or "")
                        if key:
                            mark = region or OTHER
                            seen = index.by_name.get(key)
                            if seen is None:
                                index.by_name[key] = mark
                            elif seen != mark:
                                index.by_name[key] = AMBIGUOUS
                    fide_id = player_name = country = None
                    el.clear()


def load_hand_lists(index: PlayerIndex, data_dir: Path) -> dict[str, int]:
    """The three hand-made CSVs. Returns how many rows each held."""
    rows = {"west_bengal": 0, "historical": 0, "exceptions": 0}
    for r in _read_csv(data_dir / "players_west_bengal.csv"):
        fide = (r.get("fide_id") or "").strip()
        if not fide and not r.get("name"):
            continue
        rows["west_bengal"] += 1
        if fide:
            index.by_id[fide] = "BEN"
            index.known_ids.add(fide)
        key = name_key(r.get("name", ""))
        if key:
            index.by_name[key] = "BEN"
    for r in _read_csv(data_dir / "players_historical.csv"):
        region = (r.get("region") or "").strip()
        key = name_key(r.get("name", ""))
        if not key or region not in REGIONS:
            continue
        rows["historical"] += 1
        index.historical[key] = (region, (r.get("from") or "").strip(), (r.get("to") or "").strip())
        for alias in (r.get("aliases") or "").split("|"):
            if alias.strip():
                index.historical[name_key(alias)] = index.historical[key]
                index.canonical[name_key(alias)] = key   # so one game under two spellings is one game
    for r in _read_csv(data_dir / "players_exceptions.csv"):
        region = (r.get("region") or "").strip() or None
        if region is not None and region not in REGIONS:
            continue
        rows["exceptions"] += 1
        ex = Exception_(region, (r.get("from") or "").strip(), (r.get("to") or "").strip())
        fide = (r.get("fide_id") or "").strip()
        if fide:
            index.exceptions.setdefault(fide, []).append(ex)
        else:
            index.exception_names.setdefault(name_key(r.get("name", "")), []).append(ex)
    return rows


def build_index(fide_zip: Path | None, data_dir: Path) -> PlayerIndex:
    index = PlayerIndex()
    if fide_zip is not None and fide_zip.exists():
        load_fide(fide_zip, index)
    load_hand_lists(index, data_dir)
    return index
