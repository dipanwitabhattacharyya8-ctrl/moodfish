# Addendum Q: each preset's 10+0 report against today's milestone 3.5 run (4 Dec 2026)

Seed 20261204, 200 games, the presets' usual opponents, 12 games at a time (the 3.5 runs used 8). In the tables 'Before 3.5' means the 3.5 run and 'After 3.5' the run with Addendum Q's fixes. Strength is on Maia's scale (J4).

### default

Before: `20261204-141216-m35-default-10-0`; after: `20261204-161204-q2-default-10-0`

| Measure | Milestone 3.5 | With Addendum Q |
|---|---|---|
| Strength, Maia's scale | 1654 (1562 to 1749) | 1660 (1568 to 1756) |
| Strength, Stockfish's scale | 1458 (1314 to 1560) | 1392 (1216 to 1500) |
| Blunders | 128 | 130 |
| Loss per move, opening / middlegame / endgame (cp) | 62 / 72 / 28 | 65 / 71 / 26 |
| Ordinary big mistakes (150+ cp) | 9.0% | 8.8% |
| Book moves per game | 3.5 | 3.5 |
| Different openings | 63 | 63 |
| Unique games | 200 | 200 |
| Games with no blunder | 110 | 110 |
| Average game length (plies) | 93 | 92 |
| Verdict (pass / warn / fail / n.a.) | 23 / 2 / 2 / 1 | 21 / 3 / 2 / 2 |

Marks:

