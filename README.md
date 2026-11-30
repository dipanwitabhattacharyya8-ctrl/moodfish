# Moodfish

A human-like UCI chess engine. Maia suggests moves and Stockfish vetoes the bad ones. Its style is
blended from players of France, Bengal (West Bengal and Bangladesh), Singapore, Malaysia, China,
South Korea and Japan. Its strength varies from game to game and peaks in the endgame. It blunders
in some games but not others, and it tilts after a blunder.

Status: milestone 1 (core engine, Stockfish only) and milestone 1.5 (automated test report). Maia, the
blended book and the .exe come later. The full plan is in [BUILD_BRIEF.md](BUILD_BRIEF.md).

## Setup (Windows 11)

Needs Python 3.11+ and Stockfish (for example `winget install Stockfish.Stockfish`; Moodfish finds a
winget install by itself, or set `stockfish_path` in `config.toml`).

```powershell
py -3 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[test]"
.\.venv\Scripts\python.exe -m pytest
```

This creates `.venv\Scripts\moodfish.exe`, which a chess GUI can use as a UCI engine.

## Test report (milestone 1.5)

You don't need to judge the chess yourself. The report plays Moodfish against Stockfish, grades every
move with a separate Stockfish, checks the results against the brief and writes a one-page HTML report
with a plain-English summary:

```powershell
.\.venv\Scripts\python.exe -m moodfish.report --label "my change" --open
```

- Default: 40 games, about 2 minutes. `--games 200` is the brief's acceptance run (about 9 minutes).
- Every run is saved in `reports\runs\<date>-<label>\` (`report.html`, `summary.txt`, `results.json`,
  `games.pgn`, `moves.jsonl`), and each report is compared with the previous run. Only a chosen baseline
  is committed (`reports\baseline-milestone-1\`).
- Useful options: `--levels 1600,2000,2400` (Stockfish opponents), `--movetime 1` (seconds per Moodfish move),
  `--config config-strong.toml`, `--seed N`, `--no-tests`.

## Settings

- `config.toml`: all settings, with comments. Edits apply from the next game.
- `config-beginner.toml` and `config-strong.toml`: presets. To use one, set the UCI option `ConfigFile` to its path.
- UCI options: `ConfigFile`, `BaseElo` (600–2600), `Seed` (0 = random), `Debug` (shows each decision as
  `info string`), `LogFile` (one JSON line per move).
