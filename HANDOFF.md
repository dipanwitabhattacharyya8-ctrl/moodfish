## Milestone 5c: close M5 (Addendum Y, 10 Dec 2026)

1. Result: partly done — Addendum Y added on `main` (`ba9ad73`) and merged into `milestone-1-core-engine` (`152bf9a`); Y2–Y5 implemented and tested (`ab91628`, `b2a801b`); re-pooled M5b runs show 0 fails across all three presets with `mood`, `clean` (F3), `form`, and `session_in` passing on all 3 and `autocorr` passing on `default`/`strong` while `beginner` `autocorr` is `na` (`r = +0.1512`, 141 boundary pairs, within `2/sqrt(141) = 0.1684` chance spread without loosening `autocorr_r`/`near_zero`); `tools\update_engine.ps1 -NoPause` switched `X:\moodfish-engine\current.txt` to `X:\moodfish-engine\2026-12-10-b2a801b`; nothing left running.

2. Changes:
- `BUILD_BRIEF.md`, `CLAUDE.md` (`ba9ad73` on `main`, merged via `152bf9a`): appended `## Addendum Y: milestone 5 closed (10 Dec 2026)` (`Y1`–`Y5`) marked decided for review and appended `Y` to `CLAUDE.md`.
- `moodfish\config.py`, `moodfish\timing.py` (`ab91628`): added `[timing] max_start_share = 0.4` (validated `0 < max_clock_share, max_start_share <= 1`) and updated `think_cap_ms()` so every class (band `p999_start_share`, region fallback `p99_clock_share`, or config default) is capped at `<= 0.40 * start_ms` (Y5; `10+0` rapid-sd caps `0.17–0.24` unchanged, long-clock `classical` capped at `40%`).
- `moodfish\report\metrics.py`, `moodfish\report\pool.py` (`ab91628`):
  - Y2: added `TARGETS["mood_bad_mult"] = 1.2`, `mood_good_mult = 0.8`, `mood_min_ratio = 1.5`, `mood_min_games = 10`; changed `session_in` and `form` to information-only (`pass` when `>= 20` pairs/games, `na` below, `fix=None`); aligned `c_in` N3 detail to strict `> 1.2` / `< 0.8`; added `mood_check()` (`id="mood"`) checking bad-day (`> 1.2x`) vs good-day (`< 0.8x`) blundering-game share ratio `>= 1.5x`; exported `mood_bad_share`, `mood_good_share`, `mood_ratio` in `pool.py`.
  - Y3: updated `autocorr_check()` (`id="autocorr"`) so `"whether a game has a blunder"` counts only cross-session boundary pairs (`session_index(a) != session_index(b)`) when sessions are logged.
  - Y4: added `f3_status()` and updated `clean` (`id="clean"`) to pass when its 95% CI (`session_share_stats`, else `wilson_interval`) overlaps `[target - 0.10, target + 0.10]`.
- `tests\test_basics.py`, `tests\test_fixes_u.py`, `tests\test_report.py` (`ab91628`), `tests\test_uci.py` (`b2a801b`): added/updated tests for Y2–Y5 and fixed a frozen-copy GIL race in `test_v4_stop_is_answered_even_when_the_search_is_stuck_and_the_late_answer_is_dropped`.
- `reports\runs\pooled-{default,beginner,strong}-m5b\` (outside git, backed up to `C:\Users\dipan\.gemini\antigravity\brain\834c9431-52ba-4d15-b8e4-2c5ad57bffd3\scratch\backup-m5b-pooled\`): re-pooled M5b runs via `tools\pool_runs.py` with no new games.
- `docs\HANDOFF-archive.md`, `HANDOFF.md`: archived Addendum V (`## Milestone 4 redefined: one current engine for every app (Addendum V, 9 Dec 2026)`) and prepended this report.

