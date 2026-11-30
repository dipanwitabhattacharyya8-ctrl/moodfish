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

3. Maia set up (`tools/setup_maia.py`, 58 s). Sidecar's top move = maia3-uci's in 40/40 positions. One CPU core:
   5M 10 ms, 23M 25 ms a position (4 threads: 6 / 12 ms), start 1.4 s. **Default is 23M** (E2).
4. Engine uses Maia (D4 reading below); F2 logging; F1 find roll and deliberate miss (code in `decide.py`, unit
   tests added). Smoke game: no errors, Maia's top move is among Stockfish's candidates 82% of the time, allowed
   moves cover 67% of Maia's probability; 5 blunder rolls fired, 1 played.

5. F1 mate test (`python -m moodfish.report.matetest`, in `tests/test_mate_find.py`). With Maia, 400 trials a
   position: mate-in-2 85.6% found, mate-in-3 84.9% (expected 85%), no unsafe misses. 127 tests pass.

## In progress
6. E4 unit test and report change (95% interval); report: F1/F2/F3 checks, Maia-in-use check, Maia opponents.

## Next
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
