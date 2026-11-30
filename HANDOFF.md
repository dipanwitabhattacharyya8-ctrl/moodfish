# Handoff

Rule from the user (1 Dec 2026): after each step, commit on `milestone-1-core-engine`, **push**, and update this
file. Do it before starting anything long (such as a report run).

## The task
Merge main, check the E1 downloads, then Addendum F's order (F5): milestone 2 with E2 + F1 + F2, E4's unit test,
the blunder re-tune (F2-F3), run the report, compare it with the milestone 1.5 report in plain English (F4: keep
"verified" apart from "expected at this stage"; include E5's depth check and F1's mate test). **Then stop.**

## Done
1. E1 committed; origin/main merged (Addendum G). 113 tests passed.
2. Downloads verified (02:25 IST): all 170 files + Lumbra's, 5.23 GB in `X:\moodfish-downloads`, 0 problems, both
   package sets complete.

## In progress
3. Maia install and timing. Next command: `.venv\Scripts\python.exe tools\setup_maia.py` (offline install into
   `.venv-maia`, copies 5M/23M to `models/`); then time 5M and 23M on CPU (E2: use 23M if under about 0.5 s a position).
- Written but **not wired in yet**: `moodfish/maia_sidecar.py`, `moodfish/maia.py`, `tools/setup_maia.py`,
  config keys `[maia]`, `[selection]`, `[mate]`, seeding stream `mate`. None of it has run.

## Next
4. Engine: Maia weights over Stockfish's candidates inside the veto window (D4); blunders from glance candidates,
   choosing Maia's most likely one; F2 logging of every roll with reason codes.
5. F1 mate find roll and deliberate miss; F1 test (200+ trials, mate in 2 and 3, blunders off).
6. E4 unit test and report change (95% interval); report: F1/F2/F3 checks, Maia-in-use check, Maia opponents.
7. Report run (before tuning). 8. Re-tune per preset (execution first, then `chance_per_move`). 9. Final runs,
   E5 depth check (`--movetime 1.0`). 10. Plain-English comparison, then stop.

## Must know
- Python: `.venv\Scripts\python.exe`. Git: `C:\Program Files\Git\cmd\git.exe`; commit messages via `-F <file>`.
- Foreground sleeps are blocked in the tool shell; long runs go in the background.
- Compare against the 1.5 report: `reports\runs\20261201-011621-after-addendum-d` (200 games, seed 20261201,
  8 workers, 0.25 s a move; engine commit cde3528). Local only; the committed baseline is
  `reports\baseline-milestone-1`.
- Keep `--workers 8` (16 gave only 82% of the search per move). A 200-game run took about 7 minutes before Maia.
- D4 (addendum) says blunders come from glance candidates until 3.5; section 2 says "from Maia's probabilities".
  Plan: glance candidates as the pool, Maia picks among them. Tell the user about this reading.
- Addendum G: non-commercial only; no downloaded data, or anything built from it, in the public repo.
- Maia-3's weights have no stated licence on the model pages; its code is AGPL-3.0.
