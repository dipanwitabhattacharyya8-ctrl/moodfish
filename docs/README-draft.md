<!--
Draft README for the wrap-up (queue item 16). Not the live README.md.
Written from code at b8f3acd (11 Dec 2026), BUILD_BRIEF.md addenda A-AA and HANDOFF.md (Addendum AA entry).

Summary for the planning chat:
- Ready: drop-in replacement for README.md once M7c lands; the levels table is a placeholder (marked LEVELS).
- Decision: whether the README names the apps at all (they live outside the repo, in X:\Moodfish). Draft names them briefly.
- Decision: confirm how the apps find the engine. Addendum V says each app reads its own engine_dir.txt;
  HANDOFF (AA) shows all three running the version current.txt names. Draft says "the version the updater switched to"; fix if wrong (S).
- Recommend: keep the long milestone notes of the current README in docs/ (ARCHITECTURE.md, CONFIG_REFERENCE.md now cover them) (S).
- ⚠AB: levels, preset strengths and the master preset may change with Addendum AB / M7c.
-->

# Moodfish

Moodfish is a chess engine that plays like a person. Maia-3, a model trained on human games, suggests the moves a player of a given rating would make; Stockfish only stops the ones that are too bad for that rating. On top of that Moodfish has moods: its form changes from session to session, it tires over a sitting, it blunders in some games and not others, it tilts after a blunder, it can run short of time, misclick, resign or steer for a draw, and it plays its strongest in the endgame. Its openings come from a repertoire built from players in France, Bengal (West Bengal and Bangladesh), Singapore, Malaysia, China, South Korea and Japan.

It speaks UCI, so any chess GUI can use it, and it has three small apps of its own.

## Who it may play

Moodfish is for fun.

- Play it yourself, locally, in a chess app or in Moodfish Play.
- Play it with friends on the private Moodfish Online site, reached by a secret link, where everyone knows it is an engine (Addendum N1).
- Use it to generate simulated games.

Never use it on other sites, and never against anyone who doesn't know it is an engine.

## The apps

The apps live outside this repository, in `X:\Moodfish` (Addendum AA), and use the current engine version (below).

- **Moodfish Play:** play Moodfish on your PC. Pick a level, or Full power (Stockfish 19 at full settings).
- **Moodfish Next Move:** shows the move Moodfish, or Full power, would play next in a position. "Let Moodfish blunder" is off by default.
- **Moodfish Online:** the private site for friends. It runs on the PC; only the PC can start a Full power game, and visitors get no engine help (no evaluation, best moves or analysis).

### Levels

<!-- LEVELS: placeholder until M7c. Current mapping (HANDOFF, Addendum AA; may change with Addendum AB): -->

Eleven levels, from about 700 to about 2600. Each level plays with `BaseElo` set to the level minus 100 and its own opening repertoire (`Player = level-<n>`). Levels up to 1200 use the beginner preset, 1400 to 1800 the default, 2000 and up the strong preset.

| Level | Name | Preset |
|---|---|---|
| _to be filled in after M7c_ | | |

## Update Moodfish and roll back

The apps use one engine version at a time (Addendum V):

- Each version is a frozen, tested copy in `X:\Moodfish\engine\<date>-<commit>`. `X:\Moodfish\engine\current.txt` names the one in use.
- **Update:** the desktop shortcut **Update Moodfish** builds a version from the branch head, runs its tests, and switches `current.txt` only if they pass. It keeps the three newest versions and waits while Full power or another engine job runs. Apps pick up the new version the next time they start.
- **List:** `python tools\update_engine.py --list` shows the versions and which is in use.
- **Roll back:** `python tools\update_engine.py --use <name>` (a version folder name, or `frozen-35`, the fallback copy in `X:\Moodfish\frozen-35`). Writing the folder into `current.txt` by hand does the same. Restart the apps.

## Set up from source (Windows 11)

Needs Python 3.11+ and Stockfish (for example `winget install Stockfish.Stockfish`; Moodfish finds a winget install, or set `[engine] stockfish_path` in `config.toml`, or the `MOODFISH_STOCKFISH` environment variable).

```powershell
py -3 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[test]"
.\.venv\Scripts\python.exe -m pytest -q
```

- `.venv\Scripts\moodfish.exe` is the UCI engine for a chess GUI.
- Maia-3 runs in its own process with its own environment: `py -3.13 tools\setup_maia.py` once, offline, from the files `tools\fetch_downloads.py` fetched (list and terms in `tools\DOWNLOADS.md`). Without Maia, Moodfish plays a simpler stand-in and says so.
- The blended book, style and think-time files are built locally (`tools\build_corpus.py`, `tools\fit_think_time.py`) into `data\`, which is git-ignored.

## Settings

- `config.toml` holds the default settings, with comments; edits apply from the next game. Presets: `config-beginner.toml`, `config-strong.toml`, and blended versions of each (`config-blended*.toml`, using the files in `data\`). ⚠AB
- UCI options: `ConfigFile`, `BaseElo`, `Seed`, `Debug`, `LogFile`, `SessionFile`, `SimulateTime`, `Player`.
- Every setting: [docs/CONFIG_REFERENCE.md](CONFIG_REFERENCE.md). How it works: [docs/ARCHITECTURE.md](ARCHITECTURE.md).
- Test report: `python -m moodfish.report --label "<name>" --open` plays and grades games and writes an HTML report. Game review: `moodfish-review`.

## Credits and licences

- **Maia-3** by CSSLab, University of Toronto (code AGPL-3.0).
- **Stockfish** by the Stockfish developers (GPL).
- Games: **Lumbra's Gigabase** (lumbrasgigabase.com, CC BY-NC 4.0, credit required), The Week in Chess (personal use only), Lichess official broadcasts (CC BY-SA 4.0), PGN Mentor, and the FIDE player list (used to assign federations, not republished). Opening names: Lichess chess-openings (CC0). Human targets in the test report: rated Lichess games (CC0).
- Everything built from these games is for **non-commercial use only** (Addendum G). The game data is never committed.
