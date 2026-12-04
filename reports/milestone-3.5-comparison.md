# Milestone 3.5: each preset's 10+0 report against its pre-3.5 run (4 Dec 2026)

Seed 20261204, 200 games, the presets' usual opponents. Default's 'before' is the 4 Dec dedupe run (same book); beginner's and strong's are the swap test's base-Maia runs of 3 Dec (the book before duplicate removal). Strength is on Maia's scale (J4).

### default

Before: `20261204-015919-dedupe-default-s20261204`; after: `20261204-141216-m35-default-10-0`

| Measure | Before 3.5 | After 3.5 (10+0) |
|---|---|---|
| Strength, Maia's scale | 1754 (1661 to 1852) | 1654 (1562 to 1749) |
| Strength, Stockfish's scale | 1547 (1429 to 1644) | 1458 (1314 to 1560) |
| Blunders | 121 | 128 |
| Loss per move, opening / middlegame / endgame (cp) | 61 / 73 / 31 | 62 / 72 / 28 |
| Ordinary big mistakes (150+ cp) | 9.8% | 9.0% |
| Book moves per game | 5.0 | 3.5 |
| Different openings | 127 | 63 |
| Unique games | 200 | 200 |
| Games with no blunder | 113 | 110 |
| Average game length (plies) | 92 | 93 |
| Verdict (pass / warn / fail / n.a.) | 16 / 2 / 0 / 2 | 23 / 2 / 2 / 1 |

Marks:

