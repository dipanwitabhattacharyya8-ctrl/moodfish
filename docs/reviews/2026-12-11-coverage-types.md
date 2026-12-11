# Coverage and type-check report, 2026-12-11 (duet item 19)

Findings only; no code changed. Base `milestone-1-core-engine` at b8f3acd.

## Summary (for the planning chat)
- Play modules (decide, uci, timing, timeman, session, mood, grader, book, repertoire, phase) are 88% branch-covered today; 92% with the characterisation tests in PR #10 (merge PR #10 first: S, already built).
- Whole package + tools: 62% branch coverage. The low figures are mostly Stockfish-only code: 86 of the 92 skips need Stockfish, which this sandbox lacks. A run on the owner's PC with Stockfish is the real number (S, decision: who runs it).
- Untested play paths worth a test, no play change: C1 no-Stockfish fallback uses unseeded `random` (uci.py:524-525); C2 `go` exception fallback (uci.py:542-546, the R64 path); C3 bad option values for BaseElo/Seed (uci.py:374-382); C4 per-band X1 300-side filter and band `end_fraction` in load_fit (timing.py:137-138, 149-152); C5 the 31 `config.validate` error messages (config.py:313-392). One test PR, S-M (~2 h).
- Type checks: mypy 213 errors, pyright 154, in 24 files; none found to be a live bug after reading every play-module hit. ~70% are Optional narrowing (`self.cfg`, `self.game`, `self.grader` typed `X | None`). Decision needed: adopt a checker or not. Recommendation: not now; if yes, start with a `[tool.mypy]` block limited to the play modules plus about 20 `assert x is not None` lines (M, touches play files but not behaviour).
- One naming smell: decide.py `_decide` uses `level` for the complexity label (str, :465) and later the draw-seek move set (:545). Rename on the next decide.py edit (S).
- Ready to build: C1-C5 tests (one PR). Not ready: checker adoption (needs the decision above).

## How it was run
- Python 3.13.18, chess 2.0.0, coverage 7.18.0, mypy 2.4.1, pyright 1.1.414 (all installed into a scratch venv, not the project).
- Coverage: `coverage run --branch --source=moodfish,tools -m pytest` -> 395 passed, 92 skipped. Same with PR #10's branch -> 426 passed, 92 skipped.
- mypy: `mypy --python-version 3.11 --ignore-missing-imports --check-untyped-defs moodfish`; tools separately from `tools/` with `--explicit-package-bases` (mypy refuses `moodfish tools` together: `lichess_baseline` found as two module names because `tools/` has no `__init__.py`).
- pyright: `pyright --pythonpath <venv python> --pythonversion 3.11 moodfish` (basic mode, no config in repo).
- pyflakes: `moodfish` and `tools` clean; `tests` 10 unused names (test_lichess_baseline 3, test_rt 3, test_fixes_t 2, test_review 1, test_fixes_duet_3 1).
- The repo has no mypy/pyright/coverage config and no recorded coverage figure.

## Coverage, play modules (branch, %)
| module | base | with PR #10 | missed lines on base worth noting |
|---|---|---|---|
| decide | 98 | 98 | 194, 216, 399, 448, 674, 795, 955 |
| uci | 87 | 87 | 173-174 (R56 catch), 376-382 (C3), 524-525 (C1), 542-546 (C2), 580-581 log OSError, 629-641 main() |
| timing | 83 | 88 | 99-124 band file errors, 137-138 (C4), 150-152 (C4), 159-164 caps forms |
| grader | 43 | 64 | 116-133 real Stockfish search; needs Stockfish |
| session | 95 | 97 | 44, 103 |
| timeman | 95 | 100 | |
| book | 92 | 95 | 28, 32 (R56 KeyError/AttributeError sources) |
| repertoire | 97 | 97 | 65, 132 |
| mood, phase | 100 | 100 | |
| maia | 87 | - | 130-138 sidecar failure paths |
| config | 75 | - | 313-392 (C5), 220 frozen exe |
| seeding | 100 | - | |
| maia_sidecar | 0 | - | needs torch + Maia 3 |