3. Readings and judgment calls:
- Information-only status (Y2): matched existing information-only checks in `moodfish\report\metrics.py` (`unplanned`, `yardstick`), returning `"pass"` when `>= 20` pairs/games exist (`"na"` below), `fix=None`, and updated criteria noting Y2.
- Mood check metric & buckets (Y2): read as per-game blunder presence (`g["blunders"] > 0`) in games with `slip_multiplier > 1.2` vs `< 0.8` (strict inequality; minimum `10` games per bucket -> `"na"` below, `"pass"` if `good_k == 0 and bad_k > 0` or `ratio >= 1.5`, else `"fail"`), matching M5b's `1.7–2.5x` rates (`2.52x`, `1.67x`, `2.18x`).
- Cross-session autocorrelation (Y3): applied the `session_index(a) != session_index(b)` filter to `"whether a game has a blunder"` (the N3-linked series), preserving fallback to all adjacent pairs when games lack session metadata; kept `"the move of the first blunder"` and `"the first move as White"` unchanged. Did not loosen `TARGETS["autocorr_r"] = 0.1` or `near_zero()` when `pooled-beginner-m5b` landed at `r = +0.1512` over `141` boundaries (`na`: within `2/sqrt(141) = 0.1684`; underlying `budget` boundary `r = -0.0134`, `slip_multiplier` boundary `r = +0.0010`).
- F3 interval rule (Y4): added `f3_status()` instead of altering `share_status()` so `"dice"` keeps its existing rule (`test_share_status_allows_for_luck_in_small_batches` unchanged).
- Y5 40% cap: kept raw empirical `p999_start_share` values in gitignored `data\think_time.json` (no refit/tuning) and enforced `max_start_share = 0.4` inside `think_cap_ms()` across every class.

4. Test changes:
- `tests\test_report.py`: updated `test_form_check_needs_data_and_reads_the_correlation` and `test_session_checks_see_shared_form` to expect `"pass"` (information-only) while still asserting the underlying correlation signs/magnitudes — cause: Y2 made `form` and `session_in` information only. Added `test_y2_mood_check_measures_bad_vs_good_day_blunder_rate`, `test_y3_autocorr_counts_only_across_session_boundaries`, `test_y4_f3_judged_on_95pct_interval`.
- `tests\test_fixes_u.py`, `tests\test_basics.py`: added `test_y5_no_think_exceeds_40pct_of_starting_clock_in_any_class` and `max_start_share` validation check.
- `tests\test_uci.py`: added `f.send("isready"); out.wait_for("readyok", timeout=10)` before `go infinite` in `test_v4_stop_is_answered_even_when_the_search_is_stuck_and_the_late_answer_is_dropped` — cause: the first frozen build (`2026-12-10-ab91628-FAILED`) failed this test (`0.920 s >= 0.5 s`) because frozen `config.toml` points to `data\blend_book.json` (`83,756,256` bytes), whose `json.load()` on cold start held the CPython GIL for `0.834 s` (`max_lag = 0.762 s`) right across `sleep(0.2)..stop`, preventing `Stuck.analyse()` from even being entered before `stop`. Kept `STOP_DEADLINE_S = 0.2`, `sleep(0.2)`, and `< 0.5` untouched.

5. Evidence:
- `.\.venv\Scripts\python.exe -m pytest -q` (post final edit `b2a801b`): exit 0, `390 passed in 105.19s (0:01:45)`.
- `.\.venv\Scripts\python.exe tools\pool_runs.py` on all three M5b run sets (exit 0 each; `other metric diffs: []` vs pre-Y backups):
  - `pooled-default-m5b`: `30 passed, 1 warnings, 0 failed, 2 without enough data` (`mood` `pass` `2.52x` [`69.1%` vs `27.4%`]; `autocorr` `pass` `r = -0.07` over `141` pairs; `clean` `pass` `44%` CI `39.8%–49.0%`; `form`/`session_in` `pass`; only warning `a11_zeitnot`).
  - `pooled-beginner-m5b`: `29 passed, 1 warnings, 0 failed, 3 without enough data` (`mood` `pass` `1.67x` [`86.4%` vs `51.7%`]; `clean` `pass` `70%` CI `65.8%–73.7%` reaching `[70%, 90%]`; `autocorr` `na` `r = +0.15` [`+0.1512`] over `141` pairs; `form`/`session_in` `pass`; only warning `a11_zeitnot`).
  - `pooled-strong-m5b`: `30 passed, 1 warnings, 0 failed, 2 without enough data` (`mood` `pass` `2.18x` [`24.1%` vs `11.0%`]; `autocorr` `pass` `r = -0.02` over `141` pairs; `clean` `pass` `18%` CI `15.2%–20.8%`; `form`/`session_in` `pass`; only warning `tilt`).
- `powershell.exe -NoProfile -ExecutionPolicy Bypass -File tools\update_engine.ps1 -NoPause` on `b2a801b`: exit 0 (`3m47s`), frozen copy pytest `380 passed, 0 failed (0 known), 10 skipped`, smoke test `bestmove g1f3`, `X:\moodfish-engine\current.txt` -> `X:\moodfish-engine\2026-12-10-b2a801b` (`-List` verified active).
- `git push origin main` and `git push origin milestone-1-core-engine`: exit 0 (verified after this commit).

