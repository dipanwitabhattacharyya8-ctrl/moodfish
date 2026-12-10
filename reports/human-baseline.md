# Lichess Human Baseline (Addendum W3-W4)

- **Source:** `huggingface.co/datasets/Lichess/standard-chess-games` (CC0-1.0), month `2025-09`, `603,000` games scanned.
- **Download:** `row_group_slices`, 469.6 MB HTTP transferred into `X:\moodfish-downloads\lichess` (outside git). Each whole parquet file in 2025-09 is 949-1021 MB (above the 470 MB cap), so contiguous initial row groups were sliced across 8 evenly spaced shards of 2025-09 via HTTP Range requests.
- **Filter:** rated games with `Termination` in `{Normal, Time forfeit}`; measured side within ±100 of aim, opponent within ±200 of measured side.
- **Judge:** Stockfish depth 12 (re-judged at depth 20 on 100+ cp loss), matching `moodfish.report`.

## Beginner (aim 1100, 10+0)

- Game sides at 10+0: **14,523** (wins 6,919, draws 610, losses 6,994).
- Losses (6,994): mate 2,662 (38.1%), resignation 3,489 (49.9% of all losses; **56.7%** of non-time losses, 95% CI 55.5% to 58.0%), time 843 (12.1%, 95% CI 11.3% to 12.8%).
- Draws (610, **4.2%**, 95% CI 3.9% to 4.5%): repetition 195 (32.0%), stalemate 201 (33.0%), insufficient_material 87 (14.3%), 50_moves 4 (0.7%), agreement 123 (20.2%).

| Clock left at end (share of 10 min) | Sides | Mean | 95% CI | Mix |
|---|---:|---:|---:|---:|
| Overall | 14,491 | 58.5% | 58.0% to 58.9% | 100.0% |
| Result: win | 6,904 | 63.2% | 62.6% to 63.7% | - |
| Result: draw | 607 | 43.7% | 41.6% to 45.8% | - |
| Result: loss | 6,980 | 55.2% | 54.4% to 55.9% | - |
| Plies <=60 | 8,708 | 70.2% | 69.7% to 70.8% | 60.1% |
| Plies 61-90 | 3,362 | 46.0% | 45.2% to 46.7% | 23.2% |
| Plies 91-120 | 1,612 | 36.4% | 35.3% to 37.4% | 11.1% |
| Plies >120 | 809 | 28.2% | 26.8% to 29.5% | 5.6% |

- **Judged lost games (300):** hopeless moves at end = **1.03** (95% CI 0.72 to 1.33); resigned = 0.76 (148), mated = 1.57 (122), time = 0.10 (30).
- **Premature resignations (judge >= 10% win):** 18 of 148 (**12.2%**, 95% CI 7.8% to 18.4%).
- **Time trouble 150+ cp loss rate (300 sides):** in time trouble (<60 s) 18/168 (**10.7%**, 95% CI 6.9% to 16.3%) vs other moves 1309/8,464 (**15.5%**, 95% CI 14.7% to 16.3%); ratio **0.69x** (95% CI 0.45 to 1.08).

## Default (aim 1700, 10+0)

- Game sides at 10+0: **24,510** (wins 11,688, draws 1,115, losses 11,707).
- Losses (11,707): mate 2,882 (24.6%), resignation 7,543 (64.4% of all losses; **72.4%** of non-time losses, 95% CI 71.5% to 73.2%), time 1,282 (11.0%, 95% CI 10.4% to 11.5%).
- Draws (1,115, **4.5%**, 95% CI 4.3% to 4.8%): repetition 494 (44.3%), stalemate 152 (13.6%), insufficient_material 272 (24.4%), 50_moves 6 (0.5%), agreement 191 (17.1%).

| Clock left at end (share of 10 min) | Sides | Mean | 95% CI | Mix |
|---|---:|---:|---:|---:|
| Overall | 24,438 | 54.2% | 53.9% to 54.6% | 100.0% |
| Result: win | 11,654 | 58.2% | 57.7% to 58.6% | - |
| Result: draw | 1,114 | 38.1% | 36.7% to 39.5% | - |
| Result: loss | 11,670 | 51.8% | 51.3% to 52.3% | - |
| Plies <=60 | 11,398 | 70.6% | 70.2% to 71.0% | 46.6% |
| Plies 61-90 | 7,272 | 46.7% | 46.2% to 47.2% | 29.8% |
| Plies 91-120 | 3,686 | 34.7% | 34.0% to 35.4% | 15.1% |
| Plies >120 | 2,082 | 25.5% | 24.6% to 26.4% | 8.5% |

- **Judged lost games (300):** hopeless moves at end = **0.34** (95% CI 0.21 to 0.46); resigned = 0.33 (198), mated = 0.57 (61), time = 0.00 (41).
- **Premature resignations (judge >= 10% win):** 32 of 198 (**16.2%**, 95% CI 11.7% to 21.9%).
- **Time trouble 150+ cp loss rate (300 sides):** in time trouble (<60 s) 24/289 (**8.3%**, 95% CI 5.6% to 12.1%) vs other moves 1210/10,375 (**11.7%**, 95% CI 11.1% to 12.3%); ratio **0.71x** (95% CI 0.48 to 1.05).

