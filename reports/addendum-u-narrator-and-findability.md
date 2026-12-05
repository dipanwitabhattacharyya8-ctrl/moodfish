# Addendum U3 and R6: the narrator with a retry, and findability bands (5 Dec 2026)

The same 30 games as the T narrator run (10 of Moodfish's report games checked against their logs, 20 samples), reviewed with `tools/review_samples.py --narrator on`. Fresh counts, kept in the run's own folder (`reports/reviews/20261205-samples-u-narrator`, git-ignored). The model is Qwen3.5-9B in LM Studio.

## Narrator (U3)

| | T run | U run |
|---|---|---|
| Narrations tried | 102 (it then switched itself off) | 212 (every key moment) |
| Failed the fact check on the first try | 16 (15.7%) | 56 (26.4%) |
| ...passed on the retry | (no retry) | 50 |
| Failed twice (counts toward R9's 5%) | 16 (15.7%) | **6 (2.8%)** |
| Narrator switched off | yes | **no** |
| Average model call | 0.92 s | 0.95 s |

First-try failures in the U run: the model named the class itself ("mistake" 21 times, "blunder" once), used `{pattern_sentence}` (17) or `{clock}` (16) when it wasn't given them, or wrote "develop" (once). The 6 double failures are all a class word ("mistake" 5 times, "blunder" once) on the retry.

The first-try rate is higher than T's: the T run narrated only the first 102 moments before switching off, so the two first-try figures cover different moments. Some of the T run's failures were the word "one", which U3 now allows; no first-try failure in the U run was a number word.

## Findability bands (R6)

How the key moments spread across R6's bands. The U run's findability searches use depth 18 (U2), the T run's depth 20.

| Reviews | Key moments | Most find a good move (50%+) | Some do (20-50%) | Few do (under 20%) | No figure |
|---|---|---|---|---|---|
| `20261205-samples-t-narrator` (30) | 212 | 111 (52%) | 47 (22%) | 54 (26%) | 0 (0%) |
| `20261205-samples-u-narrator` (30) | 212 | 113 (53%) | 50 (24%) | 49 (23%) | 0 (0%) |

By class (U run): blunders 50 / 32 / 30 (most / some / few), mistakes 13 / 9 / 9, inaccuracies 50 / 9 / 10. Most inaccuracies fall where most players find a good move; blunders spread more evenly.
