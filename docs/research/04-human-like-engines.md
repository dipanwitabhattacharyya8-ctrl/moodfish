# 04. Human-like engines now (research, 11 Dec 2026)

## Summary (for the planning chat)
1. Moodfish already uses the best open human-move model (Maia-3, 23M; 56.6% move-matching vs 57.1% for 79M). No model change needed for v1.0. Effort: none.
2. Recommend after v1.0: try **Maia-3 79M** for the strong/master presets only (+0.5 pp match; slower, CPU cost to measure). Effort: S to test (config `[maia] model`), but it changes play: M7-style re-measure needed.
3. Recommend after v1.0: **Allie-style "search scaled by predicted think time"**: Moodfish already plans think time before searching (decide.py step 3); a stronger veto/deeper check on long-think moves is a small extension. Changes play: post-v1.0 only. Effort: M.
4. Watch: **time-conditioned move models** (Dziwniel and Lu, Nov 2026): +2.45 pp move-matching in critical time trouble; time-blind models play 14.9 cp/move too well there. Moodfish's Q1 time-trouble slips are a hand-made stand-in for this. Code and weights released (github.com/Prof-it/temporal-chess-model, AGPL-3.0; weights via its download script). Effort to adopt: L.
5. Watch: **Matilda** (Jun 2026, v3 Jul 2026): a 1.7M re-ranker on top of frozen Maia-3; large gains only at 2800+, about equal to Maia-3 between 1000 and 2500; per-player style +1.10% for club players. Relevant to the master preset only; licence not stated. Effort: L.
6. Skip: **ChessMimic** (Jun 2026; 14 bands × 3 task models of ~9M each, move accuracy between Maia-3 5M and 23M; think-time r = 0.41, weaker than Allie's 0.70).
7. Decision needed: is a human-like **resign/draw model** (Allie, time-conditioned model have resignation heads) worth replacing S1's rules after v1.0? Moodfish's S1 is rule-based and measured against region players.
8. Ready to build: nothing urgent; all items change play and wait for after M7c/v1.0.

## Models
| Model | Date | Size | Move-match (Allie test set) | Rating input | Time | Levels / strength | Code / licence |
|---|---|---|---|---|---|---|---|
| **Maia-3** (Chessformer) | arXiv 18 May 2026; Lichess blog 24 May 2026 | 3M/5M/23M/79M | 79M 57.1%, 23M 56.6%, 5M 55.4% | Self + opponent soft rating embeddings (0-5000 interpolation); Lichess blitz | Position + previous 7 positions; no clock | Set by Elo; UCI `Elo`, `SelfElo`, `OppoElo`, `Temperature`, `TopP` | Code AGPL-3.0 (CSSLab/maia3); HF card names no weights licence, defers to the repo |
| **Allie** | arXiv 4 Oct 2024 | 355M decoder (GPT-2 medium init); 91M Lichess 2022 blitz games | Policy 55.7%, adaptive search 55.9% | Both players' Elo as input | Predicts think time (r = 0.697 vs humans, tends short); resignation as a token (TPR 86.4%, FPR 0.1%); value head | Adaptive MCTS: rollouts = c × predicted think time; human-study calibration error 49 Elo mean; 2528 vs 2500 opponents | See paper |
| **Maia-2** | 2024 | - | 52.0% | Unified skill-aware attention | none | Elo input | MIT (repo's DOWNLOADS.md) |
| **ChessMimic** | arXiv 3 Jun 2026 | 14 bands × 3 tasks × ~9M | 56.2% top-1 (Apr 2026 Lichess set; 0.562 on a reconstructed Allie slice) | One model per band | Clock head, r = 0.41; cp loss 88 at 120 s left → 116 at 1 s; blunders 8.5% → 15.0% under 5 s | Separate models per band | Code released (paper) |
| **Time-conditioned Chessformer** (Dziwniel, Lu) | arXiv 25 Nov 2026 (IEEE GEM 2026) | Chessformer-based | +0.73 pp vs time-blind overall, +2.45 pp in critical time trouble | Elo | Clock tokens; think-time head (121 bins), MAE 2.33 s vs 3.45 s; resignation head | Human CPL 60 comfortable → 136 critical; time-blind model 14.9 CPL too strong in critical; blunders in time trouble: humans 11.6%, conditioned 11.4%, blind 9.5% | Code + weights released, AGPL-3.0 (Prof-it/temporal-chess-model) |
| **Matilda** | arXiv 23 Jun 2026 (v3 29 Jul) | 1.7M re-ranker over frozen Maia-3 top-16 | Large gains only at 2800+; ≈ Maia-3 at 1000-2500 | Maia-3's plus time control and optional per-player style vector | Time control (base, increment) fed to the context encoder | Engine features (Stockfish/Lc0 scores of Maia's top 16) feed the re-ranker | Code/licence not stated |

## What Moodfish could borrow (all change play: after v1.0 unless noted)
1. **Think-time-scaled search depth** (Allie). Today: search budget ≤ 0.8 × planned think time, depth by phase. Borrow: when `long_think_fired` or think cell is "high", raise veto check depth (fewer missed tactics on long thinks, more on quick moves). Effort M.
2. **Clock-aware move quality** (time-conditioned model, ChessMimic). Today: Q1 slips + one zeitnot threshold at 10% of the clock. Both papers show quality falling gradually as the clock drops (human CPL 60 → 136 comfortable → critical; ChessMimic 88 → 116 cp from 120 s to 1 s), which suggests a graded penalty instead of one threshold. Fit the grading from the Lichess band data already downloaded (no new download). Effort M; needs M7-style re-measure.
3. **Recent-tempo input.** The time-conditioned model feeds clock state; Sigman 2010 found successive move times positively correlated. See 05-human-time-use.md gap G2. Effort S-M.
4. **Resignation model.** Allie/time-conditioned resignation heads vs S1 rules. Moodfish's S1 is measured against region players; keep unless the human-tells report shows a gap. Effort L.
5. **Top-16 candidate re-ranking with engine features** (Matilda) for the master preset only: Moodfish's veto already uses Stockfish scores of Maia's candidates; Matilda shows engine features help mainly at 2800+ (about +0.5% at 2500-2800, ≈0 at 1000-2500), loosely consistent with Z4 (Maia flattens above 2300). Supports keeping M7's "tighter veto + sharper sampling at high levels" approach. Effort: none (confirms design).
6. **Per-player style vector** (Matilda, Maia individual). Moodfish is one blended style by design (locked). Skip.

## Sources
- "Chessformer: A Unified Architecture for Chess Modeling", arXiv 2605.19091, 18 May 2026: https://arxiv.org/html/2605.19091
- "Introducing Maia-3: free and open source", Lichess blog, 24 May 2026: https://lichess.org/@/ashtonanderson/blog/introducing-maia-3-free-and-open-source/vCPPRtX3
- CSSLab/maia3 README (read 11 Dec 2026): https://github.com/CSSLab/maia3 ; HF card UofTCSSLab/Maia3-5M (read 11 Dec 2026): https://huggingface.co/UofTCSSLab/Maia3-5M
- "Human-aligned Chess with a Bit of Search" (Allie), arXiv 2410.03893, 4 Oct 2024: https://arxiv.org/pdf/2410.03893
- T. Johnson, "ChessMimic", arXiv 2606.04473, 3 Jun 2026: https://arxiv.org/html/2606.04473
- Dziwniel, Lu, "Temporal Conditioning for Human Behavioral Cloning in Chess", arXiv 2611.33106, 25 Nov 2026: https://arxiv.org/pdf/2611.33106
- J. Carlson, "Matilda: Engine-Agnostic Search with Human Policy Guidance", arXiv 2606.25176, 23 Jun 2026 (v3 29 Jul 2026): https://arxiv.org/pdf/2606.25176
- Sigman et al., "Response time distributions in rapid chess", Frontiers in Neuroscience 4:60, 7 Oct 2010: https://www.frontiersin.org/journals/neuroscience/articles/10.3389/fnins.2010.00060/full
