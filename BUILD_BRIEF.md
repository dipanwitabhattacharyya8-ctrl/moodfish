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
| Blunder kind | The losing move a human at the current level is most likely to play (from Maia's probabilities); fallback: a move that "looks fine at a glance". Changed by Addendum S2: in a game with a blind spot, a losing move from the candidate set that fits the game's theme is preferred |
| Extras | Tilt after a blunder; a simulated clock and think-time model were added later (Addendum A3–A4) |
| Style source | One blended style from the 7 regions, each region weighted equally. Openings: a per-player repertoire (A2), replacing the single book |
| Bengal | West Bengal (India) + Bangladesh |
| Era | All of history |
| Retraining | ~~Yes: retrain Maia on the blend (milestone 6), using the GPU~~ No: tried once and closed (Addendum O); base Maia at every level |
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

*Closed after one try: see Addendum O. Kept below as the record of what was planned.*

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
4. ~~**Windows packaging.** A PyInstaller one-file .exe, tested in a GUI: En Croissant, Lucas Chess or Arena.~~ Redefined in Addendum V: one current engine that every app uses, updated by one command.
5. **Tuning.** Use the test report from milestone 1.5 to tune strength, blunder rates and tilt to the targets in section 4.
6. ~~**Retrain Maia on the blend** (planned; section 5.4).~~ Closed (Addendum O).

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

- Moodfish may be played on a private site that runs on the user's PC (`X:\moodfish-online`), reached through a secret link: a long random key in the link, new each time the site starts, shared only with friends. No email sign-in. Friends there know what they're playing.
- In agreed engine duels on that site, the user's side may be played by Full power (Stockfish 19 at full settings). Friends use their own engines on their own devices. Only the user can start a Full power game, from the PC itself; those controls aren't reachable through the link.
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
---

## Addendum O: retraining closed (4 Dec 2026)

> From the user, 4 Dec 2026.

### O1. Decision

- Base Maia stays at every level: beginner, default and strong. Retraining (milestone 6) is closed as tried.
- This replaces the "Retraining" row in section 2, section 5.4, I8's first point and M3.
- Nothing in play changes. The engine, the app, the site and the next-move page never used the retrained model.

### O2. What was tried (night of 2-3 Dec 2026)

- Maia-3 23M was fine-tuned on the region players' moves on the RX 9070 XT for 5 hours. The 5 hours covered about 51.6 million positions, about 1.2 passes over the 42.8 million training positions, with the regions weighted equally and no South Korean game used more than about 4 times per pass. The model kept was the 3-hour one, which scored best on the check half.
- Whole games were held out and split into a check half and a final half. No held-out game's move list appears among the training games.
- **As first scored:** +3.12 points of top-1 move match over base Maia on the final half, so M3 passed.
- **As Moodfish's model (A/B test, same seeds):** it played stronger than base Maia at the same settings, on Maia's scale. Default was +221, beginner +358 and strong +63.

### O3. Why it's closed

- **Wrong rating scale:** training and M3's scoring fed the games' own rating tags as Maia ratings, unconverted. These are FIDE-style over-the-board ratings, and sides with no rating got 1800.
- **Size of the gap:** Maia's scale sits well above FIDE. Base Maia matches the region players best when given about 500-800 points more than their FIDE rating, and the gap is largest at low ratings.
- **The fair gain:** with matching ratings, base Maia is only 0.5 points behind (+0.51, 95% range +0.35 to +0.67; +0.60 when the inputs are chosen on other games). That is below M3's 1-point pass. About 83% of the reported gain was the model learning the rating gap, and the same gap made it play too strong.
- **Only Strong's level has data:** even the region players rated under 1400 FIDE play like about 2000 on Maia's scale, so the region games can only teach style at Strong's level. Beginner and default have no games at their level.
- **A second try:** with converted ratings, it would probably land near 0.5 points again and help only Strong.

### O4. What still carries the regions

- The regions come through the opening book now, and through the per-player repertoires (A2) from milestone 3.5.
- The style weights stay, but I8 measured them as near neutral, which agrees with O3's fair gain.

### O5. Order

- The order is now 3.5, 4, 5. Milestone 6 is dropped, so I8's "6 before 5" no longer applies.
- 9.5-9.7 stay parked (J2).
- N2's strong re-tune happens in milestone 5, with base Maia.

### O6. Kept outside the repo, never committed

- `X:\moodfish-retrain` keeps the data split, the scripts, night 1's model and `rating-scale.md`'s table of FIDE bands against Maia ratings.
- If retraining ever returns:
  - convert the ratings to Maia's scale before training;
  - judge against base Maia given matching ratings;
  - use games that reach Beginner's and Default's levels.

---

## Addendum P: milestone 3.5 decisions (4 Dec 2026)

> From the user, 4 Dec 2026. The user accepted these for the milestone 3.5 job and will review them after it. They settle J3's two open points and supersede earlier text where they differ.

### P1. Parked items from Addendum C

- C6: think-time jitter is log-normal.
- C9: no Stockfish cache. Just check that test runs use the CPU well.
- C8, C11, C13 and the v2 memory store stay parked.

### P2. Complexity (settles J3's first point)

- Complexity comes from Maia's move chances: its top move's chance, or the spread of its chances, whichever better predicts real think times.
- Three levels, each holding a third of the region games' positions.
- It sets think times only. The move limit stays I3's, so `cp_loss_max_by_bin` isn't used.

### P3. Endgames (settles J3's second point)

- A4's endgame rule drops `in_distribution`: endgames are fast at low complexity and slow at high.

### P4. Think times

- Think times are fitted from the region games' clock times, as shares of the time left, and scaled to the game's clock.
- A4's long think stays.
- In real timed games Moodfish really takes its think time. In the test report time is simulated, so runs stay as fast as now. This replaces D3.

### P5. The private site

- N1 stands: Full power starts only from the PC. Nothing on the site changes.

---

## Addendum Q: fixes after milestone 3.5 (4 Dec 2026)

> From the user, 4 Dec 2026, after the milestone 3.5 report; Q1 and Q2 revised and Q4 added on 4 Dec after the first Q report; Q2's time limit added later on 4 Dec. These supersede earlier text where they differ.

### Q1. Time trouble gets its own slips

- In time trouble, each move has a slip chance outside the per-game blunder count. Each preset's chance is set so that time-trouble moves blunder about 1.8 times as often as an average move (A3's multiplier).
- A slip roll that finds no suitable move carries over to the next time-trouble move.
- The report counts these slips apart from the per-game blunders, so F3 is unchanged.
- Why: since L1 the move limits are so loose that A3's widening barely changes anything, and Maia's rating knob is weak. That is also why N3 works through slips.

