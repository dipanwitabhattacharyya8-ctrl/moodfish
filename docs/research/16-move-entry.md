# 16. Faster move entry for Next Move and real boards (research, 11 Dec 2026)

## Summary (for the planning chat)
1. Recommend first: **keyboard entry** in Next Move: type SAN, UCI or two squares (`e4`, `Nf3`, `g1f3`, `g1 f3`), live filter of legal moves, Enter plays, Esc clears. python-chess already parses all three. Value high, effort S (0.5-1 day, app only).
2. Recommend second (only if the owner has or buys a board; buying is the owner's call): **Chessnut board over USB** with Chessnut's own EasyLinkSDK (MIT, Windows DLL, live FEN callback, LEDs to show Moodfish's reply) through `ctypes`. Effort M (2-4 days).
3. DGT boards: no maintained Python driver for Windows. Either a small `pyserial` reader of DGT's documented serial protocol (effort M) or DGT LiveChess as the bridge (closed software; the local API used by community connectors is undocumented in the manual). Rank below Chessnut.
4. Voice: offline **Vosk** (Windows wheel, ~50 MB model, reconfigurable vocabulary) matched against the legal moves, with a spoken or on-screen confirm. Effort M (2-3 days). Value medium: slower than keyboard, useful at a real board.
5. Phone-camera recognition: best published per-square error 0.23% (chesscog, 2021) still gives about 1 wrong board in 7; usable only if each photo is matched to the legal move that best fits. Effort L (> 1 week). Park.
6. A phone as a "move pad" for a real-board game depends on 17-other-devices.md (same Wi-Fi access). Effort S once that is settled.
7. Decision needed: does the owner have, or want, an electronic board (Chessnut, DGT, Millennium)? Items 2-3 only pay off with one.
8. Nothing here changes how Moodfish plays; all items are app-side.

## What Next Move needs (from the repo)
- Next Move (`X:\Moodfish\next-move`) is outside the repo; HANDOFF.md shows a Python app with `server.py`, `engine_helper.py` and an exe, and its self-test plays `e2e4 -> e7e5`. How moves are entered today is unverified here (assumed: click or drag on a board page).
- Two uses: (a) Moodfish plays a person at a real board, and someone relays both sides' moves into the PC; (b) play on the PC itself. Entry speed matters most in (a), where every move is typed or clicked twice over (the person's move in, Moodfish's move out to the real board).

## Options ranked by value per effort
| # | Option | Value | Effort | Risk | Notes |
|---|---|---|---|---|---|
| 1 | Keyboard: SAN / UCI / square pairs, legal-move filter, Enter to play | High | S | Low | `Board.parse_san`, `parse_uci` in python-chess; ambiguous input lists the candidates. Lichess offers the same (square pairs first, SAN added later; forum thread, undated). Also key shortcuts: `u` undo, `f` flip. |
| 2 | Chessnut Air/Pro/Evo/Go over USB via EasyLinkSDK | High with a board | M | Low-Med | Official SDK: real-time FEN callback, 8x8 LEDs, beep, battery; USB HID; Windows builds `easylink.dll`; BLE "seems not to work yet"; Linux/macOS experimental. Python via `ctypes`. FEN diffs → legal move (two-step for castling, captures, promotion). LEDs show Moodfish's reply on the real board. |
| 3 | DGT eBoard (USB/serial or Bluetooth) | High with a board | M | Med | Python drivers are old: `asyncdgt` 0.0.1 (13 Sep 2015, GPL-3, Python 3.4). PicoChess (tosca07 fork, GPL-3, Raspberry Pi/RaspiOS) supports DGT, Certabo, ChessLink and Chessnut and is the best reference code. DGT LiveChess 2 runs on Windows and serves a local viewer on port 1982; community connectors (Lichess Board API forum, 2020) use LiveChess's websocket API, which the 2.1/2.2 manual does not document. |
| 4 | Millennium ChessLink / eONE | Med with a board | M | Med | `python-mchess` (MIT, "Alpha", last release 0.4.1 on 3 Oct 2023): USB and BLE on Linux; Windows USB marked "x(?)". |
| 5 | Voice (offline) | Med | M | Med | Vosk 0.3.45 (14 Dec 2022) has a Windows wheel and ~50 MB models, offline. Restrict words to piece names, files, ranks, "takes", "castles", "promote", "undo". Match the phrase against legal moves; if two fit, ask. Lichess's own voice input (beta, 27 Mar 2023) processes audio in the browser and never uploads it; no accuracy figures published. |
| 6 | Phone camera, one photo per move | Low-Med | L | High | chesscog (Wölflein, Arandjelović, arXiv 2104.14963, v2 2 Jun 2021): 0.23% per-square error, 99.83% on a new set after 2 calibration photos; code public. 0.9977^64 ≈ 0.86, so about 14% of boards have a wrong square if read cold. End-to-end ChessReD model (Masouris, van Gemert, arXiv 2310.04086, 10 Oct 2023): whole board right in only 15.26% of test photos. LiveChess2FEN (Mallasén Quintana et al., arXiv 2012.06858, 12 Dec 2020): 92% piece accuracy, < 1 s per board on a Jetson Nano. A browser camera on the phone needs HTTPS (MDN getUserMedia, modified 30 Nov 2025), see 17. |

## Design notes for the recommended items
- **Keyboard (1):** accept, in order: exact SAN (`Nf3`, `O-O`, `exd5`, `e8=Q`), lower-case piece letters where unambiguous (`nf3`), UCI (`g1f3`, `e7e8q`), two squares with a space or dash. Show the parsed move before playing when it was a guess (e.g. lower-case `b` could be a bishop or the b-file). Test: table of inputs → expected move or "ambiguous" on fixed FENs.
- **Board (2-4):** treat the board as a FEN stream; play the unique legal move whose result equals the new FEN; wait while pieces are lifted (intermediate FENs); flag "board doesn't match" with LEDs on the wrong squares; never guess. Moodfish's reply: light from/to squares until the board shows it made.
- **Voice (5):** push-to-talk key or button, not always-on; show the heard text; same legal-move matcher as the keyboard.
- **Camera (6):** if ever built, compare the photo only against the positions after each legal move (about 30 candidates) and pick the best fit, rather than reading 64 squares cold.

## Gaps / unknowns
- Next Move's current input method and UI framework are not visible from the repo.
- Board prices and the owner's hardware are unknown; buying one is the owner's decision.
- I could not read `staubsauger/ChessnutPy` on GitHub (the fetch service's rate limit), so a ready Python Chessnut BLE library is unconfirmed; EasyLinkSDK covers USB.
- LiveChess's local websocket API (port and messages) is not in DGT's manual; confirm on the PC before relying on it.

## Sources
- python-chess `Board.parse_san` / `parse_uci`; version 1.11.2 is the one in the repo's venvs (HANDOFF.md, 11 Dec 2026): https://python-chess.readthedocs.io/en/latest/core.html
- Chessnut, EasyLinkSDK README (MIT; copyright 2026; read 11 Dec 2026, stored copy 10 Nov 2026): https://github.com/chessnutech/EasyLinkSDK
- asyncdgt 0.0.1 on PyPI, 13 Sep 2015: https://pypi.org/project/asyncdgt
- PicoChess, tosca07 fork README (GPL-3; undated, read 11 Dec 2026): https://github.com/tosca07/picochess
- python-mchess README, release 0.4.1 of 3 Oct 2023: https://github.com/domschl/python-mchess
- DGT LiveChess 2.2 user manual rev 1802e (covers 2.1; hosted Sep 2024): https://www.chess.cz/wp-content/uploads/2024/09/DGT-LiveChess-2.2-user-manual-rev-1802e.pdf
- Lichess forum, "Playing online with a DGT electronic board using the Board API" (2020): https://lichess.org/forum/general-chess-discussion/playing-online-with-a-dgt-electronic-board-using-the-board-api
- Lichess forum, "Keyboard move input" (undated): https://lichess.org/forum/lichess-feedback/keyboard-move-input
- Lichess, "Lichess Voice Recognition Beta", 27 Mar 2023: https://lichess.org/@/Lichess/blog/lichess-voice-recognition-beta/TQaZJVbb
- Vosk 0.3.45 on PyPI, 14 Dec 2022: https://pypi.org/project/vosk/
- Wölflein, Arandjelović, "Determining Chess Game State From an Image", arXiv 2104.14963 v2, 2 Jun 2021: https://arxiv.org/abs/2104.14963
- Masouris, van Gemert, "End-to-End Chess Recognition", arXiv 2310.04086 v2, 10 Oct 2023: https://arxiv.org/abs/2310.04086v2
- Mallasén Quintana, del Barrio García, Prieto Matías, "LiveChess2FEN", arXiv 2012.06858, 12 Dec 2020: https://arxiv.org/abs/2012.06858
- MDN, `MediaDevices.getUserMedia()`, modified 30 Nov 2025: https://developer.mozilla.org/en-US/docs/Web/API/navigator/mediaDevices.getUserMedia
