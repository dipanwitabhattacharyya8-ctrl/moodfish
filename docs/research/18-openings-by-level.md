# 18. Openings by rating vs Moodfish's repertoire design (research, 11 Dec 2026)

## Summary (for the planning chat)
1. Finding: every level uses **the same opening material**: one blended region book (`data/blend_book.json`, plies ≤ 30, ≥ 3 games), memory depth 6-15 plies, slip rate 0.05, 1-3 White systems, 1-2 Black defences, `consistent = true`. Only the seed (`level-<n>`) differs. The region players play like about 2000 on Maia's scale (BUILD_BRIEF O3), so the openings fit the 2000 level best and the 1100 and 2500 levels least.
2. Human evidence: stronger players stay longer in common or master lines (Comer 2021: master-line matches vs rating r = 0.37 in blitz; oortcloud_o 2023: the fast opening phase ends about move 10.0 for the weakest fifth vs 12.4 for the top fifth, units not stated). Beginners centre on 1.e4 but have a long tail of odd first moves; Black's replies get more varied with skill (Juarez 2026; Chowdhary et al. 2022).
3. Gap G1 (high value, effort S-M, Play): **memory depth per level** instead of one 6-15 range, fitted per band from the Lichess slices already on the PC (no new download).
4. Gap G2 (high, S, Play): **`consistent = true` makes each level open every game the same way** as White, and repeat whole lines against a repeating friend. Humans play even their favourite opening only 10-30% of the time (Chowdhary). Use `consistent = false`, or weight the first system (e.g. 60-70%).
5. Gap G3 (medium, S, Play): **in-book slip rate per level** (e.g. higher at 1100, lower at 2300-2500) instead of 0.05 everywhere; fit from the same slices.
6. Gap G4 (medium, M, Play, needs a locked decision changed): the 1100 level never plays low-rated openings (early queen raids, odd first moves) and 2500 has only club-level theory. A per-band Lichess book mixed into the region book would fix both, but section 2 locks "one blended style from 7 regions" for openings. Owner decision.
7. Gap G5 (enabler, S, no play change): the M7 yardstick starts at ply 17, so nothing measures opening human-likeness today. Add per band: book-exit ply distribution, first-move shares and line repetition across games, Moodfish vs Lichess slices.
8. Order: G5 first (measure), then G1-G3 as one M7-style tuning pass after M7c; G4 only if the owner reopens the locked decision.

## What Moodfish does (code at 90411b6, branch milestone-1-core-engine)
- `book.py`: positions keyed by EPD (transpositions match); `moves()` returns legal book moves with counts below `max_ply` (30) when the node has ≥ `min_games` (3) games; `choose()` picks by weight (plain book, used only when the repertoire is off).
- `corpus/blend.py`: the book counts only the region players' own moves; each region gets equal total weight, smoothed by `n / (n + 5)` per node.
- `repertoire.py` (A2, J3):
  - Seeded by player name (`level-<n>` in the apps, UCI `Player`), so a level keeps its repertoire in every game.
  - Counts: `white_systems` [1, 3] and `black_defenses` [1, 2], drawn once per player. White's systems start with different first moves, drawn by book counts without replacement.
  - On the player's turn: one memorised move per position (drawn once, weighted by book counts). On the opponent's turn: every book reply is covered.
  - Memory depth per line from `depth_range` [6, 15] plies, fixed per player and line (first four plies name the line).
  - `consistent = true`: always the first system per colour. With false, each game picks one system at random.
  - `decide.py`: from ply 2, a slip with chance `in_book_error_rate` (0.05) hands the move to Maia at the level; leaving the lines (deviation, memory end, out of book) starts the exit think-time cells. Novelty is the pawn-structure distance from the lines (`novelty_scale` 8) and widens the limit by 40 cp above 0.6.
- None of these keys are set per level in the presets (CONFIG_REFERENCE.md `[repertoire]`: presets column empty).