6. Open:
- `pooled-beginner-m5b` `autocorr` reports `na` (`r = +0.1512`, `141` boundary pairs, 95% CI `-0.014` to `+0.309`) rather than `pass`, because `0.10 <= 0.1512 < 2/sqrt(141) = 0.1684`; would need more boundary pairs or a rule change if `"pass"` on `beginner` is strictly required.
- Cold-start GIL hold (`0.834 s`) from `json.load()` on `83.7 MB` `data\blend_book.json` remains if `go` arrives with `isready` skipped and `Stockfish`/`Maia` fast/mocked (not touched outside scope).
- `reports\m5b-results.md` still records M5b's pre-Y verdicts (not edited per scope); `reports\runs\`, `X:\moodfish-downloads\`, `image0.jpg`, and `moodfish-handoff-2026-12-01.md` stay out of git.

---

## Milestone 5b: tuning to M5a targets (Addendum X, 10 Dec 2026)

1. Result: done on `milestone-1-core-engine` (code/configs/tests/reports commit `ba8dce6`, followed by this HANDOFF update; `main` has only approved Addendum X commit `2215774`, merged into branch at `979d224`; branch never pushed into `main`); `tools\update_engine.ps1 -NoPause` built, verified, and switched `X:\moodfish-engine\current.txt` to `X:\moodfish-engine\2026-12-10-ba8dce6`; nothing left running and Windows keep-awake released.

2. Changes:
- `BUILD_BRIEF.md`, `CLAUDE.md` (`2215774` on `main`, merged via `979d224`): added `## Addendum X: milestone 5b tuning (10 Dec 2026)` (`X1`–`X7`) marked decided for review and appended `X` to `CLAUDE.md`.
- `moodfish\timing.py`, `moodfish\decide.py`, `tools\fit_think_time.py` (`ba8dce6`): added X1 band selection nearest `base_elo + middlegame ramp` with `< 300`-side Region fallback (`MIN_BAND_CLASS_SIDES = 300`), X2 `p999_start_share` cap (`think_cap_ms`, preserving `max_clock_share`), and `class_sigma_scale` calibration in `tools\fit_think_time.py --lichess` against `reports\human-baseline.json`; backed up region `data\think_time.json` to `data\backup-before-x1-2026-12-10\think_time.json` and refitted `data\think_time.json` (`130,130` cached Maia positions from `X:\moodfish-downloads\lichess\2025-09`; Region fallback kept for `classical` in `1100` [72 sides] and `2300` [12 sides]).
- `moodfish\config.py`, `moodfish\session.py`, `moodfish\mood.py`, `moodfish\uci.py`, `moodfish\report\runner.py` (`ba8dce6`): implemented N3 `[session] session_blunder_scale = 1.5`, normalised log-linear `session_slip_multiplier`, `_truncated_scale_factor` preserving `1 - clean_game_chance` (with exact `0.0 -> 1.0` and `1.0 -> 0.0` bounds), `slip_multiplier` / `blunder_prob` logging, and session-clustered F3 intervals (`session_share_stats` in `moodfish\report\metrics.py`, `pool.py`).
- `moodfish\report\rt.py`, `moodfish\report\pool.py`, `tools\human_tells.py` (`ba8dce6`): reweighted `w6_long_think` (`Thinks over 10% of starting time (X2-X3)`) to the Lichess `by_plies` mix, exported its CI in `pool.py`, and updated `tools\human_tells.py`.
- `config.toml`, `config-blended-beginner.toml`, `config-beginner.toml`, `config-blended-strong.toml`, `config-strong.toml` (`ba8dce6`): set X4 resigns (`default` `12.5 / 2 / 0.68`, `beginner` `13.5 / 2 / 0.54`, `strong` `11.5 / 2 / 0.78`), X5 `strong` `[clock] zeitnot_slip_chance = 0.30` (`default` `0.08`, `beginner` `0.50` kept), `session_blunder_scale = 1.5`, and W7 `base_elo` shifts (`default` `1600 -> 1725`, `strong` `2200 -> 2300`; `beginner` `1000`).
- `tests\test_fixes_u.py`, `tests\test_session.py`, `tests\test_basics.py`, `tests\test_report.py` (`ba8dce6`): added X1/X2/X3/`sigma_scale`/N3/boundary/long-think tests and updated `test_basics.py` default `base_elo` check to `1725`.
- `reports\human-tells.md`, `reports\m5b-results.md` (`ba8dce6`): regenerated `human-tells.md` and wrote `m5b-results.md` comparing `M5a | M5b | human target | inside or outside`, settings, and `session_in`/`form_r` after N3.
- `docs\HANDOFF-archive.md`, `HANDOFF.md`: archived `Addendum U` (`## Follow-ups after the app update (Addendum U, 5 Dec 2026)`) and prepended this report.

