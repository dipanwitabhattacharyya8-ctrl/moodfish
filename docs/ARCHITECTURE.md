# Moodfish architecture

For AI agents. Written from the code on `milestone-1-core-engine` at `b8f3acd` (11 Dec 2026). Builds on
`docs/IMPLEMENTATION_NOTES.md` (how each milestone was built and why) and does not repeat it. Spec: `BUILD_BRIEF.md`
(section 2 locked; later addendum wins). Every key: `docs/CONFIG_REFERENCE.md`. `⚠AB` = may change with Addendum AB (M7b, pending).

## Summary

- **Ready:** this map is enough to change a play module without reading the whole brief. Play path = `uci.py` → `decide.decide()`; everything else is support (mood, session, timing, repertoire, grader, maia).
- **Recommend (S, <1 h):** point `CLAUDE.md`'s reading list at this file and `CONFIG_REFERENCE.md`; owner's call, M7b owns `CLAUDE.md` until M7c.
- **Recommend (S, <1 h, after M7c):** add `[repertoire]`, `[clock]`, `[timing]`, `[review]` and `maia.sample_power` to `config.toml` with comments; today they exist only in `config.py` `DEFAULTS`, so users can't see them.
- **Decision (owner):** UCI `BaseElo` advertises `default 1600`, but unset means `config.toml` `maia.base_elo` (1725 since W7). GUIs that send the advertised default get 1600, not 1725. Fix = advertise 1725 or read it from config (S, but it changes play for such GUIs, so owner decides).
- **Decision (owner):** `session.learning_cp_per_session` and `clock.zeitnot_blunder_multiplier` are config keys that play never reads (generator-only / report target). Keep as documented, or drop (S).
- **Known risk:** `decide.py` (962 lines) mixes ten steps in one function; any new step must keep the stream draw order or seeded replays change (see "Determinism").
- **Not covered:** apps (`X:\Moodfish\play`, `next-move`, `online`) and `tools\update_engine.*` live or act outside the repo; described only at their interface.

## 1. Processes at play time

```
Chess GUI / app ──UCI stdin/stdout──> moodfish (uci.py, Python 3.11+)
                                        ├─ Grader (grader.py): Stockfish "main" (Threads/Hash from [engine]) + "glancer" (1 thread, 1 MB hash, depth-2 glances)
                                        ├─ MaiaClient (maia.py) ──JSON lines──> maia_sidecar.py in .venv-maia (PyTorch, Maia-3 23M on CPU)
                                        ├─ Book (book.py, EPD-keyed JSON) → Repertoire (repertoire.py, per-player line trees)
                                        ├─ timing fit (timing.load_fit: [timing] + data/think_time.json bands)
                                        ├─ SessionManager (session.py, %APPDATA%\moodfish\session.json)
                                        └─ JSONL decision log (off unless LogFile / output.log_file)
```

- The sidecar imports nothing from Moodfish (`python -I`). Request: FEN some plies back + up to `HISTORY_MOVES` moves, `self_elo`, `oppo_elo`. Reply: probabilities for every legal move.
- Maia failure mid-play → stand-in prior (softmax over Stockfish candidates, `[prior]`) until the next game, then one restart (`_retry_maia`, review R4).
- No Stockfish → random legal move with an `info string error`.

## 2. Module map

### Play modules (`moodfish/`)