### Q2. Safer mate misses

- A missed mate (F1) may never be a move that Moodfish's own search rates at -5 pawns or worse.
- The chosen miss is also checked with a deeper search, like the report's judge, so it can never let the opponent mate.
- The deeper check has a time limit of about 1 second (never more than the move's think time, which already includes it, so the clock never pays for the check). If it doesn't finish in time, the miss isn't confirmed and Moodfish plays the mate: a miss is never unchecked. (Added 4 Dec 2026.)
- Test-report workers, and the engines they start, run at below-normal priority so the user's other apps stay responsive during runs. (Added 4 Dec 2026.)

### Q3. Order

- O5 left out milestone 3.6 (game review, Addendum K) by mistake; it stays in the plan. The order is 3.6, 4, 5.

### Q4. A UCI option for the player

- A UCI option `Player` (a name) sets the repertoire's player. A GUI can then give each level its own player and openings, while each game's other randomness stays fresh.

---

## Addendum R: game review decisions (4 Dec 2026)

> From the user, 4 Dec 2026. Reviewed with the user's outside reviewer and accepted for the milestone 3.6 job; the user will review them after it. They settle K2's open points (class thresholds, accuracy score, patterns) and supersede earlier text where they differ.

### R1. Classes

- A move's class comes from the drop in the mover's win% on a 0-100 scale, by Lichess's published formula: inaccuracy at a drop of 5 points, mistake at 10, blunder at 15 (Lichess's 0.1, 0.2 and 0.3 on its -1 to +1 scale).
- Moves still in known opening lines (the blended book or the app's opening-name list) are marked "book" and not classed.

### R2. Accuracy

- 0-100 per player, by Lichess's published accuracy formula.

### R3. Patterns

- A piece left hanging, a free piece missed, a fork, a pin or skewer, a missed mate, walking into mate.
- Name one only when Stockfish's line confirms it (the material really changes hands, the mate is real). Otherwise use the code's plain sentence.

### R4. Ratings

- Per player, on Maia's scale. Moodfish's side uses its level. The other side uses a setting that defaults to the level of the Moodfish it played, else 1500.
- Ratings from other sources (for example a Chess.com rating in the PGN) aren't converted.
- The review shows each player's rating and where it came from.

### R5. The judge

- Stockfish searches every position at depth 20. One search per position gives each move's best move and the line after the move played.

### R6. Findability

- Maia's total chance, at the player's rating, of playing a move that isn't an inaccuracy.
- Bands: 50% or more, "most players at this level find a good move here"; 20-50%, "some do"; under 20%, "few do".
- Report how the key moments spread across the bands.

### R7. Key moments

- Up to 5 per player, largest drops first, at least 3 moves apart, never book moves.

### R8. Only finished games

- A PGN whose result is `*` is refused.

### R9. Narrator by slot-filling (replaces K3's free-text narration)

- The model writes the wording with placeholders; code fills in every move, square, number, class and pattern.
- A narration with any chess fact outside the placeholders fails the fact check.
- If more than 5% fail (advisory below about 100 narrations), switch the narrator off and use the code's plain sentences. No LoRA in this job.

### R10. Clock

- If the PGN has clock times, key moments show the time left, and "played in under a second" where true.

### R11. JSON

- Each review also writes a JSON file with everything it shows.

### R12. Safety and header

- All PGN text is HTML-escaped.
- The header shows the opening's name.

---

## Addendum S: human realism (5 Dec 2026)

> From the user, 5 Dec 2026; the user accepted these items. They supersede earlier text where they differ, including section 2's "Blunder kind" row (S2). The rules on where Moodfish may be used (section 2's "Use" row, J1 and N1) don't change. All settings below are starting defaults in the config.

