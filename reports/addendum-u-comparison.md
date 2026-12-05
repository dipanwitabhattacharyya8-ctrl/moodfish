# Addendum U against the Addendum T runs (10+0, seed 20261204, 200 games each)

### default

Before: `20261205-151702-t-default-10-0`; after: `20261205-185216-u-default-10-0`

| Measure | With T | With U |
|---|---|---|
| Strength, Maia's scale | 1720 (1627 to 1817) | 1621 (1529 to 1716) |
| Strength, Stockfish's scale | 1448 (1300 to 1550) | 1367 (1173 to 1477) |
| Per-game blunders | 132 | 126 |
| Games with a per-game blunder (F3) | 45.0% | 44.5% |
| Time-trouble moves that blunder or slip, vs an average move (Q1 aims at 1.8x) | 3.1x (6.0% vs 1.9%, 648 moves) | 3.5x (6.5% vs 1.9%, 495 moves) |
| Slips played (rolls fired; slips after a carry-over) | 38 (51; 14) | 32 (44; 13) |
| Deliberate mate misses that let the opponent mate (F1) | 0 | 0 |
| Deliberate mate misses (turned down by the deeper check) | 21 (0) | 15 (0) |
| Mate misses blocked (the mate was played) | 12 | 8 |
| Loss per move, opening / middlegame / endgame (cp) | 63 / 78 / 37 | 64 / 81 / 40 |
| Ordinary big mistakes (150+ cp) | 10.1% | 10.9% |
| Clock left at the end | 26.5% | 26.1% |
| Average game length (plies) | 79 | 78 |
| Run time (min) | 10.3 | 15.7 |
| Verdict (pass / warn / fail / n.a.) | 27 / 3 / 0 / 1 | 26 / 4 / 0 / 1 |

Marks:

