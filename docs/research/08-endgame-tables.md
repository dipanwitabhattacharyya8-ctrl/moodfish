# 08. Endgame tables: Syzygy 3-4-5 full vs partial, and 6-piece (research, 11 Dec 2026)

## Summary (for the planning chat)
1. Moodfish's own grader **sets no SyzygyPath** today (grader.py configures Threads/Hash only); tables only matter for the Next Move app's "Full power: Stockfish 19" and any future use. The app's `.build\get_syzygy.py` is outside the repo; which tables it fetches is unverified (M7c checks the app).
2. Recommend: if the app ships tables at all, ship the **full 3-4-5 set** (290 files, 939 MiB). A partial set saves little and Stockfish silently skips missing tables. Effort S (app side).
3. Recommend: **no 6-piece**. 149 GiB for ~0-3 Elo at short time controls in recent Stockfish (SF 15: +2.7 ±1.4; SF 17.1: −1.3 ±1.5). Effort: none.
4. Decision needed (post-v1.0, changes play): give Moodfish's **grader** tables? Pro: veto would see a won-to-drawn blunder as a ~1000 cp loss for exact. Con: TB wins score 200.00 pawns → Moodfish caps at ±1000 cp, so every winning move looks equal and the veto stops guarding against slow, non-progress play; also perfect DTZ play is not human. Suggest **no** for play.
5. Ready to build after v1.0, no play change: **review uses tables** (python-chess `chess.syzygy`) to label "won → drawn" and "drawn → lost" moves exactly in ≤5-piece endings when the user has tables on disk. Effort S-M.
6. Nothing here is urgent for v1.0.

## Sizes (chessprogramming.org, read 11 Dec 2026; file and table counts are our own count, not on that page)
| Set | WDL | DTZ | Total | Files |
|---|---|---|---|---|
| 3-5 men | 378.1 MiB | 561.9 MiB | 939.0 MiB | 290 (145 tables × WDL+DTZ: 5 three-man, 30 four-man, 110 five-man) |
| 6 men | 67.8 GiB | 81.4 GiB | 149.2 GiB | 730 (365 tables) |
| 7 men | - | - | 16.7 TiB | - |

WDL-only (378 MiB) is enough for search; Stockfish needs DTZ only at the root to pick moves that keep the 50-move rule. For an app that wants correct TB play at the root, keep DTZ.

## What tables buy (Stockfish wiki "Useful data", read 11 Dec 2026)
- 6-man vs none at STC: SF 6 +14.5, SF 9 +16.5, SF 12 +7.2, SF 14 +7.3, SF 15 +2.7 ±1.4 Elo; SF 17.1 (SSD) −1.26 ±1.46.
- SF 10-dev round robin, relative ratings: 6-piece +13, 5-piece +2, 4-piece −7, none −7 (4-piece ≈ none).
- LTC 6-man vs none: +10.55 ±2.25 (older SF).
- Reading: gains shrank as NNUE learned endgames; at the app's strength a full 3-5 set is a cheap tidy-up, not strength.

## Partial sets
- Stockfish probes only the tables present (`SyzygyProbeLimit` default 7 caps by piece count, not by table). Missing tables: no error, no probe.
- A hand-picked subset (e.g. KRPvKR, KPvK, KQvKR) covers the common endings, but at 939 MiB for everything the saving is small and a partial set makes "Full power" inconsistent between endings.
- Relevant SF options: `SyzygyPath` (`;`-separated on Windows), `SyzygyProbeDepth` 1, `Syzygy50MoveRule` true, `SyzygyProbeLimit` 7.

## Interaction with Moodfish's veto (if ever turned on in grader)
- SF 16+ reports TB wins as ±20000 cp (200.00 pawns; current src/uci.cpp prints `cp 20000 − plies`, the first version not checked); decide.py (`Candidate.capped`, `BLUNDER_CAP`) caps at ±1000 cp ("so that missing a mate counts as an ordinary loss").
- Effect: in a TB-won position all winning moves score +1000 → loss 0 → veto passes any winning move, including ones that drift toward the 50-move rule; a drawing move scores ~0 → loss 1000 → vetoed (good). Net: catches the human-unlike "throw away a won ending" only where SF without tables would miss it, which is rare at Moodfish's depths. Not worth the play change before the human-tells report shows endgame errors are off.
- Tables play DTZ50-optimal moves (fastest zeroing, not fastest mate), which look odd to humans; unimportant for Moodfish since Maia proposes the move.

## Review use (no play change)
- `chess.syzygy.open_tablebase(path)` → `probe_wdl(board)` per position with ≤ 5 pieces and no castling rights: exact win/draw/loss before and after each move (`probe_wdl` assumes the 50-move counter was just reset; ±1 = cursed win/blessed loss). Label "won → drawn" as a blunder even when the eval swing looks small. python-chess 2.0 improves this module (see 06).
- Cost: one probe per endgame move, milliseconds. Needs the user's tables path in review config (new optional setting, not in config*.toml until M7b is done).

## Sources
- chessprogramming.org, "Syzygy Bases" (read 11 Dec 2026): https://www.chessprogramming.org/Syzygy_Bases
- Stockfish wiki, "Useful data" (read 11 Dec 2026): https://official-stockfish.github.io/docs/stockfish-wiki/Useful-data.html
- Stockfish wiki, "UCI & Commands" (options, read 11 Dec 2026): https://official-stockfish.github.io/docs/stockfish-wiki/UCI-&-Commands.html
- python-chess docs, `chess.syzygy` (read 11 Dec 2026): https://python-chess.readthedocs.io/en/latest/syzygy.html
- Stockfish source, src/uci.cpp (`TB_CP = 20000`) and src/syzygy/tbprobe.cpp (missing table → silent FAIL) on master (read 11 Dec 2026): https://github.com/official-stockfish/Stockfish
- Repo: moodfish/grader.py (lines 62-80), moodfish/decide.py (lines 45, 77), HANDOFF.md (app's get_syzygy.py) (read 11 Dec 2026)
