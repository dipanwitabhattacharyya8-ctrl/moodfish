# Addendum U2: review timing (5 Dec 2026)

Each game reviewed in a fresh process, as the app does (`python -m moodfish.review.cli <game> --narrator off`), on this PC with nothing else running. Times in seconds. "Loading" is the book, opening list and Maia; Python's own start-up (about 1 s) is in the wall time only.

| Game | Plies | Findability depth | Wall | Loading | Main search | Maia | Findability searches |
|---|---|---|---|---|---|---|---|
| The app's 10+0 test game (beginner) | 42 | 20 | 54.6 | 2.3 | 4.3 | 0.2 | 47.2 |
| A site game | about 50 | 20 | 10.4 | 2.3 | 3.2 | 0.2 | 4.3 |
| A default 10+0 report game | 90 | 20 | 12.8 | 2.3 | 3.7 | 0.2 | 6.1 |
| The app's 10+0 test game (beginner) | 42 | **18** | **29.4** | 2.2 | 4.4 | 0.2 | 22.0 |
| A site game | about 50 | **18** | 8.5 | 2.3 | 3.1 | 0.2 | 2.4 |
| A default 10+0 report game | 90 | **18** | 9.7 | 2.3 | 3.7 | 0.2 | 3.1 |

- **Maia is not the slow part** (0.2 s). Findability's candidate searches are.
- **More engines don't help when one position is slow.** The app game's findability searches alone, timed apart: old settings (4 engines, 16 MB) 35.1 s; U2's (8 engines here, limited by free memory, 64 MB) 35.7 s at depth 20, 13.4 s at depth 18; 4 engines at depth 18, 15.9 s. One lopsided position (a forced mate or a 13-16 pawn lead, with 10 candidate moves) takes most of the time at depth 20.
- **So findability now searches to depth 18** (`[review] findability_depth`, U2's fallback). The main search stays at depth 20.
- **Depth 18 changed no band.** Of 22 key moments in the three games, the key moments were the same and three findability figures moved by 3-11 points (42 -> 39, 68 -> 57, 36 -> 27), each staying in its band.
