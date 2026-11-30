# Moodfish

A human-like UCI chess engine. Maia suggests moves and Stockfish vetoes the bad ones. Its style is
blended from players of France, Bengal (West Bengal and Bangladesh), Singapore, Malaysia, China,
South Korea and Japan. Its strength varies from game to game and peaks in the endgame. It blunders
in some games but not others, and it tilts after a blunder.

Status: milestone 1 (core engine), milestone 1.5 (automated test report), the Addendum D changes (sessions,
seeding, logging) and milestone 2 (Maia-3 in the engine, mate finding, blunder diagnostics). The blunder re-tune and
the data pipeline (milestone 3) are in progress; the blended book and the .exe come later. The full plan is in
[BUILD_BRIEF.md](BUILD_BRIEF.md).

## Setup (Windows 11)

Needs Python 3.11+ and Stockfish (for example `winget install Stockfish.Stockfish`; Moodfish finds a
winget install by itself, or set `stockfish_path` in `config.toml`).

```powershell
py -3 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[test]"
.\.venv\Scripts\python.exe -m pytest
```

This creates `.venv\Scripts\moodfish.exe`, which a chess GUI can use as a UCI engine.

## Maia (milestone 2)

Maia-3 says how likely a human at the current rating is to play each move. It runs in its own process (a
"sidecar") with its own Python environment, so PyTorch stays out of the engine. It runs on the CPU; the GPU is not
used for play. Set it up once, offline, from the files the download script fetched:

```powershell
py -3.13 tools\setup_maia.py
```

- This creates `.venv-maia` and copies the 5M and 23M models into `models\` (both git-ignored).
- `config.toml` section `[maia]`: `enabled`, `model` (`maia3-23m` by default; `maia3-5m` is about twice as fast),
  `python`, `device`, `threads` (1 keeps seeded games reproducible), `base_elo`, `opponent_elo`.
- The sidecar starts when the GUI first sends `isready` (about 1.5 s). If it cannot start, or stops working, the engine
  tells the GUI with an `info string` and plays with the milestone 1 stand-in instead (the log says which).
- Normal moves are Stockfish's top candidates that are inside the veto window, weighted by Maia's probability.
  Blunders (until milestone 3.5) are "looks fine at a glance" moves, taking the one Maia thinks most likely.
- `[mate] find_mate_probability` (F1): the chance of playing a forced mate that is on the board. A miss is one of
  Maia's top `[selection] candidate_set_size` moves that does not mate, and never one that lets the opponent mate.
- The decision log records every blunder roll, why a fired roll produced no blunder, and each mate miss.

## Downloads for milestones 2 and 3

The list, with sources, sizes and terms, is in [tools/DOWNLOADS.md](tools/DOWNLOADS.md). One script fetches it into a
folder outside the repository, resumes if interrupted and verifies what it got. One file you click yourself.

```powershell
.\.venv\Scripts\python.exe tools\fetch_downloads.py
```

## Test report (milestone 1.5)

You don't need to judge the chess yourself. The report plays Moodfish against Stockfish, grades every
move with a separate Stockfish, checks the results against the brief and writes a one-page HTML report
with a plain-English summary:

```powershell
.\.venv\Scripts\python.exe -m moodfish.report --label "my change" --open
```

- Maia opponents: `--maia-levels 1100,1500,1900` (the default once Maia is set up; `--maia-levels=` for none) gives a
  more human strength scale. `--levels=` drops the Stockfish opponents. Write the empty value with `=` in PowerShell.
- The F1 mate test (mate-in-2 and mate-in-3 trials with blunders off) runs inside each report; `--no-mate-test` skips it,
  and `python -m moodfish.report.matetest` runs it alone (about 10 s).
- Default: 40 games, a few minutes. `--games 200` is the brief's acceptance run (roughly 10 minutes).
- Games are played in "sessions" with temporary session files; your own session file is never touched.
- Every run is saved in `reports\runs\<date>-<label>\` (`report.html`, `summary.txt`, `results.json`,
  `games.pgn`, `moves.jsonl`, `manifest.json`), and each report is compared with the previous run. Only a chosen baseline
  is committed (`reports\baseline-milestone-1\`).
- Useful options: `--levels 1600,2000,2400` (Stockfish opponents), `--movetime 1` (seconds per Moodfish move),
  `--config config-strong.toml`, `--seed N`, `--no-tests`, `--compare-to <run folder>`, and
  `--engine-dir <folder>` to measure another checkout of Moodfish (for example an older git worktree).

## Tuning blunders offline

`tools\tune_blunders.py` measures, on positions from a saved run, how often a fired blunder roll finds a move
(F2 "execution"), for several glance settings at once, without playing games:

```powershell
.\.venv\Scripts\python.exe tools\tune_blunders.py reports\runs\<run> --positions 400 --variant glance_depth=2 --variant glance_depth=3,glance_candidates=14
```

## Settings

- `config.toml`: all settings, with comments. Edits apply from the next game.
- `config-beginner.toml` and `config-strong.toml`: presets. To use one, set the UCI option `ConfigFile` to its path.
- UCI options: `ConfigFile`, `BaseElo` (600–2600), `Seed` (0 = random), `Debug` (shows each decision as
  `info string`), `LogFile` (one JSON line per game and per move), `SessionFile` (empty = the default below).
- Moodfish remembers its current sitting in `%APPDATA%\moodfish\session.json`: games close together share a
  "form", it tires a little with each game, and a gap of more than 30 minutes starts afresh.