| Module | Lines | Role | Key entry points |
|---|---|---|---|
| `uci.py` | 641 | UCI loop, options, lazy (re)load of config/engines/book/repertoire/fit, threads, `stop`, log | `UciEngine.handle`, `_ensure_ready`, `new_game`, `cmd_go`, `_search`, `stop_search` |
| `decide.py` | 962 | The move decision, blunders, mate misses, misclicks, resign/draw | `decide`, `_decide`, `maia_proposes`, `find_blunder`, `deliberate_miss`, `_misclick` |
| `config.py` | 394 | `DEFAULTS`, `extends` chain, style file, path resolution, `validate` | `load_config`, `resolve_path`, `app_dir` |
| `mood.py` | 92 | Per-game form, blunder budget (N3-normalised), tilt | `Mood.roll`, `start_tilt`, `tilt_factor` |
| `session.py` | 152 | Session state file, gaps, breaks, warm-up, fatigue, N3 slip multiplier | `SessionManager.start_game`, `touch`, `session_slip_multiplier` |
| `timing.py` | 251 | Think-time model, clock classes, complexity, zeitnot threshold, caps | `load_fit`, `think_ms_for`, `think_cap_ms`, `zeitnot_threshold_ms` |
| `timeman.py` | 63 | Parse `go`; search budget from the GUI clock (separate from think time) | `parse_go`, `think_time` |
| `seeding.py` | 46 | A15 master/game/session seeds and 13 named streams | `master_seed`, `game_streams` |
| `phase.py` | 24 | Opening / middlegame / endgame | `detect_phase` |
| `book.py` | 63 | Weighted book (format 1) | `Book.load`, `moves`, `choose` |
| `repertoire.py` | 172 | A2 systems, memory depth, novelty (A6) | `Repertoire.choose_system`, `pick`, `line_depth`, `novelty`, `warm`; `RepertoireState` |
| `grader.py` | 145 | Stockfish wrapper with abortable searches | `find_stockfish`, `Grader.analyse`, `glance`, `abort` |
| `maia.py` / `maia_sidecar.py` | 138 / 109 | Sidecar client / server | `start_maia`, `MaiaClient.probabilities` |

### Support packages

| Package | Role | Entry |
|---|---|---|
| `moodfish/report/` | Test report (M1.5 onward): play batches, judge, check, render | `python -m moodfish.report` (`cli.main`); `report.matetest`; `report.pool` |
| `moodfish/review/` | Game review (M3.6, K/R/T/U): PGN → HTML + JSON; optional "Why Moodfish lost" from the decision log (`--log`, `whylost.py`) | `moodfish-review` (`review/cli.main`) |
| `moodfish/corpus/` | Offline data pipeline (M3): corpus → blended book, style | `tools/build_corpus.py` |
| `tools/` | One-off and maintenance scripts: fits, baselines, probes, downloads, engine updater | see section 8 |

## 3. From a UCI command to a move

Command thread (`UciEngine.run` → `handle`), one line at a time:

1. `uci` → id + 8 options: `ConfigFile`, `BaseElo` (600–2600), `Seed`, `Debug`, `LogFile`, `SessionFile`, `SimulateTime`, `Player`.
2. `setoption` → `self.options`; `ConfigFile` clears `cfg` (reload on next `isready`/`ucinewgame`/`go`).
3. `isready` → `ensure_ready()` (under `_init_lock`), each part keyed so it reloads only on change:
   config (path + mtime) → Grader (path) or `configure(threads, hash)` → Maia (enabled/python/model/checkpoint/device/threads) →
   Book (path, max_ply, min_games) → Repertoire (book key + repertoire keys + `Player`; `warm()` ≈2 s on the blended book) → timing fit (`[timing]` JSON + file mtime).
4. `ucinewgame` → `end_game()`: reload check, `game = None`. The next game is counted only when a move is asked for (D2: no phantom games).
5. `position` → board; a position that does not continue the last one (not a prefix/extension of the move list, back to startpos, or a FEN not reachable in ≤2 plies) ends the game (`_continues`, `_reachable`).
6. `go` → `stop_search()`; `parse_go`; if config/grader/game missing, a cold start runs `_init_for_go` on a worker (V4) so `stop` stays responsive; `session.touch()`; search thread `_search(board copy, params, stop event)`.
7. `stop` → set event, `grader.abort()`, join `STOP_DEADLINE_S` (0.4 s); if still busy, answer the first legal move and drop the late answer (`_reply` dedupes one `bestmove` per `go`). Known issue R5: the final `join()` has no timeout.

Search thread, `_search`:

