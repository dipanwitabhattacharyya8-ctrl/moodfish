# Design notes: A11 statistical checks and lazy book loading, 2026-12-11 (duet item 20)

Report only; both items stay parked. No code changed. Base `milestone-1-core-engine` at b8f3acd.

## Summary (for the planning chat)
- Book, recommendation: write an engine-only book without the per-region `regions` counts (only corpus/report.py reads them). On a synthetic 83.4 MB stand-in this cut the file to 31.8 MB, `json.load` from 2.29 s to 0.66 s and memory from 676 MB to 196 MB, with the same `Book` code and schema. Effort S-M (blend.py writes a second file, configs point at it, update_engine copies it). Decision: OK to add a second data file to the build?
- Book, only if cold start still matters after that: SQLite (stdlib) opens in under 1 ms with about 1 MB resident; each lookup costs 16-23 µs against about 1 µs for a dict. Effort M (Book, runner.py:136, blend.py, update_engine). Not recommended now.
- Book, rejected: orjson (new dependency, 1.8x faster but +40% memory), pickle (unsafe to load, Python-version tied), background thread (json.load holds the GIL anyway).
- First measure the real book on the PC (one command below, S): the `regions` share of the real file decides how much option 1 saves.
- A11: all seven checks already exist in moodfish/report/rt.py (cards a11_*); the addenda trace's "no report check computes these" is out of date. What's left is statistical soundness, not new checks.
- A11, decisions needed (all in moodfish/report/, so after M7c): S1 game-level tests instead of move-level Mann-Whitney (M); S3 zeitnot baseline includes zeitnot moves and has no CI (S); S4/S5 add tests to long-think and novelty (S); S7 unit tests for rt.py's checks (S-M). Ready to build once M7b releases report/: S3 + S7 together (~2 h).

## Sources
- BUILD_BRIEF.md §A11, J2, J3 (repo at b8f3acd, read 2026-12-11).
- docs/reviews/2026-12-11-addenda-trace.md (A11 row, ruling 2).
- HANDOFF.md M5b "Open" (dated 2026-12-10): cold-start GIL hold 0.834 s from `json.load()` on the 83.7 MB `data\blend_book.json`.
- Code: moodfish/book.py, moodfish/corpus/blend.py, moodfish/report/rt.py, moodfish/report/pool.py, moodfish/uci.py:165-176, moodfish/report/runner.py:120-140.
- Measurements in this sandbox, 2026-12-11 (below).

## Part 1: lazy book loading

