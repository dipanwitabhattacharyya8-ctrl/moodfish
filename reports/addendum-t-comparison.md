# Addendum T against the Addendum S runs (10+0, seed 20261204, 200 games each)

Before: the Addendum S runs. After: with T1-T5 (T4, Q2's check inside the move's think time, is the one that reaches play). Ratings on Maia's (Lichess) scale. A first set of T runs measured T4's budget against the 0.25 s search cap and nearly stopped all mate misses; they are kept as *-first-T4-budget and replaced by these.

### default

Before: `20261205-133354-s-default-10-0`; after: `20261205-151702-t-default-10-0`

| Measure | With S | With T |
|---|---|---|
| Strength, Maia's scale | 1707 (1614 to 1803) | 1720 (1627 to 1817) |
| Strength, Stockfish's scale | 1416 (1253 to 1521) | 1448 (1300 to 1550) |
| Per-game blunders | 126 | 132 |
| Games with a per-game blunder (F3) | 43.5% | 45.0% |
| Time-trouble moves that blunder or slip, vs an average move (Q1 aims at 1.8x) | 2.7x (5.0% vs 1.9%, 559 moves) | 3.1x (6.0% vs 1.9%, 648 moves) |
| Slips played (rolls fired; slips after a carry-over) | 27 (41; 14) | 38 (51; 14) |
| Deliberate mate misses that let the opponent mate (F1) | 0 | 0 |
| Deliberate mate misses (turned down by the deeper check) | 18 (0) | 21 (0) |
| Mate misses blocked (the mate was played) | 10 | 12 |
| Loss per move, opening / middlegame / endgame (cp) | 65 / 77 / 36 | 63 / 78 / 37 |
| Ordinary big mistakes (150+ cp) | 10.3% | 10.1% |
| Clock left at the end | 25.7% | 26.5% |
| Average game length (plies) | 79 | 79 |
| Run time (min) | 13.1 | 10.3 |
| Verdict (pass / warn / fail / n.a.) | 25 / 3 / 1 / 2 | 27 / 3 / 0 / 1 |

Marks:

- Unit tests: pass -> pass. The project's own test suite passed: 324 passed in 77.06s (0:01:17).
- Errors, crashes and timeouts: pass -> pass. No crashes, illegal moves, timeouts or error messages in 200 games.
- Estimated strength: pass -> pass. Moodfish plays at about 1720 (95% range 1627 to 1817) on Maia's human-rating scale. That is close to the 1700 the config aims for. On Stockfish's scale: about 1448 (95% range 1300 to 1550). Time odds: Moodfish had 0.25 s a move; Stockfish opponents had 0.1 s a move (a time-limited Stockfish can play weaker than its UCI_Elo label, which would flatter Moodfish); Maia opponents have no clock.
- Per-game blunder dice: pass -> pass. 106 of 200 games (53%) rolled "no blunders planned"; the config asks for 50%.
- Games with at least one blunder (F3): pass -> pass. 90 of 200 games (45%) had a blunder; the target is 50% (1 - clean_game_chance), so 110 (55%) were blunder-free.
- Blunders per blundering game (F3): pass -> pass. Every blundering game made between 1 and 2 blunders (1.47 on average).
- Where the blunders happen: pass -> pass. 0 of 132 blunders (0%) came in the endgame; 108 in the middlegame and 24 in the opening.
- Accuracy by phase (the endgame should be best): pass -> pass. Average loss per move: opening 63, middlegame 78, endgame 37 centipawns (100 = one pawn). The endgame is the most accurate phase, as intended.
- Ordinary mistakes (not planned blunders): pass -> pass. 10.1% of 6,598 ordinary moves (not planned blunders) lost 1.5 pawns or more, and 18.5% lost 0.5 to 1.5 pawns (judged at depth 12, and again at depth 20 when the quick judge saw 100 cp or more). Of the big ones, 98 came while tilted (tilt mistakes) and 567 did not.
- Maia as the human yardstick: pass -> pass. Maia 1100 loses 150+ cp on 15.6% of moves, Moodfish on 12.0%; Maia 1500 loses 150+ cp on 11.4% of moves, Moodfish on 11.8%; Maia 1900 loses 150+ cp on 9.9% of moves, Moodfish on 13.2%.
- Strength varies from game to game: warn -> warn. Across 200 games the correlation between a game's form roll and its average loss is -0.06 (good form should mean less loss, so strongly negative). Form has little visible effect on play.
- Tilt after a blunder: pass -> pass. While tilted, moves lost 79 cp on average versus 62 cp for normal moves in the same phases (+17), with the tilt veto widening at 0 cp (rating only). Tilt makes it play measurably worse.
- Opening book use: pass -> pass. 200 of 200 games used the book (682 book moves, 3.4 per game), and every one of them is in the book file.
- Variety between games: pass -> pass. 200 of 200 games were all different move-for-move; 65 different openings were played. Each game's form roll ranged from -280 to +216 Elo.
- Maia chooses the human-like moves: pass -> pass. Maia (maia3-23m) weighed 7,103 of 7,103 decisions.
- Forced mates: found and missed (F1): pass -> pass. Moodfish saw a forced mate on 328 moves; its find roll failed on 12.2% (expected 15.3%) and the judge confirmed a lost mate on 24 (7.3%). Deliberate misses 21, through blunders 1.
- Games within a session go together: warn -> warn. 200 games in 31 sessions. In play (per-game loss adjusted for opponent and colour), neighbouring games in a session have r = +0.08 (95% interval -0.07 to +0.23) over 169 pairs (target above 0.2).
- Separate sessions are independent: na -> na. Undecided: more sittings needed. In play, last game of one session vs first game of the next: r = +0.15 (95% interval -0.22 to +0.48); consecutive sessions' average loss: r = -0.01 (95% interval -0.37 to +0.35); 30 pairs.
- No pattern from game to game (blunder timing, openings): na -> pass **(changed)**. From one game to the next: whether a game has a blunder: r = +0.04 over 199 pairs; the move of the first blunder: r = -0.08 over 89 pairs; the first move as White: N/A (never changes). Target: within +/-0.1.
- Mate test (F1): pass -> pass. mate-in-2: 85.6% found over 800 trials; mate-in-3: 84.9% found over 800 trials (setting 85%, with Maia); problems: 0.
- Repertoire consistency (A11): pass -> pass. As White the first move was c2c4 in 102 games. In 236 different early positions where Moodfish played from memory, each always got the same move. 706 moves were in the repertoire; 23 of them (3.3%) were memory slips (setting 5%).
- Regime change at the end of the repertoire (A11): pass -> pass. In the repertoire moves lost 8 cp on average, out of it 65 cp (p < 0.0001); they took 3.4 s against 12.4 s (p < 0.0001).
- Clock conservation (A11): warn -> warn. With a 10+0 clock Moodfish ended its games with 159 s on average (26% of its time). Region players in rapid-sd games end with 22% of their time budget on average (780 game sides), so the target is 20% to 25%. 0 games lost on time.
- Time trouble raises the blunder rate (A11, Q1): pass -> pass. In time trouble 6.0% of 648 judged moves were blunders or slips, against 1.9% for an average move (3.1 times). 38 time-trouble slips were played (51 slip rolls fired, 14 of the slips after a roll carried over); they are counted apart from the per-game blunders, so the F3 checks don't include them.
- Long think, then a mediocre move (A11): pass -> pass. 233 long thinks (62 s on average against 11 s) lost 147 cp on average, other moves 57 cp.
- Every move comes from the considered set (A11): pass -> pass. 6740 normal moves and blunders: 0 outside their considered set, 0 with a set bigger than 3. 28 moves were fallbacks (nothing in the set was inside the limit; I3's fallbacks, which J2 keeps).
- Novelty (A11): pass -> pass. Novelty averaged 0.00 in the repertoire and 0.75 out of it; the limit was widened by 40 cp on 72% of moves out of it (correlation with novelty +0.90).
- Think times are log-normal (C18, C6): pass -> pass. Per game, the think times' skew is 3.1 (median over games) and the slowest move (99th percentile) takes 26.2 times the typical one.
- Resigning (S1): fail -> pass **(changed)**. Moodfish resigned 85 of 117 lost games (73%). In the positions it resigned, the judge gave it at most 9.1% to win. Lost games had 0.9 hopeless moves (win% 2 or less) at the end on average; resigned games 0.5.
- Blind spots (S2): pass -> pass. 112 games had a blind spot, 88 had none. In themed games 18% of 91 blunders and slips fitted the game's theme; in the others 17% of 79 fitted a theme by chance.
- Misclicks (S3): pass -> pass. 11 misclicks in 7881 moves (1.4 per 1000; the setting is 1.5 per 1000, x3 on quick moves). At most 1 in a game.

### beginner

Before: `20261205-134711-s-beginner-10-0`; after: `20261205-152728-t-beginner-10-0`

| Measure | With S | With T |
|---|---|---|
| Strength, Maia's scale | 1069 (984 to 1152) | 1116 (1032 to 1200) |
| Strength, Stockfish's scale | 1002 (741 to 1116) | 925 (432 to 1053) |
| Per-game blunders | 323 | 318 |
| Games with a per-game blunder (F3) | 72.5% | 74.5% |
| Time-trouble moves that blunder or slip, vs an average move (Q1 aims at 1.8x) | 3.4x (19.0% vs 5.5%, 590 moves) | 3.7x (20.6% vs 5.6%, 432 moves) |
| Slips played (rolls fired; slips after a carry-over) | 112 (141; 41) | 88 (111; 36) |
| Deliberate mate misses that let the opponent mate (F1) | 0 | 0 |
| Deliberate mate misses (turned down by the deeper check) | 46 (0) | 55 (0) |
| Mate misses blocked (the mate was played) | 11 | 18 |
| Loss per move, opening / middlegame / endgame (cp) | 98 / 110 / 47 | 98 / 104 / 48 |
| Ordinary big mistakes (150+ cp) | 13.9% | 14.0% |
| Clock left at the end | 33.4% | 34.0% |
| Average game length (plies) | 69 | 68 |
| Run time (min) | 11.2 | 10.7 |
| Verdict (pass / warn / fail / n.a.) | 25 / 2 / 3 / 1 | 25 / 3 / 2 / 1 |

Marks:

- Unit tests: pass -> pass. The project's own test suite passed: 324 passed in 94.40s (0:01:34).
- Errors, crashes and timeouts: pass -> pass. No crashes, illegal moves, timeouts or error messages in 200 games.
- Estimated strength: pass -> pass. Moodfish plays at about 1116 (95% range 1032 to 1200) on Maia's human-rating scale. That is close to the 1100 the config aims for. On Stockfish's scale: about 925 (95% range 432 to 1053). Time odds: Moodfish had 0.25 s a move; Stockfish opponents had 0.1 s a move (a time-limited Stockfish can play weaker than its UCI_Elo label, which would flatter Moodfish); Maia opponents have no clock.
- Per-game blunder dice: pass -> pass. 40 of 200 games (20%) rolled "no blunders planned"; the config asks for 20%.
- Games with at least one blunder (F3): pass -> pass. 149 of 200 games (74%) had a blunder; the target is 80% (1 - clean_game_chance), so 51 (26%) were blunder-free.
- Blunders per blundering game (F3): pass -> pass. Every blundering game made between 1 and 4 blunders (2.13 on average).
- Where the blunders happen: pass -> pass. 0 of 318 blunders (0%) came in the endgame; 243 in the middlegame and 75 in the opening.
- Accuracy by phase (the endgame should be best): pass -> pass. Average loss per move: opening 98, middlegame 104, endgame 48 centipawns (100 = one pawn). The endgame is the most accurate phase, as intended.
- Ordinary mistakes (not planned blunders): pass -> pass. 14.0% of 5,239 ordinary moves (not planned blunders) lost 1.5 pawns or more, and 18.3% lost 0.5 to 1.5 pawns (judged at depth 12, and again at depth 20 when the quick judge saw 100 cp or more). Of the big ones, 204 came while tilted (tilt mistakes) and 528 did not.
- Maia as the human yardstick: pass -> pass. Maia 700 loses 150+ cp on 17.2% of moves, Moodfish on 18.3%; Maia 1100 loses 150+ cp on 14.4% of moves, Moodfish on 20.2%; Maia 1500 loses 150+ cp on 10.4% of moves, Moodfish on 17.9%.
- Strength varies from game to game: warn -> warn. Across 200 games the correlation between a game's form roll and its average loss is +0.01 (good form should mean less loss, so strongly negative). Form has little visible effect on play.
- Tilt after a blunder: pass -> pass. While tilted, moves lost 108 cp on average versus 79 cp for normal moves in the same phases (+29), with the tilt veto widening at 0 cp (rating only). Tilt makes it play measurably worse.
- Opening book use: pass -> pass. 200 of 200 games used the book (723 book moves, 3.6 per game), and every one of them is in the book file.
- Variety between games: pass -> pass. 200 of 200 games were all different move-for-move; 67 different openings were played. Each game's form roll ranged from -280 to +216 Elo.
- Maia chooses the human-like moves: pass -> pass. Maia (maia3-23m) weighed 5,985 of 5,985 decisions.
- Forced mates: found and missed (F1): pass -> fail **(changed)**. Moodfish saw a forced mate on 360 moves; its find roll failed on 24.4% (expected 30.4%) and the judge confirmed a lost mate on 75 (20.8%). Deliberate misses 55, through blunders 2.
- Games within a session go together: fail -> fail. 200 games in 31 sessions. In play (per-game loss adjusted for opponent and colour), neighbouring games in a session have r = -0.00 (95% interval -0.15 to +0.15) over 169 pairs (target above 0.2).
- Separate sessions are independent: fail -> na **(changed)**. Undecided: more sittings needed. In play, last game of one session vs first game of the next: r = +0.21 (95% interval -0.16 to +0.53); consecutive sessions' average loss: r = -0.12 (95% interval -0.46 to +0.25); 30 pairs.
- No pattern from game to game (blunder timing, openings): na -> pass **(changed)**. From one game to the next: whether a game has a blunder: r = +0.02 over 199 pairs; the move of the first blunder: r = +0.06 over 148 pairs; the first move as White: N/A (never changes). Target: within +/-0.1.
- Mate test (F1): pass -> pass. mate-in-2: 71.6% found over 800 trials; mate-in-3: 68.5% found over 800 trials (setting 70%, with Maia); problems: 0.
- Repertoire consistency (A11): pass -> pass. As White the first move was c2c4 in 100 games. In 241 different early positions where Moodfish played from memory, each always got the same move. 750 moves were in the repertoire; 26 of them (3.5%) were memory slips (setting 5%).
- Regime change at the end of the repertoire (A11): pass -> pass. In the repertoire moves lost 9 cp on average, out of it 91 cp (p < 0.0001); they took 3.6 s against 13.2 s (p < 0.0001).
- Clock conservation (A11): warn -> warn. With a 10+0 clock Moodfish ended its games with 204 s on average (34% of its time). Region players in rapid-sd games end with 22% of their time budget on average (780 game sides), so the target is 20% to 25%. 0 games lost on time.
- Time trouble raises the blunder rate (A11, Q1): pass -> pass. In time trouble 20.6% of 432 judged moves were blunders or slips, against 5.6% for an average move (3.7 times). 88 time-trouble slips were played (111 slip rolls fired, 36 of the slips after a roll carried over); they are counted apart from the per-game blunders, so the F3 checks don't include them.
- Long think, then a mediocre move (A11): pass -> pass. 198 long thinks (64 s on average against 11 s) lost 147 cp on average, other moves 77 cp.
- Every move comes from the considered set (A11): pass -> pass. 5607 normal moves and blunders: 0 outside their considered set, 0 with a set bigger than 3. 38 moves were fallbacks (nothing in the set was inside the limit; I3's fallbacks, which J2 keeps).
- Novelty (A11): pass -> pass. Novelty averaged 0.00 in the repertoire and 0.74 out of it; the limit was widened by 40 cp on 71% of moves out of it (correlation with novelty +0.90).
- Think times are log-normal (C18, C6): pass -> pass. Per game, the think times' skew is 2.8 (median over games) and the slowest move (99th percentile) takes 23.1 times the typical one.
- Resigning (S1): fail -> warn **(changed)**. Moodfish resigned 95 of 126 lost games (75%). In the positions it resigned, the judge gave it at most 22.0% to win. Lost games had 1.3 hopeless moves (win% 2 or less) at the end on average; resigned games 0.6.
- Blind spots (S2): pass -> pass. 112 games had a blind spot, 88 had none. In themed games 35% of 234 blunders and slips fitted the game's theme; in the others 14% of 172 fitted a theme by chance.
- Misclicks (S3): pass -> pass. 4 misclicks in 6806 moves (0.6 per 1000; the setting is 1.5 per 1000, x3 on quick moves). At most 1 in a game.

### strong

Before: `20261205-135832-s-strong-10-0`; after: `20261205-153821-t-strong-10-0`

| Measure | With S | With T |
|---|---|---|
| Strength, Maia's scale | 2352 (2269 to 2435) | 2311 (2227 to 2393) |
| Strength, Stockfish's scale | 1838 (1685 to 1941) | 1887 (1753 to 1986) |
| Per-game blunders | 34 | 37 |
| Games with a per-game blunder (F3) | 17.0% | 18.5% |
| Time-trouble moves that blunder or slip, vs an average move (Q1 aims at 1.8x) | 1.6x (0.6% vs 0.4%, 1079 moves) | 0.9x (0.4% vs 0.5%, 980 moves) |
| Slips played (rolls fired; slips after a carry-over) | 7 (9; 3) | 4 (9; 2) |
| Deliberate mate misses that let the opponent mate (F1) | 0 | 0 |
| Deliberate mate misses (turned down by the deeper check) | 8 (0) | 5 (0) |
| Mate misses blocked (the mate was played) | 4 | 3 |
| Loss per move, opening / middlegame / endgame (cp) | 36 / 66 / 36 | 34 / 67 / 38 |
| Ordinary big mistakes (150+ cp) | 8.5% | 8.9% |
| Clock left at the end | 20.7% | 20.3% |
| Average game length (plies) | 95 | 93 |
| Run time (min) | 10.3 | 10.0 |
| Verdict (pass / warn / fail / n.a.) | 25 / 3 / 1 / 2 | 26 / 4 / 0 / 1 |

Marks:

- Unit tests: pass -> pass. The project's own test suite passed: 324 passed in 70.62s (0:01:10).
- Errors, crashes and timeouts: pass -> pass. No crashes, illegal moves, timeouts or error messages in 200 games.
- Estimated strength: pass -> pass. Moodfish plays at about 2311 (95% range 2227 to 2393) on Maia's human-rating scale. That is close to the 2300 the config aims for. On Stockfish's scale: about 1887 (95% range 1753 to 1986). Time odds: Moodfish had 0.25 s a move; Stockfish opponents had 0.1 s a move (a time-limited Stockfish can play weaker than its UCI_Elo label, which would flatter Moodfish); Maia opponents have no clock.
- Per-game blunder dice: pass -> pass. 158 of 200 games (79%) rolled "no blunders planned"; the config asks for 75%.
- Games with at least one blunder (F3): pass -> pass. 37 of 200 games (18%) had a blunder; the target is 25% (1 - clean_game_chance), so 163 (82%) were blunder-free.
- Blunders per blundering game (F3): pass -> pass. Every blundering game made between 1 and 1 blunders (1.00 on average).
- Where the blunders happen: pass -> pass. 0 of 37 blunders (0%) came in the endgame; 34 in the middlegame and 3 in the opening.
- Accuracy by phase (the endgame should be best): pass -> pass. Average loss per move: opening 34, middlegame 67, endgame 38 centipawns (100 = one pawn). The endgame is the most accurate phase, as intended.
- Ordinary mistakes (not planned blunders): pass -> pass. 8.9% of 8,042 ordinary moves (not planned blunders) lost 1.5 pawns or more, and 16.1% lost 0.5 to 1.5 pawns (judged at depth 12, and again at depth 20 when the quick judge saw 100 cp or more). Of the big ones, 31 came while tilted (tilt mistakes) and 682 did not.
- Maia as the human yardstick: pass -> pass. Maia 1900 loses 150+ cp on 11.4% of moves, Moodfish on 11.4%; Maia 2300 loses 150+ cp on 9.3% of moves, Moodfish on 10.3%; Maia 2500 loses 150+ cp on 8.0% of moves, Moodfish on 11.9%.
- Strength varies from game to game: warn -> warn. Across 200 games the correlation between a game's form roll and its average loss is -0.07 (good form should mean less loss, so strongly negative). Form has little visible effect on play.
- Tilt after a blunder: warn -> pass **(changed)**. While tilted, moves lost 73 cp on average versus 61 cp for normal moves in the same phases (+12), with the tilt veto widening at 0 cp (rating only). Tilt makes it play measurably worse.
- Opening book use: pass -> pass. 200 of 200 games used the book (839 book moves, 4.2 per game), and every one of them is in the book file.
- Variety between games: pass -> pass. 200 of 200 games were all different move-for-move; 59 different openings were played. Each game's form roll ranged from -280 to +216 Elo.
- Maia chooses the human-like moves: pass -> pass. Maia (maia3-23m) weighed 8,370 of 8,370 decisions.
- Forced mates: found and missed (F1): pass -> pass. Moodfish saw a forced mate on 273 moves; its find roll failed on 4.0% (expected 5.0%) and the judge confirmed a lost mate on 5 (1.8%). Deliberate misses 5, through blunders 0.
- Games within a session go together: fail -> warn **(changed)**. 200 games in 31 sessions. In play (per-game loss adjusted for opponent and colour), neighbouring games in a session have r = +0.12 (95% interval -0.03 to +0.27) over 169 pairs (target above 0.2).
- Separate sessions are independent: na -> na. Undecided: more sittings needed. In play, last game of one session vs first game of the next: r = -0.09 (95% interval -0.43 to +0.28); consecutive sessions' average loss: r = -0.11 (95% interval -0.45 to +0.26); 30 pairs.
- No pattern from game to game (blunder timing, openings): na -> pass **(changed)**. From one game to the next: whether a game has a blunder: r = -0.02 over 199 pairs; the move of the first blunder: r = -0.00 over 36 pairs; the first move as White: N/A (never changes). Target: within +/-0.1.
- Mate test (F1): pass -> pass. mate-in-2: 95.0% found over 800 trials; mate-in-3: 94.0% found over 800 trials (setting 95%, with Maia); problems: 0.
- Repertoire consistency (A11): pass -> pass. As White the first move was c2c4 in 102 games. In 299 different early positions where Moodfish played from memory, each always got the same move. 868 moves were in the repertoire; 29 of them (3.3%) were memory slips (setting 5%).
- Regime change at the end of the repertoire (A11): pass -> pass. In the repertoire moves lost 7 cp on average, out of it 52 cp (p < 0.0001); they took 3.4 s against 11.4 s (p < 0.0001).
- Clock conservation (A11): pass -> pass. With a 10+0 clock Moodfish ended its games with 122 s on average (20% of its time). Region players in rapid-sd games end with 22% of their time budget on average (780 game sides), so the target is 20% to 25%. 0 games lost on time.
- Time trouble raises the blunder rate (A11, Q1): pass -> warn **(changed)**. In time trouble 0.4% of 980 judged moves were blunders or slips, against 0.5% for an average move (0.9 times). 4 time-trouble slips were played (9 slip rolls fired, 2 of the slips after a roll carried over); they are counted apart from the per-game blunders, so the F3 checks don't include them.
- Long think, then a mediocre move (A11): pass -> pass. 289 long thinks (58 s on average against 10 s) lost 144 cp on average, other moves 47 cp.
- Every move comes from the considered set (A11): pass -> pass. 8066 normal moves and blunders: 0 outside their considered set, 0 with a set bigger than 3. 17 moves were fallbacks (nothing in the set was inside the limit; I3's fallbacks, which J2 keeps).
- Novelty (A11): pass -> pass. Novelty averaged 0.00 in the repertoire and 0.81 out of it; the limit was widened by 40 cp on 79% of moves out of it (correlation with novelty +0.91).
- Think times are log-normal (C18, C6): pass -> pass. Per game, the think times' skew is 3.2 (median over games) and the slowest move (99th percentile) takes 31.0 times the typical one.
- Resigning (S1): warn -> warn. Moodfish resigned 85 of 125 lost games (68%). In the positions it resigned, the judge gave it at most 16.7% to win. Lost games had 0.9 hopeless moves (win% 2 or less) at the end on average; resigned games 0.3.
- Blind spots (S2): pass -> pass. 112 games had a blind spot, 88 had none. In themed games 27% of 26 blunders and slips fitted the game's theme; in the others 12% of 15 fitted a theme by chance.
- Misclicks (S3): pass -> pass. 14 misclicks in 9325 moves (1.5 per 1000; the setting is 1.5 per 1000, x3 on quick moves). At most 1 in a game.

### Notes

- **Q2's check ran out of time** (`deep_check_timeout`, so the mate was played) on:
  - default 5 -> 7, beginner 8 -> 12, strong 1 -> 2;
  - the first T runs: 27, 48 and 9, which stopped nearly every miss.
  - With the budget taken from the move's think time on the clock, misses are back at their earlier level, and none let the opponent mate.
- **Beginner's F1 card reads fail.** The find roll failed on 24.4% of 360 mate positions, against 30.4% expected.
  - The roll is drawn before T4's check, so T4 can't change it.
  - The repeated-trials mate test passes (71.6% and 68.5% found against the 70% setting), and the S run passed with the same code for the roll. This looks like an unlucky run of the dice (about 2.5 standard deviations).
- **S1's resign check:** the S runs show the first pass mark (fail above 10%). The T runs use the corrected one (warn up to 25%). Part of the verdict change is that.
- **Strength** is within about 50 of each aim: 1720, 1116 and 2311 (aims 1700, 1100 and 2300).
- **Strong's time-trouble check** moved to warn (0.9x, on 4 slips over 980 moves): too few slips to say.