1. Game over → `bestmove 0000`. Wait for cold start (`_await_init`; `stop` first → any legal move).
2. `tt = timeman.think_time(params, turn, move_overhead_ms)` (GUI budget: movetime, or remaining/`movestogo`(30) + 0.75·inc, capped at 20% of remaining). `clock = Clock(remaining, inc)` from `wtime/btime` (None without a clock).
3. `d = decide(board, game, cfg, grader, book, base_elo=BaseElo option or None, think_time=tt, go_depth, go_nodes, maia=_human_model(stop), repertoire, clock, fit if clock)`.
4. P4: if `d.details["think_ms"]` and not `SimulateTime`/infinite/ponder, wait until the think time is used (`stop` cuts it short).
5. `_report`: `info depth … score … time … pv …`; with `Debug`, an `info string moodfish <kind> …`; `_log` writes one JSONL row (`PENDING_LABELS` + `d.details`).
6. `info string resign` (S1, once a game) then `bestmove`.

`new_game()` (first `go` of a game): game index +1 → `game_streams(master, index)` → `SessionManager.start_game` → `Mood.roll` → `roll_blind_spot` → game record to the log → `grader.new_game()`.

### Inside `decide()` (order matters: see Determinism)

`decide` = `_Ctx` (timing labels, zeitnot flag) → `_decide` → `ctx.finish` (think time for book/only moves, clock labels) → `_misclick`.

| Step | What | Returns `kind` | Brief |
|---|---|---|---|
| 1 | One legal move | `only` | §3 |
| 2 | Repertoire: pick system (`book` stream), memorised move unless `in_book_error_rate` slip (from ply 2); leaving logs `deviation` / `memory_end` / `memory_slip`. No repertoire → plain `Book.choose` | `book` | A2, J3, Q4 |
| 3 | With a clock + fit: complexity from Maia at `timing.complexity_elo` → cell (`book`, `exit`, `<phase>-<low/mid/high>`) → `think_ms_for` → search budget ≤ 80% of think | – | A4, P2, P4, U1, X1, X2, Y5 |
| 4 | Stockfish MultiPV `veto.candidates` at `phases.depth[phase]` (capped by `go depth`), 75% of the budget. No result → random legal | `fallback` | §3, D5 |
| 5 | Optional tilt on eval drop (`tilt.on_eval_drop`, off) | – | §4 |
| 6 | Resign streak and per-game roll (`resign` stream) → `details.resign` | – | S1, X4 |
| 7 | Effective rating = base + ramp[phase] + form − tilt·`elo_penalty`, clamped 600–2600; limit = `veto_limit` (table interpolation) + warm-up + fatigue + tilt·`veto_extra_cp` + novelty + zeitnot; consult roll | – | §4, D1, D5, I3, L2, L3, A3, A5 |
| 8 | Maia probabilities at the effective rating vs `opponent_elo` (or base); considered set = `candidate_set_size` distinct draws (`maia` stream), weight = p^`sample_power` × style × draw weight × `best_move_weight` | – | A5, I3, L1, S1, Z6 |
| 9 | Blunder roll (`blunder` stream; budget left, from `first_move`, × `phase_weight`), then in zeitnot the slip roll (`slip` stream, carry-over). `find_blunder`: set first, Maia's likeliest losing move ≥ `maia_min_prob`, then glance; blind-spot theme preferred; swap into the set | `blunder` / `slip` | D4, F2, H3, Q1, S2 |
| 10 | Forced mate on the board: find with `find_mate_probability` (`mate` stream); miss from Maia's top non-mating moves, floor −500 cp, deep re-check at `miss_check_depth` within the think time | `mate` / `mate_miss` | F1, H2, I7, Q2, T4 |
| 11 | Normal: `maia_proposes` → intended / backup / long-think / Maia-list fallback / Stockfish-best fallback. No Maia → stand-in softmax over candidates inside the window | `normal` / `fallback` | I3, L1, A4 |
| 12 | Misclick (`misclick` stream) on `book`/`normal`/`fallback` from `min_ply`: neighbouring move of the same piece, scored, never allowing mate | `misclick` | S3 |

`Decision(move, kind, phase, elo, window, candidate, details)`. `details` is the log row's body; the report reads it, so renaming a field breaks `moodfish/report/`.

### Determinism