### S1. Resign and draw

- **Resign** when Moodfish's own win% (Lichess's formula on its own search) is 3 or less for 2 of its moves in a row, with chance 0.85; never before ply 12, and never while either side has a forced mate (mates are played out).
- UCI has no resign command, so Moodfish sends `info string resign` just before a normal `bestmove`. A GUI that doesn't know it just plays on.
- **Draw-seeking:** at win% 40-60 with no forced win, candidates that keep the eval within 30 cp of level get weight x1.3.
- Config `[outcome]`.

### S2. Blind spots

- 60% of games get one seeded theme: `king_safety`, `loose_pieces`, `forks` or `pawn_greed`.
- When a blunder fires, a losing move from the candidate set that fits the theme is preferred, judged from the opponent's main reply; otherwise the usual pick is made. The number of blunders doesn't change.
- Config `[blind_spot]`; the log records `blind_spot` and `blunder_fit`.

### S3. Misclicks

- A legal neighbouring move by the same piece: the other knight jump, another square on the slider's line, one pawn step instead of two.
- Chance 0.0015 a move, x3 when the think time is under 2 s; not before ply 4; at most one a game.
- Config `[misclick]`; the log records `misclick_roll`.

### S4. Clock texture (parked)

- Instant forced moves, long pauses and added lag. Parked for now at the user's request (as J2 parks items).

### S5. Human-tells report

- This unparks that part of the residual report (A14, parked in J2), at the user's request. The rest of A14 stays parked.
- `reports/human-tells.md`, for each preset: resign share and moves played after win% 2 or less; draw and repetition share; misclicks per 1000 moves; blind-spot fit in themed and unthemed games; Stockfish top-1 agreement; eval-curve smoothness.
- Each figure sits next to a human baseline: Maia against Maia at each preset's aim for the move figures (Stockfish agreement, eval curve, draws), and the region players' own games for resigning, since Maia never resigns.

---

## Addendum T: fixes after milestone 3.6 (5 Dec 2026)

> From the user, 5 Dec 2026. These are technical calls accepted for this job; the user will review them after it. They supersede earlier text where they differ (R1, R9 and Q2).

### T1. Classes follow Lichess exactly

