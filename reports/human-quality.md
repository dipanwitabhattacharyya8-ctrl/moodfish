# Lichess Human Quality Yardstick (Addendum Z3)

- **Source:** `huggingface.co/datasets/Lichess/standard-chess-games` (CC0-1.0), month `2025-09`, `1,237,000` games scanned.
- **Download:** `row_group_slices`, 954.5 MB HTTP total (485.0 MB extra beyond W3 baseline). Each whole parquet file in 2025-09 is 949-1021 MB (above the 470 MB cap), so contiguous initial row groups were sliced across 8 evenly spaced shards of 2025-09 via HTTP Range requests. Added 6 extra 2025-09 slices (485.0 MB extra HTTP <= 485 MB cap) for 2500 band.
- **Filter:** rated games with `Termination` in `{Normal, Time forfeit}`; side within ±100 of aim, opponent within ±200 of side; Z3 moves: `ply >= 17`, non-forced, judged `|eval| <= 400` cp before the move, clock `>= 60 s` (`< 60 s` shown apart); loss capped at 1000 cp; Maia-3 at band aim for both sides.
- **Judge:** Stockfish depth 12 (re-judged at depth 20 on 100+ cp loss).

## Z3 Quality Measures (>= 60 s left)

| Band | Sides | Moves | 50+ cp | 100+ cp | 150+ cp | 300+ cp | Mean loss | SF Top-1 | Maia mean p | Maia Top-1 | Engine-only (<5%) |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| beginner (1100) | 300 | 1,801 | 38.5% (36.3% to 40.7%) | 27.0% (25.0% to 29.1%) | 23.1% (21.2% to 25.1%) | 14.0% (12.5% to 15.7%) | 122.5 (112.3 to 132.7) | 36.4% (34.2% to 38.6%) | 38.3% (36.9% to 39.6%) | 52.5% (50.2% to 54.8%) | 0.7% (0.4% to 1.2%) |
| default (1700) | 300 | 4,074 | 32.8% (31.4% to 34.3%) | 19.3% (18.1% to 20.5%) | 15.7% (14.6% to 16.9%) | 8.0% (7.2% to 8.8%) | 79.1 (74.3 to 84.0) | 38.6% (37.2% to 40.1%) | 43.9% (42.9% to 44.9%) | 56.9% (55.3% to 58.4%) | 0.4% (0.2% to 0.6%) |
| 2000 (2000) | 300 | 4,717 | 26.4% (25.2% to 27.7%) | 14.1% (13.2% to 15.1%) | 11.1% (10.3% to 12.1%) | 5.4% (4.8% to 6.0%) | 58.4 (54.7 to 62.1) | 40.7% (39.3% to 42.1%) | 45.7% (44.8% to 46.6%) | 58.5% (57.1% to 59.9%) | 0.4% (0.3% to 0.7%) |
| strong (2300) | 300 | 5,347 | 22.1% (21.0% to 23.2%) | 10.5% (9.7% to 11.3%) | 8.7% (8.0% to 9.5%) | 4.1% (3.6% to 4.7%) | 47.5 (44.3 to 50.7) | 46.1% (44.7% to 47.4%) | 47.5% (46.6% to 48.3%) | 59.4% (58.0% to 60.7%) | 0.7% (0.5% to 0.9%) |
| master (2500) | 487 | 10,378 | 16.9% (16.2% to 17.7%) | 7.2% (6.7% to 7.7%) | 5.6% (5.2% to 6.1%) | 2.4% (2.1% to 2.7%) | 32.3 (30.6 to 33.9) | 49.6% (48.6% to 50.5%) | 46.4% (45.8% to 47.0%) | 57.5% (56.6% to 58.5%) | 1.7% (1.4% to 1.9%) |

## 2500 Band Split by Time Control (>= 60 s left)

