# Human tells (Addendum S5)

Rating scales: the presets' aims, Moodfish's strength and the Maia baseline use Maia's (Lichess) scale. The region games use their own ratings, mostly FIDE over the board: `rating_scale_mismatch` for the resign figures.

How each figure is measured (moodfish/report/tells.py): the judge is Stockfish at depth 12, re-judged at depth 20 for moves that lose 100 cp or more, as in the test report. Win% is Lichess's formula, which caps the score at +-10 pawns, so "win% 2 or less" is read as the floor: 10 pawns or more down, or mated. Resigned games in the region games are those decisive games that didn't end in mate (losses on time are not recorded apart). Agreement and the eval curve count the measured side's own moves; agreement from move 10 on.

## Default (aim 1700 on Maia's scale)

- Moodfish with Addendum S: `20261205-133354-s-default-10-0` (200 finished games; strength 1707 on Maia's scale). Against Maia opponents only: 99 games.
- Before S: `20261204-235300-q2-timelimit-default-10-0` (200 games; strength 1674 on Maia's scale).
- Maia against Maia: `20261205-140900-maia-baseline-default`, Maia 1700 against Maia 1100, 1500, 1900 (200 games, the same opponents as the report's Maia games).
- Region games: both players within 200 of 1700 on their own ratings (56480 games; 5000 decisive ones checked for mate, 300 judged). Warning `rating_scale_mismatch`: those ratings are mostly FIDE, not Maia's scale.

| Figure | Moodfish, all games | Moodfish vs Maia | Before S, all games | Human baseline |
|---|---|---|---|---|
| Lost games resigned | 67% | 74% | 0% | 86% (region games) |
| Hopeless moves at the end of a lost game (win% 2 or less), mean | 1.2 | 1.5 | 3.0 | 0.3 (region games) |
| ...in resigned games | 0.5 | 0.4 | n/a | 0.2 (region, not mated) |
| ...in games lost by mate | 2.6 | 4.5 | 3.0 | 1.1 (region, mated) |
| Draws | 4% | 5% | 12% | 10% (Maia); region 23% |
| Draws by repetition | 2.0% | 2.0% | 7.5% | 4.0% (Maia) |
| Misclicks per 1000 moves | 1.7 | 1.3 | 0.0 | none measured (Maia never misclicks; S3's setting is 1.5, x3 when quick) |
| Blind-spot fit in themed games | 25% | 22% | n/a | n/a |
| Blind-spot fit by chance in unthemed games | 13% | 14% | n/a | n/a |
| Stockfish top-1 agreement (judge's first choice, from move 10) | 35% | 38% | n/a | 38% (Maia) |
| Lossless moves (top-1 stand-in for older runs, from move 10) | 47% | 52% | 52% | 55% (Maia) |
| Eval curve: mean win% change between own moves (lower is smoother) | 4.8 | 5.2 | 5.1 | 4.7 (Maia) |
| Eval curve: steps that swing more than 20 points | 6.5% | 7.4% | 7.8% | 6.2% (Maia) |

Counts: 81 resignations in 121 losses; 13 misclicks in 7852 moves (at most 1 in a game); 112 themed and 88 unthemed games, with 88 and 65 blunders and slips; the judge gave Moodfish at most 11.4% to win where it resigned.

## Beginner (aim 1100 on Maia's scale)

- Moodfish with Addendum S: `20261205-134711-s-beginner-10-0` (200 finished games; strength 1069 on Maia's scale). Against Maia opponents only: 120 games.
- Before S: `20261204-225449-qrev2-beginner-10-0` (200 games; strength 1163 on Maia's scale).
- Maia against Maia: `20261205-141411-maia-baseline-beginner`, Maia 1100 against Maia 700, 1100, 1500 (200 games, the same opponents as the report's Maia games).
- Region games: both players within 200 of 1100 on their own ratings (3244 games; 2951 decisive ones checked for mate, 300 judged). Warning `rating_scale_mismatch`: those ratings are mostly FIDE, not Maia's scale.

| Figure | Moodfish, all games | Moodfish vs Maia | Before S, all games | Human baseline |
|---|---|---|---|---|
| Lost games resigned | 78% | 82% | 0% | 57% (region games) |
| Hopeless moves at the end of a lost game (win% 2 or less), mean | 1.5 | 0.9 | 3.2 | 1.1 (region games) |
| ...in resigned games | 0.6 | 0.4 | n/a | 0.7 (region, not mated) |
| ...in games lost by mate | 4.7 | 3.3 | 3.2 | 1.7 (region, mated) |
| Draws | 8% | 10% | 16% | 10% (Maia); region 9% |
| Draws by repetition | 4.5% | 4.2% | 9.0% | 3.5% (Maia) |
| Misclicks per 1000 moves | 1.0 | 0.8 | 0.0 | none measured (Maia never misclicks; S3's setting is 1.5, x3 when quick) |
| Blind-spot fit in themed games | 33% | 22% | n/a | n/a |
| Blind-spot fit by chance in unthemed games | 15% | 15% | n/a | n/a |
| Stockfish top-1 agreement (judge's first choice, from move 10) | 29% | 32% | n/a | 31% (Maia) |
| Lossless moves (top-1 stand-in for older runs, from move 10) | 44% | 48% | 54% | 57% (Maia) |
| Eval curve: mean win% change between own moves (lower is smoother) | 5.7 | 6.1 | 5.9 | 5.3 (Maia) |
| Eval curve: steps that swing more than 20 points | 8.9% | 9.9% | 9.7% | 7.8% (Maia) |

Counts: 100 resignations in 129 losses; 7 misclicks in 6902 moves (at most 1 in a game); 112 themed and 88 unthemed games, with 249 and 186 blunders and slips; the judge gave Moodfish at most 11.4% to win where it resigned.

## Strong (aim 2300 on Maia's scale)

- Moodfish with Addendum S: `20261205-135832-s-strong-10-0` (200 finished games; strength 2352 on Maia's scale). Against Maia opponents only: 99 games.
- Before S: `20261204-230947-qrev2-strong-10-0` (200 games; strength 2347 on Maia's scale).
- Maia against Maia: `20261205-141924-maia-baseline-strong`, Maia 2300 against Maia 1900, 2300, 2500 (200 games, the same opponents as the report's Maia games).
- Region games: both players within 200 of 2300 on their own ratings (178298 games; 5000 decisive ones checked for mate, 300 judged). Warning `rating_scale_mismatch`: those ratings are mostly FIDE, not Maia's scale.

| Figure | Moodfish, all games | Moodfish vs Maia | Before S, all games | Human baseline |
|---|---|---|---|---|
| Lost games resigned | 72% | 68% | 0% | 97% (region games) |
| Hopeless moves at the end of a lost game (win% 2 or less), mean | 0.7 | 0.7 | 3.0 | 0.0 (region games) |
| ...in resigned games | 0.5 | 0.5 | n/a | 0.0 (region, not mated) |
| ...in games lost by mate | 1.5 | 1.2 | 3.0 | 0.2 (region, mated) |
| Draws | 6% | 5% | 13% | 14% (Maia); region 35% |
| Draws by repetition | 4.0% | 3.0% | 10.5% | 8.0% (Maia) |
| Misclicks per 1000 moves | 1.2 | 1.5 | 0.0 | none measured (Maia never misclicks; S3's setting is 1.5, x3 when quick) |
| Blind-spot fit in themed games | 28% | 30% | n/a | n/a |
| Blind-spot fit by chance in unthemed games | 14% | 25% | n/a | n/a |
| Stockfish top-1 agreement (judge's first choice, from move 10) | 39% | 43% | n/a | 40% (Maia) |
| Lossless moves (top-1 stand-in for older runs, from move 10) | 51% | 53% | 54% | 56% (Maia) |
| Eval curve: mean win% change between own moves (lower is smoother) | 4.2 | 4.7 | 4.4 | 4.0 (Maia) |
| Eval curve: steps that swing more than 20 points | 5.3% | 6.4% | 5.9% | 5.0% (Maia) |

Counts: 89 resignations in 123 losses; 11 misclicks in 9498 moves (at most 1 in a game); 112 themed and 88 unthemed games, with 25 and 16 blunders and slips; the judge gave Moodfish at most 14.8% to win where it resigned.

