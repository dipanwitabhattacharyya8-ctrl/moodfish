# Lichess rapid to chess.com rating conversion (11 Dec 2026)

Research only. Used for Next Move's level labels, shown as **approximate** chess.com ratings.

## Answer

| Lichess rapid | chess.com rapid (approx.) | Likely range | chess.com blitz (approx., one source) |
|---|---|---|---|
| 1100 | **~600** | 500 to 750 | ~250 (below the table) |
| 1700 | **~1450** | 1380 to 1520 | ~1150 |
| 2000 | **~1900** | 1770 to 1990 | ~1650 |
| 2300 | **~2200** | 2150 to 2250 | ~2300 |
| 2500 | **~2350** | 2250 to 2450 | ~2700 |

Suggested labels: round to the nearest 50 and show with "about", for example "about 1450 chess.com rapid".

How sure each figure is:
- **1700, 2000:** all three sources have data; they differ by 140 and 250 points. Uncertainty about ±100.
- **2300:** two sources, 40 points apart, but small samples (21 people in one band). About ±100.
- **1100:** two sources (one with 15 people), one more extrapolated. About ±150.
- **2500:** one source (ChessGoals; its rows 2490 → 2340 and 2530 → 2375 bracket it). About ±150 to ±200.
- **Blitz column:** ChessGoals only, read from the same row as the rapid figure (its table is built around chess.com blitz). No source compares Lichess rapid with chess.com blitz directly. About ±200.

Whatever the table says, two players with the same Lichess rating often sit 100 to 300 points apart on chess.com (see the spreads below), so a label is a typical value, not a prediction for one player.

## Sources

| Source | Who is in it | Sample | Date | Method |
|---|---|---|---|---|
| [ChessGoals rating comparison](https://chessgoals.com/rating-comparison/) | Active profiles plus a survey; Lichess players need rating deviation under 150. The page doesn't say exactly how both-site pairs were found. | ~20,000 players in all; Lichess rapid N=1,066, Lichess blitz N=1,935 | "Updated July 2026" (page metadata Sep 2026) | Every column is mapped onto chess.com blitz (rank-based, nonparametric mapping per its 19 Nov 2020 method note; no polynomial is stated); Lichess rapid and chess.com rapid are read from the same row. "+/-" is where about half of players fall (Lichess rapid ±90, chess.com rapid ±115). |
| [Chess X-Ray](https://chessxray.com/blog/lichess-vs-chess-com-rating) | Same person on both sites, matched by profile links or same username plus an opening-similarity check; over 30 games in the time control on both sites in 6 months | 1,087 rapid pairs, 2,276 blitz pairs (from 176,702 players collected) | 16 Oct 2026 | Median chess.com rating per 100-point Lichess band; bands with under 30 players left out (none at 2200+ in rapid). |
| [Club Ladder](https://chessclubladder.com/ratings/lichess-vs-chesscom) | People who linked both accounts on that site | 283 rapid, 441 blitz (952 people) | Updated 11 Dec 2026 | Median and middle half per 200-point Lichess band; small bands left out (none at 2400+ in rapid). |

Left out: [PeekChess](https://peekchess.com/compare/lichess-to-chess-com-rating) (Nov 2026) re-publishes ChessGoals' July 2026 table, so it is not an independent source.

## Raw figures (Lichess rapid to chess.com rapid)

| Lichess rapid | ChessGoals (row) | Chess X-Ray (band median) | Club Ladder (band median, middle half, n) |
|---|---|---|---|
| ~1100 | no row; table starts at 1290 → 815 | 1100–1199 → 709 | 1000–1199 → 517 (432–744, n=15) |
| ~1700 | 1710 → 1380 | 1700–1799 → 1518 | 1600–1799 → 1413 (1256–1617, n=48) |
| ~2000 | 1990 → 1765 | 2000–2099 → 1984 | 2000–2199 → 2017 (1920–2077, n=62) |
| ~2300 | 2310 → 2165 | no band | 2200–2399 → 2204 (2083–2364, n=21) |
| ~2500 | 2490 → 2340 (2530 → 2375) | no band | no band |

ChessGoals' rows for chess.com blitz (same rows as above): 1290 → 500, 1710 → 1150, 1990 → 1650, 2310 → 2300, 2490 → 2700 (2530 → 2800).

## How the answer was formed

- Each source's figure was moved to the exact Lichess rating where the source uses bands: Chess X-Ray's bands are centred 50 points above the target, so its figures were read about 50 to 70 points lower; Club Ladder's 200-point bands are centred on the target, except at 2000 (its 2000–2199 band is centred 100 points above).
- The answer is near the middle of the sources, leaning to the larger samples. Where only ChessGoals has data (2500 and the blitz column), its rows were interpolated, and below its first row (1290) extended by the slope of its first rows.
- The sources disagree mainly because of method. Band medians (Chess X-Ray, Club Ladder) pull extreme ratings toward the average player, which makes the gap look smaller at the top and bottom; ChessGoals' row matching through chess.com blitz doesn't do that but adds the blitz-to-rapid step.
- Gaps shift over time: ChessGoals notes Lichess blitz came out about 30 points lower relative to chess.com than a year earlier. Re-check yearly.

## Limits

- None of these is a peer-reviewed study; all are websites with their own methods.
- Neither Lichess nor chess.com publishes an official conversion.
- Moodfish's labels are on the Lichess rapid scale (its human yardstick is Lichess 10+0, which Lichess counts as rapid), so the table converts that scale only.
