# Handoff

**Paused 1 Dec 2026 at the user's request ("another session will continue").** Nothing is running; no report run is
half-finished. Rule from the user: after each step, commit on `milestone-1-core-engine`, **push**, and update this
file, before starting anything long. (Nothing else is authorised for pushing; no PR was asked for.)

## Tonight's plan (overnight session, 1-2 Dec 2026; the user is asleep and said not to wait)
Taken over by a new session on another account. Checked first: no python or Stockfish process left running; 133 tests
passed; branch in sync with origin.
1. Finish milestone 2 from step 7 below through step 10 (report runs, re-tune, E5 depth check, README and brief notes).
   Blunder reading agreed by the user: until milestone 3.5, blunders come from the glance candidates and Maia picks
   the most likely one among them (this settles the "Tell the user" item below).
2. No stop for feedback after milestone 2: write its plain-English comparison to `reports/milestone-2-summary.md`,
   commit and push.
3. Do milestone 3 (section 5 and Addendum G). Web lookups (player names) are fine; no large downloads; small
   downloads the brief allows (the Bannerjee and Ghatak games) are fine.
4. Stop when milestone 3 is done and make its plain-English summary the last message. **Do not start milestone 3.5.**
5. Any step that needs a decision from the user: note it under "Decisions waiting for the user" below, skip to the next
   step that does not depend on it, carry on.
6. After every step: commit, push, update this file; keep the tests passing.

### Progress log (newest last)
- (start) plan written.

### Decisions waiting for the user
- (none yet)

## The task
Follow Addendum F's order (F5): milestone 2 with E2 + F1 + F2, E4's unit test, the blunder re-tune (F2-F3), run the
report, compare it with the milestone 1.5 report in plain English (F4: keep "verified" apart from "expected at this
stage"; include E5's depth check and F1's mate test). **Then stop.**

## Done (133 tests pass)
1. E1 committed; origin/main merged up to Addendum G.
2. Downloads verified: 170 files + Lumbra's, 5.23 GB in `X:\moodfish-downloads`, 0 problems.
3. Maia set up (`tools/setup_maia.py`). Sidecar top move = maia3-uci's in 40/40. One core: 5M 10 ms, 23M 25 ms per
   position (4 threads 6 / 12 ms), start 1.4 s. **23M is the default** (E2).
4. Engine uses Maia; F2 logging; F1 find roll and deliberate miss.
5. F1 mate test (`python -m moodfish.report.matetest`, ~10 s): mate-in-2 85.6%, mate-in-3 84.9% (setting 85%), no
   unsafe misses.
6. E4 unit test; report: F3 blunder checks, F2 roll diagnostics, F1 mate checks, E4 95% interval, Maia check,
   Maia opponents (`--maia-levels`, default 1100,1500,1900), mate test run inside each report.

## Next
7. Report run before tuning (not started). To compare like with like, Stockfish only, same seed as the 1.5 report:
   `.venv\Scripts\python.exe -m moodfish.report --games 200 --seed 20261201 --maia-levels= --label "m2 before tuning" --compare-to reports\runs\20261201-011621-after-addendum-d`
   Then Maia opponents for the human scale: same with `--games 120 --levels= --maia-levels 1100,1500,1900` (no compare).
   Open the new report page once: its new sections have not been looked at yet.
8. Re-tune per preset (`config.toml`, `config-beginner.toml`, `config-strong.toml`): first execution (glance depth,
   candidates, max loss, loss range; can be measured offline on positions from `moves.jsonl` with
   `decide.find_glance_blunder`), then `chance_per_move`. Targets for games with a blunder, within 10 points:
   default 50%, beginner 80%, strong 25% (1 - clean_game_chance). Keep D4's no-catch-up.
9. Final runs; E5: one run with `--movetime 1` (about 4x longer) and compare "unplanned big mistakes".
10. README (Maia setup, new options) and BUILD_BRIEF implementation notes for milestone 2 are **not written yet**.
11. Plain-English comparison, then stop.

## Must know
- Python `.venv\Scripts\python.exe` (engine) and `.venv-maia` (sidecar). Git `C:\Program Files\Git\cmd\git.exe`;
  commit messages via `-F <file>`.
- PowerShell 5.1 drops `""` arguments: write `--maia-levels=`. Foreground sleeps are blocked in the tool shell; run
  long things in the background. Heredocs sometimes lose backslashes: write edit scripts to a file instead.
- 1.5 report to compare with: `reports\runs\20261201-011621-after-addendum-d` (local only; 200 games, seed 20261201,
  8 workers, 0.25 s a move, engine cde3528). Keep `--workers 8`. A 200-game run took 7 min before Maia (not yet
  timed with Maia).
- One smoke game with Maia: 5 blunder rolls fired, 1 played. Maia's favourite was among Stockfish's candidates 82% of
  the time; the allowed moves held 67% of Maia's probability.
- **Tell the user:** D4 (addendum) says blunders come from glance candidates until 3.5, section 2 says "from Maia's
  probabilities"; built as glance candidates with Maia picking among them. D4 also limits Maia's normal moves to
  Stockfish's candidates.
- Addendum G: non-commercial only; no downloaded data, or anything built from it, in the public repo.
- Maia-3's weights have no stated licence on the model pages; its code is AGPL-3.0.
- The network is back on the LAN (Ethernet); nothing more needs downloading.
