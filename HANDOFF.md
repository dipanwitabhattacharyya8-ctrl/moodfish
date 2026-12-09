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

---

## Fixes after milestone 3.6 (Addendum T, 5 Dec 2026)

**State:** done, committed and pushed. Nothing is left running: LM Studio's model is unloaded and its server stopped.
- `X:\moodfish-frozen-35` is refreshed. **The Moodfish app uses it by default,** so the app's Moodfish now has Addendum S (see "The app" below).
- The site and the next-move page use frozen-l5 and are unchanged.

**In short:**
- **T1-T5 are in,** with 10 new tests. All 324 unit tests pass.
- **The 20 reviews for you to score** are in `reports\reviews\20261205-samples-t-narrator\samples` (HTML pages, with the narrator on).
- **The narrator failed its fact check on 16 of 102 narrations (15.7%; R9's limit is 5%),** so it has switched itself off.
  - None failed on T3's new words. The model wrote a class word itself, used a placeholder it wasn't given, or wrote "one".
- **T1 classes many more moves around mates,** as Lichess does.
  - Moves with a forced mate on the board that got a class: 13 -> 81.
  - "Walking into mate": 8 -> 49. "Missed mate": 5 -> 32.
- **The 10+0 runs:** strength within about 50 of every aim (1720, 1116, 2311). No mate miss let the opponent mate. The deeper mate check ran out of time a little more often (default 5 -> 7, beginner 8 -> 12, strong 1 -> 2).
- **One thing I got wrong and fixed:** my first T4 measured the time left against the 0.25 s search cap. That nearly stopped all mate misses. Details below.

### What was done
0. **Step 0: HANDOFF.md had neither the 3.6 game-review report nor Q2's time-limit report.**
   - Their session ran out of time before writing them, and its draft wasn't saved.
   - I rebuilt them from its commits, runs and log (the section below Addendum S).
1. **Addendum T on main** (6003354), made in a temporary checkout. T was added to CLAUDE.md's list, and main merged into this branch.
2. **Code** (4c3c261, bd31a1b, 1a48e4b):
   - **T1:** Lichess's grader. Classes use uncapped scores, and Lichess's mate rules apply when either score is a forced mate. Each move's win% is the one its class uses (a mate is 100% or 0%), and key moments are ranked by it. Accuracy keeps the capped scores.
   - **T2:** opening-list lines with "Trap" or "Mate" in the name (16 positions) name the opening but aren't book.
   - **T3:** the fact check also fails claim words (threat, attack, defend, kingside ... opening). It allows "no one". The model's instructions list the words.
   - **T4:** each deeper mate check gets about 1 s or what's left of the move's think time, whichever is less. With under 0.1 s left, Moodfish plays the mate.
   - **T5:** `tools/make_openings.py` makes `data/openings.json`, from the app's list (it reproduced today's file exactly) or from Lichess's TSV files.
   - Also: the test report now compares with the last real report run. A Maia-baseline folder had crashed the page step once.
3. **Reviews** (`reports/addendum-t-review-comparison.md`), the same 30 games as the 3.6 run:

| | 3.6 run | With T |
|---|---|---|
| Inaccuracies / mistakes / blunders | 149 / 60 / 166 | 189 / 79 / 178 |
| Classed moves with a mate on the board | 13 | 81 |
| Walking into mate / missed mate (patterns) | 8 / 5 | 49 / 32 |
| Moodfish's own logged blunders and slips classed (catch rate) / as key moments | 13 / 9 of 25 | 15 / 9 of 25 |
| Narrator fact-check failures | not measured | 16 of 102 (15.7%) |
| Both sides rated as R4 says | 30 of 30 | 30 of 30 |

4. **10+0 runs** (seed 20261204, 200 games each, against the Addendum S runs; `reports/addendum-t-comparison.md`; runs `reports\runs\*-t-*-10-0`):

| | Default (aim 1700) | Beginner (aim 1100) | Strong (aim 2300) |
|---|---|---|---|
| Strength, Maia's scale (S -> T) | 1707 -> 1720 | 1069 -> 1116 | 2352 -> 2311 |
| Deliberate mate misses (F1) | 18 -> 21 | 46 -> 55 | 8 -> 5 |
| ...that let the opponent mate | 0 -> 0 | 0 -> 0 | 0 -> 0 |
| Deeper check out of time (`deep_check_timeout`) | 5 -> 7 | 8 -> 12 | 1 -> 2 |
| F1 card / mate test | pass / pass | pass -> **fail** / pass | pass / pass |
| Clock left at the end (A11, target 20-25%) | 26% -> 27% (warn) | 33% -> 34% (warn) | 21% -> 20% (pass) |
| Time trouble raises blunders (A11, Q1) | pass | pass | pass -> warn (4 slips) |
| Marks (pass / warn / fail / n.a.) | 25/3/1/2 -> 27/3/0/1 | 25/2/3/1 -> 25/3/2/1 | 25/3/1/2 -> 26/4/0/1 |

