# I2: Maia's rating knob (1000 fixed positions from earlier runs, Maia asked as both players at the same rating)

Stockfish loss is judged at depth 12 on Maia's top 5 moves, weighted by probability (cp, capped at 1000).

## How far apart neighbouring ratings are

| From | To | Total variation distance (mean) | Top move changes | 
|---|---|---:|---:|
| 1100 | 1500 | 0.119 | 16.7% |
| 1500 | 1600 | 0.027 | 4.0% |
| 1600 | 1700 | 0.028 | 3.6% |
| 1700 | 1800 | 0.029 | 3.2% |
| 1800 | 1900 | 0.030 | 3.6% |
| 1900 | 2300 | 0.124 | 18.0% |
| 1100 | 2300 | 0.293 | 34.7% |
| 1500 | 1900 | 0.110 | 13.8% |

## What each rating plays (Maia's top 5, probability-weighted)

| Rating | Expected loss of Maia's move (cp) | Probability mass on 100+ cp moves | on 150+ cp moves | Probability of its top move |
|---:|---:|---:|---:|---:|
| 1100 | 77.5 | 20.3% | 14.4% | 48.4% |
| 1500 | 62.9 | 17.1% | 11.7% | 52.1% |
| 1600 | 60.2 | 16.5% | 11.2% | 52.9% |
| 1700 | 57.6 | 15.9% | 10.7% | 53.7% |
| 1800 | 55.3 | 15.3% | 10.3% | 54.4% |
| 1900 | 52.7 | 14.7% | 9.8% | 55.2% |
| 2300 | 45.2 | 12.5% | 8.2% | 58.0% |

Between 1100 and 2300 the expected loss moves by -32.2 cp; the biggest step between neighbouring ratings is 14.6 cp.
Neighbouring ratings 1500-1600-1700-1800-1900 are on average 0.028 apart in total variation distance.
