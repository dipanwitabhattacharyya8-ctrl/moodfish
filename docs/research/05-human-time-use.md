# 05. How humans use the clock vs moodfish/timing.py and timeman.py (research, 11 Dec 2026)

Read-only comparison. Nothing here changes play; every gap below is a post-v1.0 candidate that would need an M7-style re-measure.

## Summary (for the planning chat)
1. Moodfish's model (log-normal share of time left, per cell book/exit/phase × complexity, fitted per class and band; 4% long thinks; zeitnot cap; band p99.9 start cap) matches the main published facts: spread grows with the mean, long tails, inverted-U over the game. No urgent fix.
2. Biggest gap G1: think time ignores **how much a deeper look would change the evaluation** (Russek et al. 2025: move time rises with it across 519M Lichess moves). Moodfish's complexity is Maia entropy only. Fix: add a Stockfish-derived term (eval swing between a shallow and a deeper probe) to the complexity cell. Think time is planned before the main search (decide.py ~line 380 vs ~476), so this needs an extra cheap probe or a reorder. Effort M; changes play.
3. Gap G2: no **memory of its own recent tempo** (Sigman 2010: successive move times correlate). Fix: AR(1) on log think share, rho fitted from the Lichess slices already downloaded. Effort S-M.
4. Gap G3: **instant obvious moves** (recaptures, only-sensible moves) are not instant; only a single legal move is. This is S4 "clock texture", already parked. Effort S-M.
5. Gaps G4-G6 smaller: no reaction to the **opponent's clock**, log-normal vs power-law tail, timeman.py's 30-move default horizon when no `movestogo` is sent, and no `movestogo` in timing.py (classical TCs only).
6. Decision needed: which of G1-G3 go into the post-v1.0 roadmap (13-roadmap-after-v1.md ranks G1 and G3 high).
7. Ready to build: none before M7c; G2 and G3 can be fitted from existing data with no new downloads.

## What Moodfish does today (from code, branch milestone-1-core-engine at b8f3acd)
- `timing.py`: per move (drawn in decide.py's context before the main search), share of time left ~ log-normal(mu, sigma) per cell (book / book-exit / phase × complexity bin from Maia policy entropy), fitted per time-control class and band (Lichess). Long think: p = 0.04 per out-of-book move, share drawn from the cell's top decile. Caps: `max_clock_share` 0.5, `max_start_share` 0.4, band p99.9 of start share. Zeitnot when time left < 10% of (start + 40 × inc): share capped at 0.15 of clock, jitter 0.3. Only-legal-move: instant.
- `timeman.py`: search budget = remaining/30 + 0.75 × inc, cap 20% of remaining; separate from the human think time (the engine waits out think_ms, uci.py ~555, unless SimulateTime is on).

## Human findings
| Finding | Source | Moodfish today |
|---|---|---|
| Time rises with **value of computation**: how much deeper thought changes the best-move value (SF depth 15 vs depth 1); concave (≈ square root); stronger players respond more; expected (uncertain) value fits better than actual | Russek et al., Cognitive Science 49(10) e70119, 25 Oct 2025; Lichess 2019, 12.5M games, 519M moves, plies 15-75 | Complexity = Maia entropy only (G1) |
| **Cost of time is nonlinear and depends on time left**; human move times vary less with time left than the optimal policy predicts (non-monotonic: fastest at start and end) | Russek et al. 2025 | Share of time left + zeitnot cap: roughly right |
| Move-time distributions have **long tails** (power-law in opening and endgame; longer tails in middlegame; log-normal not tested) | Sigman et al., Frontiers in Neuroscience 4:60, 7 Oct 2010; FICS 3+0 games from a 2.8M-game FICS database (subset size not stated) | Log-normal + 4% long-think mixture (G5, partly covered) |
| **Inverted-U** over the game; strong players (>1900) faster in the opening, slower in the middlegame | Sigman 2010 | Phase cells per band: covered |
| **SD ∝ mean**, steeper for stronger players | Sigman 2010 | Log-normal gives this: covered |
| **Successive move times positively correlated**, distant ones negative (budgeting) | Sigman 2010 | Independent draws (G2) |
| White's and Black's times correlate (players match tempo) | Sigman 2010 | No opponent-clock input (G4) |
| Under ~30 s, quick moves are more efficient than long ones | Sigman 2010 | Zeitnot cap + Q1 slips: covered in spirit |
| Clock state helps predict rating (MAE −57 pts with clock input) | Omori, Tadepalli, arXiv 2409.11506, 16 Nov 2024 | Timing is per band: covered |
| In critical time trouble humans think ~1.2 s per move; a time-blind model would take 3.1 s; quality drops 60 → 136 CPL | Dziwniel, Lu, arXiv 2611.33106, 24 Nov 2026 | Zeitnot cap 0.15 of clock + penalty; one threshold, not graded |

## Gaps (ranked by likely human-likeness gain)
- **G1 Eval-driven think time.** Add `swing = |eval(depth d) − eval(depth 1)|` of the best move as a second complexity axis or a multiplier ≈ sqrt(swing). Today think time is drawn before the main search, so either run a cheap two-depth probe first (extra Stockfish time per move, small at low depth) or draw think time after the search. Effort M. Risk: re-fit of cells; overlaps with the long-think trigger; adds latency on fast clocks.
- **G2 Tempo memory.** log share_t = model + rho × residual_{t−1}; rho per class from the Lichess slices (no new download). Effort S-M. Risk low.
- **G3 Instant obvious moves.** Recapture of a just-captured piece with clear best, or Maia top prob ≥ ~0.9 after a forcing move → draw from a fast cell (fit from data: humans' sub-second recaptures). S4, parked. Effort S-M.
- **G4 Opponent's clock.** Small pull toward the opponent's recent tempo; speed up when opponent is low (flagging attempts). Effort M; needs data fit.
- **G5 Tail shape.** Compare fitted log-normal+long-think tail with the empirical tail per cell (p99, p99.9) in the existing yardstick; only refit if the human-tells report flags it. Effort S to check.
- **G6 timeman.py horizon.** /30 is only the default when no `movestogo` is sent (timeman.py uses `movestogo` when given); ignores game phase; fine for blitz/rapid (Lichess has no classical repeating TCs). Only matters for search budget, not visible think time. Effort S; low value.

## Sources
- Russek et al., "Time spent thinking in online chess reflects the value of computation", Cognitive Science 49(10) e70119, 25 Oct 2025: https://onlinelibrary.wiley.com/doi/10.1111/cogs.70119 (PMC copy read 11 Dec 2026)
- Sigman et al., "Response time distributions in rapid chess: a large-scale decision making experiment", Frontiers in Neuroscience 4:60, 7 Oct 2010: https://www.frontiersin.org/journals/neuroscience/articles/10.3389/fnins.2010.00060/full
- Omori, Tadepalli, "Chess Rating Estimation from Moves and Clock Times Using a CNN-LSTM", arXiv 2409.11506, v2 16 Nov 2024: https://arxiv.org/abs/2409.11506
- Dziwniel, Lu, "Temporal Conditioning for Human Behavioral Cloning in Chess", arXiv 2611.33106, 24 Nov 2026: https://arxiv.org/pdf/2611.33106
- Repo: moodfish/timing.py, moodfish/timeman.py, moodfish/uci.py, BUILD_BRIEF.md S4 (read 11 Dec 2026).