- Unit tests: pass -> pass. The project's own test suite passed: 336 passed in 95.11s (0:01:35).
- Errors, crashes and timeouts: pass -> pass. No crashes, illegal moves, timeouts or error messages in 200 games.
- Estimated strength: pass -> pass. Moodfish plays at about 1621 (95% range 1529 to 1716) on Maia's human-rating scale. That is close to the 1700 the config aims for. On Stockfish's scale: about 1367 (95% range 1173 to 1477). Time odds: Moodfish had 0.25 s a move; Stockfish opponents had 0.1 s a move (a time-limited Stockfish can play weaker than its UCI_Elo label, which would flatter Moodfish); Maia opponents have no clock.
- Per-game blunder dice: pass -> pass. 106 of 200 games (53%) rolled "no blunders planned"; the config asks for 50%.
- Games with at least one blunder (F3): pass -> pass. 89 of 200 games (44%) had a blunder; the target is 50% (1 - clean_game_chance), so 111 (56%) were blunder-free.
- Blunders per blundering game (F3): pass -> pass. Every blundering game made between 1 and 2 blunders (1.42 on average).
- Where the blunders happen: pass -> pass. 0 of 126 blunders (0%) came in the endgame; 99 in the middlegame and 27 in the opening.
- Accuracy by phase (the endgame should be best): pass -> pass. Average loss per move: opening 64, middlegame 81, endgame 40 centipawns (100 = one pawn). The endgame is the most accurate phase, as intended.
- Ordinary mistakes (not planned blunders): pass -> pass. 10.9% of 6,591 ordinary moves (not planned blunders) lost 1.5 pawns or more, and 19.5% lost 0.5 to 1.5 pawns (judged at depth 12, and again at depth 20 when the quick judge saw 100 cp or more). Of the big ones, 96 came while tilted (tilt mistakes) and 623 did not.
- Maia as the human yardstick: pass -> pass. Maia 1100 loses 150+ cp on 16.0% of moves, Moodfish on 13.2%; Maia 1500 loses 150+ cp on 11.6% of moves, Moodfish on 12.1%; Maia 1900 loses 150+ cp on 10.4% of moves, Moodfish on 15.0%.
- Strength varies from game to game: warn -> warn. Across 200 games the correlation between a game's form roll and its average loss is -0.03 (good form should mean less loss, so strongly negative). Form has little visible effect on play.
- Tilt after a blunder: pass -> pass. While tilted, moves lost 87 cp on average versus 67 cp for normal moves in the same phases (+20), with the tilt veto widening at 0 cp (rating only). Tilt makes it play measurably worse.
- Opening book use: pass -> pass. 200 of 200 games used the book (720 book moves, 3.6 per game), and every one of them is in the book file.
- Variety between games: pass -> pass. 200 of 200 games were all different move-for-move; 60 different openings were played. Each game's form roll ranged from -280 to +216 Elo.
- Maia chooses the human-like moves: pass -> pass. Maia (maia3-23m) weighed 7,023 of 7,023 decisions.
- Forced mates: found and missed (F1): pass -> pass. Moodfish saw a forced mate on 264 moves; its find roll failed on 11.0% (expected 15.0%) and the judge confirmed a lost mate on 18 (6.8%). Deliberate misses 15, through blunders 0.
- Games within a session go together: warn -> warn. 200 games in 31 sessions. In play (per-game loss adjusted for opponent and colour), neighbouring games in a session have r = +0.07 (95% interval -0.08 to +0.22) over 169 pairs (target above 0.2).
- Separate sessions are independent: na -> na. Undecided: more sittings needed. In play, last game of one session vs first game of the next: r = +0.38 (95% interval +0.03 to +0.65); consecutive sessions' average loss: r = -0.13 (95% interval -0.47 to +0.24); 30 pairs.
- No pattern from game to game (blunder timing, openings): pass -> pass. From one game to the next: whether a game has a blunder: r = +0.03 over 199 pairs; the move of the first blunder: r = +0.08 over 88 pairs; the first move as White: N/A (never changes). Target: within +/-0.1.
- Mate test (F1): pass -> pass. mate-in-2: 85.6% found over 800 trials; mate-in-3: 84.9% found over 800 trials (setting 85%, with Maia); problems: 0.
- Repertoire consistency (A11): pass -> pass. As White the first move was c2c4 in 102 games. In 242 different early positions where Moodfish played from memory, each always got the same move. 745 moves were in the repertoire; 24 of them (3.2%) were memory slips (setting 5%).
- Regime change at the end of the repertoire (A11): pass -> pass. In the repertoire moves lost 7 cp on average, out of it 68 cp (p < 0.0001); they took 3.7 s against 12.5 s (p < 0.0001).
- Clock conservation (A11): warn -> warn. With a 10+0 clock Moodfish ended its games with 157 s on average (26% of its time). Region players in rapid-sd games end with 22% of their time budget on average (780 game sides), so the target is 20% to 25%. 0 games lost on time.
- Time trouble raises the blunder rate (A11, Q1): pass -> pass. In time trouble 6.5% of 495 judged moves were blunders or slips, against 1.9% for an average move (3.5 times). 32 time-trouble slips were played (44 slip rolls fired, 13 of the slips after a roll carried over); they are counted apart from the per-game blunders, so the F3 checks don't include them.
- Long think, then a mediocre move (A11): pass -> pass. 251 long thinks (55 s on average against 11 s) lost 153 cp on average, other moves 60 cp.
- Every move comes from the considered set (A11): pass -> pass. 6732 normal moves and blunders: 0 outside their considered set, 0 with a set bigger than 3. 17 moves were fallbacks (nothing in the set was inside the limit; I3's fallbacks, which J2 keeps).
- Novelty (A11): pass -> pass. Novelty averaged 0.00 in the repertoire and 0.76 out of it; the limit was widened by 40 cp on 74% of moves out of it (correlation with novelty +0.90).
- Think times are log-normal (C18, C6): pass -> pass. Per game, the think times' skew is 2.8 (median over games) and the slowest move (99th percentile) takes 23.2 times the typical one.
- Resigning (S1): pass -> warn **(changed)**. Moodfish resigned 94 of 126 lost games (75%). In the positions it resigned, the judge gave it at most 14.9% to win. Lost games had 1.1 hopeless moves (win% 2 or less) at the end on average; resigned games 0.5.
- Blind spots (S2): pass -> pass. 112 games had a blind spot, 88 had none. In themed games 16% of 94 blunders and slips fitted the game's theme; in the others 15% of 64 fitted a theme by chance.
- Misclicks (S3): pass -> pass. 14 misclicks in 7826 moves (1.8 per 1000; the setting is 1.5 per 1000, x3 on quick moves). At most 1 in a game.

### beginner

Before: `20261205-152728-t-beginner-10-0`; after: `20261205-191834-u-beginner-10-0`

| Measure | With T | With U |
|---|---|---|
| Strength, Maia's scale | 1116 (1032 to 1200) | 1074 (990 to 1157) |
| Strength, Stockfish's scale | 925 (432 to 1053) | 947 (555 to 1071) |
| Per-game blunders | 318 | 306 |
| Games with a per-game blunder (F3) | 74.5% | 72.5% |
| Time-trouble moves that blunder or slip, vs an average move (Q1 aims at 1.8x) | 3.7x (20.6% vs 5.6%, 432 moves) | 3.4x (18.8% vs 5.5%, 357 moves) |
| Slips played (rolls fired; slips after a carry-over) | 88 (111; 36) | 67 (88; 32) |
| Deliberate mate misses that let the opponent mate (F1) | 0 | 0 |
| Deliberate mate misses (turned down by the deeper check) | 55 (0) | 34 (1) |
| Mate misses blocked (the mate was played) | 18 | 20 |
| Loss per move, opening / middlegame / endgame (cp) | 98 / 104 / 48 | 99 / 108 / 45 |
| Ordinary big mistakes (150+ cp) | 14.0% | 14.0% |
| Clock left at the end | 34.0% | 35.1% |
| Average game length (plies) | 68 | 67 |
| Run time (min) | 10.7 | 16.9 |
| Verdict (pass / warn / fail / n.a.) | 25 / 3 / 2 / 1 | 25 / 3 / 2 / 1 |

Marks:

- Unit tests: pass -> pass. The project's own test suite passed: 336 passed in 101.82s (0:01:41).
- Errors, crashes and timeouts: pass -> pass. No crashes, illegal moves, timeouts or error messages in 200 games.
- Estimated strength: pass -> pass. Moodfish plays at about 1074 (95% range 990 to 1157) on Maia's human-rating scale. That is close to the 1100 the config aims for. On Stockfish's scale: about 947 (95% range 555 to 1071). Time odds: Moodfish had 0.25 s a move; Stockfish opponents had 0.1 s a move (a time-limited Stockfish can play weaker than its UCI_Elo label, which would flatter Moodfish); Maia opponents have no clock.
- Per-game blunder dice: pass -> pass. 40 of 200 games (20%) rolled "no blunders planned"; the config asks for 20%.
- Games with at least one blunder (F3): pass -> pass. 145 of 200 games (72%) had a blunder; the target is 80% (1 - clean_game_chance), so 55 (28%) were blunder-free.
- Blunders per blundering game (F3): pass -> pass. Every blundering game made between 1 and 4 blunders (2.11 on average).
- Where the blunders happen: pass -> pass. 1 of 306 blunders (0%) came in the endgame; 241 in the middlegame and 64 in the opening.
- Accuracy by phase (the endgame should be best): pass -> pass. Average loss per move: opening 99, middlegame 108, endgame 45 centipawns (100 = one pawn). The endgame is the most accurate phase, as intended.
- Ordinary mistakes (not planned blunders): pass -> pass. 14.0% of 5,205 ordinary moves (not planned blunders) lost 1.5 pawns or more, and 19.4% lost 0.5 to 1.5 pawns (judged at depth 12, and again at depth 20 when the quick judge saw 100 cp or more). Of the big ones, 192 came while tilted (tilt mistakes) and 538 did not.
- Maia as the human yardstick: pass -> pass. Maia 700 loses 150+ cp on 17.9% of moves, Moodfish on 18.4%; Maia 1100 loses 150+ cp on 13.7% of moves, Moodfish on 19.1%; Maia 1500 loses 150+ cp on 10.7% of moves, Moodfish on 19.3%.
- Strength varies from game to game: warn -> warn. Across 200 games the correlation between a game's form roll and its average loss is +0.01 (good form should mean less loss, so strongly negative). Form has little visible effect on play.
- Tilt after a blunder: pass -> pass. While tilted, moves lost 106 cp on average versus 81 cp for normal moves in the same phases (+25), with the tilt veto widening at 0 cp (rating only). Tilt makes it play measurably worse.
- Opening book use: pass -> pass. 200 of 200 games used the book (718 book moves, 3.6 per game), and every one of them is in the book file.
- Variety between games: pass -> pass. 200 of 200 games were all different move-for-move; 70 different openings were played. Each game's form roll ranged from -280 to +216 Elo.
- Maia chooses the human-like moves: pass -> pass. Maia (maia3-23m) weighed 5,868 of 5,868 decisions.
- Forced mates: found and missed (F1): fail -> fail. Moodfish saw a forced mate on 301 moves; its find roll failed on 24.3% (expected 30.2%) and the judge confirmed a lost mate on 48 (15.9%). Deliberate misses 34, through blunders 1.
- Games within a session go together: fail -> fail. 200 games in 31 sessions. In play (per-game loss adjusted for opponent and colour), neighbouring games in a session have r = +0.01 (95% interval -0.14 to +0.16) over 169 pairs (target above 0.2).
- Separate sessions are independent: na -> na. Undecided: more sittings needed. In play, last game of one session vs first game of the next: r = +0.28 (95% interval -0.09 to +0.58); consecutive sessions' average loss: r = -0.13 (95% interval -0.47 to +0.24); 30 pairs.
- No pattern from game to game (blunder timing, openings): pass -> pass. From one game to the next: whether a game has a blunder: r = +0.07 over 199 pairs; the move of the first blunder: r = -0.04 over 144 pairs; the first move as White: N/A (never changes). Target: within +/-0.1.
- Mate test (F1): pass -> pass. mate-in-2: 71.6% found over 800 trials; mate-in-3: 68.5% found over 800 trials (setting 70%, with Maia); problems: 0.
- Repertoire consistency (A11): pass -> pass. As White the first move was c2c4 in 100 games. In 240 different early positions where Moodfish played from memory, each always got the same move. 750 moves were in the repertoire; 31 of them (4.1%) were memory slips (setting 5%).
- Regime change at the end of the repertoire (A11): pass -> pass. In the repertoire moves lost 8 cp on average, out of it 93 cp (p < 0.0001); they took 4.0 s against 13.0 s (p < 0.0001).
- Clock conservation (A11): warn -> warn. With a 10+0 clock Moodfish ended its games with 211 s on average (35% of its time). Region players in rapid-sd games end with 22% of their time budget on average (780 game sides), so the target is 20% to 25%. 0 games lost on time.
- Time trouble raises the blunder rate (A11, Q1): pass -> pass. In time trouble 18.8% of 357 judged moves were blunders or slips, against 5.5% for an average move (3.4 times). 67 time-trouble slips were played (88 slip rolls fired, 32 of the slips after a roll carried over); they are counted apart from the per-game blunders, so the F3 checks don't include them.
- Long think, then a mediocre move (A11): pass -> pass. 193 long thinks (55 s on average against 11 s) lost 188 cp on average, other moves 78 cp.
- Every move comes from the considered set (A11): pass -> pass. 5544 normal moves and blunders: 0 outside their considered set, 0 with a set bigger than 3. 34 moves were fallbacks (nothing in the set was inside the limit; I3's fallbacks, which J2 keeps).
- Novelty (A11): pass -> pass. Novelty averaged 0.00 in the repertoire and 0.72 out of it; the limit was widened by 40 cp on 69% of moves out of it (correlation with novelty +0.90).
- Think times are log-normal (C18, C6): pass -> pass. Per game, the think times' skew is 2.7 (median over games) and the slowest move (99th percentile) takes 20.7 times the typical one.
- Resigning (S1): warn -> warn. Moodfish resigned 106 of 133 lost games (80%). In the positions it resigned, the judge gave it at most 11.4% to win. Lost games had 1.1 hopeless moves (win% 2 or less) at the end on average; resigned games 0.5.
- Blind spots (S2): pass -> pass. 112 games had a blind spot, 88 had none. In themed games 30% of 207 blunders and slips fitted the game's theme; in the others 12% of 166 fitted a theme by chance.
- Misclicks (S3): pass -> pass. 10 misclicks in 6686 moves (1.5 per 1000; the setting is 1.5 per 1000, x3 on quick moves). At most 1 in a game.

### Think times (U1)

Every Moodfish think in each run. With U1, one think is at most 31.5% of the clock left at 10+0 (the region players' 99th percentile for rapid sudden-death games); before it the limit was 50%.

| Run | Moves | Mean (s) | 99th pct (s) | 99.9th pct (s) | Longest (s) | Longest, share of clock left | Thinks over 60 s / 90 s |
|---|---|---|---|---|---|---|---|
| `20261205-151702-t-default-10-0` | 7881 | 11.19 | 124.2 | 271.1 | 290.9 | 50% | 294 / 156 |
| `20261205-185216-u-default-10-0` | 7826 | 11.33 | 112.2 | 179.2 | 187.4 | 32% | 310 / 135 |
| `20261205-152728-t-beginner-10-0` | 6806 | 11.64 | 126.2 | 245.2 | 291.2 | 50% | 281 / 152 |
| `20261205-191834-u-beginner-10-0` | 6686 | 11.64 | 117.9 | 178.4 | 186.3 | 32% | 280 / 136 |
