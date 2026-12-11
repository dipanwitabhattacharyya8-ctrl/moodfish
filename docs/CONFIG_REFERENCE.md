# Moodfish config reference

For AI agents. Every key in `moodfish/config.py` `DEFAULTS` (code at `b8f3acd`, 11 Dec 2026), its default, what the shipped files set, meaning, the addendum that set it, and the tests that cover it. Architecture: `docs/ARCHITECTURE.md`. `⚠AB` = may change with Addendum AB (M7b, pending).

## Summary

- **Ready:** 144 leaf keys in 23 sections, all listed. Loader rules in "Loading" below; validation rules in `config.validate`.
- **Gap (S, 1-2 h, tests only):** keys no test names and that no test exercises through behaviour: `engine.move_overhead_ms`, `maia.startup_timeout_s`/`move_timeout_s`, `selection.novelty_threshold`, `clock.zeitnot_cap_share`/`zeitnot_jitter` (only via defaults in `test_rt`), `timing.complexity_elo`/`complexity_cuts`/`future_increment_moves`/`min_think_ms`, `mate.miss_check_time_s`, `blunders.glance_candidates`/`glance_max_loss_cp`, `blind_spot.game_chance` (only at default), `tilt.min_moves`/`max_moves`/`eval_drop_cp`, `output.*`, most `review.*` and `review.narrator.*`. Ready to build as a tests-only PR after M7c.
- **Recommend (S):** surface `[repertoire]`, `[clock]`, `[timing]`, `[review]`, `[selection]` novelty keys and `maia.sample_power` in `config.toml` with comments (owner's file; after M7c).
- **Decision (owner):** dead or report-only keys: `session.learning_cp_per_session` (nothing reads it), `clock.zeitnot_blunder_multiplier` (report target only, play ignores it). Keep documented, or remove (S).
- **Decision (owner):** code default and `config.toml` differ for 12 keys (table at the end). A missing `config.toml` silently plays the code defaults (e.g. base 1600, scalar 80/100/40 cp limits, blunder chance 0.05), a different engine. Option: make `DEFAULTS` mirror `config.toml` (M, changes play when no file is found).
- **⚠AB:** preset values (`maia.base_elo`, `veto.max_loss_cp`, `blunders.*`, `outcome.*`, `clock.zeitnot_slip_chance`, `maia.sample_power`, master preset) are M7b's to retune; re-read the presets before relying on the numbers here.

## Loading

- `load_config(path)`: `DEFAULTS` ← file. `extends = '<file>'` (top level) is resolved relative to the extending file, recursively; a loop is an error. UTF-8 BOM allowed. Dicts deep-merge; lists and scalars replace.
- `[style] file = '<toml>'` (not in `DEFAULTS`): its `[style.<phase>]` values replace the per-phase multipliers; missing file ignored; the key is removed after merging.
- `_base_dir` (internal) = the loaded file's folder. Paths: absolute, else `_base_dir/<p>`, else `app_dir()/<p>` if that exists (`resolve_path`).
- Errors (`ConfigError`) are sent as `info string error: …`; the engine keeps the last good config, or `DEFAULTS` on first load.
- Reload when the file's path or mtime changes, at `isready`, `ucinewgame` or a cold `go`.
- UCI options that override config: `BaseElo` → `maia.base_elo`; `SessionFile` → `session.state_file`; `LogFile` → `output.log_file`; `Debug` ORs `output.debug`; `Player` → `repertoire.player`. `ConfigFile` picks the file. `Seed`, `SimulateTime` have no config key.
- Env: `MOODFISH_STOCKFISH` (used when `engine.stockfish_path` is empty, before `engines/`, PATH, winget).

## Shipped files

| File | Extends | Sets |
|---|---|---|
| `config.toml` | – | Default preset. All sections except `repertoire`, `clock`, `timing`, `review`; `selection` only `candidate_set_size`; no `maia.sample_power` |
| `config-beginner.toml` (B) | `config.toml` | `maia.base_elo` 1000, `mate.find_mate_probability` 0.70, `blunders.clean_game_chance` 0.2 / `max` 4 / `chance_per_move` 0.42, `clock.zeitnot_slip_chance` 0.5, `outcome.resign_win_pct` 13.5 / `resign_moves` 2 / `resign_chance` 0.54 |
| `config-strong.toml` (S) | `config.toml` | `maia.base_elo` 2300, `find_mate_probability` 0.95, `clean_game_chance` 0.75 / `max` 1 / `chance_per_move` 0.15, `zeitnot_slip_chance` 0.30, `resign_win_pct` 11.5 / 2 / 0.78 |
| `config-blended.toml` (BL) | `config.toml` | `book.path` `data/blend_book.json`, `style.file` `data/style.toml`, `timing.file` `data/think_time.json` (all git-ignored) |
| `config-blended-beginner.toml` | BL | same overrides as B |
| `config-blended-strong.toml` | BL | same overrides as S |
| `config-blended-master.toml` (M) | blended-strong | `maia.base_elo` 2600; `veto.max_loss_cp` scalar 600 per phase (Z2 candidate) ⚠AB |

Columns below: **Code** = `DEFAULTS`; **config.toml** = value there (blank = not set, code default applies); **Presets** = overrides; **Set by** = brief section/addendum; **Tests** = files in `tests/` that name the key (grep, file names without `test_`/`.py`), plus "via" = exercised at its default by a named test.

## [engine]

| Key | Code | config.toml | Presets | Meaning | Set by | Tests |
|---|---|---|---|---|---|---|
| `stockfish_path` | `''` | `''` | – | Stockfish binary; empty = `MOODFISH_STOCKFISH`, `engines/`, PATH, winget | §6, M1 | conftest, integration, report, review (as fixture paths) |
| `threads` | 1 | 1 | – | Main Stockfish `Threads` (glancer always 1) | §6 | – |
| `hash_mb` | 64 | 64 | – | Main Stockfish `Hash` | §6 | fixes_u |
| `move_overhead_ms` | 50 | 50 | – | Subtracted from `go` budgets and from the P4 wait | M1 | – |

## [maia]

| Key | Code | config.toml | Presets | Meaning | Set by | Tests |
|---|---|---|---|---|---|---|
| `enabled` | true | true | – | Off = stand-in prior (`[prior]`) | M2 | human |
| `python` | `.venv-maia/Scripts/python.exe` | same | – | Sidecar interpreter | M2, §3 | update_engine |
| `model` | `maia3-23m` | same | – | `maia3-23m` or `maia3-5m` | E2 | fixes_duet, fixes_duet_3, fixes_u, review_duet |
| `checkpoint` | `''` | `''` | – | Empty = `models/<model>.pt` | M2 | update_engine |
| `device` | `cpu` | `cpu` | – | GPU unused for play | E2 | – |
| `threads` | 1 | 1 | – | Sidecar threads; 1 keeps seeded games reproducible | M2 | – |
| `base_elo` | 1600 | **1725** | B 1000, S 2300, M 2600 ⚠AB | Base rating; UCI `BaseElo` overrides; also picks the think-time band (with `strength.ramp.middlegame`) | §4, L2, W7 | basics, decide, fixes_u, uci |
| `opponent_elo` | 0 | 0 | – | Maia's `oppo_elo`; 0 = the base rating | M2 | decide |
| `sample_power` | 1.0 | – | ⚠AB | Maia's chances raised to this power before the candidate draw; >1 sharpens | Z6 | basics, decide |
| `startup_timeout_s` | 60 | 60 | – | Sidecar start limit | M2 | – |
| `move_timeout_s` | 10 | 10 | – | Per-request limit; exceeded = Maia stopped | M2 | – |

## [selection]

| Key | Code | config.toml | Presets | Meaning | Set by | Tests |
|---|---|---|---|---|---|---|
| `candidate_set_size` | 3 | 3 | – | K moves drawn from Maia (the considered set); also K for mate misses | A5, I3, L1, H2 | decide, human, rt, settings_coverage |
| `novelty_penalty_cp` | 40 | – | – | Limit widening when novelty > threshold | A5 | rt |
| `novelty_threshold` | 0.6 | – | – | Novelty (0-1) above which the penalty applies | A5, A6 | – (via rt `test_far_from_the_repertoire_the_limit_widens`) |

## [repertoire]

| Key | Code | config.toml | Presets | Meaning | Set by | Tests |
|---|---|---|---|---|---|---|
| `enabled` | true | – | – | Off = plain `Book.choose` | A2, J3 | human |
| `player` | `moodfish` | – | apps: `level-<n>` | Seeds the repertoire; UCI `Player` overrides | A2, Q4 | rt, uci |
| `white_systems` | [1, 3] | – | – | Range of White systems known, drawn once per player | A2 | rt |
| `black_defenses` | [1, 2] | – | – | Range of Black defences | A2 | – |
| `consistent` | true | – | – | Always the first system per colour | A2 | rt |
| `in_book_error_rate` | 0.05 | – | – | Memory slip chance per in-book move from ply 2 | A2 | rt, settings_coverage |
| `depth_range` | [6, 15] | – | – | Memory depth per line, plies from start | A2 | rt, settings_coverage |
| `novelty_scale` | 8 | – | – | Pawn-square differences for novelty 1.0 | A6, J3 | rt |

## [clock]

Active only when `go` gives `wtime/btime` and a timing fit is loaded.

| Key | Code | config.toml | Presets | Meaning | Set by | Tests |
|---|---|---|---|---|---|---|
| `zeitnot_share` | 0.1 | – | – | Time trouble below this share of (start + 40·inc) | A3, P4 | fixes_duet_3 |
| `zeitnot_quality_penalty_cp` | 60 | – | – | Limit widening in time trouble | A3 | rt |
| `zeitnot_blunder_multiplier` | 1.8 | – | – | Q1 target ratio; read by the report only, not by play | A3, Q1 | settings_coverage |
| `zeitnot_slip_chance` | 0.08 | – | B 0.5, S 0.30 ⚠AB | Slip roll per time-trouble move (outside the blunder count); failed find carries over | Q1, X5 | rt, settings_coverage |
| `zeitnot_cap_share` | 0.15 | – | – | Think cap in time trouble, share of clock | A4 | – (via rt time-trouble tests) |
| `zeitnot_jitter` | 0.3 | – | – | Log-normal jitter multiplier in time trouble | A4 | – (via rt) |

## [timing]

| Key | Code | config.toml | Presets | Meaning | Set by | Tests |
|---|---|---|---|---|---|---|
| `file` | `''` | – | BL `data/think_time.json` | Fit file (region cells + per-band Lichess cells, class shifts, caps); empty = `cells` below | P4, X1 | conftest, fixes_u, rt, update_engine |
| `complexity_elo` | 2000 | – | – | Rating at which Maia reads complexity (both sides) | P2 | – |
| `complexity_measure` | `entropy` | – | – | `entropy` or `top` (fit file overrides) | P2 | – (via rt `test_complexity_measures_and_levels`) |
| `complexity_cuts` | [1.2, 1.9] | – | – | low/mid/high cuts (fit file overrides) | P2 | – |
| `future_increment_moves` | 20 | – | – | Increments counted in "time left" (fit overrides) | P4 | – |
| `exit_moves` | 3 | – | – | Own moves after leaving the book that use the `exit` cell | A4 | settings_coverage |
| `long_think_probability` | 0.04 | – | – | Top-decile think; plays the least likely in-limit set move (band overrides) | A4 | fixes_u, rt, settings_coverage |
| `min_think_ms` | 100 | – | – | Think floor | A4 | – |
| `max_clock_share` | 0.5 | – | – | Cap: share of current clock | U1, X2 | fixes_u |
| `max_start_share` | 0.4 | – | – | Cap: share of starting clock | Y5 | fixes_u (`test_y5_…`, by value) |
| `cells` | 11 cells (`book`, `exit`, `<phase>-<low/mid/high>`) of `{mu, sigma}` | – | – | Log-share stand-ins when no fit | A4, P1 | fixes_u, rt, settings_coverage |

## [mate]

| Key | Code | config.toml | Presets | Meaning | Set by | Tests |
|---|---|---|---|---|---|---|
| `find_mate_probability` | 0.85 | 0.85 | B 0.70, S 0.95 | Chance to play a mate the search sees | F1, I7 | decide, integration, report |
| `miss_check_depth` | 20 | 20 | – | Depth of the deliberate miss re-check; 0 = off | Q2 | rt |
| `miss_check_time_s` | 1.0 | 1.0 | – | Re-check time cap (also ≤ think time left; <0.1 s = mate played) | Q2, T4 | – |

## [book]

| Key | Code | config.toml | Presets | Meaning | Set by | Tests |
|---|---|---|---|---|---|---|
| `enabled` | true | true | – | Book/repertoire on | §3 | human |
| `path` | `data/sample_book.json` | same | BL `data/blend_book.json` | Book JSON (format 1, EPD keys) | §3, M3 | basics, corpus, fixes_duet, fixes_duet_3, report, settings_coverage, update_engine |
| `max_ply` | 30 | 30 | – | No book at or beyond this ply | §3 | basics, corpus, rt |
| `min_games` | 3 | 3 | – | Node needs this many games | §3 | basics, corpus, rt |

## [phases]

| Key | Code | config.toml | Presets | Meaning | Set by | Tests |
|---|---|---|---|---|---|---|
| `endgame_material` | 8 | 8 | – | Non-pawn material (N/B 1, R 2, Q 4) at or below = endgame | §3 | fixes_duet_3 |
| `opening_last_move` | 12 | 12 | – | Move number ≤ this (and not endgame) = opening | §3 | fixes_duet_3 |
| `depth.{opening,middlegame,endgame}` | 12 / 14 / 18 | same | – | Search depth per phase; `go depth` can only lower it | §3 | basics, integration, fixes_duet_3 |

## [strength]

| Key | Code | config.toml | Presets | Meaning | Set by | Tests |
|---|---|---|---|---|---|---|
| `ramp.{opening,middlegame,endgame}` | 0 / 100 / 500 | same | – | Added to the rating per phase ("strong at the end"); middlegame ramp also sets the aim (base + 100) | §4, L2, N2 | decide, report, human |

## [session]

| Key | Code | config.toml | Presets | Meaning | Set by | Tests |
|---|---|---|---|---|---|---|
| `state_file` | `''` | `''` | apps: per slot | Empty = `%APPDATA%\moodfish\session.json`; UCI `SessionFile` overrides | A16, D2 | report, update_engine |
| `session_form_sd_elo` | 100 | 100 | – | Spread of session form (Elo, moves the rating) | A16, D1, L3 | session |
| `session_blunder_scale` | 1.5 | 1.5 | – | N3: −1 SD session ×~1.5 blunder chance, +1 SD ×~2/3, mean 1 | N3, X6 | session |
| `per_game_noise_elo` | 20 | 20 | – | Per-game form wobble | A16, D1 | settings_coverage |
| `session_length_games_mean` / `_sd` | 6 / 2 | same | – | Report generator only | A16 | session (mean) |
| `warmup_games` | 1 | 1 | – | Games over which warm-up fades | D1 | session |
| `warmup_penalty_cp` | 30 | 30 | – | Limit widening on the first game | D1 | session |
| `fatigue_rate_cp_per_game` | 8 | 8 | – | Limit widening per earlier game in the session | D1 | session, settings_coverage |
| `recovery_after_break` | 0.5 | 0.5 | – | Fatigue share removed by a break | D1 | session, settings_coverage |
| `session_gap_new_minutes` | 30 | 30 | – | Longer gap = new session | D1, D2 | session, settings_coverage |
| `session_gap_break_minutes` | 5 | 5 | – | Gap from this to the above = break; must be ≤ new | D1 | settings_coverage |
| `break_probability` | 0.15 | 0.15 | – | Report generator only | D1 | settings_coverage |
| `learning_cp_per_session` | 0 | 0 | – | Not read anywhere (parked generator idea) | A16, D1 | – |

## [consult]

| Key | Code | config.toml | Presets | Meaning | Set by | Tests |
|---|---|---|---|---|---|---|
| `consult_rate` | 1.0 | 1.0 | – | Chance the limit is applied this move (placeholder for M6's policy) | D5 | decide, uci |

## [prior]

| Key | Code | config.toml | Presets | Meaning | Set by | Tests |
|---|---|---|---|---|---|---|
| `temperature_at_600` | 200.0 | 200.0 | – | Stand-in softmax temperature (cp) at 600; linear to 2600. Used only without Maia | M1 | decide |
| `temperature_at_2600` | 25.0 | 25.0 | – | Same, at 2600 | M1 | decide |

## [veto]

| Key | Code | config.toml | Presets | Meaning | Set by | Tests |
|---|---|---|---|---|---|---|
| `candidates` | 6 | 6 | – | Stockfish MultiPV | §3, D4 | – (decide uses fake graders) |
| `best_move_weight` | 1.0 | 1.0 | – | Weight on Stockfish's top move in the draw; 1.0 = none | §3, L1 | decide |
| `max_loss_cp.{opening,middlegame,endgame}` | scalars 80 / 100 / 40 | tables: 700 → 3000/3400/2600, 1100 → 2400/2800/2000, 1700 and 2300 → 1120/1280/800 | M scalars 600 ⚠AB | Most a move may lose vs best. Number = flat; table = anchor ratings interpolated linearly on the effective rating, flat beyond the ends. Plus warm-up, fatigue, tilt, novelty, zeitnot | I3, L2, L5, Z2 | conftest, basics, decide |

## [blunders]

| Key | Code | config.toml | Presets | Meaning | Set by | Tests |
|---|---|---|---|---|---|---|
| `clean_game_chance` | 0.5 | 0.5 | B 0.2, S 0.75 | Share of games with no planned blunder (N3-adjusted per session) | §4, F3 | basics, integration, report, session |
| `min` / `max` | 1 / 2 | 1 / 2 | B max 4, S max 1 | Blunders planned in a non-clean game | §4 | integration, report, session |
| `chance_per_move` | 0.05 | **0.30** | B 0.42, S 0.15 ⚠AB | Roll per move while budget remains (× phase weight) | F2, L5 | decide, human, integration, report |
| `first_move` | 8 | 8 | – | No roll before this move number | §4 | human, integration |
| `min_loss_cp` / `max_loss_cp` | 150 / 500 | same | – | Loss band of a blunder (scores capped ±1000) | §3, F2 | basics, decide |
| `phase_weight.{opening,middlegame,endgame}` | 0.3 / 1.0 / 0.05 | same | – | Multiplies the roll per phase | §3 | – (conftest supplies them) |
| `maia_min_prob` | 0.02 | **0.01** | – | Maia must give a losing move at least this to be the blunder | H3, F2 | decide |
| `glance_depth` | 2 | 2 | – | Fallback source: shallow search depth | M1, F2 | conftest |
| `glance_candidates` | 10 | **20** | – | Fallback MultiPV at glance depth | F2 | – |
| `glance_max_loss_cp` | 80 | **200** | – | Fallback move must look this close at glance depth | F2 | – |

## [outcome]

| Key | Code | config.toml | Presets | Meaning | Set by | Tests |
|---|---|---|---|---|---|---|
| `resign_enabled` | true | true | – | Resigning on | S1 | – (via human resign tests) |
| `resign_win_pct` | 3.0 | **12.5** | B 13.5, S 11.5 ⚠AB | Own win% (Lichess formula on own search) at or below which a move counts as hopeless | S1, X4 | – (via human) |
| `resign_moves` | 2 | 2 | B 2, S 2 | Hopeless own moves in a row needed | S1, X4 | – (via human `…two_hopeless_moves…`) |
| `resign_chance` | 0.85 | **0.68** | B 0.54, S 0.78 ⚠AB | One roll per game; fail = play on | S1, X4 | human |
| `resign_min_ply` | 12 | 12 | – | Never before this ply; never with a mate on the board | S1 | – (via human `…before_ply_12`) |
| `draw_win_pct` | [40, 60] | same | – | Win% range for draw-seeking | S1 | – (via human draw test) |
| `draw_level_cp` | 30 | 30 | – | "Level" = searched score within this of 0 | S1 | settings_coverage |
| `draw_weight` | 1.3 | 1.3 | – | Weight multiplier on level moves in the draw | S1 | human, settings_coverage |

## [blind_spot]

| Key | Code | config.toml | Presets | Meaning | Set by | Tests |
|---|---|---|---|---|---|---|
| `game_chance` | 0.6 | 0.6 | – | Share of games with a theme | S2 | – (via human `…sixty_percent…`) |
| `themes` | `king_safety, loose_pieces, forks, pawn_greed` | same | – | Allowed themes (validated against `config.THEMES`) | S2 | human |

## [misclick]

| Key | Code | config.toml | Presets | Meaning | Set by | Tests |
|---|---|---|---|---|---|---|
| `chance_per_move` | 0.0015 | 0.0015 | – | Misclick roll per eligible move | S3 | human |
| `fast_multiplier` | 3.0 | 3.0 | – | × chance when think < `fast_think_ms` | S3 | – (via human `…triples_on_quick_moves`) |
| `fast_think_ms` | 2000 | 2000 | – | "Quick move" threshold | S3 | human |
| `min_ply` | 4 | 4 | – | No misclick before this ply | S3 | – (via human `…before_ply_4…`) |
| `max_per_game` | 1 | 1 | – | Cap per game | S3 | – (via human `…once_a_game`) |

## [tilt]

| Key | Code | config.toml | Presets | Meaning | Set by | Tests |
|---|---|---|---|---|---|---|
| `min_moves` / `max_moves` | 3 / 6 | same | – | Tilt length range after a blunder or slip | §4 | – |
| `elo_penalty` | 250 | 250 | – | Rating drop at full tilt, fading linearly | §4, I3 | decide |
| `veto_extra_cp` | 60 | **0** | – | Limit widening at full tilt (H1; 0 since I3) | H1, I3 | decide |
| `on_eval_drop` | false | false | – | Also tilt when the opponent's move drops the eval | M1 | decide |
| `eval_drop_cp` | 200 | 200 | – | Drop that triggers it | M1 | – |

## [style]

| Key | Code | config.toml | Presets | Meaning | Set by | Tests |
|---|---|---|---|---|---|---|
| `<phase>.{capture,check,castle,pawn_push}` | all 1.0 | all 1.0 | BL via `style.file` (measured ≈0.96-1.07) | Multipliers on a move's draw weight by feature and phase | §5.3, M3 | corpus, decide, fixes_duet_3, lichess_baseline, update_engine |
| `file` (not in `DEFAULTS`) | – | – | BL `data/style.toml` | Measured weights file, merged at load | M3 | corpus |

## [output]

| Key | Code | config.toml | Presets | Meaning | Set by | Tests |
|---|---|---|---|---|---|---|
| `log_file` | `''` | `''` | – | JSONL decision log (game record + one row per move); UCI `LogFile` overrides | §3, D | – |
| `debug` | false | false | – | `info string` per decision; UCI `Debug` also turns it on | §3 | – |

## [review] (game review only; not in `config.toml`)

| Key | Code | Meaning | Set by | Tests |
|---|---|---|---|---|
| `depth` | 20 | One search per position | R5 | fixes_duet_3, fixes_t, fixes_u, review, review_patterns |
| `workers` | 0 | 0 = one single-threaded Stockfish per core (capped by free memory) | K2, U2 | fixes_duet_3, fixes_u, review |
| `book_path` | `data/blend_book.json` | Moves in this book are "book" | R1 | – |
| `openings_path` | `data/openings.json` | Opening-name list (Lichess, CC0); also "book" except trap/mate lines | R1, T2, T5 | – |
| `opponent_rating` | 0 | Non-Moodfish side's rating; 0 = the Moodfish level it played, else 1500 | R4 | – |
| `findability_mass` | 0.95 | Judge Maia's moves until this probability mass… | R6 | – |
| `findability_max_moves` | 10 | …or this many moves | R6 | – |
| `findability_depth` | 18 | Findability candidate search depth | U2 | fixes_u |
| `findability_hash_mb` | 64 | Hash per findability engine | U2 | – |
| `narrator.enabled` | false | LLM narrator on; off = plain sentences | K3, R9 | – |
| `narrator.url` | `http://127.0.0.1:1234/v1/chat/completions` | OpenAI-compatible server (LM Studio) | K3 | fixes_duet, fixes_duet_3, fixes_u, review (fixtures) |
| `narrator.model` | `qwen3.5-9b` | Model name sent to the server | K3 | fixes_duet, fixes_duet_3, fixes_u, review, review_duet |
| `narrator.timeout_s` | 120 | Request timeout | R9 | – |
| `narrator.temperature` | 0.4 | Sampling temperature | R9 | – |
| `narrator.structured` | false | Ask for a JSON-schema reply (`placeholders` + `text`) and check banned class words first (research 02, item 3); needs a server with `response_format` json_schema | – | narrator_structured |
| `narrator.api_key` | `''` | Sent as `Authorization: Bearer <key>` when set (LM Studio API-key mode); empty = no header | – | narrator_key |
| `narrator.stats_file` | `''` | Running fact-check counts; empty = `%APPDATA%\moodfish\narrator_stats.json` | R9, U3 | – |

## Code default ≠ config.toml

Play differs if `config.toml` is missing (no error: `load_config` falls back to `DEFAULTS`).

| Key | Code | config.toml |
|---|---|---|
| `maia.base_elo` | 1600 | 1725 |
| `veto.max_loss_cp.*` | 80 / 100 / 40 (flat) | rating tables (700-2300) |
| `blunders.chance_per_move` | 0.05 | 0.30 |
| `blunders.maia_min_prob` | 0.02 | 0.01 |
| `blunders.glance_candidates` | 10 | 20 |
| `blunders.glance_max_loss_cp` | 80 | 200 |
| `outcome.resign_win_pct` | 3.0 | 12.5 |
| `outcome.resign_chance` | 0.85 | 0.68 |
| `tilt.veto_extra_cp` | 60 | 0 |
| UCI `BaseElo` advertised default | 0 (= `maia.base_elo`, R52) | (unset or 0 → 1725) |

## Validation (`config.validate`)

Rejects: probabilities outside 0-1 (`clean_game_chance`, `maia_min_prob`, `find_mate_probability`, `in_book_error_rate`, `zeitnot_slip_chance`, `resign_chance`, `game_chance`, misclick `chance_per_move`, `consult_rate`, `recovery_after_break`); `blunders.min > max`; `min_loss_cp > max_loss_cp`; negative `tilt.veto_extra_cp`; `tilt.min_moves` < 1 or > max; `miss_check_depth` outside 0-60; `miss_check_time_s` outside (0, 30]; repertoire ranges below 1 or reversed; `resign_win_pct` outside 0-50 or `resign_moves` < 1; bad `draw_win_pct`/`draw_weight`; unknown themes; `complexity_measure` not `top`/`entropy`; time shares outside (0, 1]; `candidate_set_size`, `maia.threads`, `veto.candidates` < 1; `sample_power` ≤ 0; break gap > new-session gap; `session_blunder_scale` ≤ 0; negative session values; malformed `max_loss_cp` tables; a phase missing from `phases.depth`, `strength.ramp`, `veto.max_loss_cp`, `blunders.phase_weight`.
