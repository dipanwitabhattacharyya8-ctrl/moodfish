# 06. Maintenance outlook (research, 11 Dec 2026)

## Summary (for the planning chat)
1. **python-chess 2.0.0** (6 Dec 2026) is out. Moodfish's `pyproject.toml` now says `chess>=1.10,<3` (cap added 11 Dec; tests/test_narrator_key_chess_cap_maia_smoke.py), so a fresh install gets 2.0.0. Earlier round-3 check: full suite 379 passed / 92 skipped on both 2.0.0 and 1.11.2; grep finds none of the removed APIs. Cap done; move to 2.0 after v1.0 (S). Decision: pin `==1.11.2` for v1.0 instead? (safer for release builds).
2. **Stockfish 19** (5 Sep 2026) is current; no 19.1 or 20 found as of 11 Dec 2026. SF 19 exits on invalid FEN/commands ("info string CRITICAL ERROR"); Moodfish only sends python-chess-built positions, so low risk. A new SF changes play strength slightly: re-run M7 yardstick before switching. Effort S per upgrade.
3. **Maia-3**: download pinned by GitHub commit and HF revision + SHA-256 (tools/fetch_downloads.py); safe. Risk: `maia_sidecar.py` imports maia3 internals (`maia3.dataset`, `maia3.uci`, `maia3.utils`), so a Maia update can break it. Recommend a smoke test before any bump (now in tests/test_narrator_key_chess_cap_maia_smoke.py, skips where Maia is not set up). Effort S.
4. **LM Studio** (0.4.x, Jan-Dec 2026): `/v1/chat/completions` still supported. Risks: optional API-token auth and reasoning fields moved for some models. Done 11 Dec: optional `[review.narrator] api_key` sends `Authorization: Bearer`; no specific 401 message found in narrator.py. Effort S; review-only, no play change.
5. **PyTorch** pinned 2.15.0+cpu for Python 3.13 in the sidecar venv; no action until Maia needs newer.
6. Decision needed: pin or cap python-chess for v1.0 (item 1).
7. Items 1 (pyproject cap), 3 (sidecar smoke test), 4 (narrator auth) were built 11 Dec (see the test file above); left: a clear 401 message (S).

