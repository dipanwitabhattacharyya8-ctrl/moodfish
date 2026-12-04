# Addendum Q revised: each preset's 10+0 report against the first Q runs (4 Dec 2026)

Seed 20261204, 200 games, the presets' usual opponents, 12 games at a time. 'First Q' is the run with Addendum Q's first fixes (`*-q2-*`); 'Q revised' has the slip carry-over (Q1), the -5 pawn floor and depth-20 check of mate misses (Q2) and the re-fitted slip chances (default 0.08, beginner 0.5, strong 0.011). Runs with the first revised slip chances (default 0.04, beginner 0.11, strong 0.007) are kept as `*-qrev-*-first-chances`. Strength is on Maia's scale (J4).

### default

Before: `20261204-161204-q2-default-10-0`; after: `20261204-224244-qrev2-default-10-0`

| Measure | First Q | Q revised |
|---|---|---|
| Strength, Maia's scale | 1660 (1568 to 1756) | 1754 (1661 to 1852) |
| Strength, Stockfish's scale | 1392 (1216 to 1500) | 1448 (1300 to 1550) |
| Per-game blunders | 130 | 130 |
| Games with a per-game blunder (F3) | 45.0% | 45.5% |
| Time-trouble moves that blunder or slip, vs an average move (Q1 aims at 1.8x) | 1.4x (2.2% vs 1.6%, 1042 moves) | 2.2x (3.6% vs 1.6%, 1121 moves) |
| Slips played (rolls fired; slips after a carry-over) | 22 (108; n/a) | 39 (67; 11) |
| Deliberate mate misses that let the opponent mate (F1) | 1 | 0 |
| Deliberate mate misses (turned down by the deeper check) | 25 (n/a) | 28 (0) |
| Mate misses blocked (the mate was played) | 2 | 2 |
| Loss per move, opening / middlegame / endgame (cp) | 65 / 71 / 26 | 63 / 72 / 28 |
| Ordinary big mistakes (150+ cp) | 8.8% | 9.3% |
| Clock left at the end | 19.9% | 21.8% |
| Average game length (plies) | 92 | 92 |
| Run time (min) | 10.8 | 12.1 |
| Verdict (pass / warn / fail / n.a.) | 21 / 3 / 2 / 2 | 24 / 1 / 1 / 2 |

Marks:

