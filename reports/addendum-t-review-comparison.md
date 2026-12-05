# Game review: the 3.6 run against Addendum T's run (5 Dec 2026)

Both runs review the same 30 games: 10 of Moodfish's own test games from the revised-Q 10+0 runs (checked against their logs) and 20 samples (your app and site games, topped up with test games). Ratings are on Maia's (Lichess) scale. The review folders themselves are git-ignored, because they hold your games.

- 3.6: `reports/reviews/20261204-samples-no-narrator` (narrator off: it was never measured, see HANDOFF).
- Addendum T: `reports/reviews/20261205-samples-t-narrator` (narrator on: Qwen3.5-9B in LM Studio). **These are the 20 reviews to score.**

| | 3.6 | Addendum T |
|---|---|---|
| Inaccuracies / mistakes / blunders (all 30 reviews) | 149 / 60 / 166 | 189 / 79 / 178 |
| Classed moves with a forced mate on the board | 13 | 81 |
| Pattern "walking into mate" | 8 | 49 |
| Pattern "missed mate" | 5 | 32 |
| Book moves | 192 | 192 |
| Moodfish's logged blunders and slips that got a class (catch rate) | 13 of 25 | 15 of 25 |
| ...that were key moments | 9 of 25 | 9 of 25 |
| Narrator fact-check failures | not measured | 16 of 102 (15.7%): switched off by R9 |
| Time per review (mean / max) | 9.2 s / 17.4 s | 13.7 s / 24.0 s (with the narrator) |
| Both sides rated as R4 says | 30 of 30 | 30 of 30 |

**Notes**

- **More classes, mostly around mates (T1).** Lichess's mate rules class moves the capped scores ignored. A move that walks into a mate from an already lost position (worse than -10 pawns) is now an inaccuracy. Throwing a mate away while staying above +10 pawns is now an inaccuracy too. Before, both sides of such a move read the same capped 2.5% or 97.5%, so nothing was classed. Most of the 81 classed mate moves are these small cases: 48 inaccuracies, 18 mistakes and 15 blunders.
- **Catch rate.** Two more of Moodfish's time-trouble slips are now classed. The rest happened when the game was already decided.
- **The narrator's failures** are all of the old kinds, none from T3's new words:
  - 8: it wrote a class word itself ("This was a mistake").
  - 7: it used a placeholder it wasn't given (`{clock}`, `{pattern_sentence}`).
  - 1: it wrote "one".
  - Per R9, the narrator switches itself off once 100 narrations have been checked and more than 5% failed. That point came at the very end of this run. So almost every key moment shows the model's wording, except the 16 that failed, which keep the code's plain sentence. These counts belong to this run's folder; your own reviews keep theirs elsewhere, and the narrator is off by default. *Fix (your call):* tell the model again that it must use `{class_phrase}` and only the listed placeholders, then re-measure. Otherwise keep it off and use the plain sentences.
- **R4.** The app's PGNs carry Moodfish's level only in its name, "Moodfish (Beginner, about 1000 Lichess)". The site's names it as "Moodfish (Beginner: about 1000)". The review reads both. Neither writes WhiteElo or BlackElo. The only app game saved so far is unfinished, so it was refused (R8).
