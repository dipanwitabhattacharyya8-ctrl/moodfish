# Research fact-check: docs/research/01-08, 13 and docs/rating-conversion.md (2026-12-11)

## Summary (for the planning chat)
- Docs only, no code or play change. About 70 sources opened (57 cited links, plus extra pages and repo files where a claim cited nothing); 29 had something to correct, fixed with small edits.
- Labels: Next Move's rapid labels in rating-conversion.md are unchanged (~600, ~1450, ~1900, ~2200, ~2350). The blitz column moved: 1100 from ~400 to ~250, and 2500 from ~2650 to ~2700. ChessGoals' table brackets 2500 (2490/2530), so it is not extrapolated.
- Already built, so the status lines were updated: 03 recos 1, 2 and yardstick item 4 (1400 band, side bootstrap and same-month data are all in PR #21 / R30; only the rerun after M7c is left); 06 items 1, 3, 4 (chess<3 cap, Maia smoke test, narrator api_key; a clear 401 message is left).
- Weaker evidence: 02's Gemma 4 12B "for tone" bake-off has no sourced writing advantage (only multilingual); 04 Borrow 5 (Matilda engine features help mainly at 2800+, not 2500+); 05 G6 (timeman.py already uses movestogo when it is sent). No recommendation is reversed.
- Notable factual fixes: Denisova's game was a shooter, not a puzzle game; Allie's authors; Matilda's date is 23 Jun 2026; the time-conditioned model (25 Nov 2026) has released AGPL code and weights; "main driver" for value of computation was overstated (05, 13); Syzygy files have no stated licence; FIDE IDs ~28, not ~16.
- Unverified (left as written, see the end): Lichess 0.1/0.2/0.3 thresholds, chess.com Coach text in key moments, the Lichess broadcast CC BY-SA wording, the LM Studio 0.4.1 date and token-auth default, "SF 16+" as the first version with 20000 cp TB scores, the "3.4" parked-item label, and the 379/92 test count (not re-run).
- Ready to build: nothing new. Decision for the planning chat: keep or drop the Gemma 12B tone test.

## Method
Each file was read in full. Every cited URL was opened (arXiv abs/html where the PDF failed; PyPI JSON and GitHub releases for versions). Each figure, date, sample size, author, title and licence was compared with the source. Claims about the repo were checked against milestone-1-core-engine at 90411b6 (PR #21 merged). Fixes are the smallest edit that matches the source: a corrected figure, softer wording, or "(unverified)". Pages that refused access were not reached through caches or mirrors.

## Changes by file

### 01-fun-engine-opponents.md (7 sources, 3 OK)
- Chessiverse: quotes changed to the blog's wording ("remarkably forgiving of their own blunders", "smart mistakes", a bot that drops a piece "feels wrong"). The Curator flags unnatural moves for a stronger engine to approve or reject, rather than vetoing them itself.
- Denisova CHI PLAY '15: "puzzle game" → "shooter game" (the game is "Nightmares", an isometric shooter). 121.05 vs 113.50, p=0.010, n=42 confirmed.
- Chess.com bots: "themed chat" → themed personas, one pitched for "chess conversation"; the page doesn't describe chat. The source title is now "Battle Against The A.I. Bots!".
- Ranked idea 5: the decision kinds are book, only, normal, blunder, misclick and slip; tilt and blind spot are detail fields (decide.py).
- Allie authors: Zhang, Jacob, Lai, Fried, Ippolito (ICLR 2025 poster).

### 02-game-review-and-narration.md (10 sources, 2 OK)
- ACT-Eval: 55.5% is the overall sub-claim error rate, mostly board facts. Authors are Hebbar, Sheng, Oh, Viswanath (Aug 2026, v2 Dec 2026). The 48%/21% figures come from a GPT-5.4 judge ablation over 29 confirmed-wrong claims.
- Chessiverse key moments: the made-up quote is replaced with the page's wording.
- LM Studio: JSON schema via `response_format.json_schema` is in the structured-output docs, not the changelog. The 0.4.0 date is not on that page. 0.3.18 and 0.3.23 are confirmed.
- RX 9070 XT guide: Vulkan is named only as the Windows fallback; ~46 tok/s is marked theoretical; ~100 tok/s is tagged llama.cpp ROCm.
- Models table: Gemma 4 12B is "better at multilingual" only; Gemma 4 26B-A4B was released 31 Mar 2026; the Qwen3.8-27B licence is Apache-2.0. Page dates were added (PCSP 4 Nov 2026; betterclaw 5 Aug 2026, updated 11 Dec 2026).

### 03-calibrating-levels.md (7 sources, 4 OK)
- Summary 1, 2 and 7, and yardstick items 1 and 4: marked as built in PR #21 (`BANDS` has 1400, `side_bootstrap`, `ensure_quality_parquets` on the base month; R30). Only the rerun is left.
- Maia-3: the paper doesn't claim rating saturation. The 2600+ bin and the flattening are described as Moodfish's own observation.
- Allie: the paper doesn't say the games were rated. It reports 7,483 blitz games vs 2,412 humans, 49 vs 146 Elo over 200-Elo player bins.
- Chessiverse: user-survey scaling "worked fairly well", but users play bots less seriously.
- Arithmetic: ~200-250 games → ~230-250 (5,000-5,500 ÷ 22). The SE of 0.11 pp and n≈3,600 are confirmed.
- Regan slides title: "A Statistical Spectroscope for Fair Play and Growing Minds".

### 04-human-like-engines.md (7 sources, 4 OK)
- Time-conditioned model (Dziwniel): code and weights are released (Prof-it/temporal-chess-model, AGPL-3.0); arXiv v1 is dated 25 Nov 2026, not 24 Nov.
- Matilda: 23 Jun 2026 (v3 29 Jul). Time control is fed to the context encoder, not as its own token. Engine features help mainly at 2800+ (≈+0.5% at 2500-2800).
- Maia-3 HF card: defers the weights licence to the repo.
- ChessMimic 56.2% top-1 is on its Apr 2026 Lichess set (0.562 on a reconstructed Allie slice).

### 05-human-time-use.md (4 sources, 3 OK; repo claims corrected)
- Russek: the paper shows move time rises with value of computation; it never calls it the "main driver". The cost-of-time finding is restated (move times vary less with time left than optimal; slowest at intermediate time left).
- Sigman 2010: no log-normal test; power-law tails in the opening and endgame; 2.8M is the whole FICS 1-15 min database.
- Repo: long think is p=0.04 per out-of-book move with the share from the top decile; the uci.py wait is ~line 555 and happens unless SimulateTime is on; timeman's /30 is only the default when no movestogo is sent.
- The Wiley DOI page refused access; facts were confirmed on the PMC copy.

### 06-maintenance-outlook.md (13 sources)
- Summary 1, 3, 4 and 7: the chess<3 cap, the Maia smoke test and the narrator api_key are already in the repo. A clear 401 message is what's left.
- python-chess 2.0.0: gains are the new chess.chesstb and ~25% faster move generation and PGN parsing (CHANGELOG). The py313 set is 1.10.0 wheel + 1.11.2 sdist.
- Stockfish 19: "+44 Elo" → "up to +44 Elo". "100 cp ≈ 50% win at move 32" → per the FAQ, with no move number given; FAQ URL added.
- Maia-3: the paper is 18 May 2026 (v1); the repo has no release tags.
- LM Studio: 0.3.19 is dated 22 Jul 2025; the changelog URL is now /changelog/lmstudio (/changelog shows another product).

### 07-licences.md (15 sources)
- Maia-3 HF cards: CC BY 4.0 for the paper; "see repo" for code and weights.
- FIDE IDs: 13 in players_west_bengal.csv + 15 in players_exceptions.csv (~28), not ~16.
- Syzygy files: no licence stated, rather than "free to redistribute".
- PyTorch wheel also bundles other permissive licences. PyInstaller is GPL-2.0-or-later with the bootloader exception.
- GPL/AGPL: AGPL terms (incl. §13) keep applying to the Maia-covered part; the GPL part stays GPL-3.

### 08-endgame-tables.md (4 sources + Stockfish source)
- Sizes confirmed; the file and table counts are marked as our own count.
- The ±1000 cp cap is in decide.py (`Candidate.capped`, `BLUNDER_CAP`), not grader.py. Stockfish master prints TB wins as `cp 20000 − plies` (TB_CP). A missing table fails silently (tbprobe.cpp).
- python-chess: `probe_wdl` assumes the 50-move counter was just reset; ±1 means cursed win or blessed loss.

### 13-roadmap-after-v1.md (cross-references)
- "3.4" label removed (not in BUILD_BRIEF, HANDOFF or KNOWN_ISSUES). #10 now cites HANDOFF M5c (83.8 MB book, 0.834 s GIL hold).
- #5 and Summary 2: the 1400 band and bootstrap are built; the rerun waits for M7c; blitz isn't built.
- Row 13: "main driver" → "move time rises with it", matching 05.
- Matilda: Jun 2026 (v3 Jul).

### rating-conversion.md (4 sources, 2 OK)
- ChessGoals' table runs to 2615. 2500 is bracketed by 2490 → 2340 rapid / 2700 blitz and 2530 → 2375 / 2800. Blitz at 2500 is ~2700 (was ~2650). The rapid answer of ~2350 stands.
- Blitz at 1100 is ~250 (was ~400): the first rows (1290 → 500, 1360 → 600) extended down.
- The spread at 2000 is 250 (1765/1984/2017), not 220.
- The ChessGoals method is a rank-based nonparametric mapping (19 Nov 2020 note), not a polynomial.
- Chess X-Ray has no rapid band at 2200+ (not 2300+). Club Ladder's 2000-2199 band is centred 100 points above 2000.

## Unverified (left as written)
- Lichess 0.1/0.2/0.3 win-chance thresholds (02): not on lichess.org/page/accuracy. The doc already attributes them to R1.
- chess.com Game Review "key moments and Coach text" (02): not in support article 8572705. The doc already says "not specified publicly".
- "Lichess broadcasts CC BY-SA 4.0" in README/DOWNLOADS (07): database.lichess.org states CC0 for exports and gives no broadcast-specific licence. The note already says "reconcile wording".
- LM Studio 0.4.1 date and whether token auth is off by default (06): not stated on the pages.
- "SF 16+" as the first version to print TB wins as 20000 cp (08): only current master was checked.
- SF wiki LTC +10.55 "(older SF)" (08): the page gives no version.
- "3.4" parked-item label (13): not in any repo file; it may come from the planning chat.
- 379 passed / 92 skipped on python-chess 2.0.0 and 1.11.2 (06): not re-run here.
- "GEM 2026" for the time-conditioned model (04): it rests on the DOI prefix and the repo README, not an arXiv venue field.