- Classes follow Lichess's grader (lila, `modules/tree/src/main/Advice.scala`). The class uses uncapped scores, plus Lichess's mate rules when either score is a forced mate.
- **Throwing a forced mate away:** an inaccuracy if the score stays above +999 cp, a mistake above +700, otherwise a blunder.
- **Walking into a forced mate:** an inaccuracy if the score was already below -999 cp, a mistake below -700, otherwise a blunder.
- **A slower mate** isn't classed.
- Capped scores stay for accuracy (R2), as in Lichess.
- Each move is shown and ranked by the win% its class uses, with a forced mate counted as 100% or 0%.

### T2. Trap and mate lines aren't book

- Lines in the opening-name list whose name contains "Trap" or "Mate" (16 of about 3,870) still name the opening, but their moves aren't counted as book (R1).

### T3. A wider fact check

- The narrator's fact check (R9) also fails chess claims outside the placeholders. These use words such as threat, attack, defend, kingside, queenside, centre, material, diagonal, file, rank, square, development, tempo, initiative, trade, endgame and opening.
- "No one" is allowed.
- The model's instructions list these words too.

### T4. Q2's check fits the think time

- Q2's deeper check fits in what's left of the move's think time. Each check gets about 1 s or the time left, whichever is less, counting the time already spent on the move and on any earlier check.
- With under 0.1 s left, Moodfish plays the mate.

### T5. The opening-name file

- A committed tool makes `data/openings.json`, from the app's opening-name list or from Lichess's chess-openings files (CC0).
- Refreshing a frozen copy includes this file.


---

## Addendum U: follow-ups after the app update (5 Dec 2026)

> From the user, 5 Dec 2026. These are technical calls accepted for this job; the user will review them after it. They supersede earlier text where they differ (A4's think times, R5-R6's findability searches, R9 and T3's fact check).

### U1. Think-time cap

- One move's think may not exceed the region players' 99th-percentile think as a share of the time left, per clock class, measured from the same clock data as the think-time fit.
- The fit file stores these shares. The cap is the smaller of that share and `max_clock_share` (0.5).
- Why: in the app's 10+0 test, one beginner move took 98 s.

### U2. Review speed

- The review's timing records `init_s`, `search_s`, `maia_s` and `findability_search_s`.
- Findability's candidate searches use as many engines as the main search (`default_workers()`, capped by free memory), with 64 MB hash each, instead of 4. Depth stays 20.
- If a review in a fresh process still takes over 30 s, those searches drop to depth 18.
- If Maia turns out to be the slow part, report that instead.

### U3. Narrator retry

- When a narration fails the fact check, retry once, telling the model exactly what failed (the word, or the placeholder it wasn't given) and listing the placeholders it may use.
- Only a narration that fails twice counts toward R9's 5%.
- The plain word "one" is allowed.

### U4. Reading less

- CLAUDE.md says to read section 2 and the addenda the task names, and to search the brief for anything a change touches, instead of reading the whole brief first.
- It lists the quiet test command (`pytest -q`) and has a "Compact instructions" section: keep the job prompt, decisions, changed files and results; drop raw command output.
- `HANDOFF.md` keeps the latest job's report and the three before it. Everything older moves to `docs/HANDOFF-archive.md`.

## Addendum V: milestone 4 redefined (9 Dec 2026)

> Decided by the planning chat, for the user to review. It supersedes section 7's milestone 4 and where it differs from earlier text (the notes on frozen copies in Addendum N, Addendum U's "refreshing a frozen copy"). Nothing here changes how the engine plays.

### V1. What milestone 4 is now

- It is no longer a one-file .exe tested in a chess GUI.
- It is **one current Moodfish engine that every app uses**, updated by one command, with earlier versions kept for rollback.
- The apps (the Moodfish app, the site, the next-move page) pick up the current version the next time they start.

### V2. Engine versions

- Versions live in `X:\moodfish-engine\<date>-<commit>` (for example `2026-12-09-34447d9`).
- Each is a frozen copy made the way frozen-35 was: the code from a git commit, the data it needs (`data\blend_book.json`, `style.toml`, `think_time.json`, `openings.json` and the player lists), its own `.venv`, its own `config.toml` (absolute paths, the blended book, style and think-time files, its own session file) and a `FROZEN.txt`.
- Maia is read, not copied, from the main project (`.venv-maia`, `models\maia3-23m.pt`), as in frozen-35.
- `X:\moodfish-engine\current.txt` holds one line: the folder the apps use. It may also name `X:\moodfish-frozen-35`, the fallback and the first rollback target.

### V3. `tools\update_engine.ps1`

- Makes a new version from the branch head, runs that copy's tests, and switches `current.txt` only if they pass. The known failures listed in the frozen copy's `FROZEN.txt` (`KNOWN-FAILURES`) are excepted; any other failure, or a new count below the expected pass count, stops the switch.
- Keeps the three newest versions. It never deletes the version `current.txt` names, nor frozen-35.
- Waits if Full power (Stockfish 19 in the Moodfish app) or another engine job is running, and checks enough memory is free first.
- A desktop shortcut "Update Moodfish" runs it. Apps pick up the new version the next time they start.
- Rolling back is one line in `current.txt`.

### V4. The cold-start issue

- `stop` after a `go` sent without `isready` must answer within 0.5 s. The first `go` no longer waits for Maia's start-up and the book load before `stop` is answered, so the two integration tests that failed in the frozen copies pass.

### Notes for the user to confirm

- The apps still read their own `engine_dir.txt`; pointing them at `current.txt` is a change to the apps, not made in this job.
- The `KNOWN-FAILURES` list, the three-version limit, and what counts as an "engine job" are implementation choices recorded in `HANDOFF.md`.

---

## Addendum W: milestone 5 in two jobs (10 Dec 2026)

> Decided by the planning chat, for the user to review. It supersedes earlier text where it differs (Addendum N2's `-100` base change, region baselines for A11/S1/S5, and F1's single-seed/single-highest checks).

### W1. M5 is two jobs

M5 is two jobs. M5a measures and changes no play. M5b tunes to M5a's targets and builds W6, N3 and any F1 fix.

### W2. M5 pooling and intervals

M5 measures each preset over 4 fresh seeds x 200 games, pooled, with 95% intervals.

### W3. Human targets from rated Lichess games

Human targets come from rated Lichess games (CC0) at each preset's aim (Maia's scale is Lichess's) and the run's time control. They replace the region figures for clock left at the end (A11), resigning (S1, S5) and draws (S5). Region and Maia figures stay as extra columns.

### W4. Like for like

- **Resigning:** share of lost games not lost on time.
- **Clock left at the end:** compared within game-length bins, reweighted to the human mix.
- **Draws:** games against Maia, as played and with the opponent resigning by S1's rule (judge's win%; each such game counts as 0.85 of a resignation, no roll), since test opponents never resign.
- **Time trouble:** also the judged 150+ cp loss rate in time trouble vs other moves, measured the same way for humans.
- **S1's check:** the share of resignations where the judge gives 10%+ to win, against the human share, instead of the single highest figure.

