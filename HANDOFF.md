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

---

## Milestone 4 redefined: one current engine for every app (Addendum V, 9 Dec 2026)

**State:** done, committed and pushed. Nothing is left running (the keep-awake helper is stopped). `X:\moodfish-play`, `X:\moodfish-next-move`, `X:\moodfish-online` and `X:\moodfish-frozen-35` were not changed.

**In short:**
- **There is now one current engine.** `X:\moodfish-engine\current.txt` names `X:\moodfish-engine\2026-12-09-83d9d75`, a frozen copy of commit 83d9d75 (the code of this branch's head; the only later commit is this report).
- **One command updates it.** The desktop shortcut **"Update Moodfish"** runs `tools\update_engine.ps1`. It makes a new version from the branch head, tests it, and switches `current.txt` only if the tests and a UCI smoke test pass. Apps pick it up the next time they start.
- **The cold-start problem (V4) is fixed.** `stop` after a `go` sent without `isready` is answered within 0.4 s.
- **The apps do not use `current.txt` yet.** Each still reads its own `engine_dir.txt` (the Moodfish app: frozen-35; the site and the next-move page: frozen-l5). Pointing them at `current.txt` is a change to the apps, which this job was told not to make.
- Tests: **368 pass** in the main project. The new version's own run: 360 pass, 0 fail, 8 skipped (the update tests that need the unconverted `config.toml`).

### The first update failed its own gate, and that found real problems
The first version (46a490f) was built, tested and **not switched**: 8 tests failed. Seven were my update tests reading the already converted `config.toml` (they now skip inside a version). One was a real engine problem that only shows with the blended book and Maia:
- **Cause:** after the first `isready`, the engine warms up the repertoire's pawn structures on a background thread (about 2 s of pure Python with the blended book). That thread made every other thread wait for Python's lock at each file read, so a cold `go`'s setup took 0.5 s instead of 6 ms. It is the same slowness that made the two cold-start tests fail in every frozen copy.
- **Fix 1:** `main()` sets Python's thread switch interval to 0.5 ms. Setup went from 0.5 s to 6 ms.
- **Fix 2:** the same warm-up can also hold a search where `stop` can't reach it. `stop` now waits at most 0.4 s (`STOP_DEADLINE_S`); if the search is still busy it answers with a legal move itself and the search's late answer is dropped (one `bestmove` per `go`). That move is not a considered one; it only happens during that start-up window.
- The integration test now allows 0.5 s for `stop` (V4's figure); `isready` while thinking is still held to 0.1 s.

### What was done
1. **Addendum V on main** (c445d73), made in a temporary checkout and marked as decided by the planning chat for you to review. CLAUDE.md lists it. Main is merged into this branch; the branch was never pushed into main. Section 7's milestone 4 line is struck through and points to V.
2. **V4** (1a2f8d0, 83d9d75): the load (config, Stockfish, Maia, book) runs on a worker thread; the search waits for it and `stop` cuts the wait short; `isready` and `quit` wait for it. Five new unit tests (two of the first four fail on the old code; the stuck-search one is new with the deadline) and one new integration test.
3. **V3** (46a490f): `tools\update_engine.py` (the logic) and `tools\update_engine.ps1` (the launcher), 26 tests.
   - **A version** is `X:\moodfish-engine\<date>-<commit>`: the code of one commit (`git archive`), its own `.venv` (offline, from `X:\moodfish-downloads\wheels\py313`), `data\blend_book.json`, `style.toml`, `think_time.json` and `openings.json` copied from the project, its own `config.toml` (absolute Maia paths into the main project, read only; blended book, style and think-time files; its own session file) and a `FROZEN.txt`.
   - **Gate:** the copy's whole test suite plus a UCI smoke test (`uci`, `isready`, one move after 1.e4 e5). Failures listed in `tools\engine_known_failures.txt` are excused; that list is **empty**, because the two sample-book tests now pin the sample book. A failed build is kept as `<name>-FAILED` (the newest only) and `current.txt` is not touched.
   - **Keeps** the three newest versions, never deletes the one in use, the fallback or anything outside the versions folder.
   - **Waits** (up to 120 min, then stops with a message) while Full power (Stockfish 19) or any other Stockfish or Moodfish process, or a Python process running the engine, Maia, tests, report, review or the project's tools, is running, or while free commit memory is under 10 GB or free RAM under 4 GB. It keeps Windows awake (SetThreadExecutionState) and takes a lock so two updates can't run together.
   - **Other commands:** `-List` shows the versions; `-Use <name>` (or `-Use frozen-35`) rolls back; `-InstallShortcut` makes the shortcut. A repeat run on the same commit and day only points `current.txt` at the finished version.
4. **The first version** was made by the shortcut's own script (about 3 min, nearly all of it the tests).
5. **Checks in the new version:**
   - `python -m moodfish.uci` with no `isready` before `go`: answered `bestmove g1f3` after 1.e4 e5.
   - `moodfish-review` on a finished game (a 10-minute site game, `--narrator off`, `--config config-blended.toml`): wrote the HTML and JSON in 8 s (Maia 0.2 s, findability 2.5 s).
   - `current.txt` names `X:\moodfish-engine\2026-12-09-83d9d75`; `-List` shows it as in use, with frozen-35 as the fallback.

### Things to know and decisions to review
- **The review needs `--config`.** Without it, `moodfish-review` uses built-in defaults, which look for Maia inside the version's folder and so skip findability (frozen-35 does the same). The apps already pass a config for their reviews; check that when you point them at `current.txt`.
- **"Busy" is broad.** Any matching engine process counts, even an idle one an app keeps open, so the update would wait for it. Say so if the apps keep an engine open all the time and you'd rather it only waited for busy ones.
- **Each version starts from the session file in use** (so form and fatigue carry over); the tests' own writes to it are discarded.
- **Maia is not copied.** Every version reads `X:\Documentsmoodfish\.venv-maia` and `models\maia3-23m.pt`, as frozen-35 does. Don't move them.
- **The shortcut runs the script inside this checkout**, so it follows whichever branch is checked out there, and it makes versions from that branch's head.
- **A failed copy is renamed, which breaks its own launcher** (`moodfish.exe` has its folder baked in); it is kept only to read its log and tests, which still run with `python -m pytest`.
- **Download:** pytest 9.2.0 and its four small dependencies (1.7 MB) from PyPI into the wheels folder, so updates need no network.
- **Rolling back:** `update_engine.ps1 -Use frozen-35` or `-Use <name>`, or write a folder into `current.txt`.
- **Not done:** pointing the apps at `current.txt`; the old frozen copies were left as they are; `FROZEN.txt` of frozen-35 was not touched.

## Follow-ups after the app update (Addendum U, 5 Dec 2026)

**State:** done, committed and pushed. Nothing is left running: LM Studio's model is unloaded and its server stopped, and the keep-awake helper is stopped.
- `X:\moodfish-frozen-35` is refreshed, so **the Moodfish app now has U1's think-time cap and U2's faster review.**
- `X:\moodfish-play`, the site and the next-move page were not changed.

**In short:**
- **The 98 s move was planned that long; it didn't overrun.** But **U1's cap would not have stopped it** (details below).
- **U1-U3 are in,** with 12 new tests. All 336 unit tests pass.
- **U1 cap:** the longest think in 200 games fell from 291 s to 187 s (default) and from 291 s to 186 s (beginner).
- **U2 reviews:** about 10 s for an ordinary game. The app's 10+0 test game took 55 s, now 29 s.
  - The slow part was one findability search, not Maia (0.2 s).
  - So findability now searches to depth 18, U2's fallback. No band changed.
- **U3 narrator:** 6 of 212 narrations failed twice (2.8%, under R9's 5%), so it no longer switches itself off.
  - 56 failed on the first try (26%); 50 of those passed on the retry.
  - It is still off by default.
- **Watch:** beginner's F1 card failed for the second run in a row (details below).

### The app's 98 s move
- **Which move:** 10...Bc6 in the app's 10+0 test game against "Beginner". The clock tags show 97.3 s, with 476.5 s on Moodfish's clock before it. Its other long move was 15...Bd3, 71.6 s.
- **No log:** the app runs the engine without its decision log, so I replayed the game through the engine (same positions and clocks, three seeds, without waiting).
  - At every move, the engine's own work took 0.1-4.5 s.
  - It then waits until its planned think time is up, so a 97 s reply means it planned about 97 s.
- **How likely such a plan was:** at that move (opening, complicated position, 10+0), a plan of 97 s or more came up 2.8% of the time before U1 and 3.2% with it.
- **Why U1 didn't stop it:** the region players' own 99th-percentile think at 10+0 is 31.5% of the time left. At 476 s left that is 150 s, so the cap only cuts thinks above that.
- **Why the chance rose a little:** the fit's calibration keeps the clock left at the end of the game at the human figure. With the longest thinks cut, it moved typical thinks up by about 7%.
- *If 98 s still feels too long at 10+0:* a lower percentile (for example the 95th) or a fixed cap in seconds would do it. That is a new decision, so it's yours.

### What was done
1. **Addendum U on main** (62454ff), made in a temporary checkout.
   - CLAUDE.md now says to read section 2 and the named addenda, and gives the quiet test command and "Compact instructions".
   - U is added to its addenda list. Main is merged into this branch.
2. **Code** (1c117f6, 23f41d5):
   - **U1:** `tools/fit_think_time.py` stores `think_cap` (each class's 99th-percentile think as a share of the clock before the move). `timing.py` caps every think, long thinks included, at the smaller of that and `max_clock_share`.
     - 10+0 (rapid, sudden death): 31.5%. Rapid with an increment: 49.1%. Blitz with an increment: 50% (the 0.5 limit binds).
   - **U2:** the review's `timing` has `init_s`, `search_s`, `maia_s` and `findability_search_s`. The command line prints the split.
     - Findability's searches use as many engines as the main search, with 64 MB hash each.
     - New settings `[review] findability_depth` (18) and `findability_hash_mb` (64).
   - **U3:** a failed narration is retried once. The model is told exactly what failed (the word, or the placeholder it wasn't given) and which placeholders it may use. Only a second failure counts. "One" is allowed.
3. **U4:** HANDOFF.md keeps this report and the three before it. Older ones are in `docs/HANDOFF-archive.md`, where the `datalend_book.json` typo is fixed (it was a stray control character where `\b` had been).
4. **10+0 runs** (seed 20261204, 200 games each, against the T runs; `reports/addendum-u-comparison.md`):

| | Default (aim 1700) | Beginner (aim 1100) |
|---|---|---|
| Strength, Maia's scale (T -> U) | 1720 -> 1621 | 1116 -> 1074 |
| Longest think | 291 s -> 187 s | 291 s -> 186 s |
| 99th-percentile think | 124 s -> 112 s | 126 s -> 118 s |
| Thinks over 90 s | 156 -> 135 | 152 -> 136 |
| Clock left at the end (target 20-25%) | 26.5% -> 26.1% | 34.0% -> 35.1% |
| Games with a per-game blunder (F3) | 45.0% -> 44.5% | 74.5% -> 72.5% |
| Mate misses that let the opponent mate | 0 -> 0 | 0 -> 0 |
| Marks (pass / warn / fail / n.a.) | 27/3/0/1 -> 26/4/0/1 | 25/3/2/1 -> 25/3/2/1 |

5. **Reviews in a fresh process** (`reports/addendum-u-review-timing.md`):

| Game | Before (depth 20) | Now (depth 18) | Of which findability searches |
|---|---|---|---|
| The app's 10+0 game | 55 s | 29 s | 47 s -> 22 s |
| A site game | 10 s | 8.5 s | 4.3 s -> 2.4 s |
| A default report game | 13 s | 10 s | 6.1 s -> 3.1 s |

   - Loading takes about 2.3 s and the main search 3-4 s.
   - Extra engines didn't help: one lopsided position (a forced mate, or 13-16 pawns up, with 10 candidate moves) takes about 35 s at depth 20 on its own.
6. **Narrator** (the same 30 games as the T run; `reports/addendum-u-narrator-and-findability.md`, reviews in `reports\reviews\20261205-samples-u-narrator`):
   - First try: 56 of 212 failed (26.4%). The model named the class itself 22 times, used `{pattern_sentence}` or `{clock}` without being given them 33 times, and wrote "develop" once.
   - After the retry: 6 failed (2.8%), all a class word ("mistake" or "blunder").
   - The T run had stopped after 102 narrations at 15.7%, so these 212 cover every key moment.
7. **R6 bands** (key moments in the 30 games):

| | Most players find a good move | Some do | Few do |
|---|---|---|---|
| T run (depth 20) | 111 (52%) | 47 (22%) | 54 (26%) |
| U run (depth 18) | 113 (53%) | 50 (24%) | 49 (23%) |

8. **`X:\moodfish-frozen-35`** refreshed to c24be82 (20 changed files), with the refitted `data\think_time.json`. `data\openings.json` was already the same.
   - Its own `config.toml`, data, session file and `.venv` were kept.
   - Its tests: 332 of 336 pass, with the same 4 known failures (two assume the sample book; two are cold-start `stop` timing tests).
   - The app's level configs read the new fit, so its Moodfish now uses the 31.5% cap and depth-18 findability. The app was closed.

**What passed:**
- No crashes, illegal moves or timeouts in 400 games.
- No think went over the cap.
- No mate miss let the opponent mate.
- Every review is now under 30 s.
- The narrator is under R9's 5%.

**What didn't, and what I'd fix (your call):**
- **The cap is loose at 10+0** (above). One move in about 30 can still take 90 s or more.
- **Beginner's F1 card failed again:** the find roll failed on 24.3% of mate positions, against 30.2% expected. T's run read 24.4% against 30.4%.
  - Two runs in a row makes bad luck with the dice less likely.
  - The repeated-trials mate test still passes.
  - *Fix:* look at how the beginner's expected miss rate is worked out against the rolls (my guess is a mismatch in the expected figure, not in play). This is engine work for the next job.
- **Default strength 1621** (T: 1720). The ranges overlap (1529-1716 and 1627-1817), and blunder counts and loss per move hardly moved. Changing think times changes which moves fall into time trouble, so the games differ. I read it as chance; the next run will tell.
- **Resigning (S1) reads warn for default:** one resigned position still had 14.9% by the judge (the check warns between 10% and 25%), as in the S runs.
- **Unchanged open items:** the session checks (N3's work), the clock left at the end above 20-25% for default and beginner, and the narrator's habit of naming the class itself (now caught by the retry).

### Choices I made
- **U1:**
  - "Time left" is the clock before the move, with no increments to come. This is the same base as `max_clock_share`.
  - The 99th percentile is taken over the same moves the cells are fitted on (out of time trouble).
  - A class needs 1,000 moves for its own figure; otherwise all classes count together. Sudden death comes first, as for the cells.
  - The fit's calibration replay uses the cap, so the clock left at the end still matches the region players.
- **U2:**
  - `init_s` is the one-off loading in that process: on the first review it holds the loading time, and on later reviews in the same process it is 0.
  - Findability's engines are as many as the main search, but no more than the jobs, and fewer if free memory is short (64 MB hash counts 32 MB more per engine).
  - The depth-18 fallback is now the default, since the app's game took 55 s at depth 20.
- **U3:**
  - A placeholder used without being given it, or a word written outside the placeholders, is named exactly in the retry.
  - Narrator counts kept under the old rule start again. The old counts are kept in the file under `before_U3`.
- **Runs:**
  - The first default run at 12 games at a time hit a memory error two minutes in (free commit memory went down to about 1 GB; this PC has 32 GB RAM and an 8 GB page file). I stopped it (kept as `*-ABORTED-memory`) and ran both presets at 9 at a time.
  - Each run first checked that no Full power game or engine job was running. Moodfish Next Move was open once; I waited until you closed it.
- **Review timing games:** the app's 10+0 test game, the longest site game, and a 90-ply default report game. The copies are in `reports\reviews\20261205-u-timing` (git-ignored).