- Unit tests: pass -> pass. The project's own test suite passed: 212 passed in 92.38s (0:01:32).
- Errors, crashes and timeouts: pass -> pass. No crashes, illegal moves, timeouts or error messages in 200 games.
- Estimated strength: pass -> pass. Moodfish plays at about 1754 (95% range 1661 to 1852) on Maia's human-rating scale. That is close to the 1700 the config aims for. On Stockfish's scale: about 1448 (95% range 1300 to 1550). Time odds: Moodfish had 0.25 s a move; Stockfish opponents had 0.1 s a move (a time-limited Stockfish can play weaker than its UCI_Elo label, which would flatter Moodfish); Maia opponents have no clock.
- Per-game blunder dice: pass -> pass. 106 of 200 games (53%) rolled "no blunders planned"; the config asks for 50%.
- Games with at least one blunder (F3): pass -> pass. 91 of 200 games (46%) had a blunder; the target is 50% (1 - clean_game_chance), so 109 (55%) were blunder-free.
- Blunders per blundering game (F3): pass -> pass. Every blundering game made between 1 and 2 blunders (1.43 on average).
- Where the blunders happen: pass -> pass. 0 of 130 blunders (0%) came in the endgame; 105 in the middlegame and 25 in the opening.
- Accuracy by phase (the endgame should be best): pass -> pass. Average loss per move: opening 63, middlegame 72, endgame 28 centipawns (100 = one pawn). The endgame is the most accurate phase, as intended.
- Ordinary mistakes (not planned blunders): pass -> pass. 9.3% of 7,714 ordinary moves (not planned blunders) lost 1.5 pawns or more, and 17.0% lost 0.5 to 1.5 pawns (judged at depth 12, and again at depth 20 when the quick judge saw 100 cp or more). Of the big ones, 94 came while tilted (tilt mistakes) and 621 did not.
- Maia as the human yardstick: pass -> pass. Maia 1100 loses 150+ cp on 14.8% of moves, Moodfish on 13.0%; Maia 1500 loses 150+ cp on 10.3% of moves, Moodfish on 11.1%; Maia 1900 loses 150+ cp on 9.6% of moves, Moodfish on 11.1%.
- Strength varies from game to game: warn -> warn. Across 200 games the correlation between a game's form roll and its average loss is -0.05 (good form should mean less loss, so strongly negative). Form has little visible effect on play.
- Tilt after a blunder: pass -> pass. While tilted, moves lost 76 cp on average versus 56 cp for normal moves in the same phases (+20), with the tilt veto widening at 0 cp (rating only). Tilt makes it play measurably worse.
- Opening book use: pass -> pass. 200 of 200 games used the book (710 book moves, 3.5 per game), and every one of them is in the book file.
- Variety between games: pass -> pass. 200 of 200 games were all different move-for-move; 62 different openings were played. Each game's form roll ranged from -280 to +216 Elo.
- Maia chooses the human-like moves: pass -> pass. Maia (maia3-23m) weighed 8,213 of 8,213 decisions.
- Forced mates: found and missed (F1): fail -> pass **(changed)**. Moodfish saw a forced mate on 333 moves; its find roll failed on 13.2% (expected 15.0%) and the judge confirmed a lost mate on 29 (8.7%). Deliberate misses 28, through blunders 0.
- Games within a session go together: fail -> fail. 200 games in 31 sessions. In play (per-game loss adjusted for opponent and colour), neighbouring games in a session have r = +0.02 (95% interval -0.13 to +0.17) over 169 pairs (target above 0.2).
- Separate sessions are independent: na -> na. Undecided: more sittings needed. In play, last game of one session vs first game of the next: r = -0.23 (95% interval -0.54 to +0.14); consecutive sessions' average loss: r = +0.03 (95% interval -0.33 to +0.39); 30 pairs.
- No pattern from game to game (blunder timing, openings): na -> na. From one game to the next: whether a game has a blunder: r = +0.02 over 199 pairs; the move of the first blunder: r = +0.15 over 90 pairs; the first move as White: N/A (never changes). Target: within +/-0.1. Anything above the target here is within chance for the number of pairs, so it cannot be settled yet.
- Mate test (F1): pass -> pass. mate-in-2: 85.6% found over 800 trials; mate-in-3: 84.9% found over 800 trials (setting 85%, with Maia); problems: 0.
- Repertoire consistency (A11): pass -> pass. As White the first move was c2c4 in 102 games. In 245 different early positions where Moodfish played from memory, each always got the same move. 734 moves were in the repertoire; 24 of them (3.3%) were memory slips (setting 5%).
- Regime change at the end of the repertoire (A11): pass -> pass. In the repertoire moves lost 8 cp on average, out of it 58 cp (p < 0.0001); they took 3.5 s against 11.3 s (p < 0.0001).
- Clock conservation (A11): warn -> pass **(changed)**. With a 10+0 clock Moodfish ended its games with 131 s on average (22% of its time). Region players in rapid-sd games end with 22% of their time budget on average (780 game sides), so the target is 20% to 25%. 0 games lost on time.
- Time trouble raises the blunder rate (A11, Q1): warn -> pass **(changed)**. In time trouble 3.6% of 1121 judged moves were blunders or slips, against 1.6% for an average move (2.2 times). 39 time-trouble slips were played (67 slip rolls fired, 11 of the slips after a roll carried over); they are counted apart from the per-game blunders, so the F3 checks don't include them.
- Long think, then a mediocre move (A11): pass -> pass. 266 long thinks (59 s on average against 10 s) lost 117 cp on average, other moves 51 cp.
- Every move comes from the considered set (A11): pass -> pass. 7794 normal moves and blunders: 0 outside their considered set, 0 with a set bigger than 3. 89 moves were fallbacks (nothing in the set was inside the limit; I3's fallbacks, which J2 keeps).
- Novelty (A11): pass -> pass. Novelty averaged 0.00 in the repertoire and 0.79 out of it; the limit was widened by 40 cp on 76% of moves out of it (correlation with novelty +0.91).
- Think times are log-normal (C18, C6): pass -> pass. Per game, the think times' skew is 3.2 (median over games) and the slowest move (99th percentile) takes 29.5 times the typical one.

### beginner

Before: `20261204-162351-q2-beginner-10-0`; after: `20261204-225449-qrev2-beginner-10-0`

| Measure | First Q | Q revised |
|---|---|---|
| Strength, Maia's scale | 1079 (995 to 1163) | 1163 (1079 to 1248) |
| Strength, Stockfish's scale | 1143 (999 to 1237) | 1152 (1012 to 1245) |
| Per-game blunders | 326 | 336 |
| Games with a per-game blunder (F3) | 74.0% | 75.0% |
| Time-trouble moves that blunder or slip, vs an average move (Q1 aims at 1.8x) | 1.2x (4.9% vs 4.2%, 1174 moves) | 3.1x (13.2% vs 4.3%, 1048 moves) |
| Slips played (rolls fired; slips after a carry-over) | 57 (276; n/a) | 137 (192; 58) |
| Deliberate mate misses that let the opponent mate (F1) | 0 | 0 |
| Deliberate mate misses (turned down by the deeper check) | 78 (n/a) | 74 (2) |
| Mate misses blocked (the mate was played) | 4 | 17 |
| Loss per move, opening / middlegame / endgame (cp) | 97 / 89 / 27 | 103 / 86 / 37 |
| Ordinary big mistakes (150+ cp) | 10.7% | 10.5% |
| Clock left at the end | 23.4% | 23.2% |
| Average game length (plies) | 92 | 92 |
| Run time (min) | 10.5 | 12.9 |
| Verdict (pass / warn / fail / n.a.) | 22 / 2 / 2 / 2 | 23 / 3 / 0 / 2 |

Marks:

- Unit tests: na -> na. The unit tests were skipped for this run.
- Errors, crashes and timeouts: pass -> warn **(changed)**. No crashes or illegal moves, but 2 moves took much longer than the time given.
- Estimated strength: pass -> pass. Moodfish plays at about 1163 (95% range 1079 to 1248) on Maia's human-rating scale. That is close to the 1100 the config aims for. On Stockfish's scale: about 1152 (95% range 1012 to 1245). Time odds: Moodfish had 0.25 s a move; Stockfish opponents had 0.1 s a move (a time-limited Stockfish can play weaker than its UCI_Elo label, which would flatter Moodfish); Maia opponents have no clock.
- Per-game blunder dice: pass -> pass. 40 of 200 games (20%) rolled "no blunders planned"; the config asks for 20%.
- Games with at least one blunder (F3): pass -> pass. 150 of 200 games (75%) had a blunder; the target is 80% (1 - clean_game_chance), so 50 (25%) were blunder-free.
- Blunders per blundering game (F3): pass -> pass. Every blundering game made between 1 and 4 blunders (2.24 on average).
- Where the blunders happen: pass -> pass. 1 of 336 blunders (0%) came in the endgame; 256 in the middlegame and 79 in the opening.
- Accuracy by phase (the endgame should be best): pass -> pass. Average loss per move: opening 103, middlegame 86, endgame 37 centipawns (100 = one pawn). The endgame is the most accurate phase, as intended.
- Ordinary mistakes (not planned blunders): pass -> pass. 10.5% of 7,340 ordinary moves (not planned blunders) lost 1.5 pawns or more, and 16.4% lost 0.5 to 1.5 pawns (judged at depth 12, and again at depth 20 when the quick judge saw 100 cp or more). Of the big ones, 210 came while tilted (tilt mistakes) and 561 did not.
- Maia as the human yardstick: pass -> pass. Maia 700 loses 150+ cp on 17.4% of moves, Moodfish on 18.5%; Maia 1100 loses 150+ cp on 13.1% of moves, Moodfish on 15.7%; Maia 1500 loses 150+ cp on 8.3% of moves, Moodfish on 13.9%.
- Strength varies from game to game: warn -> warn. Across 200 games the correlation between a game's form roll and its average loss is +0.02 (good form should mean less loss, so strongly negative). Form has little visible effect on play.
- Tilt after a blunder: pass -> pass. While tilted, moves lost 94 cp on average versus 60 cp for normal moves in the same phases (+35), with the tilt veto widening at 0 cp (rating only). Tilt makes it play measurably worse.
- Opening book use: pass -> pass. 200 of 200 games used the book (745 book moves, 3.7 per game), and every one of them is in the book file.
- Variety between games: pass -> pass. 200 of 200 games were all different move-for-move; 69 different openings were played. Each game's form roll ranged from -280 to +216 Elo.
- Maia chooses the human-like moves: pass -> pass. Maia (maia3-23m) weighed 8,235 of 8,235 decisions.
- Forced mates: found and missed (F1): pass -> pass. Moodfish saw a forced mate on 442 moves; its find roll failed on 27.6% (expected 30.3%) and the judge confirmed a lost mate on 87 (19.7%). Deliberate misses 74, through blunders 2.
- Games within a session go together: fail -> warn **(changed)**. 200 games in 31 sessions. In play (per-game loss adjusted for opponent and colour), neighbouring games in a session have r = +0.10 (95% interval -0.05 to +0.25) over 169 pairs (target above 0.2).
- Separate sessions are independent: na -> na. Undecided: more sittings needed. In play, last game of one session vs first game of the next: r = +0.12 (95% interval -0.25 to +0.46); consecutive sessions' average loss: r = -0.08 (95% interval -0.43 to +0.29); 30 pairs.
- No pattern from game to game (blunder timing, openings): pass -> pass. From one game to the next: whether a game has a blunder: r = +0.07 over 199 pairs; the move of the first blunder: r = -0.02 over 149 pairs; the first move as White: N/A (never changes). Target: within +/-0.1.
- Mate test (F1): fail -> pass **(changed)**. mate-in-2: 71.6% found over 800 trials; mate-in-3: 68.5% found over 800 trials (setting 70%, with Maia); problems: 0.
- Repertoire consistency (A11): pass -> pass. As White the first move was c2c4 in 100 games. In 251 different early positions where Moodfish played from memory, each always got the same move. 776 moves were in the repertoire; 31 of them (4.0%) were memory slips (setting 5%).
- Regime change at the end of the repertoire (A11): pass -> pass. In the repertoire moves lost 8 cp on average, out of it 74 cp (p < 0.0001); they took 3.7 s against 11.0 s (p < 0.0001).
- Clock conservation (A11): pass -> pass. With a 10+0 clock Moodfish ended its games with 139 s on average (23% of its time). Region players in rapid-sd games end with 22% of their time budget on average (780 game sides), so the target is 20% to 25%. 0 games lost on time.
- Time trouble raises the blunder rate (A11, Q1): warn -> pass **(changed)**. In time trouble 13.2% of 1048 judged moves were blunders or slips, against 4.3% for an average move (3.1 times). 137 time-trouble slips were played (192 slip rolls fired, 58 of the slips after a roll carried over); they are counted apart from the per-game blunders, so the F3 checks don't include them.
- Long think, then a mediocre move (A11): pass -> pass. 258 long thinks (50 s on average against 9 s) lost 129 cp on average, other moves 62 cp.
- Every move comes from the considered set (A11): pass -> pass. 7746 normal moves and blunders: 0 outside their considered set, 0 with a set bigger than 3. 67 moves were fallbacks (nothing in the set was inside the limit; I3's fallbacks, which J2 keeps).
- Novelty (A11): pass -> pass. Novelty averaged 0.00 in the repertoire and 0.79 out of it; the limit was widened by 40 cp on 77% of moves out of it (correlation with novelty +0.90).
- Think times are log-normal (C18, C6): pass -> pass. Per game, the think times' skew is 3.1 (median over games) and the slowest move (99th percentile) takes 32.5 times the typical one.

### strong

Before: `20261204-163524-q2-strong-10-0`; after: `20261204-230947-qrev2-strong-10-0`

| Measure | First Q | Q revised |
|---|---|---|
| Strength, Maia's scale | 2377 (2295 to 2461) | 2347 (2264 to 2430) |
| Strength, Stockfish's scale | 1922 (1798 to 2020) | 1947 (1829 to 2044) |
| Per-game blunders | 37 | 38 |
| Games with a per-game blunder (F3) | 18.5% | 19.0% |
| Time-trouble moves that blunder or slip, vs an average move (Q1 aims at 1.8x) | 3.6x (1.4% vs 0.4%, 1519 moves) | 1.3x (0.5% vs 0.4%, 1305 moves) |
| Slips played (rolls fired; slips after a carry-over) | 22 (47; n/a) | 7 (10; 1) |
| Deliberate mate misses that let the opponent mate (F1) | 0 | 0 |
| Deliberate mate misses (turned down by the deeper check) | 4 (n/a) | 4 (0) |
| Mate misses blocked (the mate was played) | 0 | 1 |
| Loss per move, opening / middlegame / endgame (cp) | 37 / 62 / 29 | 35 / 61 / 30 |
| Ordinary big mistakes (150+ cp) | 7.5% | 7.7% |
| Clock left at the end | 16.9% | 16.9% |
| Average game length (plies) | 105 | 102 |
| Run time (min) | 9.5 | 9.3 |
| Verdict (pass / warn / fail / n.a.) | 22 / 3 / 0 / 3 | 20 / 4 / 1 / 3 |

Marks:

- Unit tests: na -> na. The unit tests were skipped for this run.
- Errors, crashes and timeouts: pass -> pass. No crashes, illegal moves, timeouts or error messages in 200 games.
- Estimated strength: pass -> pass. Moodfish plays at about 2347 (95% range 2264 to 2430) on Maia's human-rating scale. That is close to the 2300 the config aims for. On Stockfish's scale: about 1947 (95% range 1829 to 2044). Time odds: Moodfish had 0.25 s a move; Stockfish opponents had 0.1 s a move (a time-limited Stockfish can play weaker than its UCI_Elo label, which would flatter Moodfish); Maia opponents have no clock.
- Per-game blunder dice: pass -> pass. 158 of 200 games (79%) rolled "no blunders planned"; the config asks for 75%.
- Games with at least one blunder (F3): pass -> pass. 38 of 200 games (19%) had a blunder; the target is 25% (1 - clean_game_chance), so 162 (81%) were blunder-free.
- Blunders per blundering game (F3): pass -> pass. Every blundering game made between 1 and 1 blunders (1.00 on average).
- Where the blunders happen: pass -> pass. 0 of 38 blunders (0%) came in the endgame; 35 in the middlegame and 3 in the opening.
- Accuracy by phase (the endgame should be best): pass -> pass. Average loss per move: opening 35, middlegame 61, endgame 30 centipawns (100 = one pawn). The endgame is the most accurate phase, as intended.
- Ordinary mistakes (not planned blunders): pass -> pass. 7.7% of 8,881 ordinary moves (not planned blunders) lost 1.5 pawns or more, and 15.0% lost 0.5 to 1.5 pawns (judged at depth 12, and again at depth 20 when the quick judge saw 100 cp or more). Of the big ones, 23 came while tilted (tilt mistakes) and 664 did not.
- Maia as the human yardstick: pass -> pass. Maia 1900 loses 150+ cp on 10.4% of moves, Moodfish on 10.6%; Maia 2300 loses 150+ cp on 9.1% of moves, Moodfish on 9.4%; Maia 2500 loses 150+ cp on 7.0% of moves, Moodfish on 9.2%.
- Strength varies from game to game: warn -> warn. Across 200 games the correlation between a game's form roll and its average loss is -0.11 (good form should mean less loss, so strongly negative). Form has little visible effect on play.
- Tilt after a blunder: pass -> warn **(changed)**. While tilted, moves lost 61 cp on average versus 52 cp for normal moves in the same phases (+9), with the tilt veto widening at 0 cp (rating only). No clear effect yet.
- Opening book use: pass -> pass. 200 of 200 games used the book (805 book moves, 4.0 per game), and every one of them is in the book file.
- Variety between games: pass -> pass. 200 of 200 games were all different move-for-move; 51 different openings were played. Each game's form roll ranged from -280 to +216 Elo.
- Maia chooses the human-like moves: pass -> pass. Maia (maia3-23m) weighed 9,208 of 9,208 decisions.
- Forced mates: found and missed (F1): pass -> pass. Moodfish saw a forced mate on 282 moves; its find roll failed on 3.2% (expected 5.0%) and the judge confirmed a lost mate on 4 (1.4%). Deliberate misses 4, through blunders 0.
- Games within a session go together: warn -> fail **(changed)**. 200 games in 31 sessions. In play (per-game loss adjusted for opponent and colour), neighbouring games in a session have r = -0.01 (95% interval -0.16 to +0.14) over 169 pairs (target above 0.2).
- Separate sessions are independent: na -> na. Undecided: more sittings needed. In play, last game of one session vs first game of the next: r = +0.02 (95% interval -0.34 to +0.38); consecutive sessions' average loss: r = -0.08 (95% interval -0.43 to +0.29); 30 pairs.
- No pattern from game to game (blunder timing, openings): na -> na. From one game to the next: whether a game has a blunder: r = -0.04 over 199 pairs; the move of the first blunder: r = -0.12 over 37 pairs; the first move as White: N/A (never changes). Target: within +/-0.1. Anything above the target here is within chance for the number of pairs, so it cannot be settled yet.
- Mate test (F1): pass -> pass. mate-in-2: 95.0% found over 800 trials; mate-in-3: 94.0% found over 800 trials (setting 95%, with Maia); problems: 0.
- Repertoire consistency (A11): pass -> pass. As White the first move was c2c4 in 102 games. In 297 different early positions where Moodfish played from memory, each always got the same move. 836 moves were in the repertoire; 31 of them (3.7%) were memory slips (setting 5%).
- Regime change at the end of the repertoire (A11): pass -> pass. In the repertoire moves lost 8 cp on average, out of it 46 cp (p < 0.0001); they took 3.5 s against 10.7 s (p < 0.0001).
- Clock conservation (A11): warn -> warn. With a 10+0 clock Moodfish ended its games with 102 s on average (17% of its time). Region players in rapid-sd games end with 22% of their time budget on average (780 game sides), so the target is 20% to 25%. 0 games lost on time.
- Time trouble raises the blunder rate (A11, Q1): pass -> warn **(changed)**. In time trouble 0.5% of 1305 judged moves were blunders or slips, against 0.4% for an average move (1.3 times). 7 time-trouble slips were played (10 slip rolls fired, 1 of the slips after a roll carried over); they are counted apart from the per-game blunders, so the F3 checks don't include them.
- Long think, then a mediocre move (A11): pass -> pass. 303 long thinks (54 s on average against 9 s) lost 123 cp on average, other moves 43 cp.
- Every move comes from the considered set (A11): pass -> pass. 8890 normal moves and blunders: 0 outside their considered set, 0 with a set bigger than 3. 36 moves were fallbacks (nothing in the set was inside the limit; I3's fallbacks, which J2 keeps).
- Novelty (A11): pass -> pass. Novelty averaged 0.00 in the repertoire and 0.82 out of it; the limit was widened by 40 cp on 80% of moves out of it (correlation with novelty +0.92).
- Think times are log-normal (C18, C6): pass -> pass. Per game, the think times' skew is 3.4 (median over games) and the slowest move (99th percentile) takes 36.1 times the typical one.