### W5. F1's card base

F1's card puts the find roll on one base: moves that had a roll, plus blunders. Other moves where Moodfish saw a mate are listed by kind.

### W6. M5b think-time cap

Built in M5b: no single think over 10% of the game's starting time (60 s at 10+0), on top of U1's cap.

### W7. Base strength adjustment

Replaces N2's -100: a preset's base changes only if its pooled strength is more than 50 from its aim (M4).

---

## Addendum X: milestone 5b tuning (10 Dec 2026)

> Decided by the planning chat, for the user to review. It supersedes earlier text where it differs (Addendum U1's and Addendum W6's think-time caps, region think-time fits in `data\think_time.json`, and N3's reporting error range).

### X1. Per-band think times from Lichess

Think times are refitted per band from the Lichess slices (1100, 1700, 2300; W3's band rule; clock classes as in tools\fit_think_time.py), same model, in data\think_time.json keyed by band (the updater's copy list stays the same). Each config uses the band nearest its aim. The region fit stays as the fallback for a class with under 300 sides in a band.

### X2. Think-time cap

Replaces W6 and U1's cap: one think may not exceed the band's 99.9th-percentile think, as a share of the starting clock, for that class (about 100 s at 10+0 for 1100 and 1700); max_clock_share stays. A flat 10% cap would be less human: at 10+0, 12-37% of players' game sides have a think over 10% of the start.

### X3. Think-time calibration targets

Calibration targets per preset at 10+0, length-reweighted like W4's clock card: clock left at the end, and the share of game sides with a think over 10% of the start, each within 5 points of the band's Lichess figure.

### X4. Resigning per preset

Resigning per preset (resign_win_pct, resign_moves, resign_chance) matches the band's non-time resign share, premature share (judge gives 10%+ to win) and hopeless moves: 95% intervals overlapping the human ones, or as close as the three allow together.

### X5. Strong time trouble

Strong's zeitnot_slip_chance is set so its judged 150+ cp time-trouble ratio lies inside the human interval (aim 1.25x). Default and beginner stay.

### X6. N3 as written

N3 as written; measured and reported, no further tuning.

### X7. Left as is

Left as is: draws (within about 2 points of players once agreed draws are left out; test games have no draw offers), F3 (inside its ±10-point rule), F1, default and beginner time trouble. Moodfish still never loses on time (not modelled).

---

## Addendum Y: milestone 5 closed (10 Dec 2026)

> Decided by the planning chat, for the user to review. It supersedes earlier text where it differs (Addendum C18's `session_in` and `autocorr` rules, `form` pass/fail target, Addendum F3's interval check, and Addendum X2's think-time cap).

### Y1. Accepted as is

Accepted as is, no further tuning: strong's strength (2235, 65 under its aim: a base change of +100 gained 23, and human-like resigning costs points); strong's judged time-trouble ratio (its time trouble falls in simple endgames; the human sample is thin); default's hopeless moves (0.80 vs 0.34); Moodfish never losing on time.

### Y2. N3 mood check; session_in and form information only

N3 works: games in bad-day sessions have a blunder 1.7-2.5x as often as in good-day ones. The within-session (C18, r > 0.2) and form (r <= -0.30) targets came from the original spec, not from players, and per-game average loss is too noisy to show N3, so both checks become information only. New mood check: pass when games in bad-day sessions (slip multiplier > 1.2) have a blunder at least 1.5x as often as games in good-day sessions (< 0.8).

### Y3. Across-session blunder autocorrelation

The game-to-game blunder autocorrelation check counts only pairs across session boundaries; links inside a session are N3's design.

### Y4. F3 95% interval

F3 is judged on its 95% interval like the other checks: pass when the interval reaches within 10 points of the target.

### Y5. Think-time cap of 40% of starting clock

No single think may exceed 40% of the starting clock in any class: the largest 99.9th-percentile think in human-baseline.md's table is 38.9%. Classical-1700's fitted 83% most likely comes from players leaving the board.

---

## Addendum Z: milestone 7, higher levels (10 Dec 2026)

> Decided by the planning chat, for the user to review. It supersedes earlier text where it differs.

### Z1. M5 closed; beginner across-session blunder autocorrelation

M5 is closed. Beginner's across-session blunder autocorrelation reads "not enough data" (r = +0.15 over 141 session boundaries, within chance; its slip multiplier across boundaries r = +0.00): accepted.

### Z2. Milestone 7 overview

Milestone 7: levels above 2300 that reach their labels and still play like people. Moves still come only from Maia's proposals. Levers: a tighter Stockfish veto at high levels, and sharper Maia sampling (Z6). First target: a master preset at 2500 (Lichess scale); strong is then checked against real 2300 players the same way. App levels are set to measured strength at the end of M7, replacing a separate cap. M7a measures and tries settings; M7b tunes, sets app levels and updates the engine.

### Z3. Human quality yardstick

Human yardstick: Lichess 10+0 bands 1100, 1700, 2000, 2300 and 2500 (side within +-100 of the aim, opponent within +-200 of the side). Players and Moodfish are measured the same way, on moves from ply 17 on that aren't forced, from positions not already decided (judged |eval| <= 400 cp before the move), with 60 s or more left (time-trouble moves shown apart). Measures: share of moves losing 50+, 100+, 150+ and 300+ cp; mean loss (capped at 1000); how often the move is Stockfish's first choice; Maia-3 at the band's rating for both sides: its mean chance for the move, how often the move is its first choice, and engine-only moves (Stockfish's first choice that Maia gives under 5%). Moodfish runs use their aim's band (beginner 1100, default 1700, strong 2300, master 2500). A quality rating places any run on this human curve: the band aims interpolated on the 150+ share, and separately on mean loss; outside 1100-2500 the end segment is extended and marked extrapolated.

### Z4. Strength measurement above 2300

Above 2300 Maia's rating labels flatten (+100 on strong's base gained 23), so the Maia ladder alone can't place a 2500 level. There, strength is the head-to-head score against today's strong preset, anchored at its measured 2235, checked against the quality rating and the Maia and Stockfish ladders.

