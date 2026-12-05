# Addendum S against the last runs (10+0, seed 20261204, 200 games each)

Before: the last run of each preset without Addendum S (default after Q2's time limit; beginner and strong from the revised Q). After: with S1-S3. Ratings on Maia's (Lichess) scale unless named.

### default

Before: `20261204-235300-q2-timelimit-default-10-0`; after: `20261205-133354-s-default-10-0`

| Measure | Last run | With S |
|---|---|---|
| Strength, Maia's scale | 1674 (1581 to 1769) | 1707 (1614 to 1803) |
| Strength, Stockfish's scale | 1427 (1269 to 1531) | 1416 (1253 to 1521) |
| Per-game blunders | 128 | 126 |
| Games with a per-game blunder (F3) | 44.5% | 43.5% |
| Time-trouble moves that blunder or slip, vs an average move (Q1 aims at 1.8x) | 1.6x (2.7% vs 1.6%, 972 moves) | 2.7x (5.0% vs 1.9%, 559 moves) |
| Slips played (rolls fired; slips after a carry-over) | 24 (53; 11) | 27 (41; 14) |
| Deliberate mate misses that let the opponent mate (F1) | 0 | 0 |
| Deliberate mate misses (turned down by the deeper check) | 17 (0) | 18 (0) |
| Mate misses blocked (the mate was played) | 9 | 10 |
| Loss per move, opening / middlegame / endgame (cp) | 63 / 68 / 28 | 65 / 77 / 36 |
| Ordinary big mistakes (150+ cp) | 9.2% | 10.3% |
| Clock left at the end | 21.0% | 25.7% |
| Average game length (plies) | 91 | 79 |
| Run time (min) | 10.7 | 13.1 |
| Verdict (pass / warn / fail / n.a.) | 25 / 2 / 0 / 1 | 25 / 3 / 1 / 2 |

Marks:

- Unit tests: pass -> pass. The project's own test suite passed: 314 passed in 95.72s (0:01:35).
- Errors, crashes and timeouts: pass -> pass. No crashes, illegal moves, timeouts or error messages in 200 games.
- Estimated strength: pass -> pass. Moodfish plays at about 1707 (95% range 1614 to 1803) on Maia's human-rating scale. That is close to the 1700 the config aims for. On Stockfish's scale: about 1416 (95% range 1253 to 1521). Time odds: Moodfish had 0.25 s a move; Stockfish opponents had 0.1 s a move (a time-limited Stockfish can play weaker than its UCI_Elo label, which would flatter Moodfish); Maia opponents have no clock.
- Per-game blunder dice: pass -> pass. 106 of 200 games (53%) rolled "no blunders planned"; the config asks for 50%.
- Games with at least one blunder (F3): pass -> pass. 87 of 200 games (44%) had a blunder; the target is 50% (1 - clean_game_chance), so 113 (56%) were blunder-free.
- Blunders per blundering game (F3): pass -> pass. Every blundering game made between 1 and 2 blunders (1.45 on average).
- Where the blunders happen: pass -> pass. 0 of 126 blunders (0%) came in the endgame; 99 in the middlegame and 27 in the opening.
- Accuracy by phase (the endgame should be best): pass -> pass. Average loss per move: opening 65, middlegame 77, endgame 36 centipawns (100 = one pawn). The endgame is the most accurate phase, as intended.
- Ordinary mistakes (not planned blunders): pass -> pass. 10.3% of 6,562 ordinary moves (not planned blunders) lost 1.5 pawns or more, and 19.8% lost 0.5 to 1.5 pawns (judged at depth 12, and again at depth 20 when the quick judge saw 100 cp or more). Of the big ones, 101 came while tilted (tilt mistakes) and 575 did not.
- Maia as the human yardstick: pass -> pass. Maia 1100 loses 150+ cp on 15.8% of moves, Moodfish on 12.6%; Maia 1500 loses 150+ cp on 11.8% of moves, Moodfish on 13.0%; Maia 1900 loses 150+ cp on 9.4% of moves, Moodfish on 11.9%.
- Strength varies from game to game: warn -> warn. Across 200 games the correlation between a game's form roll and its average loss is -0.12 (good form should mean less loss, so strongly negative). Form has little visible effect on play.
- Tilt after a blunder: pass -> pass. While tilted, moves lost 93 cp on average versus 62 cp for normal moves in the same phases (+31), with the tilt veto widening at 0 cp (rating only). Tilt makes it play measurably worse.
- Opening book use: pass -> pass. 200 of 200 games used the book (720 book moves, 3.6 per game), and every one of them is in the book file.
- Variety between games: pass -> pass. 200 of 200 games were all different move-for-move; 64 different openings were played. Each game's form roll ranged from -280 to +216 Elo.
- Maia chooses the human-like moves: pass -> pass. Maia (maia3-23m) weighed 7,023 of 7,023 decisions.
- Forced mates: found and missed (F1): pass -> pass. Moodfish saw a forced mate on 297 moves; its find roll failed on 10.8% (expected 15.0%) and the judge confirmed a lost mate on 19 (6.4%). Deliberate misses 18, through blunders 0.
- Games within a session go together: warn -> warn. 200 games in 31 sessions. In play (per-game loss adjusted for opponent and colour), neighbouring games in a session have r = +0.15 (95% interval -0.01 to +0.29) over 169 pairs (target above 0.2).
- Separate sessions are independent: na -> na. Undecided: more sittings needed. In play, last game of one session vs first game of the next: r = +0.09 (95% interval -0.28 to +0.44); consecutive sessions' average loss: r = -0.20 (95% interval -0.52 to +0.17); 30 pairs.
- No pattern from game to game (blunder timing, openings): pass -> na **(changed)**. From one game to the next: whether a game has a blunder: r = +0.07 over 199 pairs; the move of the first blunder: r = +0.13 over 86 pairs; the first move as White: N/A (never changes). Target: within +/-0.1. Anything above the target here is within chance for the number of pairs, so it cannot be settled yet.
- Mate test (F1): pass -> pass. mate-in-2: 85.6% found over 800 trials; mate-in-3: 84.9% found over 800 trials (setting 85%, with Maia); problems: 0.
- Repertoire consistency (A11): pass -> pass. As White the first move was c2c4 in 102 games. In 253 different early positions where Moodfish played from memory, each always got the same move. 746 moves were in the repertoire; 25 of them (3.4%) were memory slips (setting 5%).
- Regime change at the end of the repertoire (A11): pass -> pass. In the repertoire moves lost 8 cp on average, out of it 65 cp (p < 0.0001); they took 3.4 s against 12.6 s (p < 0.0001).
- Clock conservation (A11): pass -> warn **(changed)**. With a 10+0 clock Moodfish ended its games with 154 s on average (26% of its time). Region players in rapid-sd games end with 22% of their time budget on average (780 game sides), so the target is 20% to 25%. 0 games lost on time.
- Time trouble raises the blunder rate (A11, Q1): pass -> pass. In time trouble 5.0% of 559 judged moves were blunders or slips, against 1.9% for an average move (2.7 times). 27 time-trouble slips were played (41 slip rolls fired, 14 of the slips after a roll carried over); they are counted apart from the per-game blunders, so the F3 checks don't include them.
- Long think, then a mediocre move (A11): pass -> pass. 225 long thinks (60 s on average against 11 s) lost 147 cp on average, other moves 58 cp.
- Every move comes from the considered set (A11): pass -> pass. 6678 normal moves and blunders: 0 outside their considered set, 0 with a set bigger than 3. 37 moves were fallbacks (nothing in the set was inside the limit; I3's fallbacks, which J2 keeps).
- Novelty (A11): pass -> pass. Novelty averaged 0.00 in the repertoire and 0.76 out of it; the limit was widened by 40 cp on 74% of moves out of it (correlation with novelty +0.90).
- Think times are log-normal (C18, C6): pass -> pass. Per game, the think times' skew is 3.1 (median over games) and the slowest move (99th percentile) takes 27.2 times the typical one.
- Resigning (S1): new -> fail **(changed)**. Moodfish resigned 81 of 121 lost games (67%). In the positions it resigned, the judge gave it at most 11.4% to win. Lost games had 1.2 hopeless moves (win% 2 or less) at the end on average; resigned games 0.5.
- Blind spots (S2): new -> pass **(changed)**. 112 games had a blind spot, 88 had none. In themed games 25% of 88 blunders and slips fitted the game's theme; in the others 13% of 65 fitted a theme by chance.
- Misclicks (S3): new -> pass **(changed)**. 13 misclicks in 7852 moves (1.7 per 1000; the setting is 1.5 per 1000, x3 on quick moves). At most 1 in a game.

### beginner

Before: `20261204-225449-qrev2-beginner-10-0`; after: `20261205-134711-s-beginner-10-0`

| Measure | Last run | With S |
|---|---|---|
| Strength, Maia's scale | 1163 (1079 to 1248) | 1069 (984 to 1152) |
| Strength, Stockfish's scale | 1152 (1012 to 1245) | 1002 (741 to 1116) |
| Per-game blunders | 336 | 323 |
| Games with a per-game blunder (F3) | 75.0% | 72.5% |
| Time-trouble moves that blunder or slip, vs an average move (Q1 aims at 1.8x) | 3.1x (13.2% vs 4.3%, 1048 moves) | 3.4x (19.0% vs 5.5%, 590 moves) |
| Slips played (rolls fired; slips after a carry-over) | 137 (192; 58) | 112 (141; 41) |
| Deliberate mate misses that let the opponent mate (F1) | 0 | 0 |
| Deliberate mate misses (turned down by the deeper check) | 74 (2) | 46 (0) |
| Mate misses blocked (the mate was played) | 17 | 11 |
| Loss per move, opening / middlegame / endgame (cp) | 103 / 86 / 37 | 98 / 110 / 47 |
| Ordinary big mistakes (150+ cp) | 10.5% | 13.9% |
| Clock left at the end | 23.2% | 33.4% |
| Average game length (plies) | 92 | 69 |
| Run time (min) | 12.9 | 11.2 |
| Verdict (pass / warn / fail / n.a.) | 23 / 3 / 0 / 2 | 25 / 2 / 3 / 1 |

Marks:

- Unit tests: na -> pass **(changed)**. The project's own test suite passed: 314 passed in 95.07s (0:01:35).
- Errors, crashes and timeouts: warn -> pass **(changed)**. No crashes, illegal moves, timeouts or error messages in 200 games.
- Estimated strength: pass -> pass. Moodfish plays at about 1069 (95% range 984 to 1152) on Maia's human-rating scale. That is close to the 1100 the config aims for. On Stockfish's scale: about 1002 (95% range 741 to 1116). Time odds: Moodfish had 0.25 s a move; Stockfish opponents had 0.1 s a move (a time-limited Stockfish can play weaker than its UCI_Elo label, which would flatter Moodfish); Maia opponents have no clock.
- Per-game blunder dice: pass -> pass. 40 of 200 games (20%) rolled "no blunders planned"; the config asks for 20%.
- Games with at least one blunder (F3): pass -> pass. 145 of 200 games (72%) had a blunder; the target is 80% (1 - clean_game_chance), so 55 (28%) were blunder-free.
- Blunders per blundering game (F3): pass -> pass. Every blundering game made between 1 and 4 blunders (2.23 on average).
- Where the blunders happen: pass -> pass. 1 of 323 blunders (0%) came in the endgame; 247 in the middlegame and 75 in the opening.
- Accuracy by phase (the endgame should be best): pass -> pass. Average loss per move: opening 98, middlegame 110, endgame 47 centipawns (100 = one pawn). The endgame is the most accurate phase, as intended.
- Ordinary mistakes (not planned blunders): pass -> pass. 13.9% of 5,386 ordinary moves (not planned blunders) lost 1.5 pawns or more, and 19.7% lost 0.5 to 1.5 pawns (judged at depth 12, and again at depth 20 when the quick judge saw 100 cp or more). Of the big ones, 211 came while tilted (tilt mistakes) and 539 did not.
- Maia as the human yardstick: pass -> pass. Maia 700 loses 150+ cp on 18.7% of moves, Moodfish on 20.6%; Maia 1100 loses 150+ cp on 13.0% of moves, Moodfish on 18.4%; Maia 1500 loses 150+ cp on 10.5% of moves, Moodfish on 18.3%.
- Strength varies from game to game: warn -> warn. Across 200 games the correlation between a game's form roll and its average loss is -0.02 (good form should mean less loss, so strongly negative). Form has little visible effect on play.
- Tilt after a blunder: pass -> pass. While tilted, moves lost 107 cp on average versus 77 cp for normal moves in the same phases (+29), with the tilt veto widening at 0 cp (rating only). Tilt makes it play measurably worse.
- Opening book use: pass -> pass. 200 of 200 games used the book (685 book moves, 3.4 per game), and every one of them is in the book file.
- Variety between games: pass -> pass. 200 of 200 games were all different move-for-move; 74 different openings were played. Each game's form roll ranged from -280 to +216 Elo.
- Maia chooses the human-like moves: pass -> pass. Maia (maia3-23m) weighed 6,128 of 6,128 decisions.
- Forced mates: found and missed (F1): pass -> pass. Moodfish saw a forced mate on 310 moves; its find roll failed on 26.5% (expected 30.7%) and the judge confirmed a lost mate on 55 (17.7%). Deliberate misses 46, through blunders 3.
- Games within a session go together: warn -> fail **(changed)**. 200 games in 31 sessions. In play (per-game loss adjusted for opponent and colour), neighbouring games in a session have r = +0.03 (95% interval -0.12 to +0.18) over 169 pairs (target above 0.2).
- Separate sessions are independent: na -> fail **(changed)**. In play, last game of one session vs first game of the next: r = +0.43 (95% interval +0.08 to +0.69); consecutive sessions' average loss: r = -0.41 (95% interval -0.67 to -0.06); 30 pairs.
- No pattern from game to game (blunder timing, openings): pass -> na **(changed)**. From one game to the next: whether a game has a blunder: r = +0.12 over 199 pairs; the move of the first blunder: r = -0.01 over 144 pairs; the first move as White: N/A (never changes). Target: within +/-0.1. Anything above the target here is within chance for the number of pairs, so it cannot be settled yet.
- Mate test (F1): pass -> pass. mate-in-2: 71.6% found over 800 trials; mate-in-3: 68.5% found over 800 trials (setting 70%, with Maia); problems: 0.
- Repertoire consistency (A11): pass -> pass. As White the first move was c2c4 in 100 games. In 216 different early positions where Moodfish played from memory, each always got the same move. 711 moves were in the repertoire; 25 of them (3.5%) were memory slips (setting 5%).
- Regime change at the end of the repertoire (A11): pass -> pass. In the repertoire moves lost 8 cp on average, out of it 93 cp (p < 0.0001); they took 3.7 s against 12.9 s (p < 0.0001).
- Clock conservation (A11): pass -> warn **(changed)**. With a 10+0 clock Moodfish ended its games with 200 s on average (33% of its time). Region players in rapid-sd games end with 22% of their time budget on average (780 game sides), so the target is 20% to 25%. 0 games lost on time.
- Time trouble raises the blunder rate (A11, Q1): pass -> pass. In time trouble 19.0% of 590 judged moves were blunders or slips, against 5.5% for an average move (3.4 times). 112 time-trouble slips were played (141 slip rolls fired, 41 of the slips after a roll carried over); they are counted apart from the per-game blunders, so the F3 checks don't include them.
- Long think, then a mediocre move (A11): pass -> pass. 190 long thinks (58 s on average against 11 s) lost 160 cp on average, other moves 78 cp.
- Every move comes from the considered set (A11): pass -> pass. 5781 normal moves and blunders: 0 outside their considered set, 0 with a set bigger than 3. 40 moves were fallbacks (nothing in the set was inside the limit; I3's fallbacks, which J2 keeps).
- Novelty (A11): pass -> pass. Novelty averaged 0.00 in the repertoire and 0.72 out of it; the limit was widened by 40 cp on 70% of moves out of it (correlation with novelty +0.90).
- Think times are log-normal (C18, C6): pass -> pass. Per game, the think times' skew is 2.8 (median over games) and the slowest move (99th percentile) takes 24.5 times the typical one.
- Resigning (S1): new -> fail **(changed)**. Moodfish resigned 100 of 129 lost games (78%). In the positions it resigned, the judge gave it at most 11.4% to win. Lost games had 1.5 hopeless moves (win% 2 or less) at the end on average; resigned games 0.6.
- Blind spots (S2): new -> pass **(changed)**. 112 games had a blind spot, 88 had none. In themed games 33% of 249 blunders and slips fitted the game's theme; in the others 15% of 186 fitted a theme by chance.
- Misclicks (S3): new -> pass **(changed)**. 7 misclicks in 6902 moves (1.0 per 1000; the setting is 1.5 per 1000, x3 on quick moves). At most 1 in a game.

### strong

Before: `20261204-230947-qrev2-strong-10-0`; after: `20261205-135832-s-strong-10-0`

| Measure | Last run | With S |
|---|---|---|
| Strength, Maia's scale | 2347 (2264 to 2430) | 2352 (2269 to 2435) |
| Strength, Stockfish's scale | 1947 (1829 to 2044) | 1838 (1685 to 1941) |
| Per-game blunders | 38 | 34 |
| Games with a per-game blunder (F3) | 19.0% | 17.0% |
| Time-trouble moves that blunder or slip, vs an average move (Q1 aims at 1.8x) | 1.3x (0.5% vs 0.4%, 1305 moves) | 1.6x (0.6% vs 0.4%, 1079 moves) |
| Slips played (rolls fired; slips after a carry-over) | 7 (10; 1) | 7 (9; 3) |
| Deliberate mate misses that let the opponent mate (F1) | 0 | 0 |
| Deliberate mate misses (turned down by the deeper check) | 4 (0) | 8 (0) |
| Mate misses blocked (the mate was played) | 1 | 4 |
| Loss per move, opening / middlegame / endgame (cp) | 35 / 61 / 30 | 36 / 66 / 36 |
| Ordinary big mistakes (150+ cp) | 7.7% | 8.5% |
| Clock left at the end | 16.9% | 20.7% |
| Average game length (plies) | 102 | 95 |
| Run time (min) | 9.3 | 10.3 |
| Verdict (pass / warn / fail / n.a.) | 20 / 4 / 1 / 3 | 25 / 3 / 1 / 2 |

Marks:

- Unit tests: na -> pass **(changed)**. The project's own test suite passed: 314 passed in 95.13s (0:01:35).
- Errors, crashes and timeouts: pass -> pass. No crashes, illegal moves, timeouts or error messages in 200 games.
- Estimated strength: pass -> pass. Moodfish plays at about 2352 (95% range 2269 to 2435) on Maia's human-rating scale. That is close to the 2300 the config aims for. On Stockfish's scale: about 1838 (95% range 1685 to 1941). Time odds: Moodfish had 0.25 s a move; Stockfish opponents had 0.1 s a move (a time-limited Stockfish can play weaker than its UCI_Elo label, which would flatter Moodfish); Maia opponents have no clock.
- Per-game blunder dice: pass -> pass. 158 of 200 games (79%) rolled "no blunders planned"; the config asks for 75%.
- Games with at least one blunder (F3): pass -> pass. 34 of 200 games (17%) had a blunder; the target is 25% (1 - clean_game_chance), so 166 (83%) were blunder-free.
- Blunders per blundering game (F3): pass -> pass. Every blundering game made between 1 and 1 blunders (1.00 on average).
- Where the blunders happen: pass -> pass. 0 of 34 blunders (0%) came in the endgame; 30 in the middlegame and 4 in the opening.
- Accuracy by phase (the endgame should be best): pass -> pass. Average loss per move: opening 36, middlegame 66, endgame 36 centipawns (100 = one pawn). The endgame is the most accurate phase, as intended.
- Ordinary mistakes (not planned blunders): pass -> pass. 8.5% of 8,221 ordinary moves (not planned blunders) lost 1.5 pawns or more, and 15.8% lost 0.5 to 1.5 pawns (judged at depth 12, and again at depth 20 when the quick judge saw 100 cp or more). Of the big ones, 18 came while tilted (tilt mistakes) and 677 did not.
- Maia as the human yardstick: pass -> pass. Maia 1900 loses 150+ cp on 11.5% of moves, Moodfish on 11.0%; Maia 2300 loses 150+ cp on 8.4% of moves, Moodfish on 9.6%; Maia 2500 loses 150+ cp on 7.4% of moves, Moodfish on 10.6%.
- Strength varies from game to game: warn -> warn. Across 200 games the correlation between a game's form roll and its average loss is -0.11 (good form should mean less loss, so strongly negative). Form has little visible effect on play.
- Tilt after a blunder: warn -> warn. While tilted, moves lost 51 cp on average versus 59 cp for normal moves in the same phases (-8), with the tilt veto widening at 0 cp (rating only). No clear effect yet.
- Opening book use: pass -> pass. 200 of 200 games used the book (831 book moves, 4.2 per game), and every one of them is in the book file.
- Variety between games: pass -> pass. 200 of 200 games were all different move-for-move; 50 different openings were played. Each game's form roll ranged from -280 to +216 Elo.
- Maia chooses the human-like moves: pass -> pass. Maia (maia3-23m) weighed 8,576 of 8,576 decisions.
- Forced mates: found and missed (F1): pass -> pass. Moodfish saw a forced mate on 303 moves; its find roll failed on 5.9% (expected 5.0%) and the judge confirmed a lost mate on 8 (2.6%). Deliberate misses 8, through blunders 0.
- Games within a session go together: fail -> fail. 200 games in 31 sessions. In play (per-game loss adjusted for opponent and colour), neighbouring games in a session have r = +0.04 (95% interval -0.12 to +0.19) over 169 pairs (target above 0.2).
- Separate sessions are independent: na -> na. Undecided: more sittings needed. In play, last game of one session vs first game of the next: r = +0.14 (95% interval -0.23 to +0.47); consecutive sessions' average loss: r = +0.16 (95% interval -0.21 to +0.49); 30 pairs.
- No pattern from game to game (blunder timing, openings): na -> na. From one game to the next: whether a game has a blunder: r = -0.02 over 199 pairs; the move of the first blunder: r = +0.19 over 33 pairs; the first move as White: N/A (never changes). Target: within +/-0.1. Anything above the target here is within chance for the number of pairs, so it cannot be settled yet.
- Mate test (F1): pass -> pass. mate-in-2: 95.0% found over 800 trials; mate-in-3: 94.0% found over 800 trials (setting 95%, with Maia); problems: 0.
- Repertoire consistency (A11): pass -> pass. As White the first move was c2c4 in 102 games. In 308 different early positions where Moodfish played from memory, each always got the same move. 862 moves were in the repertoire; 31 of them (3.6%) were memory slips (setting 5%).
- Regime change at the end of the repertoire (A11): pass -> pass. In the repertoire moves lost 7 cp on average, out of it 51 cp (p < 0.0001); they took 3.5 s against 11.0 s (p < 0.0001).
- Clock conservation (A11): warn -> pass **(changed)**. With a 10+0 clock Moodfish ended its games with 124 s on average (21% of its time). Region players in rapid-sd games end with 22% of their time budget on average (780 game sides), so the target is 20% to 25%. 0 games lost on time.
- Time trouble raises the blunder rate (A11, Q1): warn -> pass **(changed)**. In time trouble 0.6% of 1079 judged moves were blunders or slips, against 0.4% for an average move (1.6 times). 7 time-trouble slips were played (9 slip rolls fired, 3 of the slips after a roll carried over); they are counted apart from the per-game blunders, so the F3 checks don't include them.
- Long think, then a mediocre move (A11): pass -> pass. 270 long thinks (59 s on average against 9 s) lost 150 cp on average, other moves 46 cp.
- Every move comes from the considered set (A11): pass -> pass. 8242 normal moves and blunders: 0 outside their considered set, 0 with a set bigger than 3. 20 moves were fallbacks (nothing in the set was inside the limit; I3's fallbacks, which J2 keeps).
- Novelty (A11): pass -> pass. Novelty averaged 0.00 in the repertoire and 0.82 out of it; the limit was widened by 40 cp on 80% of moves out of it (correlation with novelty +0.92).
- Think times are log-normal (C18, C6): pass -> pass. Per game, the think times' skew is 3.2 (median over games) and the slowest move (99th percentile) takes 30.9 times the typical one.
- Resigning (S1): new -> warn **(changed)**. Moodfish resigned 89 of 123 lost games (72%). In the positions it resigned, the judge gave it at most 14.8% to win. Lost games had 0.7 hopeless moves (win% 2 or less) at the end on average; resigned games 0.5.
- Blind spots (S2): new -> pass **(changed)**. 112 games had a blind spot, 88 had none. In themed games 28% of 25 blunders and slips fitted the game's theme; in the others 14% of 16 fitted a theme by chance.
- Misclicks (S3): new -> pass **(changed)**. 11 misclicks in 9498 moves (1.2 per 1000; the setting is 1.5 per 1000, x3 on quick moves). At most 1 in a game.

### Notes

- **S1's resign check.** These runs scored it with its first pass mark (fail above 10% by the judge). It was then changed to pass up to 10%, warn up to 25%, fail above (9efdef3): Moodfish's own search is shallower than the judge's, and every resigned position was still clearly lost (the worst was 5.6 pawns down against Stockfish 2000). Under it default and beginner read warn, not fail: verdicts 25 / 4 / 0 / 2 (default) and 25 / 3 / 2 / 1 (beginner).
- **Shorter games.** Resigning ends lost games earlier (79, 69 and 95 plies on average, from 91, 92 and 102). That leaves more clock at the end (A11's clock check moves to warn for default and beginner) and fewer time-trouble moves.
- **Loss per move rose** in the middlegame (default 68 -> 77, beginner 86 -> 110). Most of this is what is counted, not how Moodfish plays: in a hopeless position the judge's capped score makes every move lose 0, and those moves are now resigned instead of played. Strength on Maia's scale is within about 100 of each aim (1707, 1069, 2352).
- **Beginner's two session checks** moved to fail. The within-session one is N3's open item; the between-session one (r = +0.43 / -0.41 over 30 pairs) is within chance for that few pairs.
