# Moodfish

A human-like UCI chess engine. Maia suggests moves and Stockfish vetoes the bad ones. Its openings
come from players of France, Bengal (West Bengal and Bangladesh), Singapore, Malaysia, China,
South Korea and Japan. Its strength varies from game to game and peaks in the endgame. It blunders
in some games but not others, and it tilts after a blunder.

Status: milestones 1, 1.5, 2 (Maia-3, mate finding, blunder tuning) and 3 (the data pipeline), the Addendum D changes (sessions,
seeding, logging) and the Addendum I fixes (Maia proposes, rating-based limit, report changes, player audit); the blended book and the .exe come later. The full plan is in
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
- Normal moves follow Maia's own odds, with a veto by Stockfish (see "How moves are chosen now" below). Blunders are the move Maia
  rates most likely among those that lose 150-500 cp (with "looks fine at a glance" moves as the fallback).
- `[mate] find_mate_probability` (F1): the chance of playing a forced mate that is on the board. A miss is one of
  Maia's top `[selection] candidate_set_size` moves that does not mate, and never one that lets the opponent mate.
- The decision log records every blunder roll, why a fired roll produced no blunder, and each mate miss.

## Downloads for milestones 2 and 3

The list, with sources, sizes and terms, is in [tools/DOWNLOADS.md](tools/DOWNLOADS.md). One script fetches it into a
folder outside the repository, resumes if interrupted and verifies what it got. One file you click yourself.

```powershell
.\.venv\Scripts\python.exe tools\fetch_downloads.py
```

## How moves are chosen now (Addendum I3, changed by L1 and L2)

