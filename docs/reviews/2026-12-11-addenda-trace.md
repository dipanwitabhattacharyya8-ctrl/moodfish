# Addenda A–AA trace (11 Dec 2026)

Report only. No code, config, presets, reports, HANDOFF.md or BUILD_BRIEF.md changed.

## Scope and method

- Source: BUILD_BRIEF.md, Addenda A to AA, on `milestone-1-core-engine` at 9bde5a5.
- Each subsection (A0, A1, …, AA) was read in full. Named settings, log fields, reason codes and checks inside it were traced one by one.
- "Code" means the decision is implemented in `moodfish/`, `tools/` or `corpus/`. "Test" means a test in `tests/` names or checks it.
- Tracing was by reading and by grepping names. A setting that a test exercises only indirectly (through a config dict under another name) may be listed as untested. Each "no test" line below says what was searched.
- Decisions that are process, data runs, work outside the repo, or parked are not code by nature. They are listed once at the end and are not gaps.

## Notes

- There is no Addendum B. Headings run A, C, D, … Z, AA.
- Ids clash: R4–R12 in `tests/test_fixes_duet.py` and `docs/reviews/` are review-finding ids, not Addendum R items.

## 1. Decisions with no code

| Id | Decision | Finding |
|---|---|---|
| A5 step 3 | `engine_top1_penalty` damps Stockfish's top move | No code. Likely superseded by L1 (pick by Maia's odds, `best_move_weight` 1.0). Needs a ruling. |
| A7 | Blunder spike after leaving the book, `exit_blunder_multiplier` | No code, no config key. |
| A11 | Acceptance tests over 100 games: regime change (in-book loss and think time below out-of-book, p<0.01), zeitnot blunder rate >1.5× baseline, long-think-then-blunder, out-of-book novelty above in-book | No report check or test computes these. The mechanisms are tested (`test_rt.py`); the statistical checks are not. Clock conservation has a report input (`metrics.py` "A11 … clock check"); candidate set is tested (`test_every_set_move_is_inside_the_set`). |
| A16 / D1 | `learning_cp_per_session` | Config key only (`config.py`, default 0); nothing reads it. |
| F2 | Reason codes `not_in_candidate_set`, `not_in_distribution` | No code. `not_in_distribution` is parked by J2. `not_in_candidate_set` looks moot: D4's swap keeps the blunder in the set. |
| J4 | `rating_scale_mismatch` warning | Only in `tools/human_tells.py` and `tools/region_resign_baseline.py`; not in `moodfish/report`. No test. |
| M1 | Strength labels (base + 100) in report summaries | Not found in report code. The apps that show labels are outside the repo. |
| M2 | Per-session spread of average effective rating and performance next to `session_form_sd_elo` | Not in the report. Only per-game form spread under "variety". |
| M4 | Final tuning within about 50 points of the aim | No report threshold at 50 (or L's 100): the strength check's band is 300 Elo (`metrics.py` `strength_band`). Tuning itself is a data run. |
| Z5 | Human-like pass/fail criteria (loss shares inside band interval, first-choice/engine-only shares, <1% Stockfish-best fallback) | No pass/fail code. Z3's `quality_check` shows the inputs (fallback shares included) as information only. Z5 says it is judged in M7b, so this may be by design. |

Naming only, not a gap: F1's log name `blunder_suppressed_by_mate_filter` is not used; the code logs `allows_mate`, which F1 allows.

## 2. Decisions with code but no test

Searched `tests/` for the exact name (whole word).

| Id | Decision (code location) | Finding |
|---|---|---|
| A3 / Q1 | `zeitnot_blunder_multiplier` (2 files) | No test names it. Q1 slips are tested; the multiplier itself is not. |
| A4 | Book-exit think cell `exit_moves` (3 files) | No test names it. |
| A16 | `per_game_noise_elo` (2 files) | No test names it. |
| A16 / D1 | `session_gap_break_minutes`, `break_probability` | No test names them. |
| I5 | `RECHECK_DEPTH` (depth 20) | No test names it; RECHECK 100 cp and mate kept/lost are tested in `test_report.py`. |
| Q2 | Report workers at below-normal priority (`report/cli.py lower_priority`) | Only stubbed out in `test_fixes_duet.py`; not tested itself (Windows only). |
| S1 | `draw_level_cp` (draw-seeking) | No test names it. Other S1 parts are tested in `test_human.py`. |
| U2 | Review start-up time `init_s` (`review/cli.py`) | No test names it. |
| X1 | (one test name only) | Covered thinly. |
| A15 | Seeded generator: brief says "for example PCG64"; code uses `random.Random` | Allowed by the brief's wording; determinism is tested (`test_integration.py`). Listed for the record. |

## 3. Not code by nature (not gaps)

Process, data runs, work outside the repo, or parked:
A0, A1, A12–A14, C17–C18 (parked by J2), D3, D6–D8, E1–E3, E5, E6, F4, F5, G (data rules; README credits and .gitignore are in place), H5, I1, I2 (one-off rating-knob study), I4, I7, I8, J1–J5 (except J4's warning above), K1, K3 (now R9/U3), L4, L5, M3, M5–M7, N1, N2, N4, N5, O1–O6, P1, P3, P5, Q3, S4 (parked), V1, V2, W1, W2, W7, X4–X7, Y1, Z1, Z2, Z4.

## 4. Traced to code and a test

Spot-checked by name and by test: A2, A3, A4, A6, A9, A15, A16, D1, D2, D4, D5, E4, F1, F2 (main codes), F3, H1–H4, I3, I5, I6, L1–L3, N3, P1, Q1, Q2 (mate miss), Q4, Addendum R (review), S1–S3, S5, T1–T5, U1–U4, V3, V4, W3–W5, X2, X3, Y2–Y5, Z3, Z6, AA.

## Suggested rulings

1. A5 step 3 and A7: confirm superseded by L1, or schedule them.
2. A11: decide whether the statistical acceptance checks belong in the report.
3. M1, M2, J4: decide whether the report should carry them now or the apps cover them.
4. Section 2: add small tests where a setting changes behaviour (`zeitnot_blunder_multiplier`, `draw_level_cp`, `session_gap_break_minutes`, `break_probability`, `per_game_noise_elo`).