5. **`X:\moodfish-frozen-35`** was refreshed to 5f978cb (46 changed files), with `data\openings.json` copied in. Its own `config.toml`, data, session file and `.venv` were kept.
   - Its tests: 320 of 324 pass. The 4 failures are the same known ones: two assume the sample book, and two are cold-start `stop` timing tests.
   - `FROZEN.txt` is updated.
   - The app was closed.

**What passed:**
- No crashes or illegal moves in 600 games.
- Strength is close to every aim.
- No mate miss let the opponent mate, and the mate test passes everywhere.
- Every review rates both sides.
- T1's six mate cases and the +30 -> +7 case (now an inaccuracy; with capped scores it wasn't classed) behave as specified.
- No T3 word caused a failure.

**What didn't, and what I'd fix (your call):**
- **The narrator (15.7% failures).** It keeps writing "This was a mistake" instead of `{class_phrase}`, or uses `{clock}` or `{pattern_sentence}` when they weren't offered.
  - *Fix:* offer every placeholder in every prompt, empty when there's nothing to say, and repeat "never name the class" in the instructions. Then reset its counts and measure again.
  - Or keep it off: the code's plain sentences are already complete.
  - It is off by default (the code's default for `[review.narrator] enabled` is false). The 15.7% counts belong to this run's folder only: your own reviews keep theirs in `%APPDATA%\moodfish\narrator_stats.json`.
- **Many more small classes around mates (T1).** Moving into a mate from an already-lost position now reads "inaccuracy", and so does dropping a mate while still +10 pawns up.
  - That is Lichess's behaviour. In lost games it adds several inaccuracies near the end. Accuracy is unchanged.
  - Say if you'd rather not show those.
- **Beginner's F1 card reads fail:** the find roll failed on 24.4% of mate positions, against 30.4% expected.
  - The roll is drawn before T4's check, so T4 can't cause this, and the repeated-trials mate test passes (71.6% and 68.5% against 70%).
  - It looks like a low run of dice (about 2.5 standard deviations). Watch it in the next run.
- **Unchanged open items:**
  - Default's and beginner's clocks end a little above the human 20-25% (they resign earlier since S).
  - Strong's time-trouble check has too few slips to judge.
  - The session checks are N3's work.

### The first T runs (my mistake, fixed)
- **What went wrong.** T4 says the check fits in "what's left of the move's think time". My first version measured that against the search's time cap. In the test report that cap is 0.25 s a move, and the earlier searches use almost all of it. So the check almost never had 0.1 s left:
  - deliberate mate misses fell to 0, 1 and 0;
  - the check ran out of time 27, 48 and 9 times.
- **The fix.** Those runs are kept as `*-first-T4-budget`. I changed the budget to the move's think time on the clock. Q2 says the check comes out of that time, "so the clock never pays for the check". Without a clock, it falls back to the search time from `go`. Then I ran all three again.
- **Your call:** if you meant the stricter reading, it is a one-line change. But then mate misses would almost never happen at the report's speed.

### The app
- **The Moodfish app's default engine is `X:\moodfish-frozen-35`.** After step 5's refresh, Moodfish in the app now:
  - leans towards level moves in balanced positions;
  - has a blind spot in 60% of games;
  - misclicks about once in 700 moves.
- **Resigning:** it sends `info string resign` when its position is hopeless. The app doesn't know that line, so it just plays on. A small app change could show "Moodfish resigns".
- **The app's saved games** name Moodfish's level only in its name, for example "Moodfish (Beginner, about 1000 Lichess)", with no Elo tags. The review reads that correctly.
  - The only app game saved so far is unfinished, so the review refuses it (R8).
  - For the app job: write `[Result]` when a game ends, and optionally the `WhiteElo`/`BlackElo` tags.

### Choices I made
- **T1:**
  - Moodfish's own first choice is still never classed, as before.
  - Findability (R6) keeps the capped win%.
  - Being mated already is never classed, as in Lichess.
  - Giving mate counts as 100%.
- **T2:** "Trap" or "Mate" anywhere in the name, case-sensitive, matches 16 positions (15 names).
- **T3:** the word forms count too (attacks, defended, centre or center, central, files, trading ...). "No one" and "no-one" are allowed.
- **T4:**
  - The budget is the move's think time on the clock (above).
  - An unfinished or skipped check is logged as `deep_check_timeout`, as before.
- **The narrator run** used the same games as the 3.6 run, so the two can be compared. Its counts were kept in that run's own folder, not in the file your own reviews use.
- **Every report run** first checked that no Full power game or other engine job was running and that enough memory was free (21-24 GB free, 12 games at a time).