### Z5. Human-like play criteria (judged in M7b)

A level plays like people (judged in M7b) when, against its band: the four loss shares and the mean loss are inside the band's 95% interval or within 10% of its value, whichever is wider; its Stockfish first-choice and engine-only shares are no higher than the top of that range; and under 1% of its moves fall back to Stockfish's best move (no Maia move inside the limit).

### Z6. Maia sample power

New setting [maia] sample_power (default 1.0, no change): Maia's chances are raised to this power before Moodfish draws its candidate moves; above 1, Maia's likelier moves are chosen more often.

---

## Addendum AA: one Moodfish folder (11 Dec 2026)

> Decided by the planning chat, for the user to review. It supersedes earlier text where it differs.

All Moodfish folders live under X:\Moodfish: project (the repo, was X:\Documentsmoodfish), engine, frozen-35, next-move, play, online, downloads and assets (each was X:\moodfish-<name>); retired folders are in X:\Moodfish\old. Paths in earlier text mean these.

---

## Addendum AB: milestone 7b, levels by the human yardstick (11 Dec 2026)

> Decided by the planning chat, for the user to review. It supersedes earlier text where it differs.

### AB1. Z3 calm quality measures decide each level

The Z3 quality measures on calm moves now decide each level; the Maia ladder and head-to-head scores stay as information (Z4 no longer sets strength).

