# 14. M7c prep: repertoires, blunders off, UCI options per level (research, 11 Dec 2026)

Report only; nothing here changes code, presets or the apps. Code read at `90411b6` (`milestone-1-core-engine`, after PRs #1-#21). The apps (`X:\Moodfish\play`, `next-move`, `online`) and the engine folders are outside the repo: facts about them come from `HANDOFF.md` (Addendum AA job) and are marked **(HANDOFF)**; the PC agent should confirm them. `⚠AB`: M7b is retuning presets now; re-read the preset files after "M7b pushed".

## Summary (for the planning chat)
1. **Bug risk:** an engine built before PR #14 reads `BaseElo 0` as 600 (clamped to `ELO_MIN`). The live engine `2026-12-11-0139540` (HANDOFF) and `frozen-35` are both older. Recommend: **apps send no `BaseElo` at all** for the five levels (`None` = the preset's `maia.base_elo` in every version), and never `level - 100`.
2. Repertoires are not stored: any `Player` name seeds one from the book. Names in use: `level-{700,800,1000,...,2600}` (11) and the default `moodfish`. With ties rounded down (Next Move's rule): 1100 -> `level-1000`, 1700 -> `level-1600`, 2000 -> `level-2000`, 2300 -> `level-2200`, 2500 -> `level-2400`.
3. Per level, send: `ConfigFile` = the level's preset file (or its blunders-off file), `Player` = the name above, `LogFile` = a per-game JSONL (Review's "Why Moodfish lost" needs it), `SessionFile` as today. Nothing else.
4. Blunders-off report: a gitignored TOML in `reports\runs\` that extends the preset and zeroes 5 keys, run with M7b's own command line and seed, only `--config` and `--label` changed. Expect 0 blunders, slips, misclicks, blind spots and tilt.
5. **Decisions only you can make:** (a) **2000 has no preset**: wait for M7b to ship one, or use strong + `BaseElo ~2000` as an unmeasured stopgap; (b) reuse old repertoire names (recommended) or new `level-1100`-style names; (c) the five labels; (d) keep Next Move's custom-strength slider (needs a new mapping, below) or drop it; (e) on `frozen-35`, which has no master preset, what 2000-2500 do.
6. Next Move's blunders-off files may name a fixed engine version folder (HANDOFF lists `beginner-no-blunders.toml` among files edited to `2026-12-10-b2a801b`); the updater keeps 3 versions, so that file breaks when that version is pruned. Generate these files from `current.txt` at app start.

## 1. Repertoires ("level-N")

How it works (`moodfish/repertoire.py:30-50`, `moodfish/uci.py:206-209`): the repertoire is drawn from `sha256("moodfish-player\0" + name)` and the opening book. Nothing is saved per player; the same name + book + `[repertoire]` settings always gives the same systems. The `Player` UCI option sets the name; empty means `repertoire.player` (default `"moodfish"`, `moodfish/config.py:37-45`). No preset file sets `[repertoire]`, so all presets share the defaults (1-3 White systems, 1-2 Black defences, depth 6-15 plies, `consistent = true`, `in_book_error_rate = 0.05`). Rating plays no part: a name only fixes which openings, not how well they're played.

Names in use (HANDOFF): Play, Next Move and Online all send `Player = "level-{strength}"` for the 11 levels 700, 800, 1000, 1200, 1400, 1600, 1800, 2000, 2200, 2400, 2600. Next Move's custom strength uses the nearest of these, ties down. Online's visitor level is 1600 -> `level-1600`. Play also wrote `engine-configs\frozen-35\level-{700,1000,1600,2000,2600}.toml` (frozen-35 has no `Player` option, so the name goes into a TOML).

Nearest existing name for each M7c level:

| Level | Nearest names (distance) | Tie down (Next Move's rule) | Today's preset base (`⚠AB`) |
|---|---|---|---|
| 1100 | level-1000, level-1200 (100) | **level-1000** | beginner `config-blended-beginner.toml`, `base_elo = 1000`, measured 1083 Maia scale (m5b) |
| 1700 | level-1600, level-1800 (100) | **level-1600** | default `config-blended.toml` -> `config.toml`, `base_elo = 1725`, measured 1739 |
| 2000 | level-2000 (0) | **level-2000** | **none** (Z3 has a 2000 band; no preset) |
| 2300 | level-2200, level-2400 (100) | **level-2200** | strong `config-blended-strong.toml`, `base_elo = 2300`, measured 2235 |
| 2500 | level-2400, level-2600 (100) | **level-2400** | master candidate `config-blended-master.toml`, `base_elo = 2600` (= `ELO_MAX`); M7a's best variant C measured 2536 H2H |

Recommend reusing these names: anyone who played the old 1000/1600/2000/2200/2400 levels keeps the same openings, and Online's current friends (1600) keep theirs at 1700. New names (`level-1100`) cost nothing technically but give every friend new openings. Either way, write the chosen name into the app table, not computed at run time.

To list each name's systems with the real book (on the PC, after M7b), save this as `%TEMP%\rep_probe.py` and run it with the engine's Python; checked here against `data/sample_book.json`:

```python
import sys, chess
from pathlib import Path
from moodfish.config import load_config, resolve_path
from moodfish.book import Book
from moodfish.repertoire import Repertoire
cfg = load_config(Path(sys.argv[1]), required=True)
b = cfg["book"]; book = Book.load(resolve_path(cfg, b["path"]), b["max_ply"], b["min_games"])
for name in sys.argv[2:]:
    r = Repertoire(book, dict(cfg["repertoire"], player=name))
    print(name, r.system_name(chess.WHITE, 0), f"white systems {r.systems(chess.WHITE)}, black defences {r.systems(chess.BLACK)}")
```

```powershell
$e = Get-Content X:\Moodfish\engine\current.txt
& "$e\.venv\Scripts\python.exe" $env:TEMP\rep_probe.py "$e\config-blended.toml" level-1000 level-1600 level-2000 level-2200 level-2400
```

## 2. Running the report on a "blunders off" config

What Next Move zeroes (HANDOFF): `[blunders]`, `[clock] zeitnot_slip_chance`, `[misclick]`, `[blind_spot]`. The keys that switch each off, from the code:

| Section | Key = value | Why this key (code) |
|---|---|---|
| `[blunders]` | `clean_game_chance = 1.0`, `chance_per_move = 0.0` | per-game budget is 0 when `1 - clean_game_chance` is 0, even after the session multiplier (`moodfish/mood.py:60-71`); `chance_per_move` 0 as a second lock (`decide.py:571-572`) |
| `[clock]` | `zeitnot_slip_chance = 0.0` | time-trouble slips are outside the per-game budget (`decide.py:577`) |
| `[misclick]` | `chance_per_move = 0.0` | `decide.py:325` skips the roll when it is 0 |
| `[blind_spot]` | `game_chance = 0.0` | `decide.py:133-136` |

Tilt then never starts: it starts only after Moodfish's own blunder (`decide.py:590`) or on an eval drop, which is off by default (`tilt.on_eval_drop = false`). Still on, as in Next Move: mate misses (`mate.find_mate_probability`, 0.7 beginner, 0.85 default) and repertoire memory slips (`repertoire.in_book_error_rate = 0.05`). Recommend keeping Next Move's definition so the report measures what the app plays.

Compare the exact keys with `X:\Moodfish\next-move\engine-state\configs\*-no-blunders.toml` first; if Next Move zeroes other keys, use its values.

The file goes in the gitignored `reports\runs\` (`.gitignore`: `reports/runs/`), so nothing is committed. `extends` is relative to the file's folder (`config.py:254`); relative data paths fall back to the repo root (`config.py:296-306`), so the blended book and style files are still found. Checked here: this file loads, keeps `base_elo = 1000`, zeroes the five values, and the report picks band 1100 (`quality.band_aim_for_config`, nearest to `base_elo`).

```toml
# reports\runs\m7c-blunders-off\beginner-no-blunders.toml
extends = '../../../config-blended-beginner.toml'

[blunders]
clean_game_chance = 1.0
chance_per_move = 0.0

[clock]
zeitnot_slip_chance = 0.0

[misclick]
chance_per_move = 0.0

[blind_spot]
game_chance = 0.0
```

One file per level, with `extends` naming that level's preset (M7b's final files: beginner, default `config-blended.toml`, the 2000 preset if made, strong, master). Run from `X:\Moodfish\project`:

```powershell
.venv\Scripts\python -m moodfish.report --config reports\runs\m7c-blunders-off\beginner-no-blunders.toml <M7b's other arguments for this level, same --seed> --no-tests --label "m7c beginner blunders off" --compare-to reports\runs\<M7b's run for this level>
```

Reuse M7b's command line for the level (games, `--clock 10+0`, `--maia-levels`, `--levels`, `--seed`, `--workers`) so the two runs pair. Seeds pair colours, sessions and openings; games then drift apart once a blunder roll would have fired. One run at a time (32 GB RAM); M7a's 200-game ladders took about an hour each.

Pass checks on each run: games table blunders 0 / budget 0 in every game; zero slips, misclicks and blind spots; no tilt. Expected, not failures: F3's blunder-share target shows as missed, strength rises and the 150+/300+ shares fall against the blunders-on run. Report the strength and Z3 change per level, since the app labels blunders-off games with the same level.

## 3. UCI options the apps should send per level

Today's engine (`moodfish/uci.py:357-365`, after PR #14): `ConfigFile`, `BaseElo` (spin, default 0, min 0, max 2600; 0 or below = use the config's `maia.base_elo`), `Seed`, `Debug`, `LogFile`, `SessionFile`, `SimulateTime`, `Player`.

Before PR #14 (`16e789b`) `BaseElo` was advertised `default 1600 min 600` and any value was clamped to 600-2600, so `BaseElo 0` meant **600**. Engines without the fix: `frozen-35`, and `2026-12-11-0139540` (built from `0139540`, 45 commits before the fix), which HANDOFF says is current. In every version the option starts as `None` (= the preset's base) until a `setoption` changes it. So:

| Option | Send | Why |
|---|---|---|
| `ConfigFile` | absolute path of the level's preset in the engine folder `current.txt` names; with blunders off, the level's blunders-off file | the preset now carries the tuned rating (M5b/M7b set each `base_elo` by measurement; aim is no longer base + 100: default 1725 aims at 1700, strong 2300 at 2300, master 2600 at 2500) |
| `BaseElo` | **don't send** | unset = the preset's rating on every engine version; `0` is safe only when `uci` prints `option name BaseElo type spin default 0 min 0`; `level - 100` (today's apps, HANDOFF) undoes the tuning: for the 1700 level it would send 1600, the base M5b measured at 1576 before moving default to 1725 |
| `Player` | the level's name from section 1 | if `uci` lists no `Player` option (frozen-35), write a level TOML that extends the preset with `[repertoire] player = '...'`, as Play and Online already do (HANDOFF) |
| `LogFile` | a new JSONL per game, next to the saved PGN | the review's "Why Moodfish lost" reads it (`review/cli.py --log`, `review/whylost.py`); per game keeps files small (the reader picks the best-matching game, so one shared file also works) |
| `SessionFile` | as today (Online: one per slot; Play and Next Move: the default) | unchanged by M7c |
| `Seed`, `Debug`, `SimulateTime` | don't send | defaults: entropy seed, quiet, real think time |

Notes:
- `BaseElo` cannot go above 2600 (`decide.py:48`), and master's base is already 2600, so the middlegame and endgame ramps are clamped away at that level (`decide.py:244-247`). Strength above it comes only from the veto and `sample_power`.
- `opponent_elo = 0` means Maia models the opponent at Moodfish's own base (`decide.py:533`): unchanged.
- Check the preset files exist in the engine folder before offering a level; HANDOFF lists `config-beginner.toml` / `config-strong.toml` as fallbacks when the blended ones are missing. Master and any 2000 preset need the same check.
- Next Move's custom strength (700-2700, HANDOFF): with no `BaseElo`, a slider does nothing. If kept, recommend: nearest level's preset, `BaseElo = that preset's base_elo + (custom - level)`, clamped 600-2600, labelled "about N (not measured)". Otherwise drop it for the five levels.
- On `frozen-35`: its preset files and bases are its own (milestone 3.5, before M5b/M7). It has no master preset, so 2000-2500 can't reach their labels there. Recommend: when `current.txt` names `frozen-35`, offer the levels its presets cover and mark the rest "not available on the fallback engine", rather than sending a `BaseElo`.
- Next Move's legacy web page (`next-move\server.py` + `index.html`, HANDOFF) still uses the retired `frozen-l5` with `BaseElo = strength - 100`; recommend M7c retires it or repoints it.

## Sources
- Code: `moodfish/uci.py`, `moodfish/config.py`, `moodfish/decide.py`, `moodfish/mood.py`, `moodfish/repertoire.py`, `moodfish/report/cli.py`, `moodfish/report/quality.py`, `moodfish/review/cli.py`, `moodfish/review/whylost.py`, preset files `config*.toml` at `90411b6`.
- PR #14 diff (`moodfish/uci.py`, BaseElo default and clamp); compare `0139540...16e789b` (45 commits ahead).
- `HANDOFF.md` (Addendum AA job: app level mapping, file lists), `reports/m5b-results.md` (bases and measured strengths), `reports/m7a-results.md` (master variants), `BUILD_BRIEF.md` Addenda N, V, Z, AA.
