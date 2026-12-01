# Milestone 3 in plain English

*1 December 2026. Rounded totals only: nothing here quotes a game, and the files it describes (the games, the blended book, the style weights and the corpus report) are not in this repository (Addendum G).*

## What was built
A pipeline (`python tools\build_corpus.py all`, code in `moodfish/corpus/`) that turns the downloaded games into three things the engine can use:

- **A corpus** of about 780,000 checked, de-duplicated games in which at least one player counts for one of the seven regions (France, Bengal, Singapore, Malaysia, China, South Korea, Japan),
  plus about 20,000 baseline master games (both players rated 2300 or more). It read about 13.5 million games in a few minutes.
- **A blended opening book** of about 400,000 positions up to ply 30 (at least three games each, only the region player's moves, each region's own move counts kept for milestone 3.5).
- **Style weights** for captures, checks, castling and pawn moves, and measurements of other habits.

The engine uses them with the preset `config-blended.toml`. A 200-game test report with that preset passed everything it can check, used the book in every game and had no errors.

## Findings
1. **The book is not equal in practice.** Every region has equal weight at each position, but a region can only speak where it has games. Where two or more regions overlap, France holds about 46% of the weight
   on average and China about 27%; the others hold roughly 1% to 11%, and South Korea appears in only a small part of the book. Thin regions drop out of deep positions. This is the blend the data supports.
2. **The style weights are nearly neutral** (0.96 to 1.07). Compared at the same strength (2300 and above), these regions' basic habits barely differ from masters'. An earlier version that mixed strengths gave
   castling a weight of about 0.7; that was skill plus a sample-size mistake, both fixed and tested. Sacrifices could not be measured (they need Stockfish evaluations).
   Because base Maia shows no regional style, retraining Maia on the blend (milestone 6) is the only planned route to a regional playing style beyond the openings.
3. **Bannerjee and Ghatak** (Calcutta, 1848-1860, against John Cochrane) are already in Lumbra's Gigabase under several spellings, so no extra download was needed.
4. **Who counts is the weakest part.** Modern games are matched by FIDE ID, older ones by unambiguous name, and players who changed federation are counted under their current federation unless they are listed in
   `data/players_exceptions.csv`. See Addendum I6 and the HANDOFF notes for the audit and the remaining error.

## Credits and terms
The games come from Lumbra's Gigabase (lumbrasgigabase.com, CC BY-NC 4.0, credit required), The Week in Chess (personal use only), Lichess official broadcasts (CC BY-SA 4.0) and PGN Mentor, with the FIDE player list
used to assign federations (not republished). Maia-3 is by CSSLab, University of Toronto; Stockfish by the Stockfish developers. Everything built from these games is for **non-commercial use only**.
