# Milestone 2 in plain English

*1 December 2026. Written by the overnight session. Numbers come from the saved test reports in `reports\runs\` (local only);
the 1.5 report is the one from before Maia, the "before tuning" run is milestone 2 as first built, and "final" is where it ended up.*

## The short version

Maia-3 now picks Moodfish's moves, it finds forced mates about as often as the setting says (85%), and it blunders in about the share of
games the settings ask for. Last night's weakest point, blunders that were planned but never happened, is fixed. Two things the brief hoped
would respond to Maia still barely do: the "good form / bad form" roll and tilt. And Moodfish is far stronger than the strength the
config aims for. Both are known and are listed below as things for you to decide.

## What changed against the milestone 1.5 report (200 games, same seed)

| | 1.5 report (no Maia) | Milestone 2 as first built | Milestone 2 final |
|---|---|---|---|
| Games with at least one blunder (target 50%) | 18.5% (37 of 200) | 12% (25 of 200) | **48%** (97 of 200) |
| Fired blunder rolls that became a blunder | not logged | 21% | **73%** |
| Blunders per blundering game (allowed 1 to 2) | 1.08 | 1.08 | 1.40 |
| Forced mates missed | 0 (it had no roll for it) | 10.4% judge-confirmed (setting 15%) | roll failed **15.1%**, judge-confirmed 11.0% (setting 15%) |
| Strength, Stockfish's rating scale | about 2400 | about 2580 | about 2480 (range 2410-2570) |
| Strength, Maia's rating scale | n/a | about 2430 | about 2430 (range 2270-2800, 120 games) |
| Unplanned big mistakes | 1.6% of moves | 0.9% | 1.0% (plus 19 while tilted) |
| Neighbouring games in a session go together (r) | +0.87 | +0.87 | +0.87 (95% range +0.83 to +0.91) |
| Does good form mean fewer lost points? (r, wanted strongly negative) | +0.02 | +0.09 | -0.02 |
| Tilt's extra loss per move | +7 cp | -2 cp | +8 cp (+6 with the old rating-only tilt) |
| Test suite | 133 | 133 | 140 pass |
| Crashes, illegal moves, timeouts | none | none | none (200 games) |

All three presets were also checked in 120 games each: default 47%, beginner 79% and strong 21% of games had a blunder, against targets of
50%, 80% and 25%. All are within the 10-point allowance.

## Verified (the test report actually checked it)

- No crashes, illegal moves or timeouts in any run. (Earlier "slow move" warnings were a measuring artefact: every game's first move included the
  time to start Maia. The runner now starts the engine first.)
- Maia was used for every decision (10,616 of 10,616), and a repeated run with the same seed gives identical moves and an identical decision log (new test).
- Mate finding (F1): with blunders switched off, mate-in-2 positions were found 85.6% of the time and mate-in-3 84.9% of the time in 800 trials
  each (setting 85%). Every miss came from the logged source, and no miss let the opponent mate. In real games the engine's roll failed on 15.1% of
  forced mates, expected 15.2%. A second measure, where a separate judge confirms the mate was really thrown away, reads about 11%: some
  deliberate misses still keep a mate that only a deeper search can see, and F1 counts those as "found".
- Blunders: 136 blunders in 200 games, 116 of them chosen by Maia (the move a human at that rating is most likely to play among the ones that lose 1.5 to 5 pawns)
  and 20 from the "looked fine at a glance" fallback. Almost none in the endgame (2 of 136). The count per game never left 1 to 2.
- Games within a session go together (r +0.87, interval +0.83 to +0.91). Blunder timing and openings show no pattern from game to game.
- The endgame is the most accurate phase (14 cp lost per move, against 29 in the middlegame).

## Expected at this stage, not a pass

- **Strength is far above the aim.** The config aims for about 1700; Moodfish plays at about 2480 on Stockfish's scale and 2430 on Maia's, and beats Maia 1100,
  1500 and 1900 in 98-99% of games. Tuning `base_elo` and the phase ramp is milestone 5. Time odds for the Stockfish scale: Moodfish had 0.25 s a move and the
  opponents 0.1 s; a rushed Stockfish plays below its label, so the Stockfish figure flatters Moodfish a little. The Maia figure has no clock to worry about.
- **Form and tilt hardly show in play** (form vs loss r -0.02; tilt costs +6 to +8 cp a move, against the +10 the check asks for). Section "Decisions" below says why and what could change it.
- **Across-session independence is undecided**: 33 pairs of sessions cannot settle it (r +0.07 and +0.20, with intervals about +/-0.3). The seeding makes sessions independent by construction,
  and a unit test checks that no session state carries over. The strict check needs about 1,500 sessions.
- **"Unplanned big mistakes" are still 1.0 to 1.4% of moves**, but they are mostly not real. Re-judged with a deeper Stockfish (depth 20 instead of 12), only about a fifth to a quarter of them
  still lose 1.5 pawns; the true rate is near 0.2-0.3%. That is human-like, and per your note it is not tuned away.
- The beginner preset shows 2.7% of moves losing 1.5 pawns without a planned blunder. Its veto window is 150-200 cp, so that is by design.

## The two extra checks you asked for

- **E5, does a deeper search remove the accidental big mistakes?** No. The rate was 1.4% at 0.25 s a move, 1.1% at 1 s and 1.2% at 1 s with the search depth limits raised
  to 16/18/22. (My first 1-second run reached the same depth as before because the depth limits stop the search early, so I added the deeper-limit run.) About half of these moves are
  ones where Moodfish's own search also saw only a small loss, which points at the judge's shallow depth rather than at Moodfish.
- **H1, tilt widening the veto window.** With the widening at 60 cp, tilted moves lost 29 cp against 22 for normal moves (+8). With rating-only tilt: 27 against 21 (+6). The
  difference is within noise. With the widening, 19 tilted moves lost 1.5 pawns or more (counted as tilt mistakes, apart from the accidental ones); without it, 10.

## Waiting for milestone 3.5 or later (modules not built)

Repertoires, the clock, think time and time pressure, the long-think-then-blunder pattern, candidate sets, novelty, outcome realism (resigns, draws, forfeits), the rating blend,
the rating trajectory, the profile-contamination filter, the reference detector, the seed sweep, config consistency checks and fatigue/warm-up/break effects on play. The report lists each as "not yet built".

## Decisions and open points for you (none blocked the work)

1. **Form and tilt barely change play, even with Maia.** The likely cause is the design (D4): Maia only re-weights Stockfish's top 6 moves inside a fixed quality window, so a lower rating
   cannot show much. Options: let Maia propose moves beyond Stockfish's list (the 3.5 plan), a bigger `tilt.elo_penalty` and `session_form_sd_elo`, more `veto.candidates`. I did not change them.
2. **Strength** is about 800 points above the aim. Milestone 5's job, but you may want an earlier look at `base_elo`.
3. The beginner and strong presets' `find_mate_probability` (0.70 and 0.95) were my guesses.
4. Maia-3's model pages state no licence for the weights (the code is AGPL-3.0). Everything here is non-commercial (Addendum G).
5. Whether to commit this run as `reports\baseline-milestone-2` (as was done for milestone 1). I did not.
6. Blunder rates were tuned on 120-game runs per preset and confirmed on 200 games for the default; the beginner and strong presets would benefit from a 200-game confirmation.

## What was changed for Addendum H, in one place

Blunders now follow the locked order straight away (Maia first, glance candidates as the fallback). Tilt widens the veto window again (60 cp), switched on only for the final runs. Mate misses come
from Maia's whole distribution (they already did; there is a test). New: seed determinism test, the engine's own loss estimate in the log and beside each unplanned mistake, the within-session
correlation with its 95% range, and the time odds next to the strength estimate.