3. Readings and judgment calls:
- Pooled Lichess `cells_by_class` mixed between-player speed variance with within-player variance, inflating raw `lt10` to `31%–58%`; solving per-class `sigma_scale` (`0.7205`, `0.7627`, `0.7486` at `10+0`) against `human-baseline.json` `side_over_10pct_share` with `long_think_probability = 0.04` brought all 6 X3 targets (`clk_rew`: `54.6%`, `59.7%`, `41.1%`; `lt10_rew`: `19.2%`, `9.6%`, `41.2%`) within `0.4–4.0 pp` of Lichess with overlapping 95% CIs.
- Because `10+0` `strong` games rarely fell under `60 s`, X5 `zeitnot_slip_chance` was selected from `60–80`-game `5+0` runs (`0.20 -> 0.58x`, `0.25 -> 1.55x`, `0.35 -> 0.92x`; midpoint `0.30`).
- Because failed resign rolls against Maia at `11.5%–13.5%` frequently recover draws/wins, X4 `resign_chance` was tuned slightly below naive offline replay (`0.68`, `0.54`, `0.78`), putting `resign_not_time` (`71.1%`, `61.2%`, `79.3%`) and `premature_resign` (`16.5%`, `16.9%`, `17.8%`) within overlapping Lichess 95% CIs on all three presets (`default` `hopeless` `0.80` vs `0.34`; `beginner` `1.54` and `strong` `0.47` overlap).
- W7 ran once where `|est - aim| > 50`: `default` (`1576 -> 1725 -> 1739`, `+39` off `1700`), `beginner` (`1083`, `-17` off `1100`, no rerun), `strong` (`2212 -> 2300 -> 2235`, `-65` off `2300` after its single allowed W7 rerun).

4. Test changes:
- Updated `tests\test_basics.py` (`test_repo_config_and_presets_load`: `assert base["maia"]["base_elo"] == 1725`, previously `1600`) after W7 shifted `config.toml`'s `base_elo` (`update_engine.py` tests the built copy). Added X1–X3/N3 tests in `tests\test_fixes_u.py`, `tests\test_session.py`, and `tests\test_report.py`; no test skipped or loosened.

5. Evidence:
- `.\.venv\Scripts\python.exe -m pytest -q` (post final edit): exit 0, `386 passed in 87.41s (0:01:27)`.
- `sys.meta_path` blocking `pyarrow` + `pytest.main(["-q", "tests/test_lichess_baseline.py"])`: exit 0, `6 passed in 1.71s`.
- `.\.venv\Scripts\python.exe tools\fit_think_time.py --lichess X:\moodfish-downloads\lichess\2025-09 --games-per-class 600 --workers 8 --seed 20261210`: exit 0 (`127 s`), wrote `data\think_time.json`.
- Confirmation `10+0` runs (`seeds 20261214..20261217 × 200`, `--workers 9 --no-tests`, mate test on `20261214` only): exit 0 (`3h23m42s`, including W7 reruns for `default` and `strong`), pooled into `reports\runs\pooled-{default,beginner,strong}-m5b`.
- `.\.venv\Scripts\python.exe tools\human_tells.py --run ... --before ... --maia ...`: exit 0, wrote `reports\human-tells.md`; detailed table in `reports\m5b-results.md`.
- `powershell.exe -NoProfile -ExecutionPolicy Bypass -File tools\update_engine.ps1 -NoPause` on `ba8dce6`: exit 0 (`3m26s`), frozen copy pytest `376 passed, 0 failed (0 known), 10 skipped`, UCI smoke test `bestmove g1f3`, switched `X:\moodfish-engine\current.txt` to `X:\moodfish-engine\2026-12-10-ba8dce6` (`-List` verified active).

