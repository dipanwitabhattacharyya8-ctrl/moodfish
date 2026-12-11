# 13. Roadmap after v1.0 (research, 11 Dec 2026)

Inputs: parked items in BUILD_BRIEF.md (J2, P1, S4, K3, M2, J4), docs/KNOWN_ISSUES.md (R5, R6), HANDOFF.md (Next Move app, M7a results), and reports 01-08 in this folder. Ranked by value per effort. "Play" = changes how Moodfish plays and needs an M7-style re-measure. Effort: S ≤ 1 day, M 2-5 days, L > 1 week of agent work.

## Summary (for the planning chat)
1. Do first, no play change, all S: LICENSE file + credits (07), cap python-chess `<3` and Maia sidecar smoke test (06), narrator auth/401 handling (06). Can start now; touch no M7b-owned files except README credits.
2. Next, no play change: **yardstick upgrades** (1400 band, bootstrap intervals, blitz) (03), S-M (1400 band and bootstrap code done in PR #21, rerun after M7c; blitz not built); they make every later play change measurable.
3. Next, app value, no play change: **Review button** + narrator structured output (01, 02), S-M; **auto level per friend** (01), S-M.
4. First play changes, after M7c: **instant obvious moves** (S4 clock texture, 05 G3) and **tempo memory** (05 G2), S-M each; then **eval-driven think time** (05 G1), M.
5. Decisions needed: licence choice (AGPL vs GPL, 07); python-chess pin vs cap for v1.0 (06); takeback policy and mood display in the app (01); anchor scale for levels (03); whether to unpark S4 (user parked it).
6. Don't build: 6-piece tables, tables in the grader (08), Regan IPR (03), personas/chat (01). Detector-related parked parts (J2) stay parked and are not ranked here.

## Ranked list
| # | Item | Source | Value | Effort | Risk | Play? |
|---|---|---|---|---|---|---|
| 1 | LICENSE (AGPL-3.0-or-later suggested) + README credits rewrite | 07 | High: public repo has no licence | S | Low | No |
| 2 | Cap `chess>=1.10,<3` (or pin 1.11.2 for v1.0); move to python-chess 2.0 after release | 06 | Med: avoids surprise upgrade on fresh install | S | Low (suite already passes on 2.0.0) | No |
| 3 | Maia sidecar smoke test vs `maia3-uci` (10 positions, same Elo) | 06 | Med: catches upstream Maia breakage | S | Low | No |
| 4 | Narrator: optional API key, clear 401 message; JSON-schema structured output; banned-word check | 02, 06 | Med: fewer double-fails (U run 2.8%) | S | Low | No |
| 5 | Yardstick: 1400 band; bootstrap 95% intervals on every Z metric; pin the data month (per 03: 1400 band and bootstrap built in PR #21, data month already fixed; the rerun waits for M7c) | 03 | High: makes later tuning trustworthy | S | Low | No |
| 6 | Review button in Next Move (R1/R2/R7/R9 exist; wire the UI) | 01, 02 | High: biggest user-visible gain | S-M | Low | No |
| 7 | Auto level per friend (adjust strength after each result within 700-2700) | 01 | High for "friends of all strengths" | S-M | Low; needs takeback rule decision | No (picks a preset/level) |
| 8 | Post-game "Moodfish's side" (moods, tilt, long thinks from the decision log) | 01 | Med: fun, explains the engine | S-M | Low | No |
| 9 | Blitz yardstick (3+0/5+0 Lichess bands) | 03 | Med: separates Maia's blitz scale from Moodfish's play | M | Low; another download under the yardstick cap | No |
| 10 | Lazy/streamed book loading (84 MB `blend_book.json`, 0.83 s GIL hold at cold start, per HANDOFF M5c; the "3.4" label is not in BUILD_BRIEF or HANDOFF) | HANDOFF | Med: faster start, fewer timing-test flakes | S-M | Low | No |
| 11 | Instant obvious moves (recaptures, near-forced replies) = S4 clock texture | 05 G3, BUILD_BRIEF S4 | High human-likeness | S-M | Med: user parked S4; re-measure | Yes |
| 12 | Tempo memory: AR(1) on log think share, fitted from existing Lichess slices | 05 G2 | Med-High | S-M | Low-Med | Yes |
| 13 | Eval-driven think time (value of computation) | 05 G1 | High (move time rises with it across 519M human moves) | M | Med: extra probe latency on fast clocks | Yes |
| 14 | Graded time-trouble quality (replace single zeitnot threshold) | 04 | Med | M | Med | Yes |
| 15 | Review: exact tablebase labels in ≤5-piece endings (python-chess `chess.syzygy`) | 08 | Low-Med | S-M | Low | No |
| 16 | Measure R6 (report workers' memory on the 32-thread PC) | KNOWN_ISSUES | Med: avoids an out-of-memory crash | S (on the PC) | Low | No |
| 17 | M2 session spread in the test report; A11 stats once M7c is done | BUILD_BRIEF M2, A11 | Low-Med | S | Low | No |
| 18 | Maia-3 79M for strong/master presets | 04 | Med above 2000 | S test, M with re-measure | Med: CPU time per move | Yes |
| 19 | Levels above ~2300 (Z4: Maia labels flatten; strong measured 2235) | 03, 04, HANDOFF | Med for strong friends | L | High: no human-like model reliably above 2500; Matilda gains only at 2800+ | Yes |
| 20 | Allie-style deeper veto on long thinks | 04 | Low-Med | M | Med | Yes |
| 21 | Fix R5 (`stop_search` join without timeout) | KNOWN_ISSUES | Low (rare 10 s wait) | M | High: changes timing | Yes |
| 22 | Optional FIDE-scale label (J4, parked) | BUILD_BRIEF J4; docs/rating-conversion.md | Low | S | Low | No |

## Watch, don't build yet
- Time-conditioned move models (Dziwniel and Lu, Nov 2026): adopt if weights are released (04). L.
- Matilda re-ranker (Jun 2026, v3 Jul 2026): only matters at 2800+ (04). L.
- LM Studio API: keep `/v1/chat/completions`; re-test narrator on each minor update (06).
- Next local narrator model: bake-off Gemma 4 12B and gpt-oss-20b vs Qwen3.5-9B when R6 memory is measured (02).

## Don't build
- 6-piece Syzygy (149 GiB for ~0-3 Elo) and tables in Moodfish's grader (08).
- Regan IPR as the level yardstick (03): large error bars at game-sized samples (±555 Elo at 151 positions).
- Personas, in-game chat, odds games (01): low value for effort now.
- Detector-related parked items (J2) stay parked; not ranked here.

## Sources
- Reports 01-08 in docs/research/ (11 Dec 2026), which carry their own dated sources.
- BUILD_BRIEF.md Addenda J2, P1, S4, K3, R9, M2, J4; HANDOFF.md; docs/KNOWN_ISSUES.md R5, R6; docs/rating-conversion.md (all read 11 Dec 2026 at b8f3acd).
