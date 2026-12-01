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
| Use | For fun: a human-like engine played locally in a chess app, and on a private site for invited friends who know what they're playing (Addendum N1). It can also generate simulated games (Addenda A and J). Cheat-detector work is parked (Addendum J). Never used on other sites, or against people who don't know it's an engine |
| Foundation | Wrapper engine: our program speaks UCI to the chess GUI and decides moves; Stockfish and Maia are tools it calls |
| Language | Python 3.11+ with `python-chess` |
| Human-like moves | Maia-3 proposes; Stockfish vetoes moves too far below the best one |
| Strength | ~~Dynamic: a per-game "form" roll, plus a ramp through the game; endgame is the strongest phase~~ Dynamic: a session model (A16, settled in D1–D2), plus a ramp through the game; endgame is the strongest phase |
| Blunder timing | Per-game dice: some games are clean, others get 1–N blunders |
| Blunder kind | The losing move a human at the current level is most likely to play (from Maia's probabilities); fallback: a move that "looks fine at a glance" |
| Extras | Tilt after a blunder; a simulated clock and think-time model were added later (Addendum A3–A4) |
| Style source | One blended style from the 7 regions, each region weighted equally. Openings: a per-player repertoire (A2), replacing the single book |
| Bengal | West Bengal (India) + Bangladesh |
| Era | All of history |
| Retraining | Yes: retrain Maia on the blend (milestone 6), using the GPU |
| Machine | Windows 11 (Linux also available); AMD Ryzen 9 9950X3D2 (16 cores), 32 GB RAM, AMD Radeon RX 9070 XT (no CUDA); internet about 30 Mbps, plus a one-hour 200–300 Mbps top-up for big downloads |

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
The GPU is an AMD Radeon RX 9070 XT, so there is no CUDA. For play, run Maia on the CPU; Maia-3's 5M model is meant for CPU use, and the 16-core CPU is plenty. The GPU is for retraining (section 5.4).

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
- Form: each game rolls an Elo offset within ±150 and scales the veto window by ±20%. *(Superseded by the session model in Addendum A16.)*
- Blunder dice: `clean_game_chance` 0.5; otherwise 1–2 blunders; `chance_per_move` 0.05; none before move 8; loss range 150–500 cp.
- Blunder phase weights: opening 0.3, middlegame 1.0, endgame 0.05.
- Tilt: after a blunder, for 3–6 moves: −250 Elo and a 60 cp wider veto window, both recovering linearly. *(Addendum D4 dropped the window widening; Addendum H1 restored it.)* Optionally also trigger tilt when the opponent's move causes a sudden eval drop of 200 cp or more.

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
- **Region balancing:** every region gets equal total weight (configurable `region_weights`), so France and China don't drown out Malaysia or Japan. Smooth the weights so a region with only 3 games at a node can't dominate it. *(As built, the weights are equal at each position among the regions that have games there, which isn't equal overall. See Addendum I8.)*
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

### 5.4 Retraining (planned, milestone 6, uses the GPU): make Maia itself play like the blend

- Fine-tune a human-like model on the blended corpus, training only on the region players' moves. Options:
  - CSSLab's `maia-individual` code (personalised Maia; that research needed about 5,000 games per player to beat the base model);
  - Maia-2's training code;
  - the Maia4All approach (about 20 games per individual), if its code is available.

  The pooled corpus is far larger than any single player's, so the overall data requirement is met. Keep the region balancing.
- Swap the fine-tuned model into the sidecar, then compare its move-matching accuracy against base Maia on held-out region games.
- Hardware: train on the AMD Radeon RX 9070 XT. Use Linux with ROCm PyTorch (AMD lists the RX 9070 XT as supported), or AMD's PyTorch for Windows. Make sure PyTorch uses the RX 9070 XT and not the Ryzen's integrated graphics. Copy the finished model to Windows for play; CPU inference is fine there.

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
1.5. **Automated test report.** This is the simulator from milestone 5, built early: the user isn't a chess player and can't judge the engine's play by hand.
   - Plays batches of games (default 40, several in parallel) against Stockfish at a few `UCI_Elo` levels. Once Maia is installed (milestone 2), it also plays Maia at fixed ratings, which gives a more human scale.
   - Writes a one-page HTML report and a short plain-English summary, with a pass / warn / fail mark for each check:
     - an estimated strength, with a range;
     - the share of blunder-free games and the blunders per game, compared with the config;
     - which phase the blunders happen in;
     - accuracy by phase (the endgame should be best);
     - the tilt effect;
     - book use;
     - variety between games;
     - errors, crashes and timeouts.
   - Lists each blunder in plain words: the move, what it lost, and why it looked fine at a glance.
   - Saves every run, so results before and after a change can be compared.
   - Re-run it after every milestone. Milestone 5 tunes against it, and the residual report (Addendum A) extends it.
2. **Maia sidecar.**
   - Get Maia-3 move probabilities through its Python package. If the package doesn't expose probabilities, check Maia-2's Python inference API.
   - Dynamic Elo, tempting-mistake blunders, GPU support.
3. **Data pipeline** (section 5): player lists → corpus → blended book, style weights and report.
4. **Windows packaging.** A PyInstaller one-file .exe, tested in a GUI: En Croissant, Lucas Chess or Arena.
5. **Tuning.** Use the test report from milestone 1.5 to tune strength, blunder rates and tilt to the targets in section 4.
6. **Retrain Maia on the blend** (planned; section 5.4).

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

**Milestone 1.5: done.** The test report is `python -m moodfish.report` (code in `moodfish/report/`). Choices made (not locked):

- **How it works:** each game runs Moodfish (its own process, so its own dice) against Stockfish limited to a `UCI_Elo`
  (default 1600, 2000 and 2400, alternating colours, 0.25 s per Moodfish move, 0.1 s per opponent move). A separate judge
  Stockfish (depth 12) grades every Moodfish move by comparing it with the best move; loss is in centipawns, capped at 1000.
  Games over 240 plies are judged: ahead by 300 cp or more = win. Runs are saved under `reports/runs/` (git-ignored); a
  chosen baseline is committed under `reports/baseline-*`.
- **Accuracy statistics leave out** book moves, forced moves and forced-mate conversions (`mate`), which cannot lose anything.
- **Checks beyond the brief's list**, added because the data showed they matter: unit tests, "unplanned big mistakes"
  (ordinary moves that lose 150+ cp), and whether the form roll changes play (correlation of the form roll with a game's average loss).
- **Thresholds** are in `TARGETS` in `moodfish/report/metrics.py` and shown under each check. The 10-point rule for
  blunder-free games is applied with an allowance for luck in small batches (40 games is a smoke test; use `--games 200`).
- **The decision log gained** `budget` and `form_elo` on every row, and `glance_cp`, `glance_best_cp`,
  `best_cp` and `played_cp` on blunders, so the report can say why a blunder looked fine.
- **Opponents:** Stockfish only until Maia exists (milestone 2); then add Maia at fixed ratings.
- **Run it after every milestone** (CLAUDE.md) and summarise it in plain English.

**Addendum D work order: done.** Choices made while building it (not locked):

- **Superseded by Addendum D:** `strength.form_elo`, `strength.form_veto` and `tilt.veto_extra_cp` are gone. The settings
  are now in `[session]` and `[consult]`.
- **Seeding (A15):** `moodfish/seeding.py` uses note 2's encodings; the PRNG is Python's `random.Random` seeded from the first
  16 bytes of each stream's HMAC. `Seed` 0 draws entropy once per engine process; the hex goes into the log's game record.
- **New game (D2):** counted when a move is first requested, so a repeated `ucinewgame` adds no phantom game. A
  position with a different start FEN still continues the game if it is reachable from the previous position in two moves
  (for GUIs that send only the current FEN).
- **Fatigue:** +`fatigue_rate_cp_per_game` for each earlier game of the session; a break (5-30 min) then removes
  `recovery_after_break` of it. Warm-up fades linearly over `warmup_games`.
- **Consult (D5):** with `consult` false the veto window is not applied; everything else is unchanged.
- **Log:** one `"event": "game"` record per game (seeds, session labels, blunder budget), then one record per move. The A9
  fields whose modules arrive at milestone 3.5 are present as `null`. `session_length` is only known to the test generator.
- **Reproducibility** now needs the same `Seed` and the same session state (use a fresh `SessionFile`).
- **Not built:** `learning_cp_per_session` (belongs to `moodfish-rt generate`), and `moodfish-rt replay`.
- **Report:** plays games in sessions drawn from N(6, 2) with `break_probability` breaks, writes `manifest.json`, and adds
  the missed-mate, session-correlation and game-to-game autocorrelation checks plus a "not yet built" list (D7).
  A correlation that should be zero but is within chance for the sample size is reported as "not enough data".
  With about 33 sessions per 200 games, the across-session check cannot be settled.
- **Tilt measurement:** forced and book moves log no tilt value but use up a tilt move; the report counts them.
- **First comparison** (200 games each, seed 20261201; the milestone 1 engine is saved in `reports/baseline-milestone-1/`).
  Tilt's extra loss fell from +16 to +7 cp (D4 removed the window widening), and the link between form and loss went
  from -0.21 to +0.02 (D1 moved form from the window to the rating, which the stand-in barely responds to). Both should
  be re-checked once Maia is in. Planned blunders still often go unspent (82% blunder-free in both runs, target 50%).
- **Parallel games:** keep `--workers 8` on the 16-core machine. In a benchmark, 16 engines thinking at once got only
  82% of the positions per move that 8 got, so timed results would change.

**E1 (download list and script): done.** `tools/DOWNLOADS.md` is the list; `tools/fetch_downloads.py` fetches it into
`moodfish-downloads` on the repository's drive (about 5.4 GB). Found while checking the sources (1 Dec 2026):

- **Maia-2 needs Python 3.10–3.12 and PyTorch 2.8**, so the fallback includes the Python 3.12.10 installer and its own
  wheel folder (`wheels/py312`). Maia-3 runs on the project's Python 3.13 (`wheels/py313`).
- **Maia-3** is not on PyPI: the script takes the source at a pinned commit, plus the 5M, 23M and 79M checkpoints
  (79M is a spare; E2 plans 5M and 23M).
- **Lumbra's Gigabase** (OTB Complete) has a consent step and an automation check, so the user downloads it in the
  browser; the script only verifies it.
- **Licences to respect:** Lumbra CC BY-NC 4.0 and TWIC "personal use only" (no commercial use); FIDE lists are not to be
  republished; Lichess broadcasts are CC BY-SA 4.0; Maia-3's code is AGPL-3.0.

**Milestone 2: done** (1 Dec 2026, overnight session; Addenda E, F and H applied). Choices made while building it (not locked):

- **Maia (E2):** the 23M model on one CPU core is the default: 25 ms a position, start-up 1.4 s (5M: 10 ms). The sidecar
  (`moodfish/maia_sidecar.py`, JSON lines, run by `.venv-maia\Scripts\python.exe -I`) starts on the first `isready`; if it cannot
  start or stops, the engine says so with an `info string` and plays with the milestone 1 stand-in (each move's log row says which).
  Set up offline by `tools/setup_maia.py`. Maia-3 only: no Maia-2 fallback (H5).
- **Normal moves (D4):** Stockfish's top 6 inside the veto window, weighted by Maia's probability at the current rating
  (base + ramp + session form - tilt), damped on the engine's #1 move. Maia does not propose moves outside Stockfish's candidates until 3.5.
- **Blunders (H3, replaces the glance-only rule until 3.5):** when the roll fires, play the move Maia rates most likely among the
  moves that lose 150-500 cp and that Maia gives at least `blunders.maia_min_prob` (0.01); only if none qualifies, the "looks fine
  at a glance" candidates (depth 2, 20 candidates, within 200 cp at glance depth), again taking Maia's favourite. Never a move that
  allows a forced mate; a fired roll with nothing suitable is logged with a reason and not caught up (D4). Logged: `blunder_source`
  (`maia` or `glance`), `blunder_maia_reason`. In the final default run 116 of 136 blunders came from Maia and 20 from the glance fallback.
- **F1 mate finding:** `mate.find_mate_probability` (0.85 default, 0.70 beginner, 0.95 strong: the two presets are guesses). A miss is
  drawn from Maia's top `selection.candidate_set_size` non-mating moves over **all legal moves** (H2), never from Stockfish's candidate
  list and never one that allows mate; a blocked miss plays the mate (`mate_miss_blocked`). The F1 test (`python -m moodfish.report.matetest`)
  finds 85.6% (mate in 2) and 84.9% (mate in 3) of 800 trials each, with no unsafe miss. In games the report judges the engine's find roll
  (15.1% failures against 15.2% expected); the judge-confirmed miss rate is lower (about 11%) because a deliberate miss sometimes still
  keeps a mate that only a deeper search sees, and F1 counts such a move as finding the mate.
- **F2 logging:** every roll is logged (`blunder_roll`, `blunder_fired`, `blunder_reason`: `no_move_in_range`, `allows_mate`, `other`),
  and `own_loss_cp` (the engine's own loss estimate, H4) on every move it searched.
- **Re-tune (F2-F3), 1 Dec 2026:** on 400 saved positions the share of fired rolls that find a blunder (phase-weighted) was 23% with the old
  glance settings, 48% with Maia first (0.02), 55% (0.01), 64% with the wider glance fallback. `tools/tune_blunders.py` repeats this. The loss
  band stays 150-500. Roll rates (`chance_per_move`): default 0.18, beginner 0.16, strong 0.15. Games with a blunder, against 1 - `clean_game_chance`:
  default 48% of 200 games (target 50%), beginner 79% (80%), strong 21% (25%); execution 73%, 71%, 56%. D4's no-catch-up is kept.
- **Tilt widening (H1):** `tilt.veto_extra_cp` = 60 now widens the veto window while tilting, fading with the rating penalty. Tilt's extra
  loss was +8 cp with it on and +6 cp rating-only (200 games each; the milestone 1.5 value was +7, before D4 removed the widening): no clear
  difference. Tilted moves that lose 150+ cp are counted as tilt mistakes, apart from the unexplained ones.
- **E5 and H4:** unplanned big mistakes were 1.4% of ordinary moves at 0.25 s, 1.1% at 1 s and 1.2% at 1 s with the depth caps raised to 16/18/22:
  search depth does not explain them. About half of them are moves where the engine's own search also saw a loss below 75 cp. Re-judged at depth 20
  (`tools/rejudge_mistakes.py`) only 19-26% of them are still 150+ cp: most were the depth-12 judge's noise, so the real rate is near 0.2-0.3%. Not tuned (H4).
- **Report (milestone 2 additions):** `--maia-levels` (default 1100,1500,1900), F3 blunder checks, the F2 roll section with sources, the F1 mate
  check and mate test, E4 intervals for across-session independence, the H4 within-session interval, time odds beside the strength estimate, and
  own-loss beside the judge's loss for unplanned mistakes. The runner now pings the engine before the first timed move, so start-up no longer
  shows up as a slow move. `tests/test_integration.py` has the H4 determinism test (same `Seed`, fresh session, one thread, fixed depth:
  identical moves and decision logs).
- **Not working as the brief hoped:** a game's form roll and tilt hardly show in play (form vs loss r -0.02, tilt +6 to +8 cp), and Moodfish plays far
  above the 1700 the config aims for (about 2480 on Stockfish's scale, 2430 on Maia's, winning 98-99% against Maia 1100/1500/1900). Maia only re-weights
  Stockfish's top 6 inside a quality window, so a lower rating barely changes the move. Levers for milestone 5 or earlier: let Maia propose beyond
  Stockfish's candidates (A5, milestone 3.5), larger `tilt.elo_penalty` and `session_form_sd_elo`, lower `base_elo`, more `veto.candidates`.

**Milestone 3: done** (1 Dec 2026, overnight session; Addenda G and H5 applied). Run it with `python tools\build_corpus.py unpack|extract|book|style|report|all`
(code in `moodfish/corpus/`). Nothing it writes is committed (Addendum G): `data/region_games.jsonl`, `baseline_games.jsonl`, `blend_book.json`,
`style.toml`, `style.habits.json`, `corpus_stats.json`, `corpus_report.md` and a cached player index are all git-ignored. Choices made (not locked):

- **Who counts (5.1):** a game is matched by the FIDE ID in the PGN when it has one, else by name. FIDE federation FRA, CHN, SGP, MAS, KOR, JPN and BAN
  (Bangladesh = the second half of Bengal) give the region; West Bengal players are the hand-made `data/players_west_bengal.csv` (FIDE IDs read from the
  FIDE list and checked against titles and birth years; sourced on thebridge.in's state list, Wikipedia and aicf.in). Historical players are
  `data/players_historical.csv` (Philidor, La Bourdonnais, Alekhine, Bannerjee, Ghatak, with the spellings the sources use). A name counts only if it is
  unambiguous in the FIDE list (the same normalised name under another federation or region is skipped) and has at least two words.
- **Players who changed federation:** `data/players_exceptions.csv` (ID or name, region or none, years). Outside any listed range the player's
  current federation counts, so a player who moved in is over-counted for the years before the move unless listed. Listed so far: Firouzja, Kamsky,
  Tkachiev, Skripchenko and Zhang Zhong. Many other foreign-born players are not checked (FIDE's own transfer list could not be fetched by script).
  The three small hand-made CSVs are committed (names, public FIDE IDs, sources).
- **Games (5.2):** read from Lumbra's Gigabase (unpacked once from the 7z, about 12.3 GB), the TWIC weekly files, Lichess broadcasts and PGN Mentor,
  plus any PGN in `data/hand_games/`. Dropped: shorter than 10 moves, variants and set-up positions, games with an illegal move (checked by replaying every
  region game). Duplicates across sources are removed (same players, year and moves), and the two spellings of a historical player count as one name.
  A baseline sample (1 game in 100 where both players are 2300+, stable by hash) is kept for the style comparison.
- **Bannerjee and Ghatak (G's check):** the Gigabase already holds them, as "Bonnerjee, Mohishunder" and "Mahescandra" (the same games under two names) and as
  "Somacarana" (chessgames.com: aka Somacarana Guttock). No separate download was needed.
- **Blended book (5.3, H5):** EPD-keyed, only the region player's moves, up to ply 30, at least 3 games per position. At a position each region contributes
  its own move distribution scaled by `n / (n + 5)` (n = that region's games there), all regions with equal weight (`region_weights`). The file keeps every
  region's raw move counts per position (`regions`) for milestone 3.5; `moves` holds the blended weights; the engine's `Book` class reads it unchanged.
  Where regions overlap the split follows from those rules, but a thin region is absent from most deep positions (its voice there is zero), so France and
  China dominate the average and Korea, Japan and Singapore are heard mostly near the start. Milestone 3.5's per-player repertoires will draw on the per-region counts.
- **Style (5.3):** the engine applies four per-phase move features (`capture`, `check`, `castle`, `pawn_push`). For each, a region's propensity is how
  often it played the feature divided by how often a random legal move would have; its weight is that divided by the baseline's, the log shrunk by `n / (n + 50)`, limited to
  0.6-1.6, geometric mean over regions. Only region players rated 2300+ are compared, because the baseline is 2300+ masters (a weaker, older region sample would
  measure skill, which Maia already models). Result: weights between about 0.96 and 1.07: at that level these regions differ little from the baseline on these
  four features. Other habits (castling timing, queen trades by move 25, pawn storms, trades when ahead or behind by material, open and closed centres, game length,
  endgame reach) are measured per region in `style.habits.json` and only describe the games. **Not measured:** sacrifices (needs Stockfish evals).
- **Use:** `config-blended.toml` points the book at `data/blend_book.json` and `[style] file` at `data/style.toml` (the config loader merges that file's
  `[style.<phase>]` values; a missing file is ignored). `config.toml` itself still uses the placeholder sample book, so the tests do not depend on `data/`.
- **Report:** `corpus_report.md` gives games and players per region and era, sources, top openings by the actual first six plies (the sources' ECO tags are
  unreliable), the Bengal before 1900 check, each region's share of the book and what was dropped, with credits. It is for the user only.

**Addendum I: done** (1 Dec 2026, overnight session; milestone 3.5 not started). Choices made while building it (not locked):

- **I2, Maia's rating knob (`tools/maia_rating_probe.py`, 1,000 positions):** it is weak between neighbouring ratings. Maia at 1500, 1600, 1700, 1800 and 1900 differ by about 0.03 total variation distance and change their top move in 3-4%
  of positions; 1100 vs 1500 and 1900 vs 2300 are about 0.12 apart (17-18%). Expected Stockfish loss of Maia's move falls only about 2.5 cp per 100 rating points (77 cp at 1100, 63 at 1500, 53 at 1900, 45 at 2300).
- **I3, Maia proposes (`moodfish/decide.py`):** K = `selection.candidate_set_size` distinct moves are sampled from Maia at the effective rating with the seeded `maia` stream and scored by Stockfish; the ones inside the limit
  are chosen by Maia probability x style weight, Stockfish's top move damped by `best_move_weight`; if none is inside, Maia's next most likely move inside the limit (`selection_fallback` = `maia_list`), else Stockfish's best move
  (`stockfish_best`). `veto.max_loss_cp` is a per-phase table of anchor ratings (1100, 1700, 2300), interpolated and flat beyond the ends; the stand-in prior (no Maia) keeps the old rule. `tilt.veto_extra_cp` is 0.
  **The fit to "base 1500 about even with Maia 1500" is not reachable by the limit alone** (`tools/fit_limit.py`; 100 games each): first-guess anchors 94.5%, three times looser 83%, effectively no limit 75%, no limit and no phase ramp 66.5%,
  no limit and K=1 60%, no limit, K=1 and no ramp 47.5%. Sampling three moves and then weighting by probability sharpens Maia's distribution (about +13 points) and the +500 endgame ramp adds about +9. The anchors in `config.toml` are the
  x2 set; with them base 1100 / 1500 / 1900 score 71% / 86.5% / 94.5% against Maia 1500, so the rating is a working lever. Ordinary moves may lose 150 cp or more at low ratings and are reported apart from the dice blunders.
- **I4, re-baseline:** roll rates default 0.20, beginner 0.24, strong 0.15 (games with a blunder 48%, 74%, 20% against 50%, 80%, 25%; 200 games each). The default run is committed as `reports/baseline-before-3.5`. Against the milestone 2 final run:
  strength about 1890 (was 2480) on Stockfish's scale, middlegame loss 53 cp (was 29), ordinary 150+ cp mistakes 5.5% of moves (was about 1%), tilt's extra loss +19 cp without any window widening (was +8). Form and session effects still do not
  reach play (form vs loss r -0.14 to +0.02; neighbouring games in a session r +0.03, interval -0.13 to +0.18).
- **I5, report:** session checks judged on play with 95% intervals; judge depth 12 with a depth-20 re-check of every move rated 100 cp or worse; Maia's own moves judged as a human yardstick; book exit ply and reason; every warning and failure
  named in the summary; mate misses labelled `mate_kept` / `mate_lost` at depth 20; the mate test compares Moodfish's fastest / slower / no-mate split with Maia's at the same rating (report only). The harness has a 90 s watchdog per engine move.
- **I6, attribution:** no source records the federation at game time; team tags that name another country's national team drop the region label; `tools/audit_players.py` flags region players whose FIDE ID block belongs to another federation
  (a likely transfer), and the busiest players and a random sample were checked by web lookups, with exceptions added. Remaining error on the sample: France 0.4% confirmed (upper bound 1.8%), Singapore 0%, Japan 0% confirmed (upper bound 12%), South Korea 3.9%
  confirmed before one player was fixed (upper bound 14%).
- **I7:** `find_mate_probability` is the chance of playing a mating move that Moodfish's own search sees; a miss is chosen from Maia's top non-mating moves, so it may leave a slower mate. The birth-year column is gone from the West Bengal list;
  the milestone 3 summary is committed in `reports/`; the preset mate settings stay until milestone 5.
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
- **Downloads:** the normal connection is about 30 Mbps, and the user can buy a one-hour, 200–300 Mbps top-up.
  - Before the first big download, write one list of every download the project needs (what, source, size) and one script that fetches it all into a local folder. That covers Python wheels (use `pip download` for later offline installs), Stockfish 19, PyTorch for CPU and for ROCm, Maia models, the FIDE player list and the game databases. The user can then run everything inside that hour.
  - Don't download Lichess's monthly full-database dumps; they're huge and this project doesn't need them.
- **AMD GPU:** the Ryzen has integrated graphics too, so check that PyTorch selects the RX 9070 XT before any training run.

## 10. References

- Stockfish: https://stockfishchess.org
- Maia-3: https://github.com/CSSLab/maia3 (UCI options `Elo`, `SelfElo`, `OppoElo`, `Temperature`, `TopP`; models 5M / 23M / 79M)
- Maia-2: https://github.com/CSSLab/maia2
- maia-individual: https://github.com/CSSLab/maia-individual
- Maia4All paper: https://arxiv.org/abs/2507.21488
- FIDE player lists: https://ratings.fide.com/download_lists.phtml
- Lichess broadcast PGN export: `GET https://lichess.org/api/broadcast/{broadcastId}.pgn`
- python-chess documentation: https://python-chess.readthedocs.io

---

## Addendum A: MOODFISH-RT — repertoire, clock and human thinking patterns

> Appended on 30 Nov 2026 at the user's request ("delta-only, append to the spec"). A1–A15 are the user's text, with light formatting only. Where this addendum conflicts with sections 1–10, the addendum wins.

### A0. Use (user decision)

Changed in Addendum J1. MOODFISH-RT runs offline only. Moodfish is for fun, played locally in a chess app on the user's PC, and it can also generate simulated games. Building a cheat detector is no longer a goal; those parts are parked (J2). It is never used in online games against people.

### How this addendum's references map onto this brief

| Addendum says | In this brief |
|---|---|
| MOODFISH-RT | This project, run offline by a `moodfish-rt` CLI that generates labelled games (A15) |
| `book.py` | The book step in §3 and the blended book from §5.3 |
| M5 (selection) | §3 step 8 (normal move) |
| M6 (`consult`) | Not defined in this brief yet: decides on each move whether the simulated player checks the engine, and why |
| M7 (blunders) | §3 step 6 and the blunder dice in §4 |
| M9 (mate probe) | §3 step 7 |
| M10 (timing) | The new `timing.py` (A4) |
| §6 pipeline | §3 "Move decision, every move", replaced by A10 |
| §8 labels | Fields in the per-move JSONL log (A9 lists the new ones) |
| §9 config | §6 Configuration. Keys are shown here in JSON; use the same names in `config.toml`: `timing_add` → `[timing]`, `selection_add` → `[selection]` (the brief's `[veto]`), `blunder_add` → `[blunders]` |
| §15 acceptance tests | §8 Acceptance checks |
| `target` rating, `phase_boost` | `base_elo` and the phase ramp (§4) |
| `cp_loss_max_by_bin` | The veto window `max_loss_cp`, keyed by complexity bin as well as phase |
| Build-order step 3.5 | New milestone 3.5, after the data pipeline (3) and before packaging (4) and tuning (5) |

This brief doesn't yet define these terms used below: `consult` (M6), `complexity_bin`, `in_distribution`, the human profile corpus, the residual report and archetypes. Agree definitions with the user before milestone 3.5. Working assumptions are in "Implementation notes and open points" at the end.

### Overview

This turns MOODFISH-RT from "Maia plus filters" into a player with a *repertoire*, a *clock*, and *human thinking patterns*. Three architectural changes: opening play and non-opening play become separate regimes; selection samples from a **candidate set** not the full Maia policy; timing becomes **clock management**, not a flat function of complexity.

### A1. Purpose amendment

Add to §1: MOODFISH-RT must model a **human player with a narrow repertoire** (1–3 White systems, 1–2 Black defenses, consistently played), not a master book. In-book play is fast, accurate, memorized. Out-of-book play is slow, variable, less accurate. The in-book → out-of-book transition is a regime change in both quality and timing, and must be modeled explicitly.

### A2. New module: `repertoire.py` (replaces `book.py`)

- Per-player repertoire: `{white: [system...], black: [defense...]}`, 1–3 / 1–2, seed-selected per player (same across games).
- Each system: line tree, per-line depth, in-book error rate.
- In-book play: play book move w.p. `1 − in_book_error_rate`; else play a Maia-sampled move at `effective_rating` (imperfect memory), still logged as `in_repertoire: true` if ply ≤ line depth.
- Book exit triggers: opponent deviation (`book_exit_reason: "deviation"`) or line depth exhausted (`"memory_end"`). Log `book_exit_ply`, `book_exit_reason`.
- Default depth 6–15 plies per line; configurable.
- Config: `repertoire:{white_systems, black_defenses, in_book_error_rate, depth_range}`.
- Consistent vs varied repertoire is an archetype toggle (for testing detector's repertoire-correlation signal).

### A3. New module: `clock.py`

Simulated clock, not simulated "think time."

- Config: `clock:{initial_ms, increment_ms, zeitnot_threshold_ms, zeitnot_quality_penalty_cp}`.
- Per move: allocate `think_ms` from a policy (A4). Deduct from clock, add increment.
- When `clock_remaining < zeitnot_threshold_ms`, set `zeitnot_active: true` and widen M5 acceptance window by `zeitnot_quality_penalty_cp`; raise blunder rate by `zeitnot_blunder_multiplier`.
- Log per move: `clock_remaining_ms`, `think_ms`, `zeitnot_active`.

### A4. Expanded `timing.py` — think-time allocation

`think_ms = f(phase, in_book, complexity, eval_swing, clock_remaining, novelty)`, then jittered.

- **In-book:** fast (`base_ms * 0.3`), low variance.
- **Out-of-book transition (first 3 plies after exit):** slow (`base_ms * 2.0`), high variance — the human is now thinking.
- **Middlegame:** slow in high complexity and high eval-swing; fast in quiet.
- **Endgame:** fast in known patterns (tablebase-adjacent if `in_distribution` and low complexity); slow in complex endgames.
- **Zeitnot:** `think_ms = min(think_ms, clock_remaining * 0.15)`; jitter collapses.
- **Long-think-then-blunder** (new): w.p. `long_think_probability`, draw `think_ms` from the top decile of the distribution and *then* play a move from the bottom quartile of Maia (not a forced blunder — just a mediocre move). This is the human "I thought for 8 minutes and played badly" tell; it creates a *negative* time–quality correlation in a small subset. Log `long_think_fired: true`.
- Config: `timing:{base_ms, per_complexity_ms, in_book_multiplier, exit_multiplier, jitter_ms, long_think_probability, long_think_threshold_ms}`.

### A5. Modified M5 — candidate-set selection

Replace "sample from Maia policy" with "sample from a small candidate set," because humans consider 2–4 moves, not the full policy.

1. Sample `K = candidate_set_size` (config, 2–4) distinct moves from Maia at `effective_rating`, temperature-scaled.
2. This is the human's *considered set* — no move outside it is ever played, even if in-distribution. This prevents MOODFISH from playing a statistically-plausible move no human would actually consider.
3. Weight candidates by Maia prob; if candidate == SF top-1, weight *= `engine_top1_penalty`.
4. If consult: eval candidates, reject any with `cp_loss > window(bin, zeitnot)`, resample within candidate set.
5. If no consult: reject if `!in_distribution`, resample within candidate set.
6. If candidate set exhausted, fall back to highest-prob in-dist candidate; log `selection_fallback`.

- Novelty modifier: when `novelty_score > threshold` (out-of-book, no pattern match), widen window by `novelty_penalty_cp` — humans play worse in unfamiliar positions.
- Config additions: `selection.candidate_set_size`, `selection.novelty_penalty_cp`, `selection.novelty_threshold`.

### A6. New module: `novelty.py`

Cheap proxy for "has this human seen this kind of position": distance from repertoire lines + distance from any position in the human profile corpus. Output `novelty_score ∈ [0,1]`. Used by M5 (window widening) and M10 (think-time). Log per move.

### A7. Modified M7 — blunder additions

- Zeitnot: multiply `rate_by_phase` by `zeitnot_blunder_multiplier` when `zeitnot_active`.
- Post-exit spike: for 3 plies after `book_exit_reason == "deviation"`, multiply by `exit_blunder_multiplier` (humans blunder more right after being surprised out of book).
- Long-think-then-blunder handled in M10, not here.

### A8. New config keys (append to §9)

```json
{
  "repertoire": {"white_systems": [...], "black_defenses": [...],
    "in_book_error_rate": 0.05, "depth_range": [6, 15], "consistent": true},
  "clock": {"initial_ms": 300000, "increment_ms": 3000,
    "zeitnot_threshold_ms": 60000, "zeitnot_quality_penalty_cp": 60,
    "zeitnot_blunder_multiplier": 1.8},
  "timing_add": {"in_book_multiplier": 0.3, "exit_multiplier": 2.0,
    "long_think_probability": 0.04, "long_think_threshold_ms": 45000},
  "selection_add": {"candidate_set_size": 3, "novelty_penalty_cp": 40,
    "novelty_threshold": 0.6},
  "blunder_add": {"exit_blunder_multiplier": 1.6}
}
```

### A9. New labels (append to §8)

Per move, add: `in_repertoire`, `repertoire_system`, `book_exit_reason`, `novelty_score`, `candidate_set_size`, `candidate_set` (array), `think_ms`, `clock_remaining_ms`, `zeitnot_active`, `long_think_fired`.

### A10. Modified pipeline (replaces §6)

1. Repertoire lookup: if in-repertoire and ply ≤ depth → play book move w.p. `1 − in_book_error_rate`; log; return. Else continue.
2. Phase, complexity_bin, novelty_score.
3. `effective_rating = target + phase_boost + form − tilt` (fatigue folded into form drift).
4. `consult, reason = M6`.
5. Mate probe (M9).
6. Candidate set (K), M5 selection with window = `cp_loss_max_by_bin[bin] + novelty_penalty(if novel) + zeitnot_penalty(if zeitnot)`.
7. Compute `think_ms` (M10). If `long_think_fired`, draw `think_ms` from top decile and downgrade selection to bottom quartile of Maia within candidate set.
8. Clock tick. Update `zeitnot_active`.
9. Log all fields; emit `bestmove`.

### A11. New acceptance tests (append to §15)

- **Repertoire consistency:** across 100 games, White opening move at ply 1 is identical (config `consistent: true`); same for ply 2–6 within `depth_range`.
- **Regime change:** in-book accuracy (cp-loss mean) < out-of-book accuracy; in-book think_ms < out-of-book think_ms; both differences statistically significant (p<0.01).
- **Clock conservation:** mean `clock_remaining_ms` at game end within 10% of `initial_ms * expected_remaining_fraction` for the time control.
- **Zeitnot effect:** blunder rate when `zeitnot_active` > 1.5× baseline blunder rate.
- **Long-think-then-blunder:** mean cp-loss on `long_think_fired` moves > mean cp-loss on non-long-think moves (the negative time-quality correlation is present).
- **Candidate set:** `chosen_move ∈ candidate_set` for every ply, and `candidate_set` size ≤ `candidate_set_size`.
- **Novelty:** out-of-book `novelty_score` > in-book `novelty_score` on average; window widening correlates with novelty.

### A12. New archetypes

Add: `repertoire_narrow` (consistent, 1 system per color, deep) · `repertoire_varied` (varied, 3 systems, shallow — tests detector's repertoire-correlation signal) · `slow_thinker` (high `base_ms`, long thinks, high quality) · `fast_blitzer` (low `base_ms`, high blunder rate, high `zeitnot_blunder_multiplier`).

### A13. Build-order insert

Insert as step **3.5** (between current 3 and 4): `repertoire.py` + `clock.py` + expanded `timing.py` + `novelty.py` + candidate-set in M5. These must land before residual report tuning, because they change the acceptance-window math.

### A14. Deep rationale (why this matters for the residual report)

The residual report now exposes two new discrimination axes for the detector builder:

1. **Regime-change signature:** the shape of the accuracy-vs-ply and time-vs-ply curves around the book-exit ply. A real human has a smooth-ish decline; a naive cheater has a cliff or no change at all. MOODFISH-RT's job is to make this decline *look like a human's*, and the residual report flags any remaining cliff.
2. **Time–quality correlation:** real humans have mostly positive (longer think → better move) with a small negative tail (long-think-then-blunder). Engine users have flat or pure-positive. The residual report's `autocorr(think_ms, cp_loss)` metric is the detector target.

### A15. Seeding, replay and cross-game independence

- When seed is unspecified, draw 32 bytes from OS entropy (`secrets.token_bytes(32)`).
- Per-game seed = `sha256(master_seed ‖ game_index)` truncated to 128 bits.
- Per-stream seed = `HMAC-SHA256(game_seed, stream_name)` for `{form, blunder, tilt, book, maia, rejection, timing, consult}` — no stream shares entropy with another.
- Residual report gains a cross-game autocorrelation check: lag-1/lag-2 r on blunder timing, opening choice, think-time mean, accuracy. Flag if |r| > 0.1.

Config change:

```json
"seed": {"mode": "fixed", "value": 12345}
// or
"seed": {"mode": "entropy"}
```

`entropy` draws 32 bytes from OS and logs hex to manifest. Both modes use the same SHA-256/HMAC derivation — the derivation is what separates games, not the seed value.

CLI:

```text
moodfish-rt generate --config ... --seed entropy   # fresh corpus, seed logged
moodfish-rt generate --config ... --seed 12345    # reproducible
moodfish-rt replay   --game-id ... --run-dir ...  # uses logged seed
```

### Implementation notes and open points (added when appending)

1. **Repertoires need a per-player seed.** A2 picks the repertoire once per player and keeps it across games, but A15 only derives per-game and per-stream seeds. Derive a separate per-player seed for choosing systems, for example `sha256(master_seed ‖ "player" ‖ player_id)`. The per-game `book` stream then only picks lines inside those systems.
2. **Pin the seed encodings so replays match.**
   - Encode `game_index` as 8 bytes, big-endian.
   - In fixed mode, set `master_seed = sha256(decimal string of value)`, so both modes feed 32 bytes into the same derivation.
   - Encode stream names as UTF-8.
   - Seed each PRNG (for example NumPy `PCG64`) from the first 16 bytes of its HMAC output.
3. **Sample Maia in our own code.** Get probabilities from the sidecar and sample with the `maia` stream. Maia-3's own `Temperature`/`TopP` sampling would bypass the seeds.
4. **Opening-choice autocorrelation can be undefined.** With `consistent: true` and one system per colour, the opening series is constant, so lag-1/lag-2 r is undefined. Report it as N/A rather than flagging it. Opening choice is categorical, so encode it first (for example, "same system as the previous game") before computing r.
5. **Long-think downgrade:** assumed to stay inside the candidate set and the acceptance window, so it produces a mediocre move rather than a blunder (A4 says it is "not a forced blunder").
6. **A10 step 1, when the `in_book_error_rate` roll fails:** assumed to continue through steps 2–9 with `in_repertoire: true`, as A2 describes.
7. **A11:**
   - Read "in-book accuracy (cp-loss mean) < out-of-book" as "mean cp-loss in book < mean cp-loss out of book".
   - Use a non-parametric test (for example Mann–Whitney U) for the p < 0.01 checks.
   - Measure `expected_remaining_fraction` per time control from the human corpus.
8. **The UCI `Seed` option (§6):** 0 maps to `{"mode": "entropy"}`; any other value N maps to `{"mode": "fixed", "value": N}`.

### A16. Session model (replaces per-game form)

User's delta:

> `form` is per-game with `drift_per_game_cp`. Replace with a session model: `session_length ~ N(μ,σ)`, `warmup_games`, `fatigue_rate_cp_per_game`, `recovery_after_break`. Games within a session must correlate; games across sessions must not (unless the model includes learning).

How it applies to this brief (expanded when appending; the items marked *assumption* need the user's confirmation):

- **What it replaces:** the per-game form roll in §4, `form` in A10 step 3, and "fatigue folded into form drift".
- **Sessions:** the generator plays games in sessions. Each session draws `session_length ~ N(session_length_mean, session_length_sd)`, rounded to a whole number and at least 1. It also draws a session form offset that all of its games share. That shared state is what makes games within a session correlate.
- **Form of one game:**
  - start from the session form offset;
  - subtract a warm-up penalty during the first `warmup_games` games, fading to 0;
  - subtract `fatigue_rate_cp_per_game` × the number of games already played in the session;
  - add small per-game noise from the `form` stream.
- **Breaks:** a session can include short breaks between games (*assumption*). Each break removes a `recovery_after_break` fraction of the fatigue built up so far. *(Settled in Addendum D2.)*
- **Independence across sessions:** each session draws its own state from its own seed, and fatigue resets fully between sessions. An optional `learning_cp_per_session` adds a slow trend across sessions. Its default is 0, which means nothing carries over from one session to the next.
- **How the cp amounts are applied** (*assumption*): a positive session form raises the effective rating (A10 step 3). Fatigue and warm-up penalties widen the acceptance window by their cp amount (A10 step 6). Confirm whether they should also lower the effective rating. *(Settled in Addendum D1: session form is in Elo; fatigue and warm-up only widen the window.)*

Config (names from the delta; keys marked "added" make the model complete; all values are starting points to tune):

```json
"session": {
  "session_length_mean": 6, "session_length_sd": 2,
  "warmup_games": 1,
  "fatigue_rate_cp_per_game": 8,
  "recovery_after_break": 0.5,
  "warmup_penalty_cp": 30,        // added: size of the warm-up penalty
  "session_form_sd_cp": 25,       // superseded by Addendum D1: session_form_sd_elo = 50
  "break_probability": 0.15,      // added: chance of a break between two games in a session
  "learning_cp_per_session": 0    // added: 0 = sessions are independent
}
```

Seeding (extends A15):

- `session_seed = sha256(master_seed ‖ "session" ‖ session_index)`, with its own `session` stream for the session's length, form and breaks.
- Per-game seeds stay as defined in A15.
- Record each game's `session_index` and `game_in_session` in the manifest, so `replay` can rebuild the session state.

Labels (extends A9). Per game: `session_index`, `game_in_session`, `session_length`, `session_form_cp`, `fatigue_cp`, `warmup_active`, `after_break`.

Amendment to A15's cross-game autocorrelation check. Correlation within a session is now intended, so:

- The |r| > 0.1 flag applies only across session boundaries: between consecutive sessions' mean values, and between the last game of one session and the first game of the next.
- Within a session, compare lag-1 and lag-2 r against the human profile corpus, not against zero.

Acceptance tests (derived from the delta's requirements):

- **Within-session correlation:** lag-1 r of per-game accuracy inside sessions is positive and significant.
- **Independence across sessions:** with `learning_cp_per_session` at 0, consecutive sessions' mean accuracy, mean think time and blunder count all have |r| ≤ 0.1.
- **Fatigue:** after the warm-up games, mean cp-loss rises with the game's position in the session.
- **Warm-up:** the first `warmup_games` games of a session have higher mean cp-loss than the games straight after them.
- **Breaks:** on average, the game right after a break has lower cp-loss than the game before it.

---

## Addendum C: build order v1.5 and acceptance tests (C17–C18)

> Appended on 30 Nov 2026 at the user's request. C17 and C18 are the user's text, with light formatting only. They refer to items C1–C13, build steps 9.5–9.7, "v1.5" and a "v2 memory store", none of which are in this brief yet. Ask the user for the definitions of C1–C16 before starting step 9.5.
>
> **Parked by Addendum J2 (1 Dec 2026):** don't build steps 9.5–9.7. J2 lists the few items that aren't decided yet.

### How these references map onto this brief

| C17/C18 says | In this brief |
|---|---|
| Steps 9.5–9.7 (v1.5) | After milestone 5 (simulator and tuning), before milestone 6 (retraining) |
| v2 memory store | Not defined in this brief |
| §15 acceptance tests | §8 Acceptance checks, plus the tests in Addendum A |
| C1 detector loop, C2 account/session, C3 outcome, C4 profile filter, C5 rating blend, C6 log-normal timing, C7 seed sweep, C8 config validation, C9 SF cache + parallelism, C11 ref agreement, C12 rating distribution, C13 autocorrelation | Not defined in this brief yet. These existing parts look closest (guesses to confirm): C2 ↔ A16 sessions; C4 ↔ the human profile corpus; C6 ↔ A4 timing; C7 ↔ A15 seeding; C13 ↔ the A15/A16 autocorrelation checks |

### C17. Build-order insert (v1.5, before v2 memory)

Insert as step **9.5** (before memory store): C4 (profile filter), C8 (config validation), C9 (SF cache + parallelism). Then **step 9.6**: C2 (account/session), C3 (outcome), C5 (rating blend), C6 (log-normal timing). Then **step 9.7**: C1 (detector loop), C13 (autocorrelation), C11 (ref agreement), C7 (seed sweep), C12 (rating distribution). Then v2 memory store as before.

### C18. Acceptance tests (append to §15)

- Session correlation: within-session form r > 0.2; across-session r < 0.05.
- Rating trajectory: account IPR within ±50 of `account_rating_at_game_time` for ≥80% of games.
- Outcome realism: resign rate within ±15% of config; draw rate within ±15%; forfeit rate within ±20%.
- Profile contamination: filter rejects ≥2% of raw corpus (cheaters exist).
- Rating blend: novelty positions show mean cp-loss higher than non-novelty (leakage present).
- Log-normal timing: per-game think_ms skew > 0.5, P99/P50 > 3.0.
- Seed sweep: between-seed variance of residual metrics < config tolerance.
- Config consistency: all listed contradictions raise on `validate`.
- Ref-detector agreement: ≥1 game per 100 has high residual flags + low ref scores (unknown-unknown surfaced).
- Autocorrelation: |lag-1 r| < 0.1 on blunder timing and opening choice across 100 games.

### Notes when appending

1. **Session thresholds:** C18's "within-session form r > 0.2; across-session r < 0.05" replaces A16's looser tests (positive and significant; |r| ≤ 0.1). Read "across-session r < 0.05" as |r| < 0.05.
2. **Autocorrelation and sessions:**
   - |lag-1 r| < 0.1 on blunder timing across 100 games only holds if blunder rates don't depend on session form or fatigue. Keep session effects on the rating and the acceptance window (A16), not on the blunder dice.
   - Opening choice can't correlate when it never changes (`consistent: true` with one system per colour). Report it as N/A, as in Addendum A note 4.
3. **IPR:** "account IPR" (intrinsic performance rating) isn't defined here. Agree how to compute it, for example as a rating fitted from cp-loss on the human profile corpus.
4. **Outcome realism:** the tolerances are read as relative. For example, a configured 10% draw rate passes between 8.5% and 11.5%.
5. **Profile contamination floor:** requiring the filter to reject at least 2% depends on the corpus. The 7-region corpus (§5) is mostly over-the-board master games, which may contain far fewer engine users than online play, so a fixed 2% floor could force over-rejection there. Consider making the floor configurable per corpus.
6. **Seed sweep and config validation:** these need a config key for the tolerance and the list of residual metrics (C7), plus the list of contradictions that `validate` must catch (C8).
7. **Reference detector:** "low ref scores" needs the reference detector from C11.

---

## Addendum D: decisions settled before milestone 1.5 (30 Nov 2026)

> These answer Claude Code's six questions after milestone 1, as reviewed and agreed with the user. They supersede earlier text where they differ.

### D1. Units and session settings

- Session form is in Elo and moves the effective rating.
- Fatigue and warm-up are in cp. They only widen the acceptance window; they don't lower the rating.
- `[session]` fields (these replace A16's key names where they differ):
  - `session_form_sd_elo` (start at 50) and `per_game_noise_elo` (start at 20);
  - `session_length_games_mean` and `session_length_games_sd`;
  - `warmup_games` and `warmup_penalty_cp`;
  - `fatigue_rate_cp_per_game` and `recovery_after_break`;
  - `session_gap_new_minutes` (30) and `session_gap_break_minutes` (5);
  - generator only: `break_probability` and `learning_cp_per_session` (default 0).

### D2. Sessions and games in GUI play

- **New game:** `ucinewgame`, or a position whose move history doesn't continue the previous position's. Never a time gap: a human can think for more than 5 minutes inside one game.
- **Gaps between games:** more than 30 minutes starts a new session; 5–30 minutes counts as a break.
- **State file:** `%APPDATA%\moodfish\session.json` on Windows. On Linux, `$XDG_DATA_HOME/moodfish/session.json`, or `~/.local/share/moodfish/session.json` if `XDG_DATA_HOME` is unset.
- The N(μ, σ) session length applies only in `moodfish-rt generate`.

### D3. Clock

- In GUI play there's no waiting. The simulated clock and `think_ms` apply only in `moodfish-rt generate`.

### D4. Blunders and tilt

- The blunder roll comes before the mate probe (between A10 steps 4 and 5).
- If the roll fires and no move fits, there's no blunder this move. The per-game count isn't used up, and the next move rolls at the normal chance, with no catch-up.
- **Until milestone 3.5:** normal moves come from Stockfish's candidates inside the veto window. Blunders come from the glance candidates, as now. Never take blunders from the veto-window pool: it's capped below the 150 cp blunder minimum, so blunders would almost never happen.
- **From milestone 3.5**, when the blunder roll fires:
  1. Look for a losing move inside the K Maia-sampled moves. If one is in the blunder range, play it.
  2. Otherwise, replace the lowest-probability move in the set with the glance blunder before choosing, then play it. The set size stays K.
  3. Log `candidate_set_source`: `"maia"` or `"glance_swap"`.
  4. Never append a move to `candidate_set` after the fact. The A11 checks (`chosen_move ∈ candidate_set`, and size ≤ `candidate_set_size`) must hold without exceptions.
- **Tilt** lowers the effective rating only. Section 4's +60 cp window widening is dropped.
- **Mate misses:** at 1.5 they happen only through blunders, so the miss rate on forced-mate positions is roughly the blunder rate. Measure it in the test report and document it. Calibrate it once M9's find-mate probability is defined.

### D5. Consult and fallback

- **Consult placeholder:** a per-preset `consult_rate`, logged with a reason on every move. The default is 1.0, which is the current behaviour. It stands in for M6's random policy; the full spec's five consult policies replace it at 3.5.
- **`selection_fallback`:** Stockfish's best move until 3.5, then the highest-probability in-distribution candidate after A5. Log which one fired.

### D6. Naming

- M-numbers (M6 consult, M9 mate probe) refer to the fuller MOODFISH-RT spec. A-numbers are this brief's addenda: A6 is novelty and A9 is the labels.

### D7. Test report scope at milestone 1.5

- **Basic checks:** strength range, blunder-free share, blunder phase, accuracy by phase, tilt, book use, variety, errors.
- **C18 checks that can run now:** session correlation (once A16 is in), blunder-timing and opening autocorrelation, and the mate-miss rate via blunders.
- **Seed sweep and config consistency:** only once C7's tolerance and metric list and C8's contradiction list are defined.
- **Everything else:** report it as "not yet built — milestone 3.5 or later", so the baseline is honest.

### D8. Work order for the next Claude Code session

1. Build milestone 1.5 (the test report) and run it on milestone 1 as the baseline.
2. Implement what doesn't need Maia or the corpus:
   - A16 sessions, following D1–D2;
   - A15 seeding, with the seed logged;
   - the run manifest and labels (A9 and A16);
   - the blunder and tilt changes in D4;
   - consult logging (D5).
3. Leave A5 candidate sets and the A10 window formula for milestone 3.5, as A13 says.
4. Re-run the report, compare it with the baseline in plain English, and stop.

---

## Addendum E: decisions after the milestone 1.5 report (1 Dec 2026)

> Based on the 200-game before/after report. These supersede earlier text where they differ.

### E1. Downloads before milestone 2

- Before milestone 2, write one download list (what, source, size) and one script. The script fetches everything milestones 2 and 3 need into a folder outside the repo:
  - PyTorch (CPU build);
  - the Maia-3 package and models;
  - the Maia-2 package and weights, as a fallback;
  - the FIDE player list;
  - the game databases from section 5.2.
- Show the user the list with its total size, then stop. The user runs the script during a one-hour, high-speed top-up.
- The downloads for milestone 6 (ROCm PyTorch for training) come later, in a separate top-up.

### E2. Maia for play

- Start with Maia-3's 5M model on the CPU.
- Also time the 23M model on the CPU, and use it if each position still takes under about 0.5 s.
- The GPU isn't used for play.

### E3. Blunder rate

- The 1.5 report found that only 37 of the 100 games that planned a blunder actually made one. As a result, 82% of games had no blunder, against a target of about 50%.
- Re-tune straight after milestone 2, not at milestone 5, because Maia changes which blunder moves are available.
- Raise `chance_per_move`, and widen the glance search if needed, until the share of blunder-free games is within 10 percentage points of `clean_game_chance` (§8).
- Keep D4's no-catch-up rule.

### E4. Across-session independence check

- A 200-game run has only about 33 sittings, which can't pin r down to ±0.05. So the check reports a 95% confidence interval instead of a bare r:
  - pass if the interval lies within −0.1 to +0.1;
  - fail if the interval lies entirely outside −0.05 to +0.05;
  - otherwise report "undecided: more sittings needed".
- Independence comes from the seeding (A15), so it can also be tested directly. Add a unit test that no session state carries over from one sitting to the next.
- C18's strict |r| < 0.05 is checked in an occasional large run before a corpus is frozen. That needs roughly 1,500 or more sittings, which is about 9,000 games.

### E5. Accidental big mistakes

- 1.6% of moves lose a lot without the blunder dice choosing them.
- After milestone 2, run the report once with a deeper veto search, to see whether search depth is the cause, and report the result. Don't tune for it yet.

### E6. Order

1. Do E1: write the download list and script, then stop.
2. After the user has run the script, do milestone 2, following E2.
3. Re-tune blunders (E3) and run the report. Compare it with the 1.5 report in plain English, including strength, form and tilt (which should respond once Maia is in) and E5's depth check. Then stop.

---

## Addendum F: additions for milestone 2 (1 Dec 2026)

> Additions from a review of the 1.5 report, checked and agreed with the user. They add to Addendum E and don't change it, except that F5 replaces steps 2–3 of E6.

### F1. Mate finding (M9's find roll), added in milestone 2

- **Find roll:** when we have a forced mate and no blunder was played, play the fastest mate with probability `find_mate_probability` (default 0.85, set per preset).
- **Deliberate miss (the roll fails).** Normally a miss would be impossible: next to a mate, every other move looks like a huge loss, so the veto rejects them all and the fallback plays the mate. So, for this move only:
  - Bypass the cp-loss window and the `in_distribution` check.
  - Keep the filter against moves that let the opponent mate. A miss must not become a blunder into mate unless a separate blunder roll chose it.
  - Pick the miss from moves a human would consider, weighted by Maia's probability:
    - in milestone 2, Maia's top K non-mating moves (K = `candidate_set_size`);
    - from milestone 3.5, the A5 considered set;
    - if Maia isn't available, the glance candidates.

    Never pick from all legal moves: a human who misses a mate usually plays a move that looks reasonable.
  - Log `mate_miss_override: true` and `mate_miss_source` (`maia_top`, `candidate_set` or `glance`).
- **Blocked miss:** if every eligible move either mates or lets the opponent mate, play the mate. Log `mate_miss_blocked` with the reason: `candidate_set_exhausted` or `all_unsafe`. Never fall back to a random non-mating move.
- **Blunders in mate positions:** if a blunder roll fires but every in-range candidate lets the opponent mate, no blunder is played. Log it with F2's reason `allows_mate` (the review calls it `blunder_suppressed_by_mate_filter`), and count it as not played.
- **Mate-in-1:** if tuning shows unrealistically many missed mate-in-1s, split `find_mate_probability` by mate length.
- **Test:** build mate-in-2 and mate-in-3 positions and run at least 200 trials of each, with blunders off. A move that keeps a forced mate counts as finding it.
  - The find rate is within 5 percentage points of `find_mate_probability`.
  - Every miss comes from its logged source.
  - No miss lets the opponent mate.
- **Report:** replace "forced checkmates missed: none ✅" with the measured mate-miss rate next to the expected rate, `blunder + (1 − blunder) × (1 − find_mate_probability)` (D4). Count deliberate misses separately from blunders. The 1.5 baseline reads 0 because it had no find roll; that's expected at that stage, not a pass.

### F2. Blunder diagnostics before the re-tune (E3)

- **Log every blunder roll.** Log whether it fired. When it fired but no blunder was played, also log a reason code:
  - `no_move_in_range`: no glance candidate was in the blunder loss range;
  - `allows_mate`: every in-range candidate lets the opponent mate;
  - from milestone 3.5, also `not_in_candidate_set` and `not_in_distribution`;
  - `other`, with a note.
- **Report per preset:**
  - rolls fired per game;
  - blunders played per game;
  - the execution rate (played ÷ fired);
  - the breakdown of reason codes.
- **Re-tune in two steps:**
  1. Fix execution first: glance width and depth, and the loss band.
  2. Then set the roll rate (`chance_per_move`) to reach the F3 target.

### F3. Blunder metric and targets

- **Metric:** the share of games with at least one blunder, P(≥1), plus the blunders per blundering game compared with [min, max].
- **Target, per preset or archetype:** 1 − that preset's `clean_game_chance`, within 10 percentage points. Each preset gets its own target this way. The review's archetype names (`subtle_human`, `noisy_tilt`) aren't defined in this brief.
- **1.5 value (default preset):** 37 of 200 games, P(≥1) = 0.185, against a target of 0.5. All 37 were among the 100 games that planned a blunder ("37 of 100"), so the 82% blunder-free figure and the 37 agree.

### F4. What the 1.5 baseline does and doesn't show

- **Verified at 1.5:**
  - no crashes, illegal moves or timeouts;
  - variety between games and book use;
  - no repeating pattern between games;
  - seed replay, where a test covers it;
  - the endgame is the most accurate phase.
- **Expected values at 1.5, not passes:**
  - 0 mate misses (there's no find roll yet);
  - strength far too high (Stockfish stands in for Maia);
  - weak form and tilt effects (they act through the rating, which the stand-in barely uses);
  - a low blunder share.
- **Waiting for milestone 2 (needs Maia or F1–F3):** the strength target, form and tilt effects, within-session correlation, the blunder re-tune, and the mate-miss rate.
- **Waiting for milestone 3.5 or later (modules not built yet):** think-time and log-normal timing checks, outcome realism, rating blend, rating trajectory, profile contamination, and reference-detector agreement.
- **Still to add (E4):** the unit test that no session state carries over between sittings.

### F5. Order for milestone 2 (replaces steps 2–3 of E6)

1. After the user has run the E1 download script, do milestone 2, following E2, and add the F1 find roll and the F2 logging.
2. Add E4's session-independence unit test.
3. Run the report. Tune blunder execution, then the roll rate (F2–F3), and run the report again.
4. Compare it with the 1.5 report in plain English. Use F4 to keep "verified" separate from "expected at this stage", and include E5's depth check and F1's mate test. Then stop.

---

## Addendum G: data use and licences (1 Dec 2026)

- **Non-commercial only (user decision).** The cheat detector and everything built from these games are for non-commercial use only. On that basis these sources are fine: Lumbra's Gigabase (non-commercial, with credit), TWIC (personal use only) and the FIDE player list (not to be republished).
- **Keep source data out of the public repo.** The repo is public, so the downloaded games and anything built from them stay out of it. That includes the blended opening book, the style files, and any report that quotes those games.
  - Keep them in `X:\moodfish-downloads`, or in a `data/` folder.
  - Add those files and folders to `.gitignore`.
- **Credit the sources.** Credit Lumbra's Gigabase and the other game sources in the README, and in every report built from their games.
- **Commercial use:** if it ever comes up, stop and ask the user before reusing any of this data or the files built from it.
- **Milestone 3 check:** confirm where the games of Moheschunder Bannerjee and Shyamacharan Ghatak (Bengal, against John Cochrane, 1848–1860) come from. If none of the downloads include them, find a source. It's a small download that can run at normal speed.

---

## Addendum H: decisions after the design review (1 Dec 2026)

> From an outside review of the design summary, checked against this brief. The user asked for these to be settled before the overnight run on 1 Dec. They supersede earlier text where they differ. The list at the end is pending the user's decision: don't act on it.

### H1. Tilt also widens the veto window (reverses part of D4)

- The fixed veto window caps how much a lower rating can show. In the 1.5 reports, tilt's extra loss fell from +16 to +7 cp when D4 dropped the window widening.
- During tilt, the veto window also widens by `tilt.veto_extra_cp` (default 60, as in section 4), fading out linearly with the rating penalty. Tilt still lowers the rating.
- Measure it in milestone 2. The report before tuning (F5 step 3) runs with rating-only tilt. Turn the widening on before the final runs, and report tilt's extra loss for both. There's no fixed target, because there's no human tilt data yet.
- With the widening, a tilted move can lose 150 cp or more without the dice choosing it. Count those as tilt mistakes in the report, separate from the unexplained ones (E5).

### H2. Mate misses come from Maia's whole distribution

F1's deliberate miss takes Maia's top K non-mating moves from Maia's probabilities over all legal moves. Don't take them from Stockfish's candidate list: in a mating position its top moves may all mate, which would block nearly every miss.

### H3. Blunders: Maia first, glance as the fallback (replaces D4's glance-only rule until 3.5)

- D4's glance-only rule was written before Maia was available. Now that Maia is in, follow section 2's locked order straight away, rather than waiting for milestone 3.5. With glance candidates as the only pool, adding Maia changes which blunder is chosen but not how often a roll finds one.
- When the blunder roll fires, play the move Maia rates most likely among moves in the blunder loss band that Maia gives at least `blunders.maia_min_prob` (start at 0.02, then tune). If no move qualifies, fall back to the glance candidates and choose the one Maia rates most likely.
- Log the source (`maia` or `glance`). In F2's first tuning step, tune `maia_min_prob` and the loss band before the glance settings.
- From milestone 3.5, D4's candidate-set rule applies: the K-set first, then the glance swap.

### H4. Tests and report changes in milestone 2

- **Seed determinism test:** two runs must produce identical moves and identical decision logs, apart from timestamps and timings. Run them with the same `Seed`, a fresh session state, Stockfish `Threads = 1`, Maia on the CPU and fixed-depth searches (time limits aren't deterministic).
- **E5, made more direct:** log Moodfish's own loss estimate for every played move. For each unplanned big mistake, the report shows it next to the judge's loss, so it's clear whether the engine misjudged the move. Keep E5's deeper-search run.
- **Unplanned big mistakes** are part of human-like play. The aim is a human-like rate, not zero, so don't tune them away.
- **Within-session correlation:** report it with its 95% interval, like E4's across-session check.
- **Strength estimate:** state the time odds next to it (0.25 s against 0.1 s a move). A time-limited opponent can play weaker than its `UCI_Elo` label, which would make Moodfish look stronger than it is. The Maia opponents give the human-scale estimate.

### H5. Smaller decisions

- **No Maia-2 fallback:** Maia-3 works. Keep the downloads, but don't build Maia-2 support. If Maia is unavailable, F1's glance fallback still applies.
- **Milestone 3:** keep per-region move counts in the blended book, so milestone 3.5 can draw per-player repertoires from it. Style extraction stays in milestone 3, because the blended style is a locked decision.
- **Era:** no era weighting for now. The corpus report's per-era counts will show whether old games need less weight.

### Pending the user's decision (don't act on these)

> Settled or parked by Addendum J (see J5). Kept here for the record.

- **Milestones 9.5–9.7:** the review proposes cutting them to two items (account and outcome labels; a detector loop), and dropping the v2 memory store, the seed sweep, the Stockfish cache and the rating-distribution check. The definitions of these items are still missing from this brief.
- **Detector loop:** the review suggests moving it to right after milestone 3, so that it can judge the corpus.
- ~~**Retraining (milestone 6, a locked decision):** the review suggests cutting it. Decide after milestone 5.~~ Settled in Addendum I8: retraining stays.
- **Novelty:** measure only the distance from the repertoire until a human profile corpus exists.
- **Long think, then a mediocre move:** keep A4's mechanism until milestone 3.5's test shows whether complexity-linked think times produce the pattern on their own.
- **Repertoires:** draw them from the blended book.
- **Profile filter test (C18):** replace "rejects at least 2%" with a false-positive rate under 1% on master games, plus a separate check of 0.5–2% rejections on mixed online games.
- **Large across-session run** (about 9,000 games, roughly 5 hours): keep it optional, for before a corpus is frozen.

---

## Addendum I: fixes before milestone 3.5 (1 Dec 2026)

> From reviewing the milestone 2 and 3 results with the user and an outside reviewer. These supersede earlier text where they differ. Do them before milestone 3.5, in this order: I2, I3, I5, I4, I6, I7.

### I1. Why: one cause behind several symptoms

Until now (D4), Stockfish drew up the shortlist (its top moves inside a fixed window), and Maia only re-weighted it. So every ordinary move was engine-approved:
- Moodfish plays at about 2450 against an aim of about 1700 (Maia's and Stockfish's scales agree), and it beats Maia 1100–1900 in 98–99% of games;
- it loses 29 cp a move in the middlegame, which is master level;
- it makes almost no small mistakes;
- form, tilt and session effects barely reach the moves.

Section 2's locked rule is the other way round: Maia proposes, and Stockfish vetoes moves that are too bad.

### I2. First, test Maia's rating knob

Use 1,000 fixed positions from earlier runs, and Maia at 1100, 1500, 1600, 1700, 1800, 1900 and 2300. Report:
- how far apart the move distributions of neighbouring ratings are: total variation distance, and how often the top move changes;
- the expected Stockfish loss of Maia's move at each rating: judge Maia's top 5 moves at depth 12, weighted by probability.

If neighbouring ratings barely differ, say so plainly. Then the rating-based limit in I3 becomes the main lever for strength, form and tilt. Carry on with I3 either way.

### I3. Maia proposes; the limit depends on the rating (replaces D4's normal-move rule until 3.5)

- Sample K = `selection.candidate_set_size` (3) distinct moves from Maia at the effective rating, using the seeded `maia` stream. Score them with Stockfish (`root_moves`, phase depth).
- Keep the moves within the limit. Choose among them by Maia's probability × style weights, damping Stockfish's top move by `best_move_weight`.
- If none is within the limit, go down Maia's list for its most likely move within the limit. If there is none, play Stockfish's best move. Log `selection_fallback`.
- The limit: `max_loss_cp` for each phase becomes a function of the effective rating. Give each phase a table of anchor ratings in the config (for example 1100, 1700 and 2300), interpolated linearly between anchors and held flat beyond the ends.
  - Fatigue and warm-up still add their cp.
  - Tilt and form now act through the rating, so set `tilt.veto_extra_cp` to 0 unless tilt still doesn't show.
- Starting values: fit roughly so that Moodfish with a base rating of 1500 scores about even against Maia 1500. Fine-tuning is milestone 5.
- At low ratings the limit may pass 150 cp, so ordinary moves may then lose 150 cp or more. Report those as ordinary mistakes, separately from the dice blunders (H3 is unchanged).
- What to expect: the middlegame will change most. The endgame may stay the most accurate phase, by design (the endgame ramp).
- At milestone 3.5 this becomes A5's candidate set, which adds the consult step and the in-distribution test.

### I4. Re-baseline milestone 2 after I3

The earlier tuning ran on an engine about 800 points too strong, so re-baseline everything rather than just re-checking it:
- re-tune each preset's blunder roll rate to its target (F3), with 200 games per preset;
- re-measure the find roll, form, tilt, session correlation, mate misses and mistake rates.

Save the default preset's run as `reports/baseline-before-3.5`, the new reference.

### I5. Report changes

- **Sessions:** judge "games within a session go together", and the across-session check, on play: per-game loss adjusted for opponent and colour. The form setting is correlated by design, so show it only as a detail.
- **Judge:** depth 12 for every move. Re-judge at depth 20 every move the quick judge rates as losing 100 cp or more, and use the deeper figure.
- **Maia as the human yardstick:** in runs against Maia, judge Maia's moves too. Show Maia's rates of 50–150 cp and 150+ cp losses at each rating next to Moodfish's.
- **Book:** show the ply where each game leaves the book, and why: the opponent's move isn't in the book, the book ran out, or the line fell below the minimum-games cut-off.
- **Warnings:** list every warning by name in the summary.
- **Mate misses:**
  - label each one `mate_kept` or `mate_lost`, judged at depth 20;
  - on the mate-test positions, show how often Maia at the same rating plays the fastest mate, a slower mate, or no mate, next to Moodfish's split;
  - report only; no tuning.

### I6. Player attribution

- First check whether the game headers in the Gigabase, TWIC or Lichess files record a player's federation at the time of the game (for example `WhiteFed`, `WhiteTeam` or `WhiteCountry`). Where they do, use it.
- Audit the 20 busiest players in each region for federation changes. Web lookups are fine. Add exceptions as needed.
- Measure the error that remains. Sample 200 random France-labelled games and 50 each from Singapore, Japan and South Korea, and check each player's federation at the time of the game. Report the error rate per region, with its interval.
- If exceptions change, rebuild the corpus, the book and the report.

### I7. Smaller items

- **The mate setting, defined:** `find_mate_probability` is the chance of playing a mating move that Moodfish's own search sees. A miss is chosen from Maia's top non-mating moves, so it may still leave a slower mate that only a deeper search finds, as happens with human players.
- **Player list:** drop the birth-year column from `data/players_west_bengal.csv`. Keep names, FIDE IDs, titles and sources.
- **Milestone 3 summary:** commit it as `reports/milestone-3-summary.md`, with rounded totals, credits and no game content. The corpus report stays private.
- **Preset mate settings:** keep the guessed values until milestone 5.

### I8. Plan changes

- **Retraining stays (milestone 6, as locked).**
  - The measured style weights are near neutral, so base Maia shows no regional style. Retraining is the only planned route to a regional playing style beyond the openings.
  - Its own evaluation measures style directly: move-matching accuracy on held-out region games, compared with base Maia.
  - This settles Addendum H's pending item.
- **Order:** retraining changes Maia's choices, so final strength tuning (milestone 5) moves after retraining. The new order is 3.5, 4, 6, 5, then 9.5–9.7 once they're defined.
- **Region weighting, stated plainly:**
  - Section 5.3's equal weights apply at each position among the regions that have games there.
  - Thin regions have no games at most positions, so in practice France and China dominate the book, and South Korea, Japan, Singapore and Malaysia contribute little. The local corpus report has the shares.
  - This is the blend the data supports. It isn't equal overall.

---

## Addendum J: purpose and parked parts (1 Dec 2026)

> From the user, after Addendum I. These supersede earlier text where they differ, including section 2's "Use" row and A0. Addendum I is unchanged: finish it first.

### J1. Purpose

- Moodfish is a human-like engine for fun, played offline in a chess app on the user's PC.
- MOODFISH-RT's simulation features stay because the user likes them: repertoires, the clock, think times and sessions.
- Building a cheat detector is no longer a goal. Its parts are parked (J2).
- Offline only, as before: never used in online games against people.

### J2. Parked: don't build these

Parked means the text stays in this brief for later, nothing new is built for it, and code that already exists stays as it is.

- **Consult policies (M6).** Stockfish checks every move: keep `consult_rate` at 1.0, as now (D5). A10 step 4 always consults, so A5 step 5 never runs.
- **The in-distribution test** (`in_distribution`). The fallback stays as I3 sets it: Maia's most likely move within the limit, otherwise Stockfish's best move.
- **The residual report** (A14).
- **Archetypes beyond the default player:** `repertoire_narrow`, `repertoire_varied`, `slow_thinker` and `fast_blitzer` (A12). The strength presets (beginner, default, strong) aren't archetypes, so they stay.
- **The human profile corpus.**
- **Steps 9.5–9.7:** account labels (C2), outcome labels (C3), the profile filter (C4) and its C18 test, the detector loop (C1), the rating blend (C5), the rating-distribution check (C12) and the seed sweep (C7).

Not decided yet, so don't build them: log-normal timing (C6), config validation (C8), the Stockfish cache and parallelism (C9), reference-detector agreement (C11), autocorrelation (C13) and the v2 memory store.

### J3. Milestone 3.5, as kept

- **Repertoires (A2),** drawn from the blended book.
- **Clock (A3).**
- **Think time (A4),** including the long think followed by a mediocre move. As A10 step 7 says, that move is chosen within the candidate set, so `chosen_move ∈ candidate_set` still holds.
- **Novelty (A6):** only the distance from the repertoire lines.
- **Candidate set:** as I3 builds it, with A5's novelty widening and A3's time-trouble widening added to the limit.
- A9's labels and A11's tests apply.
- **To settle with the user before 3.5 starts:**
  - how to measure how complicated a position is (A4's think times and A10's `complexity_bin`);
  - what replaces `in_distribution` in A4's endgame rule.

### J4. Rating scales

- Rating labels in generated games use Maia's (Lichess) scale, which `base_elo` and the effective rating already use. Name the scale in the label.
- Every report that shows ratings names each rating's scale at the top. If a comparison mixes scales, raise the named warning `rating_scale_mismatch`.
- Whether to add an approximate FIDE rating is parked with the human profile corpus.

### J5. What this settles

- **Addendum H's pending items:** J3 settles novelty, the long think and repertoires. J2 parks the 9.5–9.7 cut, the move of the detector loop and the profile-filter test. The large across-session run stays optional.
- **Definitions still owed by the outside reviewer** are no longer needed, except for the items J2 hasn't decided.
- **Order:** finish Addendum I, then 3.5, 4, 6 and 5.

---

## Addendum K: game review (1 Dec 2026)

> From the user, after a review of the plan with the outside reviewer. Adds milestone 3.6. Nothing for it is built, downloaded or configured before then.

### K1. Purpose and place

- Review the user's own games, like the paid game reviews on chess sites, so the user doesn't have to pay for one.
- New milestone **3.6**, after 3.5 and before 4, so the review ships inside the .exe. The order becomes: finish Addendum I, then 3.5, 3.6, 4, 6 and 5.

### K2. The review

- Input: a PGN of one of the user's games, for example exported from Chess.com. Output: a one-page HTML review, like the test report.
- Stockfish checks every move with the test report's judge (I5's depths), using all cores.
- For each mistake: its class (inaccuracy, mistake or blunder), the better move, and the line that shows what it lost.
- Pattern-spotting code names the reason where it can, for example a piece left undefended, a fork, a pin or a missed mate.
- Maia at the player's rating shows how likely a player at that level was to find the better move, so understandable mistakes stand apart from ones the player should have spotted.
- The code picks the key moments (the biggest losses), so the narrator never chooses what to talk about.
- To settle with the user before 3.6 starts: the class thresholds, the accuracy score and the list of patterns.

### K3. Narrator (the last step of 3.6)

- **Default:** Qwen3.5-9B as released, run locally (for example in LM Studio). The prompt gives it the engine's facts in plain words, plus a few example explanations. The model is a config setting.
- **Fact check on every narration:** pick out every move and square it mentions and check each against the facts it was given. If any doesn't match, drop the narration and show the code's plain sentence instead. In testing, if more than 5% of narrations fail, the model isn't suitable.
- **Judging the wording:** the user reads 20 sample reviews and scores clarity and tone from 1 to 5. If the average is below 3, try the fine-tune fallback.
- **Fine-tune fallback:** a LoRA on Qwen3.5-4B, which fits the 16 GB card at full precision (train on Linux, like Maia's retraining). It needs a set of example explanations first. Keep it only if it beats the 9B on the same 20 games.

---

## Addendum L: fixes after Addendum I (1 Dec 2026)

> From reviewing Addendum I's results with the user and the outside reviewer. Do these before milestone 3.5, in this order. They supersede earlier text where they differ, including I3's way of choosing among the candidates and its "about even" target.

### L1. Pick the move by Maia's own odds

Choosing among Maia's three suggestions by their probabilities favours its top move more often than real players play it. In I3's tests this was worth about 13 points of score. So:

- Maia still proposes K = 3 distinct moves at the effective rating, from the seeded `maia` stream. The first one drawn, by Maia's probabilities × style weights, is the move it intends to play.
- Stockfish scores all three. If the intended move is within the limit, play it.
- If not, play the likelier of the other two that is within the limit. If neither is, use I3's fallbacks (Maia's likeliest move within the limit, then Stockfish's best) and log `selection_fallback`.
- `best_move_weight` defaults to 1.0 (no damping of Stockfish's top move), since the move now follows Maia's odds. Milestone 5 may use it.
- Unchanged: blunders (H3, with D4's swap into the set), the mate find roll (F1), and `chosen_move ∈ candidate_set`.

### L2. Strength target and limits

- The target is the report's aim on Maia's scale: base rating + the middlegame ramp (100). The default preset (base 1600) aims at about 1700, beginner (1000) at about 1100 and strong (2200) at about 2300. Equivalently, at base X Moodfish should score about 64% against Maia X. This replaces I3's "about even".
- Stockfish's scale stays in the report as a detail, named as such (J4).
- Extend I2's probe down to 700 to see how Maia behaves below 1100. Add a low anchor (for example 700) to each phase's limit table, so the beginner preset can play weakly enough.
- After L1, re-fit the anchors so each preset lands within about 100 points of its aim. Fine-tuning stays in milestone 5.

### L3. Moods

- Log on every move the effective rating and the limit actually applied, with their parts: base, phase ramp, session form, fatigue or warm-up, and tilt. Check that session form changes them.
- Raise `session_form_sd_elo` from 50 to 100 (section 4 first allowed ±150).
- Measure the within-session check on play over about 600 games (around 100 sessions). The target stays r > 0.2. If it still falls short, try 150 and report both. Go no higher.

### L4. Japan and South Korea attribution

- Hand-check the flagged foreign-born players for Japan and South Korea, in about 30 minutes at most. Add exceptions, rebuild the corpus, book and report if anything changed, and report the new error rates.
- Accept the France and Singapore results as they are.

### L5. Re-baseline, then stop

- Re-run I4's preset runs. Re-tune the blunder roll rates if L1 moved them, and save the default run as `reports/baseline-before-3.5`, replacing the current one.
- Report each preset's strength on both scales against its aim, the mood check, the mistake rates next to Maia's, and the attribution error rates. Then stop with a plain-English summary. Don't start 3.5.
- Unchanged: the 90-second watchdog, and `tilt.veto_extra_cp` at 0 (tilt's size is for milestone 5).


### L6. Implementation notes (1 Dec 2026, from building L1-L5)

- **L1:** built as written in `decide.maia_proposes`. The draw weight is Maia's probability x the style weight (x `best_move_weight`, now 1.0). `details.selection` says `intended` or `backup`; fallbacks as in I3.
- **L2:** the limit can only make play stronger, never weaker than Maia at the same rating, so after L1 the preset strengths come mostly from Maia's rating plus the phase ramp. Anchors are now 700 / 1100 / 1700 / 2300; the 700 anchor is loose (3000 / 3400 / 2600) and the limits above 1700 are flat
  (1120 / 1280 / 800 per phase), 1100 is 2400 / 2800 / 2000, and 1700 is 1120 / 1280 / 800. Fit points (100 games vs Maia at the base rating): base 1000 71%, base 1500 64%, base 2200 67.5% (target about 64%); the final 200-game runs put the presets at 1131 / 1647 / 2423 on Maia's scale (aims 1100 / 1700 / 2300).
  Maia's own knob is stronger below 1100 (about 5 cp of loss per 100 rating points, against about 2.3 above); see `reports/l2-maia-low-rating-probe.md`.
- **L3:** every decision-log row (and `moves.jsonl`) carries `rating_base`, `rating_ramp`, `rating_session_form`, `rating_game_noise`, `rating_tilt`, `rating_clamped`, `rating_effective`, `limit_table_cp`, `limit_warmup_cp`, `limit_fatigue_cp`, `limit_tilt_cp`, `limit_cp`.
  `session_form_sd_elo` is 100. Over 600 games form reached the logged rating (r +0.66) and limit (r -0.57), but not play: within-session r +0.06 at spread 100 and +0.02 at 150 (target above 0.2). **To settle with the user:** let form show by a tighter limit table around the playing range (stronger play, so lower base ratings or ramp), or give form another channel.
- **L4:** exception rows for Japan and South Korea were added from web lookups (FIDE's transfer list was not reachable); remaining flagged players are listed in `data/players_exceptions.csv`. Upper-bound error: Japan 1.6%, South Korea 3.7%.
- **L5:** blunder roll rates: default 0.30, beginner 0.42, strong 0.15. The default run is `reports/baseline-before-3.5`. To settle with the user: strong measures 2423 against an aim of 2300 (lever: lower base or the endgame ramp, milestone 5).

---

## Addendum M: labels, checks and prototypes (1 Dec 2026)

> From the user and the outside reviewer, after Addendum L's first results. These add to L without changing its steps; the session running L doesn't need to act on them.

### M1. Strength labels

- Anywhere a rating is shown to the user (app levels, settings, report summaries), show the playing strength: base + 100, as one number with a note, for example "Club player: about 1700, stronger in endgames". The `BaseElo` option itself is unchanged.

### M2. Session spread

- The test report shows how widely sessions differ: the spread of each session's average effective rating and of each session's performance, next to `session_form_sd_elo`.

### M3. Retraining checks (milestone 6)

- The measure is section 5.4's: top-1 move match on held-out region games, compared with base Maia.
- **Stopping point:** after about an hour of training, the retrained model must be at least 0.5 percentage points ahead of base Maia. If not, stop and report.
- **Pass:** at least 1 point ahead overall, and no region worse than base Maia.
- These numbers are provisional; revisit them before milestone 6.

### M4. Strength tolerance

- Addendum L keeps "within about 100 points of the aim". Milestone 5's final tuning targets within about 50.

### M5. Beginner preset

- If L5 still shows the beginner preset about 50 or more points above its aim, lower its base by that amount. Don't raise the blunder rate to fix strength: it has its own target (F3).

### M6. Prototypes outside the repo

- These live outside the repo and aren't part of the build:
  - the Moodfish app, `X:\moodfish-play`: a PyInstaller window that runs a frozen engine copy over UCI, with a desktop shortcut;
  - the next-move page, `X:\moodfish-next-move`: a local page where hand-set positions count as move 20;
  - frozen engine copies `X:\moodfish-frozen-i`, `-l1` and `-l2`.
- Take a new frozen copy after each job. Don't change the copies or the app from inside the repo.
- Piece images (`X:\moodfish-assets`, the app's `custom-pieces`) are never committed.
- Milestone 4 will be redefined around the app before it starts.

### M7. Known issue

- `test_session_form_is_spread_as_configured` still expects a spread of about 50. L3 raised `session_form_sd_elo` to 100 (measured 107), so update the test to the configured value if L5 hasn't already.

---

## Addendum N: decisions after Addendum L (1 Dec 2026)

> From the user, after Addendum L's summary (last commit 65a37e1). These supersede earlier text where they differ, including section 2's "Use" row and J1.

### N1. Private site for friends

- Moodfish may be played on a private site that runs on the user's PC (`X:\moodfish-online`), reached through a link that only invited email addresses can use. Friends there know what they're playing.
- In agreed engine duels on that site, the user's side may be played by Full power (Stockfish 19 at full settings). Friends use their own engines on their own devices.
- The site gives visitors no engine help: no evaluation, no best moves, no analysis, no position setup.
- Never used on other sites, or against people who don't know it's an engine.

### N2. Strong preset

- L5 measured strong at 2423 against an aim of 2300 (2352 with no limit). Accept this until milestone 5, then lower strong's base by about 100. Milestone 5 already comes after retraining (I8), so this is tuned once. Don't shrink the endgame ramp: it's the "strong at the end" design.
- Until then, user-facing levels above about 2000 play stronger than their labels.

### N3. Moods show through slips (next engine job)

- Session form barely moves play through the rating (L3: r = +0.06 at a spread of 100, +0.02 at 150). Keep that path, and add one more: form also scales the per-game blunder chance.
- A session one spread below average slips about 1.5 times as often; one spread above, about two-thirds as often. Across sessions, the share of games with a blunder stays on F3's targets.
- One mood value per session drives both effects, in the same direction: a bad day lowers the rating and raises the slip chance. Log the rating offset and the slip multiplier for every game, so each effect can be measured on its own.
- Normalise the slip multiplier so its average over sessions is exactly 1 (a plain 1.5× and ⅔× doesn't keep the average). Check with a batch that the share of games with a blunder stays on F3's targets.
- Once slips cluster by session, compute the report's error range for the blunder share over sessions, not games.
- Measure the within-session check on play again (target r > 0.2) and report it. This doesn't change the strength fit.

### N4. Engine snapshots

- Make `X:\moodfish-frozen-l5` from 65a37e1 in the same way as frozen-l2: git archive, its own .venv, and L4's rebuilt book and style files. Leave frozen-i, -l1 and -l2 as they are.
- Switch the app, the next-move page and the website to it only after the sessions currently working on them have finished.

### N5. Prototypes (adds to M6)

- The next-move page (`X:\moodfish-next-move`) is finished and in use. Full power (Stockfish 19 at full settings) is being added to the app and the next-move page, and the private site lives in `X:\moodfish-online`. None of these are in the repo.