## Human findings
| Finding | Source | Moodfish today |
|---|---|---|
| Matches with master-game lines rise with rating in blitz (slope +30.7 rating points per matched move, r = 0.37, R² 0.14); ECO-book matches barely (r = 0.08); in bullet, ECO matches fall with rating | Comer, blog, 16 Feb 2021 (modified 8 Aug 2021); Lichess Apr 2017, 11,562 blitz and 5,555 bullet games | Same depth for all levels (G1) |
| The fast opening phase (time-based) ends later for stronger players: 9.96, 11.28, 12.02, 12.13, 12.36 (weakest to strongest fifth; units not stated, most likely move numbers); spread similar across groups | oortcloud_o, Lichess blog, 21 Jul 2023; Lichess 3+0 and 3+2, Jun 2023; author calls it incomplete | 6-15 plies (moves 3-8) memorised; then the exit cells |
| Novices (1000-1200) are highly predictable and centre on 1.e4; 2000+ spread over 1.d4, 1.c4, 1.g3 | Juarez, SSRN, posted 20 Jul 2026; 302,812 Lichess games; no per-band figures in the abstract | First moves drawn from region book counts at every level (G4) |
| White's first move is more varied for weaker players (a tail of odd moves); Black's replies to 1.e4/d4/c4/e3 are more varied for stronger players | Chowdhary, Iacopini, Battiston, arXiv 2207.07780, 15 Jul 2022 (Sci. Rep. 2023); Lichess blitz 2013-2016, 123M games | One memorised reply per position, region-weighted (G4) |
| Players play their favourite opening only 10-30% of the time; experts lean on a favourite more, but are bimodal, and switch main openings between games more than beginners | Chowdhary et al. 2022 | `consistent = true`: same system every game (G2) |
| Opening diversity falls over a player's career (first 3,000 games) | Chowdhary et al. 2022 | Fixed repertoire per player; fine for a stable level |

Caveats: Comer's and oortcloud_o's studies are blog posts with simple methods; oortcloud_o measures fast play, not memorised theory. Juarez's abstract gives no numbers. Together they agree on direction (longer, more varied theory with rating), not on exact depths, so G1-G3 should be fitted from data, not copied from these numbers.

## Gaps that matter for the five levels
- **1100:** too-correct openings: region-weighted first moves and replies, 6-15 plies of memory, 5% slips. Humans at 1100 leave common lines earlier and play more odd moves. G1, G3, G4.
- **1700:** closest after 2000; still one depth range and no variety across games. G1, G2.
- **2000:** best fit to the book's own players (O3). G2 only.
- **2300 / 2500:** region book is weaker than these levels (about 2000 Maia), memory ends by ply 15, and the book stops at ply 30. Strong humans follow master lines longer. G1 (longer depth), G4 (master or 2500-band lines).

## How to fit G1-G3 without new downloads (sketch)
1. Data: the Lichess 10+0 slices already on the PC (`X:\Moodfish\downloads\lichess`, 2025-09, fetched by `tools/lichess_baseline.py`), bands 1100/1700/2000/2300/2500 as in the M7 yardstick.
2. Per band, build a move tree of the band's own games (plies ≤ 30). For each game side, the **book-exit ply** is the first own move into a position seen fewer than N times in that band (N = 3, as `min_games`). Median and IQR → `depth_range` per level (G1).
3. **Slip rate:** share of own moves inside the tree that are not the side's most common move there, minus what the memorised-move draw already produces → `in_book_error_rate` per level (G3).
4. **Variety:** for players with ≥ 10 games as White, share of games with their most common first two plies → target share for the first system (G2).
5. Run the same three measures on Moodfish games per level (G5) before and after.
6. Lichess's explorer can filter by rating group, but its API now requires authentication (Lichess blog title, page not readable by the fetch service), so the slices are the practical source.

## Sources
- Comer, "Relationship Between Chess Opening Knowledge and Player Rating", 16 Feb 2021 (modified 8 Aug 2021): https://adambcomer.com/blog/chess-analysis/
- oortcloud_o, "How long is an opening?", Lichess blog, 21 Jul 2023: https://lichess.org/@/oortcloud_o/blog/how-long-is-an-opening/Kwxe88CS
- Juarez, "Multivariate Analysis of Opening Predictability in Digital Chess", SSRN 7011658, written 25 Jun 2026, posted 20 Jul 2026: https://papers.ssrn.com/sol3/papers.cfm?abstract_id=7011658
- Chowdhary, Iacopini, Battiston, "Quantifying human performance in chess", arXiv 2207.07780, 15 Jul 2022 (Scientific Reports 2023): https://arxiv.org/pdf/2207.07780
- Lichess, "The opening explorer now requires authentication" (thibault's blog; title only, not readable here): https://lichess.org/@/thibault/blog/the-opening-explorer-now-requires-authentication/FSWh9Zg3
- Repo: `moodfish/repertoire.py`, `moodfish/book.py`, `moodfish/corpus/blend.py`, `moodfish/decide.py`, `docs/CONFIG_REFERENCE.md`, BUILD_BRIEF.md section 2, A2, J3, O3, Z (read at 90411b6, 11 Dec 2026).