## python-chess
- Versions: 1.11.2 (25 Feb 2025, installed per HANDOFF.md, and frozen in the Maia sidecar's offline wheels); 2.0.0rc1 29 Nov 2026; **2.0.0 6 Dec 2026**, needs Python ≥ 3.11 (Moodfish needs 3.11+, sidecar uses 3.13). Licence GPL-3.0-or-later unchanged.
- Breaking changes in 2.0 (CHANGELOG): `BaseVisitor.parse_san` removed; stricter time-control parsing, `parse_time_control`/`TimeControlType` removed (`TimeControl.from_pgn`); `Wdl` no longer a tuple; `Status` flags reworked; `epd()` operations as dict; `promoted`/`chess960` keyword-only; `Piece`/`Move`/scores frozen; `SQUARES_180` removed; `DefaultEventLoopPolicy` removed; PGN comments are lists (`GameNode.comments`); `Protocol.options` abstract; `svg.Arrow` moved, `flipped` removed.
- Moodfish usage (grep, 11 Dec 2026): `board.epd()` without operations (fine), `board.parse_san` (Board method, still present), `score.pov`, `chess.pgn.read_game`. No hits on removed APIs. Review (review.py:175) and lichess_baseline.py read `[%clk]` via `node.clock()`, not `node.comment`, so the comments-as-list change does not touch them.
- Gains in 2.0: new `chess.chesstb` (ChessTB tablebase probing), `gives_checkmate`, WDL model defaults to SF 19, engine fixes (search cancel, Hash after Threads), ~25% faster move generation and PGN parsing.
- Note: `tools/setup_maia.py` installs `python-chess` (the 1.999 name stub) and `chess` from local wheels; the py313 set in fetch_downloads.py is chess 1.10.0 (wheel) + 1.11.2 (sdist), so the sidecar is frozen at 1.11.2 regardless of PyPI.

## Stockfish
- SF 19: 5 Sep 2026, up to +44 Elo vs SF 18 (release notes), new net architecture, universal binaries, strict input validation (invalid FEN or command → `info string CRITICAL ERROR` and exit).
- Moodfish touch points: UCI options set in grader.py; scores capped ±1000 cp; WDL not used for play. A new major version shifts eval scale slightly (SF normalises 100 cp ≈ 50% win probability per the Stockfish FAQ, so drift is small) but veto windows are in cp: **re-run the M7 yardstick after any SF upgrade**.
- No SF 19.1 / 20 announced as of 11 Dec 2026 (stockfishchess.org, GitHub releases).

## Maia-3
- Fetched by commit zip (`MAIA3_COMMIT`) and HF model files by revision + SHA-256: reproducible. Updates only when someone edits fetch_downloads.py.
- Sidecar couples to internals: `get_historical_tokens`, `get_legal_moves_mask`, `tokenize_board`, `load_model`, `parse_args`, `get_all_possible_moves`, `mirror_move`. Any upstream refactor breaks it. Mitigation: a 10-position smoke test comparing sidecar output with Maia's own `maia3-uci` for the same Elo (S).
- Upstream signals: Maia-3 paper (arXiv 2605.19091, "Chessformer") v1 18 May 2026; repo shows no release tags; 79M model exists (see 04). No breaking release found after May 2026 (GitHub read 11 Dec 2026).

## LM Studio (narrator, review only)
| Version | Date | Change | Moodfish impact |
|---|---|---|---|
| 0.3.19 | 22 Jul 2025 | ROCm on Linux | none (Windows uses Vulkan) |
| 0.3.23 | 12 Aug 2025 | reasoning moved to `message.reasoning` for gpt-oss | narrator reads `content` only: fine; would matter if switching to gpt-oss with reasoning on |
| 0.3.29 | 6 Oct 2025 | `/v1/responses` added | none |
| 0.4.0 | 28 Jan 2026 | native REST `/api/v1`, stateful chats, optional API-token auth, parallel requests, headless daemon | **auth**: narrator sends `Authorization: Bearer` only if `[review.narrator] api_key` is set |
| 0.4.1 | early 2026 | Anthropic-compatible `/v1/messages` | none |
| up to 0.4.26 | 2026 | point releases | `/v1/chat/completions` still documented |
- Request fields used: `reasoning_effort: none`, `chat_template_kwargs.enable_thinking: false` (Qwen-specific). Other models (see 02) may ignore or reject these: test before switching.

## Sources
- python-chess CHANGELOG.md from the 2.0.0 sdist on PyPI (read 11 Dec 2026): https://pypi.org/project/chess/2.0.0/ ; 1.11.2 release 25 Feb 2025: https://pypi.org/project/chess/1.11.2/
- Stockfish 19 release notes, 5 Sep 2026: https://stockfishchess.org/blog/ and https://github.com/official-stockfish/Stockfish/releases (read 11 Dec 2026)
- Stockfish UCI and options docs (read 11 Dec 2026): https://official-stockfish.github.io/docs/stockfish-wiki/UCI-&-Commands.html ; eval normalisation: https://official-stockfish.github.io/docs/stockfish-wiki/Stockfish-FAQ.html
- CSSLab/maia3 GitHub (read 11 Dec 2026): https://github.com/CSSLab/maia3
- LM Studio changelog and docs (read 11 Dec 2026): https://lmstudio.ai/changelog/lmstudio ; https://lmstudio.ai/docs/developer/api-changelog ; https://lmstudio.ai/docs/developer
- Repo: pyproject.toml, tools/setup_maia.py, tools/fetch_downloads.py, moodfish/maia_sidecar.py, moodfish/review/narrator.py (read 11 Dec 2026).