- Unit tests: pass -> pass. The project's own test suite passed: 206 passed in 90.62s (0:01:30).
- Errors, crashes and timeouts: pass -> pass. No crashes, illegal moves, timeouts or error messages in 200 games.
- Estimated strength: pass -> pass. Moodfish plays at about 1660 (95% range 1568 to 1756) on Maia's human-rating scale. That is close to the 1700 the config aims for. On Stockfish's scale: about 1392 (95% range 1216 to 1500). Time odds: Moodfish had 0.25 s a move; Stockfish opponents had 0.1 s a move (a time-limited Stockfish can play weaker than its UCI_Elo label, which would flatter Moodfish); Maia opponents have no clock.
- Per-game blunder dice: pass -> pass. 106 of 200 games (53%) rolled "no blunders planned"; the config asks for 50%.
- Games with at least one blunder (F3): pass -> pass. 90 of 200 games (45%) had a blunder; the target is 50% (1 - clean_game_chance), so 110 (55%) were blunder-free.
- Blunders per blundering game (F3): pass -> pass. Every blundering game made between 1 and 2 blunders (1.44 on average).
- Where the blunders happen: pass -> pass. 0 of 130 blunders (0%) came in the endgame; 101 in the middlegame and 29 in the opening.
- Accuracy by phase (the endgame should be best): pass -> pass. Average loss per move: opening 65, middlegame 71, endgame 26 centipawns (100 = one pawn). The endgame is the most accurate phase, as intended.
- Ordinary mistakes (not planned blunders): pass -> pass. 8.8% of 7,844 ordinary moves (not planned blunders) lost 1.5 pawns or more, and 17.5% lost 0.5 to 1.5 pawns (judged at depth 12, and again at depth 20 when the quick judge saw 100 cp or more). Of the big ones, 85 came while tilted (tilt mistakes) and 609 did not.
- Maia as the human yardstick: pass -> pass. Maia 1100 loses 150+ cp on 15.2% of moves, Moodfish on 13.0%; Maia 1500 loses 150+ cp on 10.3% of moves, Moodfish on 10.9%; Maia 1900 loses 150+ cp on 9.4% of moves, Moodfish on 10.8%.
- Strength varies from game to game: warn -> warn. Across 200 games the correlation between a game's form roll and its average loss is -0.06 (good form should mean less loss, so strongly negative). Form has little visible effect on play.
- Tilt after a blunder: pass -> pass. While tilted, moves lost 83 cp on average versus 58 cp for normal moves in the same phases (+25), with the tilt veto widening at 0 cp (rating only). Tilt makes it play measurably worse.
- Opening book use: pass -> pass. 200 of 200 games used the book (710 book moves, 3.5 per game), and every one of them is in the book file.
- Variety between games: pass -> pass. 200 of 200 games were all different move-for-move; 63 different openings were played. Each game's form roll ranged from -280 to +216 Elo.
- Maia chooses the human-like moves: pass -> pass. Maia (maia3-23m) weighed 8,269 of 8,269 decisions.
- Forced mates: found and missed (F1): fail -> fail. 1 deliberate misses let the opponent force mate, which must never happen.
- Games within a session go together: fail -> fail. 200 games in 31 sessions. In play (per-game loss adjusted for opponent and colour), neighbouring games in a session have r = -0.00 (95% interval -0.15 to +0.15) over 169 pairs (target above 0.2).
- Separate sessions are independent: na -> na. Undecided: more sittings needed. In play, last game of one session vs first game of the next: r = -0.03 (95% interval -0.38 to +0.34); consecutive sessions' average loss: r = -0.16 (95% interval -0.49 to +0.21); 30 pairs.
- No pattern from game to game (blunder timing, openings): pass -> na **(changed)**. From one game to the next: whether a game has a blunder: r = +0.06 over 199 pairs; the move of the first blunder: r = +0.19 over 89 pairs; the first move as White: N/A (never changes). Target: within +/-0.1. Anything above the target here is within chance for the number of pairs, so it cannot be settled yet.
- Mate test (F1): pass -> pass. mate-in-2: 85.6% found over 800 trials; mate-in-3: 84.9% found over 800 trials (setting 85%, with Maia); problems: 0.
- Repertoire consistency (A11): pass -> pass. As White the first move was c2c4 in 102 games. In 241 different early positions where Moodfish played from memory, each always got the same move. 734 moves were in the repertoire; 24 of them (3.3%) were memory slips (setting 5%).
- Regime change at the end of the repertoire (A11): pass -> pass. In the repertoire moves lost 8 cp on average, out of it 57 cp (p < 0.0001); they took 3.5 s against 11.5 s (p < 0.0001).
- Clock conservation (A11): pass -> warn **(changed)**. With a 10+0 clock Moodfish ended its games with 119 s on average (20% of its time). Region players in rapid-sd games end with 22% of their time budget on average (780 game sides), so the target is 20% to 25%. 0 games lost on time.
- Time trouble raises the blunder rate (A11, Q1): warn -> warn. In time trouble 2.2% of 1042 judged moves were blunders or slips, against 1.6% for an average move (1.4 times). 22 time-trouble slips were played (108 slip rolls fired); they are counted apart from the per-game blunders, so the F3 checks don't include them.
- Long think, then a mediocre move (A11): pass -> pass. 269 long thinks (55 s on average against 10 s) lost 126 cp on average, other moves 51 cp.
- Every move comes from the considered set (A11): pass -> pass. 7924 normal moves and blunders: 0 outside their considered set, 0 with a set bigger than 3. 72 moves were fallbacks (nothing in the set was inside the limit; I3's fallbacks, which J2 keeps).
- Novelty (A11): pass -> pass. Novelty averaged 0.00 in the repertoire and 0.79 out of it; the limit was widened by 40 cp on 77% of moves out of it (correlation with novelty +0.91).
- Think times are log-normal (C18, C6): pass -> pass. Per game, the think times' skew is 3.3 (median over games) and the slowest move (99th percentile) takes 31.2 times the typical one.

### beginner

Before: `20261204-143025-m35-beginner-10-0`; after: `20261204-162351-q2-beginner-10-0`

| Measure | Milestone 3.5 | With Addendum Q |
|---|---|---|
| Strength, Maia's scale | 1079 (995 to 1163) | 1079 (995 to 1163) |
| Strength, Stockfish's scale | 1071 (884 to 1174) | 1143 (999 to 1237) |
| Blunders | 329 | 326 |
| Loss per move, opening / middlegame / endgame (cp) | 104 / 94 / 29 | 97 / 89 / 27 |
| Ordinary big mistakes (150+ cp) | 11.3% | 10.7% |
| Book moves per game | 3.6 | 3.5 |
| Different openings | 72 | 70 |
| Unique games | 200 | 200 |
| Games with no blunder | 53 | 52 |
| Average game length (plies) | 92 | 92 |
| Verdict (pass / warn / fail / n.a.) | 22 / 2 / 2 / 2 | 22 / 2 / 2 / 2 |

Marks:

- Unit tests: na -> na. The unit tests were skipped for this run.
- Errors, crashes and timeouts: pass -> pass. No crashes, illegal moves, timeouts or error messages in 200 games.
- Estimated strength: pass -> pass. Moodfish plays at about 1079 (95% range 995 to 1163) on Maia's human-rating scale. That is close to the 1100 the config aims for. On Stockfish's scale: about 1143 (95% range 999 to 1237). Time odds: Moodfish had 0.25 s a move; Stockfish opponents had 0.1 s a move (a time-limited Stockfish can play weaker than its UCI_Elo label, which would flatter Moodfish); Maia opponents have no clock.
- Per-game blunder dice: pass -> pass. 40 of 200 games (20%) rolled "no blunders planned"; the config asks for 20%.
- Games with at least one blunder (F3): pass -> pass. 148 of 200 games (74%) had a blunder; the target is 80% (1 - clean_game_chance), so 52 (26%) were blunder-free.
- Blunders per blundering game (F3): pass -> pass. Every blundering game made between 1 and 4 blunders (2.20 on average).
- Where the blunders happen: pass -> pass. 1 of 326 blunders (0%) came in the endgame; 253 in the middlegame and 72 in the opening.
- Accuracy by phase (the endgame should be best): pass -> pass. Average loss per move: opening 97, middlegame 89, endgame 27 centipawns (100 = one pawn). The endgame is the most accurate phase, as intended.
- Ordinary mistakes (not planned blunders): pass -> pass. 10.7% of 7,403 ordinary moves (not planned blunders) lost 1.5 pawns or more, and 15.5% lost 0.5 to 1.5 pawns (judged at depth 12, and again at depth 20 when the quick judge saw 100 cp or more). Of the big ones, 218 came while tilted (tilt mistakes) and 576 did not.
- Maia as the human yardstick: pass -> pass. Maia 700 loses 150+ cp on 16.1% of moves, Moodfish on 18.2%; Maia 1100 loses 150+ cp on 12.3% of moves, Moodfish on 15.2%; Maia 1500 loses 150+ cp on 8.4% of moves, Moodfish on 13.9%.
- Strength varies from game to game: warn -> warn. Across 200 games the correlation between a game's form roll and its average loss is +0.06 (good form should mean less loss, so strongly negative). Form has little visible effect on play.
- Tilt after a blunder: pass -> pass. While tilted, moves lost 99 cp on average versus 62 cp for normal moves in the same phases (+36), with the tilt veto widening at 0 cp (rating only). Tilt makes it play measurably worse.
- Opening book use: pass -> pass. 200 of 200 games used the book (701 book moves, 3.5 per game), and every one of them is in the book file.
- Variety between games: pass -> pass. 200 of 200 games were all different move-for-move; 70 different openings were played. Each game's form roll ranged from -280 to +216 Elo.
- Maia chooses the human-like moves: pass -> pass. Maia (maia3-23m) weighed 8,215 of 8,215 decisions.
- Forced mates: found and missed (F1): pass -> pass. Moodfish saw a forced mate on 437 moves; its find roll failed on 29.1% (expected 30.5%) and the judge confirmed a lost mate on 85 (19.5%). Deliberate misses 78, through blunders 3.
- Games within a session go together: fail -> fail. 200 games in 31 sessions. In play (per-game loss adjusted for opponent and colour), neighbouring games in a session have r = +0.04 (95% interval -0.12 to +0.19) over 169 pairs (target above 0.2).
- Separate sessions are independent: na -> na. Undecided: more sittings needed. In play, last game of one session vs first game of the next: r = +0.26 (95% interval -0.12 to +0.56); consecutive sessions' average loss: r = -0.13 (95% interval -0.47 to +0.24); 30 pairs.
- No pattern from game to game (blunder timing, openings): pass -> pass. From one game to the next: whether a game has a blunder: r = +0.06 over 199 pairs; the move of the first blunder: r = +0.05 over 147 pairs; the first move as White: N/A (never changes). Target: within +/-0.1.
- Mate test (F1): fail -> fail. mate-in-2: 71.6% found over 800 trials; mate-in-3: 80.2% found over 800 trials (setting 70%, with Maia); problems: 0.
- Repertoire consistency (A11): pass -> pass. As White the first move was c2c4 in 100 games. In 228 different early positions where Moodfish played from memory, each always got the same move. 729 moves were in the repertoire; 28 of them (3.8%) were memory slips (setting 5%).
- Regime change at the end of the repertoire (A11): pass -> pass. In the repertoire moves lost 8 cp on average, out of it 71 cp (p < 0.0001); they took 3.6 s against 11.1 s (p < 0.0001).
- Clock conservation (A11): pass -> pass. With a 10+0 clock Moodfish ended its games with 140 s on average (23% of its time). Region players in rapid-sd games end with 22% of their time budget on average (780 game sides), so the target is 20% to 25%. 0 games lost on time.
- Time trouble raises the blunder rate (A11, Q1): warn -> warn. In time trouble 4.9% of 1174 judged moves were blunders or slips, against 4.2% for an average move (1.2 times). 57 time-trouble slips were played (276 slip rolls fired); they are counted apart from the per-game blunders, so the F3 checks don't include them.
- Long think, then a mediocre move (A11): pass -> pass. 246 long thinks (52 s on average against 9 s) lost 136 cp on average, other moves 60 cp.
- Every move comes from the considered set (A11): pass -> pass. 7680 normal moves and blunders: 0 outside their considered set, 0 with a set bigger than 3. 106 moves were fallbacks (nothing in the set was inside the limit; I3's fallbacks, which J2 keeps).
- Novelty (A11): pass -> pass. Novelty averaged 0.00 in the repertoire and 0.80 out of it; the limit was widened by 40 cp on 78% of moves out of it (correlation with novelty +0.91).
- Think times are log-normal (C18, C6): pass -> pass. Per game, the think times' skew is 3.3 (median over games) and the slowest move (99th percentile) takes 34.7 times the typical one.

### strong

Before: `20261204-145018-m35-strong-10-0`; after: `20261204-163524-q2-strong-10-0`

| Measure | Milestone 3.5 | With Addendum Q |
|---|---|---|
| Strength, Maia's scale | 2377 (2295 to 2461) | 2377 (2295 to 2461) |
| Strength, Stockfish's scale | 1887 (1753 to 1986) | 1922 (1798 to 2020) |
| Blunders | 31 | 37 |
| Loss per move, opening / middlegame / endgame (cp) | 39 / 61 / 28 | 37 / 62 / 29 |
| Ordinary big mistakes (150+ cp) | 7.4% | 7.5% |
| Book moves per game | 4.0 | 4.2 |
| Different openings | 56 | 61 |
| Unique games | 200 | 200 |
| Games with no blunder | 169 | 163 |
| Average game length (plies) | 107 | 105 |
| Verdict (pass / warn / fail / n.a.) | 21 / 4 / 1 / 2 | 22 / 3 / 0 / 3 |

Marks:

- Unit tests: na -> na. The unit tests were skipped for this run.
- Errors, crashes and timeouts: pass -> pass. No crashes, illegal moves, timeouts or error messages in 200 games.
- Estimated strength: pass -> pass. Moodfish plays at about 2377 (95% range 2295 to 2461) on Maia's human-rating scale. That is close to the 2300 the config aims for. On Stockfish's scale: about 1922 (95% range 1798 to 2020). Time odds: Moodfish had 0.25 s a move; Stockfish opponents had 0.1 s a move (a time-limited Stockfish can play weaker than its UCI_Elo label, which would flatter Moodfish); Maia opponents have no clock.
- Per-game blunder dice: pass -> pass. 158 of 200 games (79%) rolled "no blunders planned"; the config asks for 75%.
- Games with at least one blunder (F3): pass -> pass. 37 of 200 games (18%) had a blunder; the target is 25% (1 - clean_game_chance), so 163 (82%) were blunder-free.
- Blunders per blundering game (F3): pass -> pass. Every blundering game made between 1 and 1 blunders (1.00 on average).
- Where the blunders happen: pass -> pass. 0 of 37 blunders (0%) came in the endgame; 31 in the middlegame and 6 in the opening.
- Accuracy by phase (the endgame should be best): pass -> pass. Average loss per move: opening 37, middlegame 62, endgame 29 centipawns (100 = one pawn). The endgame is the most accurate phase, as intended.
- Ordinary mistakes (not planned blunders): pass -> pass. 7.5% of 9,082 ordinary moves (not planned blunders) lost 1.5 pawns or more, and 15.3% lost 0.5 to 1.5 pawns (judged at depth 12, and again at depth 20 when the quick judge saw 100 cp or more). Of the big ones, 27 came while tilted (tilt mistakes) and 658 did not.
- Maia as the human yardstick: pass -> pass. Maia 1900 loses 150+ cp on 10.6% of moves, Moodfish on 10.8%; Maia 2300 loses 150+ cp on 8.7% of moves, Moodfish on 9.2%; Maia 2500 loses 150+ cp on 6.8% of moves, Moodfish on 8.6%.
- Strength varies from game to game: warn -> warn. Across 200 games the correlation between a game's form roll and its average loss is -0.13 (good form should mean less loss, so strongly negative). Form has little visible effect on play.
- Tilt after a blunder: pass -> pass. While tilted, moves lost 62 cp on average versus 51 cp for normal moves in the same phases (+11), with the tilt veto widening at 0 cp (rating only). Tilt makes it play measurably worse.
- Opening book use: pass -> pass. 200 of 200 games used the book (835 book moves, 4.2 per game), and every one of them is in the book file.
- Variety between games: pass -> pass. 200 of 200 games were all different move-for-move; 61 different openings were played. Each game's form roll ranged from -280 to +216 Elo.
- Maia chooses the human-like moves: pass -> pass. Maia (maia3-23m) weighed 9,404 of 9,404 decisions.
- Forced mates: found and missed (F1): pass -> pass. Moodfish saw a forced mate on 264 moves; its find roll failed on 3.0% (expected 5.0%) and the judge confirmed a lost mate on 5 (1.9%). Deliberate misses 4, through blunders 0.
- Games within a session go together: fail -> warn **(changed)**. 200 games in 31 sessions. In play (per-game loss adjusted for opponent and colour), neighbouring games in a session have r = +0.07 (95% interval -0.08 to +0.22) over 169 pairs (target above 0.2).
- Separate sessions are independent: na -> na. Undecided: more sittings needed. In play, last game of one session vs first game of the next: r = +0.06 (95% interval -0.31 to +0.41); consecutive sessions' average loss: r = -0.13 (95% interval -0.47 to +0.24); 30 pairs.
- No pattern from game to game (blunder timing, openings): warn -> na **(changed)**. From one game to the next: whether a game has a blunder: r = -0.06 over 199 pairs; the move of the first blunder: r = -0.13 over 36 pairs; the first move as White: N/A (never changes). Target: within +/-0.1. Anything above the target here is within chance for the number of pairs, so it cannot be settled yet.
- Mate test (F1): pass -> pass. mate-in-2: 95.0% found over 800 trials; mate-in-3: 94.0% found over 800 trials (setting 95%, with Maia); problems: 0.
- Repertoire consistency (A11): pass -> pass. As White the first move was c2c4 in 102 games. In 309 different early positions where Moodfish played from memory, each always got the same move. 868 moves were in the repertoire; 33 of them (3.8%) were memory slips (setting 5%).
- Regime change at the end of the repertoire (A11): pass -> pass. In the repertoire moves lost 7 cp on average, out of it 47 cp (p < 0.0001); they took 3.4 s against 10.5 s (p < 0.0001).
- Clock conservation (A11): warn -> warn. With a 10+0 clock Moodfish ended its games with 101 s on average (17% of its time). Region players in rapid-sd games end with 22% of their time budget on average (780 game sides), so the target is 20% to 25%. 0 games lost on time.
- Time trouble raises the blunder rate (A11, Q1): warn -> pass **(changed)**. In time trouble 1.4% of 1519 judged moves were blunders or slips, against 0.4% for an average move (3.6 times). 22 time-trouble slips were played (47 slip rolls fired); they are counted apart from the per-game blunders, so the F3 checks don't include them.
- Long think, then a mediocre move (A11): pass -> pass. 298 long thinks (57 s on average against 9 s) lost 132 cp on average, other moves 43 cp.
- Every move comes from the considered set (A11): pass -> pass. 9087 normal moves and blunders: 0 outside their considered set, 0 with a set bigger than 3. 54 moves were fallbacks (nothing in the set was inside the limit; I3's fallbacks, which J2 keeps).
- Novelty (A11): pass -> pass. Novelty averaged 0.00 in the repertoire and 0.83 out of it; the limit was widened by 40 cp on 81% of moves out of it (correlation with novelty +0.92).
- Think times are log-normal (C18, C6): pass -> pass. Per game, the think times' skew is 3.4 (median over games) and the slowest move (99th percentile) takes 37.9 times the typical one.
