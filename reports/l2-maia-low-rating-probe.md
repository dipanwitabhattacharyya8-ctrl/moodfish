# I2: Maia's rating knob (1000 fixed positions from earlier runs, Maia asked as both players at the same rating)

Stockfish loss is judged at depth 12 on Maia's top 5 moves, weighted by probability (cp, capped at 1000).

## How far apart neighbouring ratings are

| From | To | Total variation distance (mean) | Top move changes | 
|---|---|---:|---:|
| 700 | 900 | 0.109 | 12.0% |
| 900 | 1100 | 0.081 | 12.1% |
| 1100 | 1300 | 0.064 | 10.1% |
| 1300 | 1500 | 0.055 | 7.1% |
| 1500 | 1700 | 0.053 | 6.4% |
| 1700 | 1900 | 0.056 | 6.5% |
| 1900 | 2300 | 0.120 | 13.9% |
| 700 | 2300 | 0.393 | 44.8% |
| 1100 | 2300 | 0.288 | 34.7% |
| 1500 | 1900 | 0.107 | 12.5% |

## What each rating plays (Maia's top 5, probability-weighted)

| Rating | Expected loss of Maia's move (cp) | Probability mass on 100+ cp moves | on 150+ cp moves | Probability of its top move |
|---:|---:|---:|---:|---:|
| 700 | 99.7 | 26.2% | 18.8% | 42.9% |
| 900 | 87.7 | 23.4% | 16.4% | 47.4% |
| 1100 | 79.1 | 21.4% | 14.6% | 50.2% |
| 1300 | 73.3 | 19.9% | 13.4% | 52.1% |
| 1500 | 68.2 | 18.7% | 12.4% | 53.7% |
| 1700 | 63.5 | 17.5% | 11.4% | 55.4% |
| 1900 | 59.1 | 16.2% | 10.3% | 57.0% |
| 2300 | 51.3 | 13.8% | 8.5% | 59.7% |

Between 700 and 2300 the expected loss moves by -48.4 cp; the biggest step between neighbouring ratings is 12.0 cp.

## Reading (L2)

Below 1100 the rating knob is stronger than above it: from 1100 down to 700 Maia's expected loss rises by about 20 cp (about 5 cp per 100 rating points), where from 1100 up to 2300 it falls by about 28 cp over 1,200 points (about 2.3 cp per 100). Neighbouring 200-point steps change its top move in 12% of positions at 700-1100 and 6-7% at 1300-1900. So a low anchor (700) in the limit tables is useful, and Maia's own rating does carry some strength at the weak end. Positions are 1,000 of those played in the I4 default runs (a different draw from I2's, which is why 1100-1900 differ slightly from it).