### Today
- `Book.load` (book.py:23) does one `json.load` of the whole file and keeps `positions` as a dict keyed by EPD. Every reader uses point lookups only: `Book.moves`/`choose` (decide.py:443, repertoire.py:84/95/143, metrics.py:935, review/review.py:150, tools/fit_think_time.py) and `book.positions.get` (report/runner.py:136). Nothing iterates the positions in the engine.
- Loaded at `isready` (uci.py:172), by report workers (runner.py:124, cached per process), metrics (cached per run, R22), review/cli.py:37 and fit_think_time.py.
- The blended book (blend.py:113-117) stores per node `games`, `moves` (blended weights) and `regions` (every region's raw counts). Only corpus/report.py:109 reads `regions`.
- The real book is not in the repo (data/* is git-ignored, Addendum G) and was not downloaded.

### Measurement setup
- Stand-in: 257,213 positions, 83.4 MB, same schema as blend.py (7 regions, 1-6 book moves per node, plies 0-29), built by random walks from the start position. The real file's node count and `regions` share are unknown, so absolute numbers are indicative; ratios are the useful part.
- Each format loaded in a fresh process, 3 runs, medians. Python 3.13.18, 4 vCPU, Linux. "GIL hold" = the longest gap seen by a thread ticking every 1 ms during the load. RSS = peak resident growth. Lookup = 2,000 present EPDs; miss = 500 absent.
- This sandbox looks about 2.6x slower than the PC (2.16 s GIL hold here vs 0.834 s on the PC for a similar size), so scale the times down.

| format | file MB | load s | GIL hold s | RSS MB | lookup µs | miss µs |
|---|---|---|---|---|---|---|
| json, full (today) | 83.4 | 2.29 | 2.16 | 676 | 1.3 | 0.6 |
| orjson, full | 83.4 | 1.27 | 1.22 | 963 | 1.5 | 0.5 |
| pickle, full | 59.4 | 1.27 | 0.50 | 621 | 1.3 | 0.5 |
| sqlite, full | 89.0 | 0.00 | 0.00 | 1 | 22.9 | 11.0 |
| json, no regions | 31.8 | 0.66 | 0.60 | 196 | 0.9 | 0.4 |
| orjson, no regions | 31.8 | 0.36 | 0.34 | 269 | 1.1 | 0.4 |
| pickle, no regions | 29.1 | 0.32 | 0.10 | 162 | 1.0 | 0.4 |
| marshal, no regions | 31.0 | 1.69 | 0.39 | 158 | 1.1 | 0.4 |
| sqlite, no regions | 33.4 | 0.00 | 0.00 | 1 | 15.6 | 9.0 |

- SQLite layout used: `create table pos (epd text primary key, node text) without rowid`, node as compact JSON, read-only URI connection.
- Repertoire warm-up on the stand-in called `Book.moves` 78 times (0.024 s); the real tree is wider (HANDOFF says 0.2-0.9 s per colour), so with SQLite add roughly 20 µs per call; even 20,000 calls would add about 0.4 s, on a background thread that does not hold the GIL during the query.

### Options
1. Engine book without `regions` (recommended). blend.py writes `blend_book.json` (full, for corpus reports) and a second file, e.g. `blend_book.engine.json`, with only `games` and `moves`; blended configs point `[book] path` at it; tools/update_engine.py copies it into frozen versions. Book code unchanged, so moves and counts are identical; prove it with PR #10's characterisation tests plus a same-seed game replay against the full file. Risk: two files to keep in step (write both in one build; stamp both with the same build id in the header).
2. SQLite, lazy. `Book` gets a backend with `node(epd)`; `moves`/`choose` unchanged on top of it; runner.py:136 switches from `positions.get` to `node`. Needs one connection per thread (uci's search thread, the warm-up thread) or `check_same_thread=False` with a lock; report workers are processes, so no sharing. Windows: read-only opens don't lock writers out of a rebuild, but a frozen version should hold its own copy (as today). Keeps JSON floats as text, so weights round-trip exactly. Add a small LRU (functools.lru_cache on `node`) if lookups ever show up in profiles.
3. Rejected: orjson (new runtime dependency, more memory); pickle/marshal (load runs arbitrary code from a tampered file per the Python docs, and marshal is tied to the Python version; still loads everything); loading on a background thread (json.load holds the GIL, which is the problem in HANDOFF's cold start).

### Before deciding, measure the real book on the PC
```
python -c "import json,time;t=time.perf_counter();d=json.load(open(r'data\blend_book.json',encoding='utf-8'));P=d['positions'];print(len(P),round(time.perf_counter()-t,2));import sys;s=sum(len(json.dumps(v['regions'],separators=(',',':'))) for v in P.values());print('regions bytes',s)"
```
It prints the position count, the load time and how many bytes `regions` takes. If `regions` is under about a third of the file, option 1 saves less than shown here and option 2 becomes the better choice.

### Not changed by any option
- What the book returns, so how Moodfish plays. The only play-adjacent effect is timing: a faster `isready` and, with SQLite, slower per-move lookups (microseconds against think times of seconds).

## Part 2: A11 statistical checks

### What exists
moodfish/report/rt.py `rt_checks` builds one card per A11 test; pool.py pools them across runs.

| A11 test | card | how it decides |
|---|---|---|
| Repertoire consistency | a11_repertoire | White's ply-0 move unique when `consistent`; every early (ply < 12) memorised position always got the same move |
| Regime change | a11_regime | in-repertoire vs judged out-of-repertoire loss and think time, Mann-Whitney U at move level, p < 0.01 |
| Clock conservation | a11_clock | mean end-of-game clock share within 10% of the Lichess target, reweighted by game-length bins (W3-W4); region fallback; miss = warn |
| Zeitnot effect | a11_zeitnot | (blunders+slips)/judged moves in zeitnot > 1.5 x blunder rate over all judged moves; miss = warn; needs 30 moves |
| Long-think-then-blunder | a11_long_think | mean loss after long thinks > mean loss of the rest; needs 15 |
| Candidate set | a11_candidates | every selected move inside its set; set size <= `candidate_set_size` |
| Novelty | a11_novelty | out-of-repertoire mean novelty > in-repertoire mean, and correlation with the widening > 0 |

### Findings
- S1 (decision, M). Regime change and, if added, other tests compare moves as if independent. Moves of one game share mood, tilt, opponent and clock, so move-level Mann-Whitney p-values are too small; HANDOFF-archive records p < 0.0001, which says little. Options: compare per-game means (n = games), or a permutation test that shuffles labels within games, or a cluster bootstrap by game. Recommendation: per-game means with Mann-Whitney; simplest and keeps the existing helper.
- S2 (note). In-repertoire moves are mostly book moves that lose about 0 cp by construction, so the loss half of a11_regime passes almost by definition. The think-time half is the informative part. Keep the card, but don't read the loss half as evidence of human-like play.
- S3 (fix, S). a11_zeitnot: numerator is blunders+slips over zeitnot moves (rt.py:327-330); baseline `avg` is blunders only over all judged moves, zeitnot moves included (rt.py:308). Counting slips only on top is Q1's intent (slips, which fire only in zeitnot (decide.py:576), are how `zeitnot_blunder_multiplier` is applied). The flaws are that the baseline includes the zeitnot moves it is compared with, and the ratio has no CI. Use non-zeitnot judged moves as the baseline and add the CI that `ratio_ci` already gives the W4 150 cp ratio.
- S4 (fix, S). a11_long_think passes on any difference in means; add a test (per-game, as in S1) or at least the CI from `mean_interval`, and report n of games.
- S5 (fix, S). a11_novelty passes when r > 0 with no significance; with about 20 pairs r > 0 happens by chance half the time when there is no effect. Require a CI on r excluding 0 (Fisher z) or a p-value. `in_mean or 0` also turns "no in-repertoire scores" into 0.
- S6 (note). Seven cards per run at p < 0.01 across three presets and pooled runs: a fail on one card in one run is weak evidence; pool.py's pooled verdict is the one to read.
- S7 (fix, S-M). Tests: only a11_clock and a11_zeitnot appear in tests (test_report.py:590, :641); `mann_whitney_p` and the other five cards have no direct test. Add unit tests on hand-built move rows: one pass and one fail per card, and `mann_whitney_p` against exact small-sample values (rt.py is 77% covered today).
- Sample size, for planning: A11 asks for 100 games. Long thinks (needs 15) and zeitnot moves (needs 30) are the scarce ones; the M5b pooled runs show a11_zeitnot still at warn, so pooled runs, not single 100-game runs, are the unit for those two.

### Constraints
- All fixes are in moodfish/report/, which M7b owns until M7c is done: nothing to build before then.
- None changes how Moodfish plays; they change what the report says.

## Not checked
- The real blended book (not available here); load figures on Windows; Maia/Stockfish together with the book at cold start.
- Real run data for A11 (no runs in reports/runs/ here); the S1 effect size on real games.
