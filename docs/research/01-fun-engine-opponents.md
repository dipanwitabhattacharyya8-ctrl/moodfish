# 01. Fun engine opponents for Next Move (research, 11 Dec 2026)

## Summary (for the planning chat)
1. Recommend: add a **Review button** after each Next Move game, reusing `moodfish-review` (narrator off by default). Highest value per effort. Effort: S (0.5-1 day, app side only).
2. Recommend: **auto level suggestion** per friend: start at a placement level, move ±50-100 after each game by result (Elo-style, K small), always shown and overridable. Effort: S-M (1-2 days, app side; no engine change).
3. Recommend: **"what would players at your level play?" hint**: Maia at the friend's level (not Stockfish best). Novel, fits Moodfish's identity. Effort: M (2-3 days; needs a sidecar call from the app).
4. Recommend: **post-game "why it went wrong for Moodfish"**: show Moodfish's own decision log (book / tilt / blind spot / misclick / time trouble) in plain words. Effort: S-M; data already logged (`LogFile`).
5. Decision needed: takebacks: unlimited, N per game, or only in "friendly" games (no result recorded)? Next Move already reports `undo_ok: true` (HANDOFF.md self-test), so this is a policy choice, not a build.
6. Decision needed: show Moodfish's mood (form/tilt) live, or only after the game? Live adds fun; after-game avoids exploiting it.
7. Park: chat/banter personas (LLM), handicap/odds games, multiple named personalities. Lower value or higher risk; see ranking.
8. Not ready: anything needing new strength labels waits for M7c (level relabel).

## What makes engine opponents enjoyable (evidence)
- **Believable mistakes beat random ones.** Chessiverse: players are "remarkably forgiving of their own blunders" but expect bots to make "smart mistakes"; a bot that randomly drops a piece "feels wrong"; they built a "Move Curator" that flags unnatural moves for a stronger engine to approve or reject (Chessiverse blog, published 19 Sep 2025, updated 29 Apr 2026). Moodfish already does this (Maia proposes, Stockfish vetoes; blunders are Maia's likeliest losing moves, S2 blind spots).
- **Beginners find classic bots bizarre.** CMU on Allie: "For beginners, it's not interesting or instructive to play against chess bots because the moves they make are often bizarre and incomprehensible" (CMU news, 5 Aug 2025). Allie played ~10,000 Lichess games.
- **Level match matters more than level label.** Allie's human study: adaptive search had mean calibration error 49 Elo vs 146 for Maia across 200-Elo opponent bins, 7,483 games vs 2,412 players (Zhang et al., arXiv 2410.03893, 4 Oct 2024, ICLR 2025).
- **Hidden adaptation can raise immersion.** Denisova and Cairns, CHI PLAY 2015 (Oct 2015): a hidden adaptive timer raised total immersion 121.1 vs 113.5 (p = 0.010, n = 42); no player noticed it. Effect of disclosing adaptation untested. Caveat: shooter game, not chess; small n.
- **Casual-player features the market leads with** (Chessiverse comparison page, published 28 Apr 2026, modified 9 Sep 2026; vendor-written, treat as marketing): guided hints "from a nudge to a full explanation", post-game review with critical moments, no rating stress, personalities. Chess.com: hints on some bots; "Play vs Coach" bots that comment on moves (chess.com announcement, undated). Chess.com themed AI bot personas, one pitched for "chess conversation" (chess.com news, updated 18 Feb 2023; chat itself not described).
- **Personality is measured, not designed** at Chessiverse: run thousands of bot games, measure aggression/positional/tactical/risk/endgame, then label (same blog). Moodfish's equivalent: the region blend and presets; labels could come from `tools/human_tells.py`-style metrics.

## Ranked ideas for Next Move (friends of all strengths)
Value = fun for mixed-strength friends; Effort S < 1 day, M 1-3 days, L > 3 days; Risk = chance it changes play or breaks M7 rules.

| # | Idea | Value | Effort | Risk | Notes |
|---|---|---|---|---|---|
| 1 | Review button after a game (existing review pipeline, HTML page) | High | S | Low | Narrator optional; Qwen3.5-9B passes R9 after retry 97.2% (reports/addendum-u-narrator-and-findability.md). Needs `isready` warm-up for the 84 MB book (V4). |
| 2 | Auto level per friend (placement + per-game nudge, shown) | High | S-M | Low | App stores a per-friend level; engine untouched (BaseElo/Player options). Use expected score from rating difference; K about 32-50 on the app's 700-2700 scale. |
| 3 | Level-appropriate hint: Maia's top move at the friend's level, plus "a strong player would play X" on second tap | High | M | Low | Needs a Maia call from the app (sidecar or a second engine instance with Maia only). Hint count limit per game. |
| 4 | Takebacks policy (undo exists) | Med-High | S | Low | Suggest: unlimited in "friendly", none in "rated-with-Moodfish". Record takebacks in the PGN comment so reviews can mark them. |
| 5 | Post-game "Moodfish's side": its slips explained from its decision log | Med-High | S-M | Low | Already logged: kinds book, only, normal, blunder, misclick, slip (time trouble), plus tilt and blind-spot fields in each decision's details. Friends see the engine is human-like on purpose. |
| 6 | Mood indicator (form/tilt), after the game or live | Med | S | Low-Med | Live display lets players exploit tilt; after-game is safer. Decision needed. |
| 7 | Win-chance bar for the friend (Lichess win% from eval) | Med | S | Low | Formula in 02-game-review-and-narration.md; optional, off by default (spoils the game for some). |
| 8 | Odds games (piece odds, time odds) | Med | M | Med | Needs FEN start + repertoire off; GUI side. Repertoire assumes the start position. |
| 9 | Named personas (region presets as "players": e.g. aggressive / solid) | Med | M-L | Med | Needs measured style differences first; region blend is one style by design (section 2 locked decision). Park until after v1.0. |
| 10 | Chat/banter via the local LLM | Low-Med | M | Med | Hallucination risk (see 02); RAM contention with review. Park. |

## Gaps / unknowns
- Next Move's source is outside the repo (`X:\Moodfish\next-move`); its current features beyond the HANDOFF.md self-test (profiles, strength 700-2700, "Let Moodfish blunder", undo) are unverified here.
- No user study of Moodfish itself; the planning chat could log per-friend completion and rematch rates in the app as a fun proxy (local only).

## Sources
- Chessiverse, "How We Build Human-Like Chess Bots", 19 Sep 2025 (updated 29 Apr 2026): https://chessiverse.com/blog/how-we-build-human-like-chess-bots
- Chessiverse, "Best Chess Platform for Casual Players in 2026", 28 Apr 2026 (modified 9 Sep 2026): https://chessiverse.com/compare/best-chess-platform-for-casual-players
- CMU News, "Allie chessbot", 5 Aug 2025: https://www.cs.cmu.edu/news/2025/allie-chessbot
- Zhang, Jacob, Lai, Fried, Ippolito, "Human-aligned Chess with a Bit of Search", arXiv 2410.03893, 4 Oct 2024 (ICLR 2025 poster): https://arxiv.org/pdf/2410.03893
- Denisova, Cairns, "Adaptation in Digital Games", CHI PLAY 2015 (Oct 2015): https://www-users.york.ac.uk/~pc530/pubs/Denisova_CHIPLAY15.pdf
- Chess.com, "NEW: Play vs Coach" (undated): https://www.chess.com/announcements/view/new-play-vs-coach
- Chess.com, "Battle Against The A.I. Bots!", updated 18 Feb 2023: https://www.chess.com/news/view/chesscom-ai-bots
