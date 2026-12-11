# 02. Game review and narration (research, 11 Dec 2026)

## Summary (for the planning chat)
1. Keep R1/R2 (Lichess win% classes and accuracy). They match Lichess's published formulas; chess.com's model is rating-dependent and its formula is unpublished, so it cannot be copied. Effort: none.
2. Recommend: keep slot-filling (R9). Independent 2026 evidence: an 8B open model gets 55.5% of sub-claims wrong when commenting freely, mostly board facts (Qwen3-8B, ACT-Eval). Slot-filling removes that class of error. Effort: none.
3. Recommend: cut first-try failures (26.4% in the U run) with **structured output** (JSON schema: template text + list of placeholders used) and a **banned-word list** in the prompt and checker (class words "mistake"/"blunder", unsupplied placeholders). Effort: S (1 day) + one 30-game re-run.
4. Recommend: optional **"rating-aware" class label** like chess.com's (same thresholds, but on expected score from the player's rating). Decision needed; changes review output, not play. Effort: M.
5. Model choice: keep **Qwen3.5-9B** as default. Candidates worth one bake-off on the same 30 games: Gemma 4 12B (Q4, ~8 GB), gpt-oss-20b (MXFP4, ~12-13 GB, needs reasoning-field handling). Effort: S per model with an agent-scored rubric (user wants no hand checks).
6. Decision needed: is wording quality still judged by the user (K3: 20 reviews scored 1-5) or by an agent rubric? HANDOFF/plan says agent rubric (K3 narrator scoring is open).
7. RAM: review runs depth-20 Stockfish on all cores; a 12-13 GB model on a 16 GB GPU is fine for VRAM, but LM Studio also holds a CPU-side copy/mmap; keep the 32 GB system RAM budget in mind (R6 open). Prefer ≤ 9 GB models while R6 is unmeasured.
8. Ready to build now: items 3 and 5. Not ready: 4 (needs a decision).

## How the sites classify moves
**Lichess** (lichess.org/page/accuracy, read 11 Dec 2026):
- Win% = 50 + 50 * (2 / (1 + exp(-0.00368208 * cp)) - 1).
- Move accuracy% = 103.1668 * exp(-0.04354 * (win%before - win%after)) - 3.1669.
- Game accuracy = mean of (volatility-weighted mean of move accuracies over sliding windows) and (harmonic mean of move accuracies).
- Classes: inaccuracy/mistake/blunder at win-chance drops of 0.1/0.2/0.3 on the -1..1 scale (as R1 records; the accuracy page itself does not state them).
**Chess.com** "Classification V2", Expected Points model (support article 8572705, "updated this week" when read 11 Dec 2026):
- Expected points lost: Best 0.00; Excellent 0-0.02; Good 0.02-0.05; Inaccuracy 0.05-0.10; Mistake 0.10-0.20; Blunder 0.20-1.00.
- Expected points depend on the player's **rating** and the eval; formula not published.
- Great = critical/only move that changes the outcome band; Brilliant = best or near-best move with a good piece sacrifice, not when already winning or worse after; Miss = failing to punish an opponent's error. "Winning/equal/losing" bands vary by rating; newer players get more generous Great/Brilliant labels.
- Mapping for Moodfish: Lichess 0.1/0.2/0.3 on -1..1 equals 5/10/15 win% points = 0.05/0.10/0.15 expected points. Chess.com's blunder starts at 0.20, so chess.com calls fewer moves blunders at the same eval drop, and its labels move with rating.
**Key moments:** chess.com's Game Review shows key moments and Coach text (not specified publicly). Chessiverse's review pulls out critical moments that can be "filtered by how badly they went" (vendor page, Sep 2026). Moodfish's R7 (up to 5 per player, largest drops, ≥3 moves apart, not book) is in line; a possible addition is **"Great/only move found"** moments (positive moments), cheap to detect: the only move within the inaccuracy limit, found.

## Explaining moves with a small local model
- **Free-text narration is unreliable at small sizes.** ACT-Eval (Hebbar, Sheng, Oh, Viswanath, arXiv 2608.04240, Aug 2026, v2 Dec 2026; evaluates GPT-5.4, Claude Opus 4.7): sub-claim error rate without tools Qwen3-8B 55.5%, Qwen3-32B 44.1%, GPT-5.4 22.0%, Gemini 3.1 Pro 10.0%. Open-weight errors are mostly board facts (piece locations, attackers, illegal lines); tools remove those and leave tactical misjudgements. In the paper's judge ablation, a GPT-5.4 judge without tools missed 48% of 29 confirmed-wrong claims (21% with tools).
- **Implication:** R9's design (model writes wording, code fills every chess fact; any chess fact outside placeholders fails) is the right one for a 9B model. Do not move to free text.
- **Earlier work:** Concept-guided commentary (arXiv 2410.20811, Oct 2024) and "LM + symbolic engine" commentary (arXiv 2212.08195, Dec 2022) both ground text in engine facts; same direction.
- **Moodfish's own numbers** (reports/addendum-u-narrator-and-findability.md, 5 Dec 2026, Qwen3.5-9B in LM Studio, 30 games, 212 key moments): first-try fact-check failures 26.4%; after one retry 2.8% fail (under R9's 5%); ~0.95 s per call. Failure causes: class words (22), unsupplied `{pattern_sentence}` (17) and `{clock}` (16).
- **Cheap fixes** (no play change): (a) list allowed placeholders per moment and reject others in a JSON schema field; (b) state the banned words in the system prompt with one negative example; (c) LM Studio OpenAI-compatible endpoint accepts `response_format` (0.3.18 added `type: "text"`; JSON-schema structured output via `response_format.json_schema` is documented in LM Studio's structured-output docs, verify on the installed version); (d) keep `reasoning_effort: none` / `enable_thinking: false` (already sent in narrator.py) so thinking tokens don't eat `max_tokens: 400`.

## Local models for a 16 GB AMD RX 9070 XT (LM Studio)
Hardware: RX 9070 XT 16 GB GDDR6, 640 GB/s (AMD figure via bestllmfor.com guide, read 11 Dec 2026). On Windows, the guide names llama.cpp's **Vulkan** engine as the fallback (it does not state LM Studio's Windows backend for RDNA4); ROCm support for 9000-series arrived on Linux in LM Studio 0.3.19 (same guide). Rough theoretical ceiling ~46 tok/s for a 14 GB model (bandwidth-bound; same guide); 7B Q4 ~100 tok/s generation (llama.cpp ROCm) in a community table. Narrations are ~100-200 tokens, so any model below is fast enough (< 3 s).