### AB2. Human-like pass criteria

A level passes against its band when, on calm moves: the 50+, 100+, 150+ and 300+ cp shares and the mean loss are inside Z5's window on both sides (the band's 95% interval or ±10% of its value, whichever is wider); its Stockfish and Maia first-choice shares are within ±3 percentage points of the band's; engine-only moves are no higher than the band's window top; and under 1% of moves fall back to Stockfish's best. This replaces Z5 for retuned levels.

### AB3. Levels retuned and default kept

Beginner (band 1100), strong (2300), expert (2000, starting from strong's final values with base_elo lowered toward 2000) and master (2500, from M7a's variant C) are retuned to AB2. Default (1700) stays as M5 left it: its losses fit, and its first-choice shares sit 5-6 points under the band (less engine-like than people), which is accepted.

### AB4. Tuning levers and preset isolation

Levers, in this order: [veto] best_move_weight above 1 (Moodfish picks Stockfish's first choice 5-8 points less often than people at every level; about 1.3-1.5 should close it); [maia] sample_power up to 1.5 (Maia first choice); the veto limit (300+ tail); the blunder dice (300+ and 150+); [maia] base_elo (mean loss). The expert and master presets write every lever in their own files, so strong's retune doesn't leak into them. The non-blended twins copy the final values.

### AB5. Measurement for M7b's trials and M7c's confirms

Measurement for M7b's trials and M7c's confirms: 200 games at 10+0 per run, 7 workers as in M7a, below-normal priority, default move times, against a ladder around the band: beginner Maia 900/1100/1300 (Stockfish can't play below 1320); default Maia 1500/1700/1900 + Stockfish 1320/1600/2000; expert Maia 1800/2000/2200 + Stockfish 1500/1900/2300; strong Maia 2100/2300/2500 + Stockfish 1800/2200/2600; master Maia 2300/2500/2600 + Stockfish 2000/2400/2800 (M7a's). A run counts only if other processes averaged 10% CPU or less. Each preset names its band; the report no longer guesses it from base_elo.

### AB6. Apps (M7c)

Apps (M7c): five levels labelled 1100, 1700, 2000, 2300 and 2500 (Lichess rapid), each its blended preset (fallback: the non-blended twin); nothing above 2500. Next Move, the user's main app, comes first: each level is also measured with blunders off, its default mode, and labelled from that measurement when blunders are off (2500+ at the top); labels also give an approximate chess.com rating.

### AB7. Rulings on the Addenda A-AA trace

Rulings on the Addenda A-AA trace (docs/reviews/2026-12-11-addenda-trace.md): A5 step 3 superseded by L1 and AB4; A7 parked (it would change play); A11's statistical checks parked until after M7c; M1 and M4 superseded by AB; M2 and J4 parked; the untested settings get tests (Duet).