6. Open:
- `strong` Maia strength after W7 rerun is `2235` (`-65` from `2300`, `[2192, 2276]`; Maia-3 policy + fixed `1700` veto flatten above `2250`).
- `strong` `Q1 judged 150+` ratio is `0.64x` (`0.45 to 0.92`, `6.2%` vs `9.6%`) vs `1.25x` (`0.96 to 1.61`), despite `14.81x PASS` on logged slips (`39/511` zeitnot moves = `7.6%`, `24/39` `>=150 cp`), because `94%+` of `strong`'s `10+0` zeitnot occurs in deep endgames (`+500` ramp, non-slip `150+` rate `1.1%`). `default` (`0.14x`, `124` zt moves) and `beginner` (`0.22x`, `104` zt moves) rarely hit zeitnot at `10+0`.
- N3 (`X6`, kept as written): `slip_multiplier` strongly modulates blundering (`r = +0.20..+0.36`; good vs bad day `27%->69%`, `52%->86%`, `11%->24%`) and raises adjacent-game blunder `autocorr` to `+0.11`/`+0.12` (`fail` on `default`/`beginner`), while game-level `session_in` (`+0.00`, `-0.01`, `+0.01`) and `form_r` (`-0.05`, `-0.07`, `-0.04`) remain dominated by chess variance.
- `beginner` `F3` (`69.8%` vs `80.0%`, `-10.2 pp` `fail`), `default` `hopeless_moves` (`0.80` vs `0.34`), and `0.0%` time losses (`X7`). `data\backup-before-x1-2026-12-10\think_time.json`, `reports\runs\`, `X:\moodfish-downloads\`, `image0.jpg`, and `moodfish-handoff-2026-12-01.md` stay out of git.

---

## Milestone 5a: measurement and fair targets (Addendum W, 10 Dec 2026)

1. Result: done on `milestone-1-core-engine` (code/reports commit `2714e78`; `main` has only approved Addendum W commit `ad3f3dd`, merged into branch at `e515d68`; branch not pushed into `main`); no play changes, no tuning, no engine version built or updater run; F1 passes on all 3 pooled presets so no F1 fix needed; nothing left running and Windows keep-awake released.

2. Changes:
- `BUILD_BRIEF.md`, `CLAUDE.md` (`ad3f3dd` on `main`, merged via `e515d68`): added `## Addendum W: milestone 5 in two jobs (10 Dec 2026)` (W1–W7) marked decided for review and appended `W` to `CLAUDE.md`.
- `tools\update_engine.py`, `tests\test_update_engine.py` (`2714e78`): added `_rmtree_onerror`, `leftover_removals`, `cleanup_leftover_removals` (called at the start of both `cmd_update` paths), and fixed `prune_old_versions` logging when `.removing-*` staging stays partially deleted; added `test_partial_rmtree_failure_logs_what_happened_and_leftovers_clean_on_next_update`.
- `moodfish\report\metrics.py`, `moodfish\report\page.py`, `moodfish\report\summary.py` (`2714e78`): updated `mate_check` to W5 base (`rolled + blunders_seen`), rendering `"Forced mates seen by Moodfish (F1)"` table (`page.py`) and `"FORCED MATES SEEN (F1, W5)"` (`summary.py`); added `load_human_baseline`, `match_human_baseline`, and W3–W4 `s1_resign` logic (`resign_share_not_time`, `resign_10pct_share` vs Lichess).
- `moodfish\report\runner.py`, `moodfish\report\tells.py`, `moodfish\report\rt.py` (`2714e78`): saved `best_cp`/`is_mate` on `opp_moves` in `_grade_opponent`; added `wilson_interval`, `mean_interval`, `ratio_ci`, `opponent_would_resign`, non-time/10%+ resign metrics, and Maia S1-adjusted draws (`maia_draws_adj`, `maia_draw_share_adj`) in `tells.py`; updated `a11_clock` (W3–W4 ply-bin reweighting to Lichess `by_plies`), added `w6_long_think` (`Thinks over 10% of starting time (W6)`), and added `judged_150` to `a11_zeitnot` in `rt.py`.
- `moodfish\report\pool.py`, `tools\pool_runs.py` (`2714e78`): added `pool_runs`, `compute_pooled_intervals`, and `render_intervals_markdown` producing pooled `results.json`, `report.html`, `summary.txt`, and `pooled-intervals.md`.
- `tools\lichess_baseline.py`, `tools\region_resign_baseline.py`, `pyproject.toml` (`2714e78`): extracted `eval_hopeless_tail` in `region_resign_baseline.py`; added optional `[project.optional-dependencies] lichess = ["pyarrow>=14"]` in `pyproject.toml`; added Lichess `2025-09` fetcher/aggregator/judge writing `reports\human-baseline.json` (26.8 KB) and `reports\human-baseline.md` (6.8 KB) from `469.6 MB` HTTP (`244.6 MB` slices across 8 shards in `X:\moodfish-downloads\lichess\2025-09`, outside git).
- `tools\human_tells.py`, `reports\human-tells.md`, `reports\m5a-gaps.md` (`2714e78`): added `--lichess` column and W4/W6 rows while retaining Maia and Region columns, regenerated `reports\human-tells.md`, and wrote `reports\m5a-gaps.md`.
- `tests\test_report.py`, `tests\test_human.py`, `tests\test_lichess_baseline.py` (`2714e78`): added coverage for W5 F1 table, W3–W4 clock reweighting, `w6_long_think`, `judged_150`, pooling, `s1_resign` W4, `maia_draw_share_adj`, `human_tells`, and no-`pyarrow` baseline aggregation/filtering.
- `docs\HANDOFF-archive.md`, `HANDOFF.md`: archived Addendum T (`## Fixes after milestone 3.6 (Addendum T, 5 Dec 2026)`) and prepended this report.