## Coverage, rest (branch, %)
- moodfish/report: metrics 94, pool 88, page 95, summary 90, tells 93, rt 77, quality 56, matetest 21, runner 20, cli 29.
- moodfish/review: narrator 90, page 91, review 86, cli 63, judge 40, patterns 36.
- moodfish/corpus: blend 69, players 62, style 55, extract 45.
- tools: human_tells 89, make_openings 83, update_engine 76, fetch_downloads 71, lichess_baseline 55, review_samples 21, region_resign_baseline 19, fit_think_time 12; 0% for audit_players, build_corpus, compare_runs, findability_spread, fit_limit, maia_baseline, maia_rating_probe, make_sample_book, pool_runs, rejudge_mistakes, setup_maia, think_extremes, tune_blunders and the `__main__` files.
- TOTAL 11096 statements, 3884 branches, 62%.
- Skips: 86 need Stockfish, 1 needs Maia, 5 Windows-only. runner/matetest/judge/patterns/grader are low mainly for that reason.

## Untested play paths (C1-C5)
- C1 uci.py:523-525: with no grader, `go` plays `random.choice(list(board.legal_moves))` from the module-level `random`, so the move ignores the `Seed` option and is not reproducible. Behaviour question for the owner (seed it from the game stream or keep). Test can pin "a legal move and an error line" without fixing the choice.
- C2 uci.py:542-546: any exception in `decide` answers the first legal move. Probe in round 4 (R64) reached it; no test does.
- C3 uci.py:374-382: non-numeric BaseElo/Seed log an error and keep the old value. Untested.
- C4 timing.py:131-164: a band file whose class has under `MIN_BAND_CLASS_SIDES` (300) sides keeps the region fit (X1); band `end_fraction`; `think_cap` as dict with `p999_start_share` vs `p99_clock_share` vs bare float. Only the bare float form is tested.
- C5 config.py:313-392: each `validate` problem message (31 of them) is unreached; one bad value per message in a parametrised test is cheap.

## Type-check findings
- Counts, mypy `--check-untyped-defs` on moodfish: 213 errors in 24 files. Top: report/metrics 41, uci 30, report/rt 21, review/judge 14, report/runner 14, session 13, decide 10. By code: union-attr 57, operator 56, arg-type 37, var-annotated 29, index 12, assignment 11.
- mypy on tools: 88 errors in 10 files (lichess_baseline 28, update_engine 20, fit_think_time 16, region_resign_baseline 11).
- pyright on moodfish: 154 errors in 20 files. By rule: reportOptionalMemberAccess 62, reportArgumentType 45, reportOptionalOperand 10, reportOptionalSubscript 8, reportAttributeAccessIssue 8, reportMissingImports 5 (zstandard, torch, maia3: optional deps).
- Every play-module hit was read. All are checker limits, not bugs:
  - uci.py: `self.cfg`, `self.game`, `self.session_info`, `self._thread` are `X | None` and set before use by the call order (`_ensure_ready` before `go`); `self.grader` is typed `object` (pyright: `.abort`, `.reset_abort`, `.new_game`, `.close` not on object, guarded by `hasattr` or the factory). uci.py:141 reuses `e` after `except ... as e` (legal; `e` is deleted at the end of the except).
  - session.py:131-146: `st` is `SessionState | None`; the else branch runs only when `st` exists (`new_session` is true when `st is None`).
  - decide.py:368-456: `clock`, `think`, `repertoire` Optional, guarded by `ctx` flags the checker cannot follow. decide.py:465/545 is the `level` str/set reuse (naming only; the set is always assigned before use).
  - maia.py: `proc.stdin/stdout` typed `IO | None` by `subprocess`; set by `Popen(..., stdin=PIPE, stdout=PIPE)`.
  - grader.py:98 `self._game = object()` into a None-typed attribute; :112 `self.glancer` Optional.
  - timing.py:79 `p` reassigned to `Path | None` (handled on :80).
- Outside the play modules, also read and found to be narrowing gaps or variable reuse: report/runner.py:411 `opp_log_path` "possibly unbound" (bound whenever `clock` is set with an opponent engine, :318); review/judge.py:121 missing return (only if `retries < 0`); tools/audit_players.py:68 (`c` reused); tools/fit_think_time.py:313 (declared `dict`, returns None on purpose per R33).
- If a checker is adopted: limit to the play modules first; narrow `self.cfg`/`self.game` with asserts or a typed `ReadyState` returned by `_ensure_ready`; give `grader` the `GraderLike` protocol already in decide.py; add `tools/__init__.py` or run tools with `--explicit-package-bases`.

## Not checked
- Coverage with Stockfish, Maia or on Windows (the 92 skips).
- chess 1.11.2 under the type checkers (only 2.0.0 stubs used).
- pyright strict mode.
