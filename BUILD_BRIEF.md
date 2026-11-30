# Moodfish — build brief for Claude Code

> "Moodfish" is a working name; rename it freely. This file records the design decisions made in chat.
> Build it milestone by milestone (section 7) and update this file if a decision changes.

## 1. What we're building

A UCI chess engine for Windows 11 that plays like a human whose openings and habits come from players of
**France, Bengal (West Bengal + Bangladesh), Singapore, Malaysia, China, South Korea and Japan**, blended
into one style. It:

- plays good-but-not-always-best moves;
- varies in strength from game to game and gets stronger as the game goes on, so the endgame is its strongest phase;
- blunders in some games but not others (per-game dice), and its blunders are the kind a human would actually make;
- tilts after a blunder, playing a bit worse for a few moves.

It does no search of its own. Stockfish judges moves; Maia (a neural network trained on human games)
suggests human-like moves. Our code decides which move is actually played.

## 2. Decisions (locked)

| Topic | Decision |
|---|---|
| Foundation | Wrapper engine: our program speaks UCI to the chess GUI and decides moves; Stockfish and Maia are tools it calls |
| Language | Python 3.11+ with `python-chess` |
| Human-like moves | Maia-3 proposes; Stockfish vetoes moves too far below the best one |
| Strength | Dynamic: a per-game "form" roll, plus a ramp through the game; endgame is the strongest phase |
| Blunder timing | Per-game dice: some games are clean, others get 1–N blunders |
| Blunder kind | The losing move a human at the current level is most likely to play (from Maia's probabilities); fallback: a move that "looks fine at a glance" |
| Extras | Tilt after a blunder (no artificial think time, no other extras for now) |
| Style source | One blended style from the 7 regions, each region weighted equally |
| Bengal | West Bengal (India) + Bangladesh |
| Era | All of history |
| Machine | Windows 11 (Linux available for data work); Ryzen 9 9950X3D2 (16 cores), 32 GB RAM, strong GPU |

## 3. Architecture

```
Chess GUI <--UCI--> moodfish (Python; packaged as a .exe)
                      |-- Stockfish 19 (subprocess, UCI): grades moves (MultiPV + single-move scoring)
                      |-- Maia sidecar (subprocess, JSON lines over stdin/stdout): move probabilities at a given Elo
                      |-- Blended opening book (built offline from the 7-region game corpus)
                      |-- Style weights (measured offline from the same corpus)
                      |-- Mood state: form, blunder budget, tilt
                      '-- config.toml (+ presets) and a JSONL decision log (off by default)
```

**Why a Maia sidecar:** it keeps PyTorch/CUDA out of the PyInstaller .exe and lets Maia run in a normal
Python environment that can use the GPU. The engine starts it using a configured `python.exe` path.
If the GPU isn't NVIDIA (no CUDA), run Maia on the CPU; Maia-3's 5M model is the one meant for CPU use.

### Move decision, every move

1. Only one legal move: play it.
2. **Book:** if the position is in the blended book (up to `book.max_ply`, node seen in at least `book.min_games` games), pick a move weighted by frequency.
3. **Phase:** endgame if non-pawn material is at or below the threshold (knight/bishop = 1, rook = 2, queen = 4; the start position has 24; default threshold 8); opening if the move number is 12 or less; otherwise middlegame.
4. **Current level:** `elo = base_elo + phase_ramp[phase] + form_offset - tilt_penalty`, clamped to Maia's range (600–2600).
5. Ask Stockfish for its top `candidates` moves at the phase's `depth`. Ask Maia for move probabilities at `elo`.
6. **Blunder roll:** if this game still has blunders left and `random() < chance_per_move × phase_weight` (endgame weight about 0), play the move Maia rates most likely among moves whose Stockfish loss is within [`min_loss_cp`, `max_loss_cp`]. Never pick a move that allows a forced mate. Missing a mate counts as a valid blunder; to allow it, cap scores at ±1000 cp when measuring the loss. Fallback: a move that a depth 1–2 search ranks highly but the full-depth search refutes. If nothing fits, keep the blunder for later. After a blunder, start tilt.
7. If no blunder was played and we have a forced mate, play the fastest mate (otherwise it can shuffle forever).
8. **Normal move:** from Maia's distribution, keep moves Stockfish rates within the phase's `max_loss_cp` of the best (widened during tilt), multiply by the style weights, damp the engine's #1 move by `best_move_weight`, then sample. If nothing survives the veto, sample from Stockfish's acceptable moves instead.
9. Send `info depth … score … pv …` and `bestmove`. Never reveal that a move was a deliberate blunder unless the `Debug` option is on.

## 4. Strength model ("dynamic but strong at the end")

Starting values, to be tuned with the simulator (milestone 5):

- `base_elo`: UCI option, default 1600.
- Phase ramp: opening +0, middlegame +100, endgame +500.
- Veto window (`max_loss_cp`): opening 80, middlegame 100, endgame 40. Stockfish depth: 12 / 14 / 18.
- Form: each game rolls an Elo offset within ±150 and scales the veto window by ±20%.
- Blunder dice: `clean_game_chance` 0.5; otherwise 1–2 blunders; `chance_per_move` 0.05; none before move 8; loss range 150–500 cp.
- Blunder phase weights: opening 0.3, middlegame 1.0, endgame 0.05.
- Tilt: after a blunder, for 3–6 moves: −250 Elo and +60 cp veto window, recovering linearly. Optionally also trigger tilt when the opponent's move causes a sudden eval drop of 200 cp or more.

## 5. The blended style: offline data pipeline (scripts in `tools/`)

### 5.1 Who counts

- **Modern players:** FIDE's downloadable player list (TXT/XML) includes each player's federation (`FED`). Use FRA, CHN, SGP, MAS, KOR, JPN and BAN. Check these codes against the list itself.
- **West Bengal:** FIDE lists these players under IND, so keep a hand-made `data/players_west_bengal.csv` (name, FIDE ID, source). Seed names to verify and extend: Dibyendu Barua, Surya Shekhar Ganguly, Sandipan Chanda, Neelotpal Das, Saptarshi Roy Chowdhury, Deep Sengupta, Diptayan Ghosh.
- **Historical players** (before FIDE lists, or missing from them): a hand-curated `data/players_historical.csv` with sources. Seeds to verify:
  - Bengal: Moheschunder Bannerjee and Shyamacharan Ghatak, from their games against John Cochrane in Calcutta, 1848–1860.
  - France: François-André Danican Philidor and Louis-Charles Mahé de La Bourdonnais. Also consider players who represented France in team events, for example Alexander Alekhine in the 1930s.
- **Players who changed federation:** count their games only while they represented the region, when the dates are known. Otherwise use their current federation. List exceptions in the CSVs.

### 5.2 Game sources (check each source's terms)

- Large free master-game collections, for example Lumbra's Gigabase (which includes TWIC games) and historical collections such as PGN Mentor.
- TWIC weekly files.
- Lichess official broadcasts, which can be downloaded as PGN through the broadcast API.
- Remove duplicates across sources (same players, date and moves). Drop games shorter than 10 moves, chess variants, and games with illegal moves.

### 5.3 Outputs

- `data/blend_book.json`: an opening tree keyed by EPD (so transpositions match and the side to move counts). For each position where a 7-region player was to move, store the moves they played, with counts. Record only the region player's moves; the opponent's moves are just the path. Depth up to `max_ply` 30; drop nodes with fewer than `min_games` games.
- **Region balancing:** every region gets equal total weight (configurable `region_weights`), so France and China don't drown out Malaysia or Japan. Smooth the weights so a region with only 3 games at a node can't dominate it.
- `data/style.toml`: habit metrics for the blend compared with a baseline of general master games:
  - castling timing;
  - queen trades by move 25;
  - share of captures and checks;
  - pawn storms (pawn advances toward the enemy king);
  - appetite for trades when ahead and when behind;
  - sacrifices (material given up while Stockfish's eval stays at or above −50 cp);
  - open versus closed centres;
  - game length and how often games reach an endgame.

  Turn the deviations into per-phase style weights that the engine applies to Maia's probabilities.
- `data/corpus_report.md`: games and players per region and per era, the top openings per region, and how much each region actually contributes to the book. Show this report to the user. Expect thin data for Japan, South Korea and Malaysia.

### 5.4 Later (optional, uses the GPU): make Maia itself play like the blend

- Fine-tune a human-like model on the blended corpus, training only on the region players' moves. Options:
  - CSSLab's `maia-individual` code (personalised Maia; that research needed about 5,000 games per player to beat the base model);
  - Maia-2's training code;
  - the Maia4All approach (about 20 games per individual), if its code is available.

  The pooled corpus is far larger than any single player's, so the overall data requirement is met. Keep the region balancing.
- Swap the fine-tuned model into the sidecar, then compare its move-matching accuracy against base Maia on held-out region games.

## 6. Configuration

- `config.toml` sits next to the .exe. In TOML, write Windows paths in single quotes: `path = 'C:\Chess\stockfish.exe'`.
- Sections: `[engine]`, `[maia]` (python path, model, device, base_elo, opponent_elo), `[book]`, `[phases]`, `[strength]` (ramp, form), `[veto]`, `[blunders]`, `[tilt]`, `[style]`, `[output]`.
- On `ucinewgame`, reload the config if the file changed, so edits apply from the next game.
- Presets use `extends = 'config.toml'` and override only what differs, for example `config-beginner.toml` and `config-strong.toml`.
- UCI options: `ConfigFile`, `BaseElo` (600–2600), `Seed` (0 = random), `Debug`, `LogFile`.

## 7. Milestones

1. **Core engine, Stockfish only.**
   - UCI loop: `uci`, `isready`, `setoption`, `ucinewgame`, `position`, `go`, `stop`, `quit`. `go infinite` waits for `stop`.
   - Phases, veto plus weighted choice, per-game dice with "glance" blunders, tilt, a sample book, config, log.
   - Unit tests, plus tests that drive the engine through python-chess as a real UCI engine.
2. **Maia sidecar.**
   - Get Maia-3 move probabilities through its Python package. If the package doesn't expose probabilities, check Maia-2's Python inference API.
   - Dynamic Elo, tempting-mistake blunders, GPU support.
3. **Data pipeline** (section 5): player lists → corpus → blended book, style weights and report.
4. **Windows packaging.** A PyInstaller one-file .exe, tested in a GUI: En Croissant, Lucas Chess or Arena.
5. **Simulator and tuning.** Play N games against Stockfish at several `UCI_Elo` levels. Report results, blunders per game, average loss per phase, book usage and tilt effects.
6. **Optional:** the fine-tuned blend model (section 5.4).

### Status and implementation notes

**Milestone 1: done** (branch `milestone-1-core-engine`). Choices made while building it (not locked):

- **Stand-in for Maia:** until the sidecar exists, the "human" distribution is a softmax over Stockfish's
  MultiPV candidates, `exp(-loss / T)`, where the temperature `T` falls linearly from `prior.temperature_at_600`
  (200 cp) to `prior.temperature_at_2600` (25 cp). In milestone 1, the Elo only affects this temperature.
- **Glance blunders** use a second, small Stockfish process (1 MB hash, cleared before each glance). The main
  process's hash already holds the deep search, so a depth-1 search there "sees" everything and never finds a
  glance blunder. Extra keys: `blunders.glance_depth` (2), `glance_candidates` (10) and `glance_max_loss_cp` (80):
  at glance depth, the move must look within 80 cp of the best move.
- **Style weights** for now are per-phase multipliers on four move features: `capture`, `check`, `castle` and
  `pawn_push` (all 1.0). Milestone 3 replaces them with measured weights.
- **`go depth N`** caps the phase depth and never deepens it. `go wtime/btime/movetime` gives a time budget:
  75% for the main search and 20% for scoring glance moves.
- **Tilt on the opponent's eval swing** (`tilt.on_eval_drop`) is implemented but off by default.
- Stockfish is found via `engine.stockfish_path`, then `engines\`, `PATH`, then a winget install.
- Config files may carry a UTF-8 BOM (Notepad / PowerShell 5.1 add one).
- The book is `data/sample_book.json`, a placeholder of 12 hand-written lines built by `tools/make_sample_book.py`.

## 8. Acceptance checks

- Over 200 simulated games with default settings:
  - the share of blunder-free games is close to `clean_game_chance` (within 10 percentage points);
  - non-clean games have between `min` and `max` blunders;
  - there are almost no endgame blunders.
- Average loss per move is lower in the endgame than in the middlegame.
- It never plays an illegal move.
- It sends `bestmove` promptly after `stop`, aborting any Stockfish search in progress (target: under 100 ms).
- It answers `isready` while thinking.
- It doesn't crash when the GUI sends `position` without `ucinewgame`.
- Book moves come only from the blended book.
- With a fixed `Seed`, Stockfish `Threads = 1` and Maia on the CPU, games are reproducible.
- No console windows appear on Windows when it starts Stockfish or Maia.

## 9. Gotchas

- **Console windows:** on Windows, start child processes with `subprocess.CREATE_NO_WINDOW`. python-chess doesn't do this by default.
- **Config location:** in the frozen .exe, find `config.toml` via `sys.executable`, not `__file__`.
- **python-chess:**
  - It manages `MultiPV` itself, so don't set MultiPV with `configure`.
  - To score one specific move, use `analyse(..., root_moves=[move])`.
- **Mate scores:** convert them so shorter mates rank higher.
- **Maia-3 first run:** it downloads its weights the first time it runs. Download them ahead of time and give the sidecar a long startup timeout, because some GUIs time out.
- **Stockfish 19 for Windows:** it ships as a universal binary that detects CPU features itself, so you don't need to pick an AVX-512 build.
- **Stockfish's `UCI_Elo`:** the minimum is 1320, and it's calibrated against engines, not humans. It's fine as a test opponent, but not as a human-strength label.

## 10. References

- Stockfish: https://stockfishchess.org
- Maia-3: https://github.com/CSSLab/maia3 (UCI options `Elo`, `SelfElo`, `OppoElo`, `Temperature`, `TopP`; models 5M / 23M / 79M)
- Maia-2: https://github.com/CSSLab/maia2
- maia-individual: https://github.com/CSSLab/maia-individual
- Maia4All paper: https://arxiv.org/abs/2507.21488
- FIDE player lists: https://ratings.fide.com/download_lists.phtml
- Lichess broadcast PGN export: `GET https://lichess.org/api/broadcast/{broadcastId}.pgn`
- python-chess documentation: https://python-chess.readthedocs.io