3. Readings and judgment calls:
- Whole shards in `Lichess/standard-chess-games` (`2025-09`) are `949–1021 MB` each (> 500 MB cap). To stay under 500 MB while spreading across the month (`2025-09-01`..`2025-09-30`), `_PartialParquetFile` fetched contiguous prefix byte ranges + footers across 8 evenly spaced shards (`0, 9, 17, 26, 35, 44, 52, 61`), totaling `469.6 MB` HTTP (`603,000` games -> `14,523` beginner, `24,510` default, and `1,653` strong sides at `10+0`). `strong` stayed below `3,000` due to the cap (`thin_note` recorded).
- `"opponent within ±200 of it"` was read as `abs(opp_elo - me_elo) <= 200` relative to the measured side's rating.
- Pooled F1 `roll_failure_rate` lies inside the 95% interval of `1 - find_mate_probability` for every preset (`default`: `14.7%` [`12.8%–16.8%`] vs `15.0%` [`13.0%–17.0%`], `179/1,217`; `beginner`: `31.2%` [`29.0%–33.6%`] vs `30.0%` [`27.7%–32.3%`], `479/1,533`; `strong`: `4.5%` [`3.4%–6.0%`] vs `5.0%` [`3.6%–6.4%`], `44/969`). Pre-W5 `u-beginner` F1 fail came from counting 19 unrolled `slip` moves in the denominator (`73/301 = 24.3%`) plus seed-`20261204` low variance (`72/281 = 25.6%`); no engine fix needed.
- Ran `tools\human_tells.py` with `--before` pointing to the latest pre-M5a runs (`20261205-185216-u-default-10-0`, `20261205-191834-u-beginner-10-0`, `20261205-153821-t-strong-10-0`), existing Maia baselines (`20261205-*-maia-baseline-*`), Lichess (`reports\human-baseline.json`), and Region (`reports\human-tells-region-baseline.json`).

4. Test changes:
- Added `test_partial_rmtree_failure_logs_what_happened_and_leftovers_clean_on_next_update` (`tests\test_update_engine.py`, verified failing on `e0b2364` with `AssertionError`), W5/W3-W4/W6/pooling tests (`tests\test_report.py`), W4 `s1_resign`/`maia_draw_share_adj`/`human_tells` tests (`tests\test_human.py`), and `tests\test_lichess_baseline.py`; no existing test deleted, skipped, or loosened.

5. Evidence:
- `.\.venv\Scripts\python.exe -m pytest -q`: exit 0, `381 passed in 110.03s (0:01:50)`.
- `sys.meta_path` blocking `pyarrow` + `pytest.main(["-q", "tests/test_lichess_baseline.py"])`: exit 0, `6 passed in 1.68s`.
- Smoke test (`--games 20 --clock 10+0 --config config-blended.toml --workers 9 --no-tests --no-mate-test --seed 20261210 --label m5a-smoke-default`): exit 0, `reports\runs\20261210-021111-m5a-smoke-default\report.html` (`21 passed, 4 warnings, 0 failed, 6 without enough data`).
- `.\.venv\Scripts\python.exe tools\lichess_baseline.py`: exit 0 (`Duration: 23m8s`), wrote `reports\human-baseline.json` and `reports\human-baseline.md`.
- 4 seeds (`20261210..20261213`) x 200 games at `10+0` (`--workers 9 --no-tests`, mate test on `20261210` only), all exit 0:
  - `default` (`52m22s`): `20261210-021541-m5a-default-20261210` .. `20261210-025512-m5a-default-20261213` -> pooled `reports\runs\pooled-default-m5a` (`25 passed, 4 warnings, 1 failed, 2 without enough data`).
  - `beginner` (`57m26s`): `20261210-030814-m5a-beginner-20261210` .. `20261210-035110-m5a-beginner-20261213` -> pooled `reports\runs\pooled-beginner-m5a` (`25 passed, 4 warnings, 1 failed, 2 without enough data`).
  - `strong` (`53m33s`): `20261210-040551-m5a-strong-20261210` .. `20261210-044719-m5a-strong-20261213` -> pooled `reports\runs\pooled-strong-m5a` (`25 passed, 4 warnings, 1 failed, 2 without enough data`).