Maia proposes, Stockfish vetoes by a limit that depends on the rating. Each move: Maia draws three distinct moves at the current effective rating (base rating + phase ramp + session form - tilt), each draw by Maia's own
probability (times the style weights). **The first move drawn is the one Maia intends to play.** Stockfish scores all three: if the intended move loses no more than the limit it is played; if not, the likelier of the other two that is inside
the limit; if neither is, Maia's next most likely move inside the limit, and finally Stockfish's best move (the decision log says which: `selection` = intended / backup, `selection_fallback`). The limit is a per-phase table of anchor
ratings in `config.toml` (`[veto.max_loss_cp.<phase>]`, anchors at 700, 1100, 1700 and 2300, interpolated between them), plus a little extra for warm-up and fatigue. A limit can only trim a player's worst moves, so it can make play stronger but never
weaker than Maia at the same rating; the preset strengths come mostly from Maia's rating plus the phase ramp. **Aim (L2):** on Maia's own scale, base rating + the middlegame ramp (100), so base 1600 aims at about 1700 and scores about 64% against Maia 1600.
Every move's decision-log row holds the effective rating and the limit with their parts (`rating_*` and `limit_*`). Useful tools: `tools\maia_rating_probe.py` (Maia's rating knob, 700-2300), `tools\fit_limit.py` (play a trial limit table against Maia),
`tools\audit_players.py` (player attribution audit).
The report also judges Maia's own moves as a human yardstick, re-checks every move rated 100 cp or worse at depth 20, and shows where each game left the book.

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
- Default: 40 games, a few minutes. `--games 200` is the brief's acceptance run (roughly 10 minutes with the default 12 games at a time).
- Games are played in "sessions" with temporary session files; your own session file is never touched.
- Every run is saved in `reports\runs\<date>-<label>\` (`report.html`, `summary.txt`, `results.json`,
  `games.pgn`, `moves.jsonl`, `manifest.json`), and each report is compared with the previous run. Only a chosen baseline
  is committed (`reports\baseline-milestone-1\`).
- Useful options: `--levels 1600,2000,2400` (Stockfish opponents), `--movetime 1` (seconds per Moodfish move),
  `--config config-strong.toml`, `--seed N`, `--no-tests`, `--compare-to <run folder>`, and
  `--engine-dir <folder>` to measure another checkout of Moodfish (for example an older git worktree).
- `--clock 10+0` (milestone 3.5) gives Moodfish a simulated clock: its think times are taken off the clock and logged, but
  nothing waits, so a run takes as long as before. In a real timed game (a GUI sending `go wtime ...`) Moodfish does take
  its think time; the UCI option `SimulateTime` turns that off.
- Milestone 3.5's think times come from the region games' clock times:
  `.\.venv\Scripts\python.exe tools\fit_think_time.py` writes `data\think_time.json` (about 15 minutes; git-ignored),
  which `config-blended.toml` uses. Blended versions of the presets: `config-blended-beginner.toml`, `config-blended-strong.toml`.

## Tuning blunders offline

`tools\tune_blunders.py` measures, on positions from a saved run, how often a fired blunder roll finds a move
(F2 "execution"), for several glance settings at once, without playing games:

```powershell
.\.venv\Scripts\python.exe tools\tune_blunders.py reports\runs\<run> --positions 400 --variant glance_depth=2 --variant glance_depth=3,glance_candidates=14
```

## Data pipeline (milestone 3)

Builds the blended style from the games of players in France, Bengal (West Bengal and Bangladesh), Singapore,
Malaysia, China, South Korea and Japan. Needs the downloads (see above) and `py7zr` and `zstandard` (installed
from the download folder's `wheels\py313`). Everything it writes goes to `data\` and is **git-ignored**: the repository
is public and the games are licensed for non-commercial use only.

```powershell
.\.venv\Scripts\python.exe tools\build_corpus.py unpack     # one time: Lumbra's 7z -> a 12.3 GB PGN beside it
.\.venv\Scripts\python.exe tools\build_corpus.py all        # extract, book, style, report
```

- `data\region_games.jsonl`: the checked, de-duplicated games of region players. `data\baseline_games.jsonl`: about 1 in 100
  master games (both players 2300+) as the style baseline.
- `data\blend_book.json`: opening book keyed by EPD, region players' moves only, up to ply 30, at least 3 games per position, every
  region with equal total weight and small samples smoothed. Per-region move counts are kept for milestone 3.5.
- `data\style.toml`: per-phase weights for captures, checks, castling and pawn moves; `data\style.habits.json`: the habit metrics.
- `data\corpus_report.md`: games and players per region and era, top openings, each region's share of the book, what was dropped.
- Hand-made lists, committed: `data\players_west_bengal.csv`, `players_historical.csv` and `players_exceptions.csv` (players who
  changed federation). Extra PGN files in `data\hand_games\` are read too.
- To play with the results, use the preset `config-blended.toml` (book and style weights from `data\`).

## Credits and licences

- Maia-3 by CSSLab, University of Toronto (code AGPL-3.0). Stockfish by the Stockfish developers (GPL).
- Games: **Lumbra's Gigabase** (lumbrasgigabase.com, CC BY-NC 4.0, credit required), The Week in Chess (personal use only),
  Lichess official broadcasts (CC BY-SA 4.0), PGN Mentor, and the FIDE player list (used to assign federations, not republished).
- Everything built from these games is for **non-commercial use only** (Addendum G). If commercial use ever comes up, stop and ask first.

## Settings

- `config.toml`: all settings, with comments. Edits apply from the next game.
- `config-beginner.toml` and `config-strong.toml`: presets. To use one, set the UCI option `ConfigFile` to its path.
- UCI options: `ConfigFile`, `BaseElo` (0 = the config's rating, else 600–2600), `Seed` (0 = random), `Debug` (shows each decision as
  `info string`), `LogFile` (one JSON line per game and per move), `SessionFile` (empty = the default below).
- Moodfish remembers its current sitting in `%APPDATA%\moodfish\session.json`: games close together share a
  "form", it tires a little with each game, and a gap of more than 30 minutes starts afresh.