| Model | Released | Size (params) | 4-bit file | Licence | Fit / note vs Qwen3.5-9B |
|---|---|---|---|---|---|
| **Qwen3.5-9B** (current) | Feb-Mar 2026 | 9B dense | ~6-8 GB | Apache-2.0 | Baseline. Leads Gemma 4 12B on knowledge and tool use (betterclaw comparison, read 11 Dec 2026). Measured in Moodfish: 2.8% double-fail. |
| Gemma 4 12B | 3 Jun 2026 | 11.95B dense | ~7-8 GB (Q8 12.7 GB) | Apache-2.0 | Fits easily; reported better at multilingual; weaker tool use. Worth one bake-off for tone. |
| gpt-oss-20b | Aug 2025 | 21B MoE, 3.6B active | MXFP4 12.1 GB | Apache-2.0 | Fits (12.9 GB at 32k ctx). Reasoning model: LM Studio puts reasoning in `message.reasoning` (0.3.23 change); content may be short. Needs a test that `content` is non-empty. |
| Gemma 4 26B-A4B | 31 Mar 2026 | 25.2B MoE, 3.8B active | IQ4_XS 13.6 GB | Apache-2.0 | Tight (14.6 GB at 32k, text only). Writing pick in PCSP's list. Only if 12B's tone wins and RAM allows. |
| Qwen3.8-27B | Aug 2026 | 27.8B dense | IQ3_XXS 10.9 GB | Apache-2.0 | Fits only at 3-bit; quality loss at 3-bit; slower. Not recommended for a slot-filler. |
| Qwen3.5-4B | Feb-Mar 2026 | 4B | ~3.3 GB | Apache-2.0 | The K3 LoRA fallback base; only if RAM is the constraint. |
Sources for sizes/dates: PCSP "Best Local AI Models 2026 by VRAM" and betterclaw "Gemma 4 vs Qwen 3.5, 3.6 and 3.8" (both read 11 Dec 2026; PCSP dated 4 Nov 2026; betterclaw published 5 Aug 2026, updated 11 Dec 2026). Treat benchmark claims as third-party.

**Recommendation:** the task is short, constrained rewriting; model size has diminishing returns once placeholders do the facts. Keep Qwen3.5-9B; run one 30-game bake-off with Gemma 4 12B (tone) and gpt-oss-20b (rule-following), scored on (1) double-fail rate, (2) first-try fail rate, (3) an agent rubric for clarity/tone on 20 reviews, (4) seconds per call. Switch only if (1) stays ≤ 5% and (3) improves.

## Sources
- Lichess, "Accuracy metric" page (read 11 Dec 2026): https://www.lichess.org/page/accuracy
- Chess.com support, "How are moves classified?" (Classification V2; updated week of 11 Dec 2026): https://support.chess.com/en/articles/8572705-how-are-moves-classified-what-is-a-blunder-or-brilliant-etc
- Hebbar, Sheng, Oh, Viswanath, "Hallucinations on the Board: Tool-Augmented Evaluation of LLM Chess Commentary", arXiv 2608.04240 (6 Aug 2026; v2 2 Dec 2026): https://arxiv.org/pdf/2608.04240
- "Bridging the Gap between Expert and Language Models: Concept-guided Chess Commentary Generation and Evaluation", arXiv 2410.20811 (Oct 2024): https://arxiv.org/abs/2410.20811
- "Improving Chess Commentaries by Combining Language Models with Symbolic Reasoning Engines", arXiv 2212.08195 (Dec 2022): https://arxiv.org/pdf/2212.08195
- LM Studio API changelog (0.3.x dated 2025; 0.4.0 undated on the page): https://lmstudio.ai/docs/developer/api-changelog
- bestllmfor.com, "LLM on Radeon RX 9070 XT" (read 11 Dec 2026): https://bestllmfor.com/guide/llm-radeon-rx-9070-xt/
- PCSP, "Best Local AI Models 2026 by VRAM" (4 Nov 2026; read 11 Dec 2026): https://pcserverandparts.com/news/best-local-ai-models-2026/
- betterclaw, "Gemma 4 vs Qwen 3.5, 3.6 and 3.8" (5 Aug 2026, updated 11 Dec 2026; read 11 Dec 2026): https://www.betterclaw.io/blog/gemma-4-vs-qwen-3-5
- Moodfish reports/addendum-u-narrator-and-findability.md (5 Dec 2026).
