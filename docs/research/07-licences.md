# 07. Licences (research, 11 Dec 2026)

Not legal advice; a checklist from the licence texts and the repo as it stands at b8f3acd.

## Summary (for the planning chat)
1. **The public repo has no LICENSE file**, so by default nobody may reuse the code, and it doesn't state the terms its GPL/AGPL parts require when the engine is shared. Recommend adding **AGPL-3.0-or-later** (or GPL-3.0-or-later) at the repo root. Effort S. Decision needed: which one (see "Which licence").
2. Recommend AGPL-3.0-or-later because `moodfish/maia_sidecar.py` imports Maia-3 code (AGPL-3.0); a build that ships Moodfish with Maia must meet AGPL anyway, and AGPL also covers a hosted version (play-online site) of modified Maia code.
3. **Stockfish (GPL-3.0)** and **python-chess (GPL-3.0-or-later)**: compatible with either choice. When a build ships the Stockfish binary, ship its licence text and say where its source is. Effort S.
4. **Maia-3 weights**: the HF model card names CC BY 4.0 for the paper only and says "see repo" for code/weights; the code repo is AGPL-3.0. Treat weights as AGPL until CSSLab says otherwise; don't put them in the repo (already git-ignored). Decision: ask CSSLab? (optional, S).
5. **Data**: Lumbra CC BY-NC 4.0 and TWIC personal-use keep every built data file non-commercial and out of git (already so). Lichess exports are **CC0** per database.lichess.org (read 11 Dec 2026); README says Lichess broadcasts are CC BY-SA 4.0: reconcile wording (S). FIDE player list: 13 hand-checked IDs in `data/players_west_bengal.csv` plus 15 in `data/players_exceptions.csv`; low risk, keep.
6. **Syzygy** table files (if added, see 08): no licence stated for the files (freely downloadable, e.g. from Lichess); probing code in Stockfish is GPL; generator GPL-2. No new obligation.
7. Ready to build now: LICENSE file + README credits rewrite (text below). Both touch README.md, which M7b does not list as owned: OK to do now. Effort S total.

## Inventory
| Component | How Moodfish uses it | Licence | Obligation when sharing a build |
|---|---|---|---|
| Stockfish 19 | separate process over UCI; binary downloaded | GPL-3.0 | ship licence + offer/point to source; separate process = aggregation, but ship notice anyway |
| python-chess 1.11.2 / 2.0.0 | imported library | GPL-3.0-or-later | Moodfish's combined work under GPL-3 compatible terms |
| Maia-3 code (CSSLab/maia3, pinned commit) | imported by maia_sidecar.py | AGPL-3.0 | sidecar + combination under AGPL; §13: users interacting over a network with a *modified* Maia must get source |
| Maia-3 weights (5M, 23M) | loaded by sidecar | HF card: CC BY 4.0 for the paper, "see repo" for weights; repo AGPL-3.0 | attribute CSSLab; treat as AGPL; don't commit |
| Maia-2 (downloaded, not used in play) | optional | MIT | attribution |
| PyTorch 2.15.0+cpu | sidecar venv | BSD-3-Clause (wheel also bundles other permissive licences) | notice in a bundle |
| numpy | sidecar venv | BSD-3-Clause | notice in a bundle |
| huggingface-hub | sidecar venv | Apache-2.0 | notice in a bundle |
| pyarrow (optional) | yardstick tools | Apache-2.0 | none unless bundled |
| pytest (optional) | tests | MIT | none |
| PyInstaller (milestone 4) | packaging | GPL-2.0-or-later with bootloader exception | none for the packaged app |
| py7zr, zstandard | data pipeline | LGPL-2.1+ / BSD-3-Clause | none (not shipped) |
| Lumbra's Gigabase | data pipeline input | CC BY-NC 4.0 | credit; non-commercial; built files not committed |
| The Week in Chess | data input | personal use | don't republish |
| Lichess database exports (incl. yardstick slices, openings list) | yardstick, openings.json | CC0 (database.lichess.org; lichess-org/chess-openings) | none; credit is polite |
| PGN Mentor | data input | no licence stated | don't republish |
| FIDE rating list | federation lookup | FIDE copyright, "do not republish" (DOWNLOADS.md) | ~28 IDs committed (13 + 15); fine |
| LM Studio | user's own install; HTTP only | proprietary, free | not distributed: none |
| Qwen3.5-9B (narrator) | user's own download | Apache-2.0 | none (not distributed) |

## Which licence (decision)
- **AGPL-3.0-or-later** (recommended): matches Maia-3; one licence for the whole repo including the sidecar; protects a hosted Moodfish. Cost: anyone hosting a modified Moodfish must publish source; fine for a non-commercial hobby project.
- **GPL-3.0-or-later**: matches Stockfish/python-chess; `maia_sidecar.py` still has to be AGPL-compatible (GPL-3 and AGPL-3 allow combination via §13 of each), and AGPL terms (incl. the §13 network source offer) keep applying to the Maia-covered part of the combined program.
- **Private repo instead**: no licence needed while nobody else gets a copy; the moment a build is shared with a friend, GPL/AGPL apply to that build. README says the repo is public, so add the file.
- Not possible: MIT/BSD for the whole repo (code imports GPL/AGPL libraries).

## Suggested README "Credits and licences" text (draft; README.md is not M7b-owned)
```
Moodfish is licensed under the GNU Affero General Public License v3.0 or later (see LICENSE).
- Stockfish by the Stockfish developers, GPL-3.0. https://stockfishchess.org
- Maia-3 by CSSLab, University of Toronto, AGPL-3.0 (code; model weights from UofTCSSLab on Hugging Face).
- python-chess by Niklas Fiekas, GPL-3.0-or-later.
- PyTorch (BSD-3-Clause), NumPy (BSD-3-Clause), huggingface-hub (Apache-2.0).
- Games: Lumbra's Gigabase (CC BY-NC 4.0), The Week in Chess (personal use), Lichess database (CC0),
  PGN Mentor; FIDE player list used for federations, not republished.
- Anything built from these games is for non-commercial use only and is not in this repository.
```

## Sources
- GNU AGPL-3.0 §13 and GPL-3.0 §13 (combination), https://www.gnu.org/licenses/agpl-3.0.html (read 11 Dec 2026)
- Stockfish Copying.txt, GPL-3.0: https://github.com/official-stockfish/Stockfish (read 11 Dec 2026)
- python-chess LICENSE.txt in the 2.0.0 sdist, GPL-3.0-or-later (read 11 Dec 2026)
- CSSLab/maia3 LICENSE, AGPL-3.0 (read 11 Dec 2026); HF card UofTCSSLab/Maia3-5M: CC BY 4.0 (paper), code/weights "see repo" (read 11 Dec 2026)
- Lichess database page, "Database exports are released under the Creative Commons CC0 license" (read 11 Dec 2026): https://database.lichess.org/
- Syzygy: chessprogramming.org "Syzygy Bases" (read 11 Dec 2026); Fathom MIT: https://github.com/jdart1/Fathom
- Repo: README.md, tools/DOWNLOADS.md (licences checked 1 Dec 2026), tools/setup_maia.py, data/ (read 11 Dec 2026)