- `.\.venv\Scripts\python.exe tools\human_tells.py ...`: exit 0, wrote `reports\human-tells.md`.
- Gap and seed-`20261204` artefact report written to `reports\m5a-gaps.md`.

6. Open:
- Real gaps for M5b (details and intervals in `reports\m5a-gaps.md`): `session_in` fails near 0 across all presets (`-0.02`, `+0.01`, `+0.05` vs `> +0.20`); `form_r` warns (`-0.09` to `-0.15` vs `<= -0.30`); `w6_long_think` (`84.6%–90.8%` vs `11.9%–37.2%` on Lichess `10+0`); `a11_clock` (`26.5%–36.1%` vs `42.9%–58.5%`) and `0.0%` time losses (vs `11.0%–13.4%`); `resign_not_time` too high in `beginner` (`78.8%` vs `56.7%`) and too low in `strong` (`68.5%` vs `82.5%`); `premature_resign` (`1.1%–2.2%` vs `12.2%–27.0%`); `hopeless_moves` (`1.05` vs `0.34` in `default`, `1.04` vs `0.63` mean in `strong`); `strong` `q1_logged` (`1.41x`) & `q1_judged_150` (`0.57x` vs `1.25x`), and `strong` draws vs Maia S1-adj (`4.9%` vs `9.7%`); F3 blunder-game share falls `3.4–8.0 pp` below `1 - clean_game_chance` due to F2 execution (`58%–63%`).
- Strength clears W7 (`±50` of aim on all presets: `default` `1660`, `beginner` `1073`, `strong` `2275`).
- Pooled `errors` warns on `default` (`8` moves `>1.75s`, max `1.90s`) and `beginner` (`5` moves, max `1.86s`), with `0` crashes, illegal moves, or timeouts.
- `pyarrow` (`26.0.1`) is installed in `.venv` for offline `tools\lichess_baseline.py` use; `reports\runs\` and `X:\moodfish-downloads\` stay out of git. Pre-existing untracked files in root (`image0.jpg`, `moodfish-handoff-2026-12-01.md`) untouched.

---

## Engine updater fix: busy rule in Python and safe pruning (9 Dec 2026)

**State:** done, committed on `milestone-1-core-engine` (`344c8b5` plus this report), and pushed to `origin milestone-1-core-engine` only (never pushed into `main`). Nothing is left running and Windows keep-awake was released. No app folder (`X:\moodfish-play`, `X:\moodfish-next-move`, `X:\moodfish-online`), `X:\moodfish-engine` version, or frozen copy was changed.

**In short:**
- **Busy rule moved into `tools\update_engine.py`:** `tools\update_engine.ps1` now simply launches `tools\update_engine.py` with `-List`, `-Use`, `-Commit`, `-WaitMinutes`, and `-InstallShortcut`.
- **Idle engines never block updates:** `find_busy()` (plus `PrivatePageCount` in `list_processes()`) waits only while Full power is loaded (`stockfish-19*.exe`, any Stockfish under `X:\moodfish-play` or `X:\moodfish-online`, or any Stockfish using 700 MB or more private memory), another update is running, a test/report/review run is going, or free memory is short (< 10 GB commit or < 4 GB RAM).
- **Safe pruning:** pruning skips any version folder whose path matches a running process's executable path or command line, stages removals by renaming before `shutil.rmtree` so locked folders are left completely whole (never half-deleted), logs why an old folder stayed, lets the update finish, and retries on the next update.
- **Tests:** all 29 tests in `tests\test_update_engine.py` and all 371 tests in `X:\Documentsmoodfish` pass; live `find_busy()` checks passed against an idle `moodfish.uci` instance (temp config/data/session) and a 1 GB non-19 Stockfish process.

### What was done & implementation choices
1. **`tools\update_engine.py` (`344c8b5`):**
   - Added `FULL_POWER_BYTES = 700 * 1024 * 1024`, `_is_full_power`, `TEST_CMD_RE`, and `UPDATE_CMD_RE`; updated `list_processes()` to include `@{n='priv';e={[int64]$_.PrivatePageCount}}`.
   - Checked `path` and `cmd` in `version_in_use_by_process()` using case- and slash-normalized boundary matching so `-FAILED` or longer commit-prefix folders do not false-match. Kept `procs=None` optional on `to_prune()` so pure unit tests stay fast without spawning PowerShell, while `prune_old_versions()` (called from `cmd_update()`) passes live `list_processes()` whenever old candidate folders exist beyond the newest 3.
   - `remove_tree()` renames a candidate folder to `.removing-<name>-<pid>` before `shutil.rmtree(..., onerror=onerror)` and restores it if failure occurs before any entry is deleted; on Windows an open handle or working directory stops the rename before anything is removed. `prune_old_versions()` catches `(OSError, UpdateError)`, logs that it left the folder whole to retry at the next update, and lets `cmd_update()` finish cleanly (and also retries pruning on a repeat `cmd_update()` run even when today's commit is already built).
2. **`tools\update_engine.ps1` (`344c8b5`):**
   - Removed the embedded PowerShell `$pyBootstrap` override and restored the simple `update_engine.py` launcher with an updated header comment.
3. **`tests\test_update_engine.py` (`344c8b5`):**
   - Replaced the old busy-rule tests with `test_idle_app_engines_and_unrelated_processes_do_not_block` and `test_full_power_updates_tests_reports_and_reviews_block_an_update`.
   - Added `test_pruning_skips_versions_used_by_a_running_process` and `test_locked_or_in_use_old_versions_are_left_whole_and_retried_next_update` (testing both a real open file handle inside an old version and a fake running process using another old version, confirming both remain whole and are removed on the next update once released).
4. **Archived older report:** moved `Human realism (Addendum S, 5 Dec 2026)` to `docs\HANDOFF-archive.md` per Addendum U4.

### Verification commands and output
- Unit tests (`tests\test_update_engine.py`):
  ```
  > .\.venv\Scripts\python.exe -m pytest -q tests\test_update_engine.py
  .............................                                            [100%]
  29 passed in 4.81s
  ```
- Full test suite (`X:\Documentsmoodfish`):
  ```
  > .\.venv\Scripts\python.exe -m pytest -q
  ........................................................................ [ 19%]
  ........................................................................ [ 38%]
  ........................................................................ [ 58%]
  ........................................................................ [ 77%]
  ........................................................................ [ 97%]
  ...........                                                              [100%]
  371 passed in 113.80s (0:01:53)
  ```
- Launcher smoke check:
  ```
  > powershell -NoProfile -ExecutionPolicy Bypass -File .\tools\update_engine.ps1 -List -NoPause
  --- 2026-12-09 23:09:40 ---
  In use (current.txt): X:\moodfish-engine\2026-12-09-83d9d75
    2026-12-09-83d9d75   built 2026-12-09T21:59:17   commit 83d9d75  <- in use
    X:\moodfish-frozen-35   (the fallback)

  Update finished.
  ```
- Direct live `find_busy()` check (`own_pid=0` so child processes are inspected, using temp `config.toml`, `data/`, and `session.json`):
  - Idle `X:\moodfish-engine\2026-12-09-83d9d75\.venv\Scripts\python.exe -m moodfish.uci --config <tmp>\config.toml` (`moodfish.uci` 615.6 MB, Grader Stockfish 107.3 MB and 44.2 MB, `maia_sidecar.py` 1187.5 MB):
    `FIND_BUSY_IDLE: []`
  - `C:\Users\dipan\AppData\Local\Microsoft\WinGet\Packages\Stockfish.Stockfish_Microsoft.Winget.Source_8wekyb3d8bbwe\stockfish\stockfish-windows-x86-64-universal.exe` with `Hash = 1024` (1069.2 MB private memory):
    `FIND_BUSY_1GB: ['Full power is loaded (stockfish-windows-x86-64-universal.exe, process 18048)']`
  - All started processes closed cleanly afterwards (no `stockfish`, `moodfish`, or Python processes left running).