| Band | Sides | Moves | 50+ cp | 100+ cp | 150+ cp | 300+ cp | Mean loss | SF Top-1 | Maia mean p | Maia Top-1 | Engine-only (<5%) |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 2500 (10+0 only) | 424 | 8,856 | 17.9% (17.1% to 18.7%) | 7.9% (7.3% to 8.5%) | 6.1% (5.6% to 6.6%) | 2.6% (2.2% to 2.9%) | 34.3 (32.5 to 36.2) | 49.6% (48.6% to 50.6%) | 46.9% (46.3% to 47.6%) | 58.4% (57.4% to 59.4%) | 1.5% (1.2% to 1.7%) |
| 2500 (10+5 + 15+10) | 63 | 1,522 | 11.2% (9.7% to 12.9%) | 3.4% (2.6% to 4.4%) | 2.7% (2.0% to 3.6%) | 1.2% (0.7% to 1.9%) | 20.2 (17.0 to 23.4) | 49.5% (47.0% to 52.0%) | 43.2% (41.6% to 44.8%) | 52.6% (50.1% to 55.1%) | 2.8% (2.0% to 3.7%) |
| 2500 (combined) | 487 | 10,378 | 16.9% (16.2% to 17.7%) | 7.2% (6.7% to 7.7%) | 5.6% (5.2% to 6.1%) | 2.4% (2.1% to 2.7%) | 32.3 (30.6 to 33.9) | 49.6% (48.6% to 50.5%) | 46.4% (45.8% to 47.0%) | 57.5% (56.6% to 58.5%) | 1.7% (1.4% to 1.9%) |

## Z3 Time-Trouble Moves (< 60 s left, shown apart)

| Band | Sides | Moves | 50+ cp | 100+ cp | 150+ cp | 300+ cp | Mean loss | SF Top-1 | Maia mean p | Maia Top-1 | Engine-only (<5%) |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| beginner (1100) | 300 | 20 | 25.0% (11.2% to 46.9%) | 10.0% (2.8% to 30.1%) | 5.0% (0.9% to 23.6%) | 5.0% (0.9% to 23.6%) | 67.8 (-29.5 to 165.1) | 50.0% (29.9% to 70.1%) | 61.0% (50.6% to 71.4%) | 90.0% (69.9% to 97.2%) | 0.0% (0.0% to 16.1%) |
| default (1700) | 300 | 77 | 19.5% (12.2% to 29.7%) | 18.2% (11.2% to 28.2%) | 16.9% (10.1% to 26.8%) | 13.0% (7.2% to 22.3%) | 96.6 (46.4 to 146.9) | 42.9% (32.4% to 54.0%) | 47.0% (40.4% to 53.6%) | 66.2% (55.1% to 75.8%) | 0.0% (0.0% to 4.8%) |
| 2000 (2000) | 300 | 228 | 16.7% (12.4% to 22.0%) | 11.0% (7.5% to 15.7%) | 9.6% (6.5% to 14.2%) | 5.3% (3.0% to 9.0%) | 55.4 (34.6 to 76.2) | 39.9% (33.8% to 46.4%) | 55.9% (51.8% to 59.9%) | 67.1% (60.8% to 72.9%) | 0.9% (0.2% to 3.1%) |
| strong (2300) | 300 | 322 | 25.8% (21.3% to 30.8%) | 15.2% (11.7% to 19.5%) | 14.0% (10.6% to 18.2%) | 7.5% (5.1% to 10.9%) | 70.0 (52.1 to 87.9) | 40.4% (35.2% to 45.8%) | 48.8% (45.3% to 52.3%) | 62.1% (56.7% to 67.2%) | 0.9% (0.3% to 2.7%) |
| master (2500) | 487 | 836 | 15.2% (12.9% to 17.8%) | 8.6% (6.9% to 10.7%) | 8.3% (6.6% to 10.3%) | 5.1% (3.8% to 6.9%) | 42.7 (33.9 to 51.4) | 48.3% (45.0% to 51.7%) | 47.8% (45.7% to 50.0%) | 60.5% (57.2% to 63.8%) | 1.0% (0.5% to 1.9%) |