## Strong (aim 2300, 10+0)

- *Note:* reached 1653 of 3000 target sides before hitting the download cap (1,653 sides).
- Game sides at 10+0: **1,653** (wins 786, draws 160, losses 707).
- Losses (707): mate 107 (15.1%), resignation 505 (71.4% of all losses; **82.5%** of non-time losses, 95% CI 79.3% to 85.3%), time 95 (13.4%, 95% CI 11.1% to 16.1%).
- Draws (160, **9.7%**, 95% CI 8.3% to 11.2%): repetition 75 (46.9%), stalemate 5 (3.1%), insufficient_material 29 (18.1%), 50_moves 0 (0.0%), agreement 51 (31.9%).

| Clock left at end (share of 10 min) | Sides | Mean | 95% CI | Mix |
|---|---:|---:|---:|---:|
| Overall | 1,652 | 42.9% | 41.5% to 44.2% | 100.0% |
| Result: win | 786 | 47.8% | 46.0% to 49.7% | - |
| Result: draw | 159 | 34.7% | 30.6% to 38.9% | - |
| Result: loss | 707 | 39.1% | 36.9% to 41.3% | - |
| Plies <=60 | 628 | 64.7% | 62.9% to 66.5% | 38.0% |
| Plies 61-90 | 530 | 38.0% | 36.1% to 39.8% | 32.1% |
| Plies 91-120 | 301 | 23.3% | 21.1% to 25.5% | 18.2% |
| Plies >120 | 193 | 15.8% | 13.2% to 18.3% | 11.7% |

- **Judged lost games (300):** hopeless moves at end = **0.63** (95% CI 0.34 to 0.92); resigned = 0.17 (211), mated = 2.77 (53), time = 0.17 (36).
- **Premature resignations (judge >= 10% win):** 57 of 211 (**27.0%**, 95% CI 21.5% to 33.4%).
- **Time trouble 150+ cp loss rate (300 sides):** in time trouble (<60 s) 57/645 (**8.8%**, 95% CI 6.9% to 11.3%) vs other moves 766/10,810 (**7.1%**, 95% CI 6.6% to 7.6%); ratio **1.25x** (95% CI 0.96 to 1.61).

## Think times across time controls (share of starting clock)

| Time control | Slice | Sides | Moves | 99th pct | 99.9th pct | Sides with think > 10% | 95% CI |
|---|---|---:|---:|---:|---:|---:|---:|
| 10+0 | All ratings | 124,879 | 3,951,648 | 8.7% | 18.0% | 16.1% | 15.9% to 16.3% |
| 10+0 | beginner (1100) | 14,391 | 407,666 | 8.2% | 17.0% | 11.9% | 11.4% to 12.5% |
| 10+0 | default (1700) | 24,369 | 818,440 | 8.5% | 17.3% | 16.4% | 15.9% to 16.9% |
| 10+0 | strong (2300) | 1,649 | 61,004 | 11.3% | 24.0% | 37.2% | 34.9% to 39.5% |
| 3+2 | All ratings | 103,056 | 3,329,514 | 17.8% | 33.3% | 67.6% | 67.3% to 67.9% |
| 3+2 | beginner (1100) | 8,792 | 252,608 | 16.7% | 30.6% | 60.0% | 59.0% to 61.1% |
| 3+2 | default (1700) | 20,388 | 672,627 | 17.8% | 33.3% | 68.1% | 67.4% to 68.7% |
| 3+2 | strong (2300) | 4,573 | 165,996 | 20.6% | 38.9% | 82.4% | 81.3% to 83.5% |
| 5+0 | All ratings | 154,825 | 5,134,383 | 10.0% | 19.3% | 24.9% | 24.7% to 25.1% |
| 5+0 | beginner (1100) | 16,914 | 507,822 | 10.0% | 19.3% | 22.5% | 21.9% to 23.2% |
| 5+0 | default (1700) | 30,915 | 1,065,539 | 10.0% | 19.0% | 24.4% | 23.9% to 24.9% |
| 5+0 | strong (2300) | 1,768 | 69,551 | 11.3% | 22.0% | 39.1% | 36.8% to 41.4% |
| 15+10 | All ratings | 7,108 | 212,119 | 13.9% | 28.3% | 38.7% | 37.6% to 39.9% |
| 15+10 | beginner (1100) | 1,082 | 29,428 | 12.1% | 28.5% | 28.1% | 25.5% to 30.8% |
| 15+10 | default (1700) | 1,109 | 35,147 | 14.9% | 28.1% | 49.7% | 46.7% to 52.6% |
| 15+10 | strong (2300) | 48 | 1,665 | 19.8% | 30.8% | 83.3% | 70.4% to 91.3% |