- Unit tests: pass -> pass. The project's own test suite passed: 201 passed in 86.12s (0:01:26).
- Errors, crashes and timeouts: pass -> pass. No crashes, illegal moves, timeouts or error messages in 200 games.
- Estimated strength: pass -> pass. Moodfish plays at about 1654 (95% range 1562 to 1749) on Maia's human-rating scale. That is close to the 1700 the config aims for. On Stockfish's scale: about 1458 (95% range 1314 to 1560). Time odds: Moodfish had 0.25 s a move; Stockfish opponents had 0.1 s a move (a time-limited Stockfish can play weaker than its UCI_Elo label, which would flatter Moodfish); Maia opponents have no clock.
- Per-game blunder dice: pass -> pass. 106 of 200 games (53%) rolled "no blunders planned"; the config asks for 50%.
- Games with at least one blunder (F3): pass -> pass. 90 of 200 games (45%) had a blunder; the target is 50% (1 - clean_game_chance), so 110 (55%) were blunder-free.
- Blunders per blundering game (F3): pass -> pass. Every blundering game made between 1 and 2 blunders (1.42 on average).
- Where the blunders happen: pass -> pass. 0 of 128 blunders (0%) came in the endgame; 101 in the middlegame and 27 in the opening.
- Accuracy by phase (the endgame should be best): pass -> pass. Average loss per move: opening 62, middlegame 72, endgame 28 centipawns (100 = one pawn). The endgame is the most accurate phase, as intended.
- Ordinary mistakes (not planned blunders): pass -> pass. 9.0% of 8,006 ordinary moves (not planned blunders) lost 1.5 pawns or more, and 17.4% lost 0.5 to 1.5 pawns (judged at depth 12, and again at depth 20 when the quick judge saw 100 cp or more). Of the big ones, 86 came while tilted (tilt mistakes) and 637 did not.
- Maia as the human yardstick: pass -> pass. Maia 1100 loses 150+ cp on 14.6% of moves, Moodfish on 13.1%; Maia 1500 loses 150+ cp on 10.4% of moves, Moodfish on 11.2%; Maia 1900 loses 150+ cp on 10.0% of moves, Moodfish on 11.5%.
- Strength varies from game to game: warn -> warn. Across 200 games the correlation between a game's form roll and its average loss is -0.02 (good form should mean less loss, so strongly negative). Form has little visible effect on play.
- Tilt after a blunder: pass -> pass. While tilted, moves lost 96 cp on average versus 62 cp for normal moves in the same phases (+34), with the tilt veto widening at 0 cp (rating only). Tilt makes it play measurably worse.
- Opening book use: pass -> pass. 200 of 200 games used the book (697 book moves, 3.5 per game), and every one of them is in the book file.
- Variety between games: pass -> pass. 200 of 200 games were all different move-for-move; 63 different openings were played. Each game's form roll ranged from -280 to +216 Elo.
- Maia chooses the human-like moves: pass -> pass. Maia (maia3-23m) weighed 8,381 of 8,381 decisions.
- Forced mates: found and missed (F1): pass -> fail **(changed)**. 2 deliberate misses let the opponent force mate, which must never happen.
- Games within a session go together: warn -> fail **(changed)**. 200 games in 31 sessions. In play (per-game loss adjusted for opponent and colour), neighbouring games in a session have r = +0.02 (95% interval -0.14 to +0.17) over 169 pairs (target above 0.2).
- Separate sessions are independent: na -> na. Undecided: more sittings needed. In play, last game of one session vs first game of the next: r = +0.01 (95% interval -0.36 to +0.37); consecutive sessions' average loss: r = +0.13 (95% interval -0.24 to +0.47); 30 pairs.
- No pattern from game to game (blunder timing, openings): na -> pass **(changed)**. From one game to the next: whether a game has a blunder: r = +0.06 over 199 pairs; the move of the first blunder: r = +0.06 over 89 pairs; the first move as White: N/A (never changes). Target: within +/-0.1.
- Mate test (F1): pass -> pass. mate-in-2: 85.6% found over 800 trials; mate-in-3: 84.9% found over 800 trials (setting 85%, with Maia); problems: 0.
- Repertoire consistency (A11): new -> pass **(changed)**. As White the first move was c2c4 in 102 games. In 247 different early positions where Moodfish played from memory, each always got the same move. 720 moves were in the repertoire; 23 of them (3.2%) were memory slips (setting 5%).
- Regime change at the end of the repertoire (A11): new -> pass **(changed)**. In the repertoire moves lost 8 cp on average, out of it 57 cp (p < 0.0001); they took 3.5 s against 11.2 s (p < 0.0001).
- Clock conservation (A11): new -> pass **(changed)**. With a 10+0 clock Moodfish ended its games with 122 s on average (20% of its time). Region players in rapid-sd games end with 22% of their time budget on average (780 game sides), so the target is 20% to 25%. 0 games lost on time.
- Time trouble raises the blunder rate (A11): new -> warn **(changed)**. In time trouble 0.0% of 1281 judged moves were blunders, against 1.9% otherwise.
- Long think, then a mediocre move (A11): new -> pass **(changed)**. 261 long thinks (56 s on average against 10 s) lost 130 cp on average, other moves 51 cp.
- Every move comes from the considered set (A11): new -> pass **(changed)**. 8064 normal moves and blunders: 0 outside their considered set, 0 with a set bigger than 3. 70 moves were fallbacks (nothing in the set was inside the limit; I3's fallbacks, which J2 keeps).
- Novelty (A11): new -> pass **(changed)**. Novelty averaged 0.00 in the repertoire and 0.80 out of it; the limit was widened by 40 cp on 78% of moves out of it (correlation with novelty +0.91).
- Think times are log-normal (C18, C6): new -> pass **(changed)**. Per game, the think times' skew is 3.3 (median over games) and the slowest move (99th percentile) takes 29.5 times the typical one.

### beginner

Before: `20261203-040349-swap-a-beginner-r1`; after: `20261204-143025-m35-beginner-10-0`

| Measure | Before 3.5 | After 3.5 (10+0) |
|---|---|---|
| Strength, Maia's scale | 1173 (1090 to 1258) | 1079 (995 to 1163) |
| Strength, Stockfish's scale | 1152 (1012 to 1245) | 1071 (884 to 1174) |
| Blunders | 318 | 329 |
| Loss per move, opening / middlegame / endgame (cp) | 110 / 83 / 30 | 104 / 94 / 29 |
| Ordinary big mistakes (150+ cp) | 11.2% | 11.3% |
| Book moves per game | 4.5 | 3.6 |
| Different openings | 115 | 72 |
| Unique games | 200 | 200 |
| Games with no blunder | 55 | 53 |
| Average game length (plies) | 90 | 92 |
| Verdict (pass / warn / fail / n.a.) | 14 / 1 / 2 / 3 | 22 / 2 / 2 / 2 |

Marks:

- Unit tests: na -> na. The unit tests were skipped for this run.
- Errors, crashes and timeouts: pass -> pass. No crashes, illegal moves, timeouts or error messages in 200 games.
- Estimated strength: pass -> pass. Moodfish plays at about 1079 (95% range 995 to 1163) on Maia's human-rating scale. That is close to the 1100 the config aims for. On Stockfish's scale: about 1071 (95% range 884 to 1174). Time odds: Moodfish had 0.25 s a move; Stockfish opponents had 0.1 s a move (a time-limited Stockfish can play weaker than its UCI_Elo label, which would flatter Moodfish); Maia opponents have no clock.
- Per-game blunder dice: pass -> pass. 40 of 200 games (20%) rolled "no blunders planned"; the config asks for 20%.
- Games with at least one blunder (F3): pass -> pass. 147 of 200 games (74%) had a blunder; the target is 80% (1 - clean_game_chance), so 53 (26%) were blunder-free.
- Blunders per blundering game (F3): pass -> pass. Every blundering game made between 1 and 4 blunders (2.24 on average).
- Where the blunders happen: pass -> pass. 0 of 329 blunders (0%) came in the endgame; 257 in the middlegame and 72 in the opening.
- Accuracy by phase (the endgame should be best): pass -> pass. Average loss per move: opening 104, middlegame 94, endgame 29 centipawns (100 = one pawn). The endgame is the most accurate phase, as intended.
- Ordinary mistakes (not planned blunders): pass -> pass. 11.3% of 7,526 ordinary moves (not planned blunders) lost 1.5 pawns or more, and 16.7% lost 0.5 to 1.5 pawns (judged at depth 12, and again at depth 20 when the quick judge saw 100 cp or more). Of the big ones, 195 came while tilted (tilt mistakes) and 657 did not.
- Maia as the human yardstick: pass -> pass. Maia 700 loses 150+ cp on 16.7% of moves, Moodfish on 17.8%; Maia 1100 loses 150+ cp on 12.6% of moves, Moodfish on 14.7%; Maia 1500 loses 150+ cp on 8.3% of moves, Moodfish on 13.6%.
- Strength varies from game to game: warn -> warn. Across 200 games the correlation between a game's form roll and its average loss is +0.00 (good form should mean less loss, so strongly negative). Form has little visible effect on play.
- Tilt after a blunder: pass -> pass. While tilted, moves lost 105 cp on average versus 77 cp for normal moves in the same phases (+28), with the tilt veto widening at 0 cp (rating only). Tilt makes it play measurably worse.
- Opening book use: pass -> pass. 200 of 200 games used the book (729 book moves, 3.6 per game), and every one of them is in the book file.
- Variety between games: pass -> pass. 200 of 200 games were all different move-for-move; 72 different openings were played. Each game's form roll ranged from -280 to +216 Elo.
- Maia chooses the human-like moves: pass -> pass. Maia (maia3-23m) weighed 8,178 of 8,178 decisions.
- Forced mates: found and missed (F1): pass -> pass. Moodfish saw a forced mate on 327 moves; its find roll failed on 28.4% (expected 30.9%) and the judge confirmed a lost mate on 68 (20.8%). Deliberate misses 64, through blunders 4.
- Games within a session go together: fail -> fail. 200 games in 31 sessions. In play (per-game loss adjusted for opponent and colour), neighbouring games in a session have r = -0.02 (95% interval -0.17 to +0.14) over 169 pairs (target above 0.2).
- Separate sessions are independent: na -> na. Undecided: more sittings needed. In play, last game of one session vs first game of the next: r = +0.21 (95% interval -0.16 to +0.53); consecutive sessions' average loss: r = -0.16 (95% interval -0.49 to +0.21); 30 pairs.
- No pattern from game to game (blunder timing, openings): na -> pass **(changed)**. From one game to the next: whether a game has a blunder: r = -0.00 over 199 pairs; the move of the first blunder: r = -0.00 over 146 pairs; the first move as White: N/A (never changes). Target: within +/-0.1.
- Mate test (F1): fail -> fail. mate-in-2: 71.6% found over 800 trials; mate-in-3: 80.2% found over 800 trials (setting 70%, with Maia); problems: 0.
- Repertoire consistency (A11): new -> pass **(changed)**. As White the first move was c2c4 in 100 games. In 239 different early positions where Moodfish played from memory, each always got the same move. 757 moves were in the repertoire; 28 of them (3.7%) were memory slips (setting 5%).
- Regime change at the end of the repertoire (A11): new -> pass **(changed)**. In the repertoire moves lost 8 cp on average, out of it 75 cp (p < 0.0001); they took 3.6 s against 11.0 s (p < 0.0001).
- Clock conservation (A11): new -> pass **(changed)**. With a 10+0 clock Moodfish ended its games with 144 s on average (24% of its time). Region players in rapid-sd games end with 22% of their time budget on average (780 game sides), so the target is 20% to 25%. 0 games lost on time.
- Time trouble raises the blunder rate (A11): new -> warn **(changed)**. In time trouble 0.0% of 963 judged moves were blunders, against 4.8% otherwise.
- Long think, then a mediocre move (A11): new -> pass **(changed)**. 243 long thinks (51 s on average against 9 s) lost 153 cp on average, other moves 64 cp.
- Every move comes from the considered set (A11): new -> pass **(changed)**. 7778 normal moves and blunders: 0 outside their considered set, 0 with a set bigger than 3. 77 moves were fallbacks (nothing in the set was inside the limit; I3's fallbacks, which J2 keeps).
- Novelty (A11): new -> pass **(changed)**. Novelty averaged 0.00 in the repertoire and 0.80 out of it; the limit was widened by 40 cp on 78% of moves out of it (correlation with novelty +0.90).
- Think times are log-normal (C18, C6): new -> pass **(changed)**. Per game, the think times' skew is 3.3 (median over games) and the slowest move (99th percentile) takes 30.4 times the typical one.

### strong

Before: `20261203-041635-swap-a-strong-r1`; after: `20261204-145018-m35-strong-10-0`

| Measure | Before 3.5 | After 3.5 (10+0) |
|---|---|---|
| Strength, Maia's scale | 2372 (2290 to 2456) | 2377 (2295 to 2461) |
| Strength, Stockfish's scale | 1887 (1753 to 1986) | 1887 (1753 to 1986) |
| Blunders | 37 | 31 |
| Loss per move, opening / middlegame / endgame (cp) | 38 / 61 / 28 | 39 / 61 / 28 |
| Ordinary big mistakes (150+ cp) | 7.3% | 7.4% |
| Book moves per game | 6.1 | 4.0 |
| Different openings | 115 | 56 |
| Unique games | 200 | 200 |
| Games with no blunder | 163 | 169 |
| Average game length (plies) | 108 | 107 |
| Verdict (pass / warn / fail / n.a.) | 14 / 2 / 1 / 3 | 21 / 4 / 1 / 2 |

Marks:

- Unit tests: na -> na. The unit tests were skipped for this run.
- Errors, crashes and timeouts: pass -> pass. No crashes, illegal moves, timeouts or error messages in 200 games.
- Estimated strength: pass -> pass. Moodfish plays at about 2377 (95% range 2295 to 2461) on Maia's human-rating scale. That is close to the 2300 the config aims for. On Stockfish's scale: about 1887 (95% range 1753 to 1986). Time odds: Moodfish had 0.25 s a move; Stockfish opponents had 0.1 s a move (a time-limited Stockfish can play weaker than its UCI_Elo label, which would flatter Moodfish); Maia opponents have no clock.
- Per-game blunder dice: pass -> pass. 158 of 200 games (79%) rolled "no blunders planned"; the config asks for 75%.
- Games with at least one blunder (F3): pass -> pass. 31 of 200 games (16%) had a blunder; the target is 25% (1 - clean_game_chance), so 169 (84%) were blunder-free.
- Blunders per blundering game (F3): pass -> pass. Every blundering game made between 1 and 1 blunders (1.00 on average).
- Where the blunders happen: pass -> pass. 0 of 31 blunders (0%) came in the endgame; 29 in the middlegame and 2 in the opening.
- Accuracy by phase (the endgame should be best): pass -> pass. Average loss per move: opening 39, middlegame 61, endgame 28 centipawns (100 = one pawn). The endgame is the most accurate phase, as intended.
- Ordinary mistakes (not planned blunders): pass -> pass. 7.4% of 9,329 ordinary moves (not planned blunders) lost 1.5 pawns or more, and 15.3% lost 0.5 to 1.5 pawns (judged at depth 12, and again at depth 20 when the quick judge saw 100 cp or more). Of the big ones, 23 came while tilted (tilt mistakes) and 671 did not.
- Maia as the human yardstick: pass -> pass. Maia 1900 loses 150+ cp on 10.9% of moves, Moodfish on 10.5%; Maia 2300 loses 150+ cp on 8.9% of moves, Moodfish on 9.1%; Maia 2500 loses 150+ cp on 7.4% of moves, Moodfish on 9.2%.
- Strength varies from game to game: warn -> warn. Across 200 games the correlation between a game's form roll and its average loss is -0.14 (good form should mean less loss, so strongly negative). Form has little visible effect on play.
- Tilt after a blunder: warn -> pass **(changed)**. While tilted, moves lost 91 cp on average versus 57 cp for normal moves in the same phases (+34), with the tilt veto widening at 0 cp (rating only). Tilt makes it play measurably worse.
- Opening book use: pass -> pass. 200 of 200 games used the book (808 book moves, 4.0 per game), and every one of them is in the book file.
- Variety between games: pass -> pass. 200 of 200 games were all different move-for-move; 56 different openings were played. Each game's form roll ranged from -280 to +216 Elo.
- Maia chooses the human-like moves: pass -> pass. Maia (maia3-23m) weighed 9,630 of 9,630 decisions.
- Forced mates: found and missed (F1): pass -> pass. Moodfish saw a forced mate on 270 moves; its find roll failed on 2.2% (expected 5.0%) and the judge confirmed a lost mate on 3 (1.1%). Deliberate misses 3, through blunders 0.
- Games within a session go together: fail -> fail. 200 games in 31 sessions. In play (per-game loss adjusted for opponent and colour), neighbouring games in a session have r = +0.01 (95% interval -0.14 to +0.16) over 169 pairs (target above 0.2).
- Separate sessions are independent: na -> na. Undecided: more sittings needed. In play, last game of one session vs first game of the next: r = -0.12 (95% interval -0.46 to +0.25); consecutive sessions' average loss: r = -0.07 (95% interval -0.42 to +0.30); 30 pairs.
- No pattern from game to game (blunder timing, openings): na -> warn **(changed)**. From one game to the next: whether a game has a blunder: r = -0.07 over 199 pairs; the move of the first blunder: r = -0.38 over 30 pairs; the first move as White: N/A (never changes). Target: within +/-0.1.
- Mate test (F1): pass -> pass. mate-in-2: 95.0% found over 800 trials; mate-in-3: 94.0% found over 800 trials (setting 95%, with Maia); problems: 0.
- Repertoire consistency (A11): new -> pass **(changed)**. As White the first move was c2c4 in 102 games. In 284 different early positions where Moodfish played from memory, each always got the same move. 837 moves were in the repertoire; 29 of them (3.5%) were memory slips (setting 5%).
- Regime change at the end of the repertoire (A11): new -> pass **(changed)**. In the repertoire moves lost 7 cp on average, out of it 46 cp (p < 0.0001); they took 3.3 s against 10.4 s (p < 0.0001).
- Clock conservation (A11): new -> warn **(changed)**. With a 10+0 clock Moodfish ended its games with 96 s on average (16% of its time). Region players in rapid-sd games end with 22% of their time budget on average (780 game sides), so the target is 20% to 25%. 0 games lost on time.
- Time trouble raises the blunder rate (A11): new -> warn **(changed)**. In time trouble 0.0% of 1456 judged moves were blunders, against 0.4% otherwise.
- Long think, then a mediocre move (A11): new -> pass **(changed)**. 309 long thinks (55 s on average against 9 s) lost 136 cp on average, other moves 42 cp.
- Every move comes from the considered set (A11): new -> pass **(changed)**. 9303 normal moves and blunders: 0 outside their considered set, 0 with a set bigger than 3. 57 moves were fallbacks (nothing in the set was inside the limit; I3's fallbacks, which J2 keeps).
- Novelty (A11): new -> pass **(changed)**. Novelty averaged 0.00 in the repertoire and 0.83 out of it; the limit was widened by 40 cp on 81% of moves out of it (correlation with novelty +0.92).
- Think times are log-normal (C18, C6): new -> pass **(changed)**. Per game, the think times' skew is 3.4 (median over games) and the slowest move (99th percentile) takes 38.8 times the typical one.