## Band 2000 (aim 2000, 10+0 game-level)

- Game sides at 10+0: **25,517** (wins 12,122, draws 1,468, losses 11,927).
- Losses (11,927): mate 2,220 (18.6%), resignation 8,254 (69.2% of all losses; **78.8%** of non-time losses, 95% CI 78.0% to 79.6%), time 1,453 (12.2%, 95% CI 11.6% to 12.8%).
- Draws (1,468, **5.8%**, 95% CI 5.5% to 6.0%): repetition 721 (49.1%), stalemate 132 (9.0%), insufficient_material 331 (22.5%), 50_moves 14 (1.0%), agreement 270 (18.4%).

| Clock left at end (share of 10 min) | Sides | Mean | 95% CI | Mix |
|---|---:|---:|---:|---:|
| Overall | 25,331 | 49.1% | 48.7% to 49.4% | 100.0% |
| Result: win | 12,032 | 53.4% | 52.9% to 53.9% | - |
| Result: draw | 1,455 | 34.7% | 33.4% to 35.9% | - |
| Result: loss | 11,844 | 46.5% | 45.9% to 47.0% | - |
| Plies <=60 | 10,435 | 68.5% | 68.1% to 69.0% | 41.2% |
| Plies 61-90 | 8,065 | 42.5% | 42.0% to 42.9% | 31.8% |
| Plies 91-120 | 4,360 | 30.3% | 29.7% to 31.0% | 17.2% |
| Plies >120 | 2,471 | 21.6% | 20.8% to 22.3% | 9.8% |

- **Judged lost games (300):** hopeless moves at end = **0.40** (95% CI 0.22 to 0.58); resigned = 0.27 (201), mated = 0.80 (60), time = 0.44 (39).
- **Premature resignations (judge >= 10% win):** 35 of 201 (**17.4%**, 95% CI 12.8% to 23.3%).

## Band 2500 / Master (aim 2500, 10+0 game-level)

- *Note:* reached 424 of 3000 target sides before hitting the download cap (424 sides).
- Game sides at 10+0: **424** (wins 233, draws 43, losses 148).
- Losses (148): mate 31 (20.9%), resignation 104 (70.3% of all losses; **77.0%** of non-time losses, 95% CI 69.3% to 83.3%), time 13 (8.8%, 95% CI 5.2% to 14.4%).
- Draws (43, **10.1%**, 95% CI 7.6% to 13.4%): repetition 20 (46.5%), stalemate 3 (7.0%), insufficient_material 10 (23.3%), 50_moves 0 (0.0%), agreement 10 (23.3%).

| Clock left at end (share of 10 min) | Sides | Mean | 95% CI | Mix |
|---|---:|---:|---:|---:|
| Overall | 424 | 33.7% | 31.2% to 36.2% | 100.0% |
| Result: win | 233 | 38.2% | 34.8% to 41.5% | - |
| Result: draw | 43 | 22.5% | 16.0% to 29.0% | - |
| Result: loss | 148 | 29.9% | 25.7% to 34.1% | - |
| Plies <=60 | 117 | 59.1% | 55.2% to 63.0% | 27.6% |
| Plies 61-90 | 141 | 36.1% | 32.8% to 39.3% | 33.3% |
| Plies 91-120 | 71 | 16.6% | 12.8% to 20.4% | 16.7% |
| Plies >120 | 95 | 11.7% | 9.0% to 14.4% | 22.4% |

- **Judged lost games (148):** hopeless moves at end = **0.48** (95% CI 0.21 to 0.75); resigned = 0.19 (104), mated = 1.52 (31), time = 0.31 (13).
- **Premature resignations (judge >= 10% win):** 19 of 104 (**18.3%**, 95% CI 12.0% to 26.8%).