- A15: `Seed` 0 = entropy per process; N = `sha256(str(N))`. Game seed = master + game index; 13 streams by HMAC: `form, blunder, tilt, book, maia, rejection, timing, consult, mate, slip, resign, blind_spot, misclick`.
- Same `Seed` + fresh `SessionFile` + Maia `threads = 1` + fixed depth ⇒ identical moves and logs (`tests/test_integration.py`).
- Each stream's draw count per move is part of behaviour. Adding a draw to an existing stream, or moving a draw before another step's, changes every later seeded game. New randomness → new stream name in `seeding.STREAMS`.

## 4. Mood, sessions and time

- **Session (A16, D1–D2, N3):** `SessionManager` keeps index, games, last activity in the state file. Gap > `session_gap_new_minutes` → new session (new form from `session_form_sd_elo`); `session_gap_break_minutes`..new → break (fatigue × (1 − `recovery_after_break`)). Warm-up cp fades over `warmup_games`; fatigue += `fatigue_rate_cp_per_game` per earlier game. N3: session form also sets `slip_multiplier` (log-linear in form, mean 1) on the per-game blunder chance.
- **Mood (per game):** form = session form + N(0, `per_game_noise_elo`); budget = `randint(min, max)` with probability (1 − `clean_game_chance`) × N3 multiplier × truncation correction; tilt lasts `randint(min_moves, max_moves)` own moves, factor falls linearly 1 → 0.
- **Think time (A4/P4/X1/X2/Y5/U1):** share of "time left" (clock + `future_increment_moves` × inc) drawn log-normal from the cell (`cells_by_class` for the clock class, `-sd` variant for no increment, then region cells, then config cells), shifted per class, long think with `long_think_probability` (top decile), capped by `think_cap_ms` (≤ `max_start_share` and the band's p99.9 of start; ≤ `max_clock_share` of clock) and in zeitnot by `zeitnot_cap_share`; floor `min_think_ms`. Band = nearest to `base_elo + ramp.middlegame` ⚠AB.
- **Zeitnot (A3, Q1):** clock < `zeitnot_share` × (start + 40 × inc) → limit + `zeitnot_quality_penalty_cp`, jitter × `zeitnot_jitter`, slip roll.

## 5. Config and presets

- Load: `DEFAULTS` ← file (`extends` resolved recursively relative to each file; loop = error; UTF-8 BOM allowed) → `_base_dir` = the file's folder → `[style] file` merged and removed → `validate`. Errors → `info string error`, keep the last good config (or `DEFAULTS`).
- Reload: on `isready` / `ucinewgame` / cold `go` when path or mtime changes (edits apply from the next game).
- Paths: relative to the config's folder, else the program folder (`resolve_path`). Frozen engine copies use absolute paths (V2).
- Preset tree (`⚠AB` for all values):

```
config.toml (default, base 1725, sample book, config think-time cells)
├─ config-beginner.toml (base 1000)          ├─ config-strong.toml (base 2300)
└─ config-blended.toml (blend_book, style.toml, think_time.json)
   ├─ config-blended-beginner.toml (1000)    ├─ config-blended-strong.toml (2300)
                                             │  └─ config-blended-master.toml (2600, scalar 600 cp limits; Z2 candidate)
```

- Apps (outside the repo, from HANDOFF AA): 11 levels 700–2600; `BaseElo = level − 100`; `Player = "level-<level>"`; ≤1200 → blended beginner, 1400–1800 → `config.toml`, ≥2000 → blended strong. M7b replaces this mapping ⚠AB.
- Engine versions: `tools/update_engine.py` (shortcut "Update Moodfish" via `update_engine.ps1`) freezes the branch head into `X:\Moodfish\engine\<date>-<commit>` with data files and its own `.venv`/`config.toml`, runs its tests (minus `tools/engine_known_failures.txt`), then switches `current.txt`; keeps 3; `--use <name>` rolls back; `frozen-35` is the permanent fallback.

## 6. Test report pipeline (`moodfish/report/`, read-only for agents until M7c)

```
cli.main ─ parse args (--games, --levels, --maia-levels, --config, --clock, --seed, --workers, --engine-dir …)
 ├─ build_sessions: games grouped into sessions N(6,2) with breaks (generator-only [session] keys)
 ├─ ProcessPool(workers, below-normal priority) → runner.play_session (temp session file)
 │    └─ per game: own Moodfish process (SimulateTime, own dice) vs Stockfish UCI_Elo or MaiaOpponent;
 │       judge = separate Stockfish (depth 12, re-check ≥100 cp at depth 20); moves.jsonl, games.pgn
 ├─ quality.annotate_games_band_maia (Z3: Maia at the band for both sides)
 ├─ metrics.analyse (+ rt.rt_checks A11/P, tells.compute S5, quality Z3-Z5, mate_check F1) → checks pass/warn/fail/na; TARGETS
 ├─ matetest.run_mate_test (F1) unless --no-mate-test
 └─ page.render → report.html; summary.plain_summary → summary.txt; results.json, manifest.json
    in reports/runs/<date>-<label>/ (git-ignored); compared with the previous run
pool.py: several runs of one preset → pooled 95% intervals (W2)
```

## 7. Game review pipeline (`moodfish/review/`)

```
review/cli.main(game.pgn, --config, --opponent-rating, --out)
 └─ Reviewer(cfg): Stockfish path, Book(review.book_path), openings.json, Maia (optional), Narrator (optional), init_s
     └─ review.build_review
          read_game (refuses result "*", R8) → judge.analyse_positions (depth 20, workers = cores capped by free memory)
          → classify_move (lila Advice: win% drops 5/10/15; mate rules, T1) → book marks (blended book + opening list, not trap lines, T2)
          → accuracy (lila formula, R2) → ratings (R4) → findability (Maia at the player's rating, mass/max moves, depth 18, U2)
          → patterns.detect (only when Stockfish's line confirms, R3) → pick_key_moments (≤5 per player, ≥3 moves apart, R7) → clock (R10)
     └─ Narrator (optional, LM Studio OpenAI-compatible URL): slot-filling text, fact_check, one retry with the failure (U3), running stats file
 └─ page.render (html.escape on all PGN text, R12) + JSON (R11)
```

## 8. Offline and maintenance tools

| Area | Tools | Writes |
|---|---|---|
| Data (M3, git-ignored) | `build_corpus.py` (unpack, extract, book, style, report), `audit_players.py`, `make_openings.py` | `data/region_games.jsonl`, `blend_book.json`, `style.toml`, `openings.json`, `corpus_report.md` |
| Think-time fit | `fit_think_time.py`, `lichess_baseline.py`, `think_extremes.py` | `data/think_time.json` (region cells + per-band Lichess cells), `reports/human-*.{json,md}` |
| Tuning probes | `fit_limit.py`, `tune_blunders.py`, `maia_rating_probe.py`, `maia_baseline.py`, `findability_spread.py`, `rejudge_mistakes.py`, `region_resign_baseline.py`, `human_tells.py`, `compare_runs.py`, `pool_runs.py` | reports |
| Setup | `fetch_downloads.py` (+ `DOWNLOADS.md`), `setup_maia.py` | outside the repo, `.venv-maia`, `models/` |
| Engine versions | `update_engine.py` / `.ps1` | `X:\Moodfish\engine\…` |
| Review samples | `review_samples.py` | `reports/reviews/` (git-ignored) |

## 9. Rules and traps for agents

- Allowed now: docs, tests, report-only reviews. Not allowed without the owner: anything that changes play (any `decide.py` branch, stream draws, defaults, presets), data files, `moodfish/report/`, `reports/`, `HANDOFF.md`, `BUILD_BRIEF.md`, `CLAUDE.md`, `docs/jobs/` (M7b owns them until M7c).
- Tests: `.venv\Scripts\python -m pytest -q` (Windows). Many tests use `conftest.FakeGrader` and `fake_maia`, so most run without Stockfish or Maia; integration tests need Stockfish.
- `config.toml` deliberately uses the sample book so tests don't depend on git-ignored `data/` (IMPLEMENTATION_NOTES, M3).
- Log fields are a contract with `moodfish/report/` and `tools/`; add fields, don't rename.
- Maia's rating knob is weak between neighbours (I2: ~2.5 cp per 100 points above 1100); strength comes mostly from the rating + ramp, not the limit (L2).
- Never use Moodfish on other sites or against people who don't know it's an engine (section 2, J, N1).
