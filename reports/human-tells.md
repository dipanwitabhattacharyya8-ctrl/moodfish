# Human tells (Addendum S5, W3-W4)

Rating scales: the presets' aims, Moodfish's strength, the Lichess baseline and the Maia baseline all use Lichess/Maia's scale. Region games use their own ratings, mostly FIDE over the board: `rating_scale_mismatch`.

How each figure is measured (moodfish/report/tells.py): the judge is Stockfish at depth 12, re-judged at depth 20 for moves that lose 100 cp or more, as in the test report. Win% is Lichess's formula, which caps the score at +-10 pawns, so "win% 2 or less" is read as the floor: 10 pawns or more down, or mated. Per W4, resign share is over lost games not lost on time, and draws against Maia are shown both as played and with the opponent resigning by S1's rule (0.85 per triggered game).

## Default (aim 1700 on Maia's scale)

- Moodfish: `pooled-default-m5b` (800 finished games; strength 1739 on Maia's scale). Against Maia opponents only: 396 games.
- Before S: `pooled-default-m5a` (800 games; strength 1660 on Maia's scale).
- Lichess (10+0): 24,510 game sides within ±100 of 1700 (opponent ±200); 300 lost games and 300 sides judged.
- Maia against Maia: `20261205-140900-maia-baseline-default`, Maia 1700 against Maia 1100, 1500, 1900 (200 games, the same opponents as the report's Maia games).
- Region games: both players within 200 of 1700 on their own ratings (56480 games; 5000 decisive ones checked for mate, 300 judged). Warning `rating_scale_mismatch`: those ratings are mostly FIDE, not Maia's scale.

| Figure | Moodfish, all games | Moodfish vs Maia | Before S, all games | Lichess (10+0) | Maia baseline | Region games |
|---|---|---|---|---|---|---|
| Lost games resigned (non-time losses, W4) | 71.1% | 80.4% | 75.0% | 72.4% | n/a (never resigns) | 86.1% (incl. time) |
| Lost games resigned (all losses) | 71.1% | 80.4% | 75.0% | 64.4% | n/a | 86.1% |
| Premature resigns (judge >= 10% win, W4) | 16.5% | 11.1% | 1.1% | 16.2% | n/a | n/a |
| Losses on time (of losses) | 0.0% | 0.0% | 0.0% | 11.0% | n/a | n/a |
| Hopeless moves at the end of a lost game (win% 2 or less), mean | 0.80 | 0.00 | 1.05 | 0.34 | n/a | 0.30 |
| ...in resigned games | 0.03 | 0.00 | 0.53 | 0.33 | n/a | 0.16 |
| ...in games lost by mate | 2.68 | 0.00 | 2.63 | 0.57 | n/a | 1.09 |
| Draws (as played) | 6.8% | 6.3% | 6.6% | 4.5% | 9.5% | 23.2% |
| Draws vs Maia with S1 opponent resigning (W4) | n/a | 5.0% | n/a | 4.5% | 9.5% | n/a |
| Draws by repetition | 4.0% | 2.0% | 4.2% | 2.0% | 4.0% | n/a |
| Misclicks per 1000 moves | 1.0 | n/a | 1.0 | n/a | none (never misclicks) | n/a |
| Blind-spot fit in themed games | 22% | n/a | 22% | n/a | n/a | n/a |
| Blind-spot fit by chance in unthemed games | 12% | n/a | 13% | n/a | n/a | n/a |
| Stockfish top-1 agreement (judge's first choice, from move 10) | 37% | n/a | 35% | n/a | 38% | n/a |
| Lossless moves (top-1 stand-in for older runs, from move 10) | n/a | n/a | n/a | n/a | 55% | n/a |
| Eval curve: mean win% change between own moves (lower is smoother) | 4.7 | n/a | 4.9 | n/a | 4.7 | n/a |
| Eval curve: steps that swing more than 20 points | 6.3% | n/a | 6.7% | n/a | 6.2% | n/a |
| Time trouble 150+ cp loss rate (zeitnot vs other, W4) | 0.14x (1.6% vs 11.8%) | n/a | n/a | 0.71x (8.3% vs 11.7%) | n/a | n/a |
| Clock left at the end (length-reweighted / raw, W4) | 54.6% (raw 54.1%) | n/a | n/a | 54.2% | n/a | n/a |
| Game sides with a think over 10% of start (length-reweighted / raw, X2-X3) | 19.2% (raw 19.2%) | n/a | n/a | 16.4% | n/a | n/a |

Counts: 328 resignations in 461 losses (0 on time); 28 misclicks in 28428 moves (at most 1 in a game); 483 themed and 317 unthemed games, with 307 and 193 blunders and slips; premature resignations (>=10% win): 54/328 (max 17.5%).

## Beginner (aim 1100 on Maia's scale)

- Moodfish: `pooled-beginner-m5b` (800 finished games; strength 1083 on Maia's scale). Against Maia opponents only: 480 games.
- Before S: `pooled-beginner-m5a` (800 games; strength 1073 on Maia's scale).
- Lichess (10+0): 14,523 game sides within ±100 of 1100 (opponent ±200); 300 lost games and 300 sides judged.
- Maia against Maia: `20261205-141411-maia-baseline-beginner`, Maia 1100 against Maia 700, 1100, 1500 (200 games, the same opponents as the report's Maia games).
- Region games: both players within 200 of 1100 on their own ratings (3244 games; 2951 decisive ones checked for mate, 300 judged). Warning `rating_scale_mismatch`: those ratings are mostly FIDE, not Maia's scale.

| Figure | Moodfish, all games | Moodfish vs Maia | Before S, all games | Lichess (10+0) | Maia baseline | Region games |
|---|---|---|---|---|---|---|
| Lost games resigned (non-time losses, W4) | 61.2% | 64.7% | 78.8% | 56.7% | n/a (never resigns) | 57.0% (incl. time) |
| Lost games resigned (all losses) | 61.2% | 64.7% | 78.8% | 49.9% | n/a | 57.0% |
| Premature resigns (judge >= 10% win, W4) | 16.9% | 10.3% | 1.5% | 12.2% | n/a | n/a |
| Losses on time (of losses) | 0.0% | 0.0% | 0.0% | 12.1% | n/a | n/a |
| Hopeless moves at the end of a lost game (win% 2 or less), mean | 1.54 | 0.00 | 0.98 | 1.03 | n/a | 1.11 |
| ...in resigned games | 0.01 | 0.00 | 0.58 | 0.76 | n/a | 0.65 |
| ...in games lost by mate | 3.91 | 0.00 | 2.48 | 1.57 | n/a | 1.72 |
| Draws (as played) | 9.0% | 9.4% | 7.6% | 4.2% | 10.5% | 9.0% |
| Draws vs Maia with S1 opponent resigning (W4) | n/a | 6.7% | n/a | 4.2% | 10.5% | n/a |
| Draws by repetition | 3.6% | 2.1% | 2.9% | 1.3% | 3.5% | n/a |
| Misclicks per 1000 moves | 0.9 | n/a | 0.8 | n/a | none (never misclicks) | n/a |
| Blind-spot fit in themed games | 29% | n/a | 27% | n/a | n/a | n/a |
| Blind-spot fit by chance in unthemed games | 15% | n/a | 15% | n/a | n/a | n/a |
| Stockfish top-1 agreement (judge's first choice, from move 10) | 32% | n/a | 31% | n/a | 31% | n/a |
| Lossless moves (top-1 stand-in for older runs, from move 10) | n/a | n/a | n/a | n/a | 57% | n/a |
| Eval curve: mean win% change between own moves (lower is smoother) | 5.9 | n/a | 5.9 | n/a | 5.3 | n/a |
| Eval curve: steps that swing more than 20 points | 9.2% | n/a | 9.1% | n/a | 7.8% | n/a |
| Time trouble 150+ cp loss rate (zeitnot vs other, W4) | 0.22x (3.8% vs 17.3%) | n/a | n/a | 0.69x (10.7% vs 15.5%) | n/a | n/a |
| Clock left at the end (length-reweighted / raw, W4) | 59.7% (raw 56.3%) | n/a | n/a | 58.5% | n/a | n/a |
| Game sides with a think over 10% of start (length-reweighted / raw, X2-X3) | 9.6% (raw 10.1%) | n/a | n/a | 11.9% | n/a | n/a |

Counts: 307 resignations in 502 losses (0 on time); 24 misclicks in 26342 moves (at most 1 in a game); 483 themed and 317 unthemed games, with 699 and 437 blunders and slips; premature resignations (>=10% win): 52/307 (max 18.7%).

## Strong (aim 2300 on Maia's scale)

- Moodfish: `pooled-strong-m5b` (800 finished games; strength 2235 on Maia's scale). Against Maia opponents only: 396 games.
- Before S: `pooled-strong-m5a` (800 games; strength 2275 on Maia's scale).
- Lichess (10+0): 1,653 game sides within ±100 of 2300 (opponent ±200); 300 lost games and 300 sides judged.
- Maia against Maia: `20261205-141924-maia-baseline-strong`, Maia 2300 against Maia 1900, 2300, 2500 (200 games, the same opponents as the report's Maia games).
- Region games: both players within 200 of 2300 on their own ratings (178298 games; 5000 decisive ones checked for mate, 300 judged). Warning `rating_scale_mismatch`: those ratings are mostly FIDE, not Maia's scale.

| Figure | Moodfish, all games | Moodfish vs Maia | Before S, all games | Lichess (10+0) | Maia baseline | Region games |
|---|---|---|---|---|---|---|
| Lost games resigned (non-time losses, W4) | 79.3% | 84.2% | 68.5% | 82.5% | n/a (never resigns) | 97.4% (incl. time) |
| Lost games resigned (all losses) | 79.3% | 84.2% | 68.5% | 71.4% | n/a | 97.4% |
| Premature resigns (judge >= 10% win, W4) | 17.8% | 18.8% | 2.2% | 27.0% | n/a | n/a |
| Losses on time (of losses) | 0.0% | 0.0% | 0.0% | 13.4% | n/a | n/a |
| Hopeless moves at the end of a lost game (win% 2 or less), mean | 0.47 | 0.00 | 1.04 | 0.63 | n/a | 0.02 |
| ...in resigned games | 0.01 | 0.00 | 0.47 | 0.17 | n/a | 0.02 |
| ...in games lost by mate | 2.22 | 0.00 | 2.26 | 2.77 | n/a | 0.20 |
| Draws (as played) | 6.4% | 6.8% | 7.8% | 9.7% | 14.5% | 34.8% |
| Draws vs Maia with S1 opponent resigning (W4) | n/a | 6.4% | n/a | 9.7% | 14.5% | n/a |
| Draws by repetition | 4.2% | 4.3% | 5.4% | 4.5% | 8.0% | n/a |
| Misclicks per 1000 moves | 0.9 | n/a | 1.1 | n/a | none (never misclicks) | n/a |
| Blind-spot fit in themed games | 16% | n/a | 19% | n/a | n/a | n/a |
| Blind-spot fit by chance in unthemed games | 12% | n/a | 13% | n/a | n/a | n/a |
| Stockfish top-1 agreement (judge's first choice, from move 10) | 39% | n/a | 38% | n/a | 40% | n/a |
| Lossless moves (top-1 stand-in for older runs, from move 10) | n/a | n/a | n/a | n/a | 56% | n/a |
| Eval curve: mean win% change between own moves (lower is smoother) | 4.5 | n/a | 4.2 | n/a | 4.0 | n/a |
| Eval curve: steps that swing more than 20 points | 5.8% | n/a | 5.3% | n/a | 5.0% | n/a |
| Time trouble 150+ cp loss rate (zeitnot vs other, W4) | 0.64x (6.2% vs 9.6%) | n/a | n/a | 1.25x (8.8% vs 7.1%) | n/a | n/a |
| Clock left at the end (length-reweighted / raw, W4) | 41.1% (raw 42.4%) | n/a | n/a | 42.9% | n/a | n/a |
| Game sides with a think over 10% of start (length-reweighted / raw, X2-X3) | 41.2% (raw 40.4%) | n/a | n/a | 37.2% | n/a | n/a |

Counts: 438 resignations in 552 losses (0 on time); 27 misclicks in 30174 moves (at most 1 in a game); 483 themed and 317 unthemed games, with 114 and 69 blunders and slips; premature resignations (>=10% win): 78/438 (max 18.5%).

