# Milestone 5a Gaps and Seed-20261204 Artefacts

Measured across 4 fresh seeds (`20261210`, `20261211`, `20261212`, `20261213`) x 200 games = **800 games per preset** at `10+0` (`--workers 9 --no-tests`, mate test on seed `20261210` only), with **no play or config changes** relative to commit `e0b2364`:
- Default: `reports/runs/pooled-default-m5a` (`config-blended.toml`, aim 1700 on Maia scale)
- Beginner: `reports/runs/pooled-beginner-m5a` (`config-blended-beginner.toml`, aim 1100 on Maia scale)
- Strong: `reports/runs/pooled-strong-m5a` (`config-blended-strong.toml`, aim 2300 on Maia scale)

Human targets come from `reports/human-baseline.json` (Lichess `2025-09` standard rated `10+0`, within +/-100 of aim, opponent within +/-200; 300 lost games and 300 sides judged at depth 12 / 20 per band), with Maia self-play (`20261205-*-maia-baseline-*`) and Region OTB (`reports/human-tells-region-baseline.json`) shown as extra reference where applicable, and config / spec targets for internal controls (`W7`, `F3`, `F1`, `Q1`, `session_in`, `form_r`). Note that the Lichess `2300` sample (`strong`) reached `1,653` of the `3,000` target sides before hitting the 500 MB download cap.

---

## Default (aim 1700, `config-blended.toml`)

| Measure | Moodfish pooled (95% interval) | Human / spec target (95% interval, source) | Inside or outside |
|---|---|---|---|
| Strength (Maia scale) | `1660` (`1614 to 1708`, n=396) *(SF scale: `1377`, `1301 to 1436`, n=404)* | `1700` (`+/-50` W7 band, config aim) | **Inside** (`-40` from aim; `1700` in CI) |
| F3: games with >=1 blunder | `44.2%` (`40.8% to 47.7%`, 354/800) | `50.0%` (no CI, config `1 - clean_game_chance`) | **Outside** (`-5.8 pp`, CI below `50.0%`; F2 exec `58%`; card passes via +/-10 pp rule) |
| F1: find-roll failure rate | `14.7%` (`12.8% to 16.8%`, 179/1217) *(W5 base judge-lost `7.5%`, `6.2% to 9.1%`, 92/1222)* | `15.0%` (`13.0% to 17.0%`, config `1 - find_mate_probability`) | **Inside** |
| Q1: logged blunder+slip ratio | `2.59x` (`2.13x to 3.15x`; `5.1%` vs `2.0%`, 117/2311) | `> 1.50x` (no CI, A11/Q1 check; config `3.0x`) | **Inside** (`pass`) |
| Q1: judged 150+ cp ratio (W4) | `0.52x` (`0.44x to 0.61x`; `6.5%` vs `12.5%`, 150/2311 vs 3076/24621) | `0.71x` (`0.48x to 1.05x`, Lichess 1700 10+0 `8.3%` vs `11.7%`) | **Inside** (CIs overlap) |
| Session r (`session_in`) | `-0.02` (`-0.09 to +0.06`, 661 pairs) | `> +0.20` (no CI, C18 / mood session spec) | **Outside** (`fail`) |
| Form vs loss (`form_r`) | `-0.09` (`-0.16 to -0.02`, n=800) | `<= -0.30` (no CI, report `form` pass rule) | **Outside** (`warn`) |
| Draws (W4 vs Maia / all) | Vs Maia S1-adj: `6.5%` (`4.1% to 8.9%`, n=396); vs Maia raw: `7.6%` (`5.4% to 10.6%`, 30/396); all: `6.6%` (`5.1% to 8.6%`, 53/800) | `4.5%` (`4.3% to 4.8%`, Lichess 1700 10+0, 1115/24510) *(Maia `9.5%`, Region `23.2%`)* | **Inside** (S1-adj vs Maia CI overlaps Lichess; all-games CI `5.1% to 8.6%` sits slightly above) |
| Resigning (non-time losses, W4) | `75.0%` (`71.0% to 78.6%`, 369/492) | `72.4%` (`71.5% to 73.2%`, Lichess 1700 10+0, 7543/10425) *(Region `86.1%` incl. time)* | **Inside** (CIs overlap) |
| Premature resigns (>=10% win, W4) | `1.1%` (`0.4% to 2.8%`, 4/369) | `16.2%` (`11.7% to 21.9%`, Lichess 1700 judged, 32/198) | **Outside (much lower)** (S1 card passes via `<= human + 5%`) |
| Losses on time (of all losses) | `0.0%` (`0.0% to 0.8%`, 0/492) | `11.0%` (`10.4% to 11.5%`, Lichess 1700 10+0, 1282/11707) | **Outside** |
| Hopeless moves (mean, all losses) | `1.05` (`0.87 to 1.24`, n=492) | `0.34` (`0.21 to 0.46`, Lichess 1700 judged 300 losses) *(Region `0.30`)* | **Outside** (`+0.71` higher) |
| Clock left at end (reweighted, W4) | `30.3%` (`29.2% to 31.4%`, n=800) *(raw `26.5%`, `25.2% to 27.8%`)* | `54.2%` (`53.9% to 54.6%`, Lichess 1700 10+0, 24438 sides) *(Region `22.4%`)* | **Outside** (`warn`, `-23.9 pp`) |
| Thinks >10% of start (sides, W6) | `85.2%` (`82.6% to 87.5%`, 682/800) | `16.4%` (`15.9% to 16.9%`, Lichess 1700 10+0, 3996/24369 sides) | **Outside** (`warn`, `5.2x` higher) |

---

## Beginner (aim 1100, `config-blended-beginner.toml`)

| Measure | Moodfish pooled (95% interval) | Human / spec target (95% interval, source) | Inside or outside |
|---|---|---|---|
| Strength (Maia scale) | `1073` (`1031 to 1114`, n=480) *(SF scale: `1052`, `975 to 1110`, n=320)* | `1100` (`+/-50` W7 band, config aim) | **Inside** (`-27` from aim; `1100` in CI) |
| F3: games with >=1 blunder | `72.0%` (`68.8% to 75.0%`, 576/800) | `80.0%` (no CI, config `1 - clean_game_chance`) | **Outside** (`-8.0 pp`, CI below `80.0%`; F2 exec `63%`; card passes via +/-10 pp rule) |
| F1: find-roll failure rate | `31.2%` (`29.0% to 33.6%`, 479/1533) *(W5 base judge-lost `17.2%`, `15.4% to 19.2%`, 266/1547)* | `30.0%` (`27.7% to 32.3%`, config `1 - find_mate_probability`) | **Inside** (CIs overlap) |
| Q1: logged blunder+slip ratio | `3.87x` (`3.47x to 4.32x`; `20.3%` vs `5.2%`, 342/1686) | `> 1.50x` (no CI, A11/Q1 check; config `3.0x`) | **Inside** (`pass`) |
| Q1: judged 150+ cp ratio (W4) | `0.60x` (`0.52x to 0.68x`; `11.3%` vs `18.9%`, 190/1686 vs 4180/22131) | `0.69x` (`0.45x to 1.08x`, Lichess 1100 10+0 `10.7%` vs `15.5%`) | **Inside** (CIs overlap) |
| Session r (`session_in`) | `+0.01` (`-0.07 to +0.09`, 661 pairs) | `> +0.20` (no CI, C18 / mood session spec) | **Outside** (`fail`) |
| Form vs loss (`form_r`) | `-0.15` (`-0.22 to -0.08`, n=800) | `<= -0.30` (no CI, report `form` pass rule) | **Outside** (`warn`) |
| Draws (W4 vs Maia / all) | Vs Maia S1-adj: `4.8%` (`3.0% to 6.5%`, n=480); vs Maia raw: `9.4%` (`7.1% to 12.3%`, 45/480); all: `7.6%` (`6.0% to 9.7%`, 61/800) | `4.2%` (`3.9% to 4.5%`, Lichess 1100 10+0, 610/14523) *(Maia `10.5%`, Region `9.0%`)* | **Inside** (S1-adj vs Maia CI overlaps Lichess; all-games `6.0% to 9.7%` is above) |
| Resigning (non-time losses, W4) | `78.8%` (`75.0% to 82.1%`, 401/509) | `56.7%` (`55.5% to 58.0%`, Lichess 1100 10+0, 3489/6151) *(Region `57.0%` incl. time)* | **Outside** (`+22.1 pp` too high) |
| Premature resigns (>=10% win, W4) | `1.5%` (`0.7% to 3.2%`, 6/401) | `12.2%` (`7.8% to 18.4%`, Lichess 1100 judged, 18/148) | **Outside (much lower)** (S1 card passes via `<= human + 5%`) |
| Losses on time (of all losses) | `0.0%` (`0.0% to 0.7%`, 0/509) | `12.1%` (`11.3% to 12.8%`, Lichess 1100 10+0, 843/6994) | **Outside** |
| Hopeless moves (mean, all losses) | `0.98` (`0.82 to 1.15`, n=509) | `1.03` (`0.72 to 1.33`, Lichess 1100 judged 300 losses) *(Region `1.11`)* | **Inside** (CIs overlap) |
| Clock left at end (reweighted, W4) | `36.1%` (`34.9% to 37.3%`, n=800) *(raw `31.6%`, `30.1% to 33.1%`)* | `58.5%` (`58.0% to 58.9%`, Lichess 1100 10+0, 14491 sides) *(Region `22.4%`)* | **Outside** (`warn`, `-22.4 pp`) |
| Thinks >10% of start (sides, W6) | `84.6%` (`82.0% to 87.0%`, 677/800) | `11.9%` (`11.4% to 12.5%`, Lichess 1100 10+0, 1717/14391 sides) | **Outside** (`warn`, `7.1x` higher) |

---

## Strong (aim 2300, `config-blended-strong.toml`)

| Measure | Moodfish pooled (95% interval) | Human / spec target (95% interval, source) | Inside or outside |
|---|---|---|---|
| Strength (Maia scale) | `2275` (`2233 to 2316`, n=396) *(SF scale: `1804`, `1734 to 1861`, n=404)* | `2300` (`+/-50` W7 band, config aim) | **Inside** (`-25` from aim; `2300` in CI) |
| F3: games with >=1 blunder | `21.6%` (`18.9% to 24.6%`, 173/800) | `25.0%` (no CI, config `1 - clean_game_chance`) | **Outside** (`-3.4 pp`, CI below `25.0%`; F2 exec `63%`; card passes via +/-10 pp rule) |
| F1: find-roll failure rate | `4.5%` (`3.4% to 6.0%`, 44/969) *(W5 base judge-lost `2.9%`, `2.0% to 4.1%`, 28/969)* | `5.0%` (`3.6% to 6.4%`, config `1 - find_mate_probability`) | **Inside** |
| Q1: logged blunder+slip ratio | `1.41x` (`0.96x to 2.07x`; `0.8%` vs `0.5%`, 30/3944) | `> 1.50x` (no CI, A11/Q1 check; config `3.0x`) | **Outside point estimate** (`warn`, `1.41x < 1.50x`; CI overlaps `1.50x`) |
| Q1: judged 150+ cp ratio (W4) | `0.57x` (`0.50x to 0.66x`; `5.2%` vs `9.1%`, 205/3944 vs 2549/28129) | `1.25x` (`0.96x to 1.61x`, Lichess 2300 10+0 thin `8.8%` vs `7.1%`) | **Outside** (`0.50 to 0.66` below `0.96 to 1.61`) |
| Session r (`session_in`) | `+0.05` (`-0.03 to +0.12`, 661 pairs) | `> +0.20` (no CI, C18 / mood session spec) | **Outside** (`fail`) |
| Form vs loss (`form_r`) | `-0.10` (`-0.17 to -0.03`, n=800) | `<= -0.30` (no CI, report `form` pass rule) | **Outside** (`warn`) |
| Draws (W4 vs Maia / all) | Vs Maia S1-adj: `4.9%` (`2.8% to 7.0%`, n=396); vs Maia raw: `5.6%` (`3.7% to 8.3%`, 22/396); all: `7.8%` (`6.1% to 9.8%`, 62/800) | `9.7%` (`8.3% to 11.2%`, Lichess 2300 10+0 thin, 160/1653) *(Maia `14.5%`, Region `34.8%`)* | **Outside vs Maia** (S1-adj `2.8% to 7.0%` below `8.3% to 11.2%`; note all-games CI `6.1% to 9.8%` overlaps) |
| Resigning (non-time losses, W4) | `68.5%` (`64.3% to 72.3%`, 358/523) | `82.5%` (`79.3% to 85.3%`, Lichess 2300 10+0 thin, 505/612) *(Region `97.4%` incl. time)* | **Outside** (`-14.0 pp` too low) |
| Premature resigns (>=10% win, W4) | `2.2%` (`1.1% to 4.3%`, 8/358) | `27.0%` (`21.5% to 33.4%`, Lichess 2300 judged, 57/211) | **Outside (much lower)** (S1 card passes via `<= human + 5%`) |
| Losses on time (of all losses) | `0.0%` (`0.0% to 0.7%`, 0/523) | `13.4%` (`11.1% to 16.1%`, Lichess 2300 10+0 thin, 95/707) | **Outside** |
| Hopeless moves (mean, all losses) | `1.04` (`0.87 to 1.20`, n=523) | `0.63` (`0.34 to 0.92`, Lichess 2300 judged 300 losses) *(Region `0.02`)* | **Slight CI overlap / outside mean** (CIs overlap at `0.87 to 0.92`; mean outside human CI) |
| Clock left at end (reweighted, W4) | `26.5%` (`25.4% to 27.7%`, n=800) *(raw `20.4%`, `19.3% to 21.5%`)* | `42.9%` (`41.5% to 44.2%`, Lichess 2300 10+0 thin, 1652 sides) *(Region `22.4%`)* | **Outside** (`warn`, `-16.4 pp`) |
| Thinks >10% of start (sides, W6) | `90.8%` (`88.5% to 92.6%`, 726/800) | `37.2%` (`34.9% to 39.5%`, Lichess 2300 10+0 thin, 613/1649 sides) | **Outside** (`warn`, `2.4x` higher) |

---

## Earlier `warn`/`fail` marks vs seed `20261204`

Comparing prior `seed = 20261204` runs (`s-default`, `s-beginner`, `s-strong`, `t-default`, `t-beginner`, `t-strong`, `u-default`, `u-beginner`) against the 4 fresh seeds (`20261210`–`20261213`) and pooled 800-game runs separates true **seed-`20261204` / single-run artefacts** from **target/metric artefacts** fixed by W3–W5 and **real gaps**:

### 1. Artefacts of seed `20261204` (and single 200-game seeds)
- **`mates` (`FAIL` on `u-beginner` and `t-beginner`):** Seed `20261204` rolled unusually few mate misses (`24.3%` in `u-beginner`, `24.4%` in `t-beginner`), and pre-W5 code mixed unrolled `slip` moves (`mate_find_roll=None`, e.g., `19` slips in `u-beginner` diluting `73/301 = 24.3%` below `25%`, vs `72/281 = 25.6%` on rolled moves). Across 4 fresh seeds pooled, Beginner is **`31.2%` (`29.0% to 33.6%`, `479/1,533`)** vs `30.0%` (`PASS`), Default is `14.7%` vs `15.0%` (`PASS`), Strong is `4.5%` vs `5.0%` (`PASS`). Individual 200-game seeds still fluctuate (`m5a-beginner-20261212` rolled `36.8%` `FAIL`). No engine bug was present.
- **`session_in` (`WARN` instead of `FAIL` on `s-default`, `t-default`, `u-default`, and `t-strong`):** Seed `20261204` gave atypically positive adjacent-game correlation on `default` (`s-default +0.15`, `t-default +0.08`, `u-default +0.07`) and `t-strong` (`+0.12`), letting their 95% CI upper bounds cross `+0.20` and show `WARN` instead of `FAIL`. Pooled on fresh seeds (`661` pairs each), all three presets hover near zero and **`FAIL`**: default `-0.02` (`-0.09 to +0.06`), beginner `+0.01` (`-0.07 to +0.09`), strong `+0.05` (`-0.03 to +0.12`). Single 200-game M5a seeds still flicker to `WARN` (`m5a-default-20261210 +0.10`, `m5a-beginner-20261213 +0.08`, `m5a-strong-20261210/12/13 +0.14/+0.08/+0.07`).
- **`a11_zeitnot` sign inversion on `t-strong` (`WARN`, `0.89x`):** On `t-strong` (`seed = 20261204`), Strong had `0.4%` vs `0.5%` (`0.89x < 1.0x`), making time trouble appear *more* accurate than normal play (while `s-strong` earlier gave `1.58x PASS`). Across 4 fresh seeds, Strong averages **`1.41x` (`0.96x to 2.07x`)** (`20261210` `1.87x PASS`, `20261212` `1.82x PASS`, `20261211` `0.67x WARN`, `20261213` `1.34x WARN`). So the inverted direction `<1.0x` on `t-strong` was seed `20261204` noise, while the weak magnitude (`1.41x < 1.50x`) remains a real `WARN`.
- **Single-seed / small-sample `WARN` and `FAIL` marks that disappear in 800-game pools:** `s-strong` `tilt` (`WARN`, `-8 cp`; also `m5a-strong-20261211` `+3 cp WARN`), `s-beginner` `session_out` (`FAIL`, `+0.43`/`-0.41`; also `m5a-beginner-20261212` and `m5a-strong-20261210`), `m5a-default-20261213` / `m5a-beginner-20261212` / `m5a-beginner-20261213` `clean` (`FAIL`), `m5a-default-20261210` `autocorr` (`WARN`), and `m5a-strong-20261212` `s2_blind_spot` (`WARN`) all resolve to `PASS` (or `na` for `session_out` awaiting more sessions) in the 800-game pools.

### 2. Earlier marks caused by flawed targets/metrics (resolved by W3–W4, not seed `20261204`)
- **`s1_resign` (`FAIL` on `s-default`/`s-beginner`; `WARN` on `u-default`, `u-beginner`, `t-strong`):** Driven by comparing a single-game highest win% outlier (`11.4%`–`22.0%` max > `5%`) instead of the share of `>=10%`-win resignations (`1.1%`–`2.2%`) against Lichess (`12.2%`–`27.0%`). Under W4, `s1_resign` passes on all 3 presets.
- **`a11_clock` (`PASS` on `t-strong` vs `WARN` on `u-default`, `u-beginner`):** Under the old Region OTB target (`20%–25%`), `t-strong` (`20%`, `122 s`) showed `PASS` while `default` (`26%`) and `beginner` (`35%`) warned for leaving *too much* clock. Against the fair `10+0` Lichess target (`42.9%`–`58.5%`) and W4 length reweighting (`26.5%`–`36.1%`), **every preset uses too much clock** (`16.4` to `23.9 pp` below Lichess), so `strong` is actually `WARN` too.

### 3. Confirmed real marks (hold across fresh seeds and pools)
- **`form` (`WARN` across all presets):** `20261204` (`-0.03` default, `+0.01` beginner, `-0.07` strong) slightly understated the weak negative slope due to seed variance, but the pooled correlations (`-0.09`, `-0.15`, `-0.10`) remain far weaker than `-0.30`.
- **`session_in` (`FAIL` across all presets):** Essentially zero (`-0.02`, `+0.01`, `+0.05`) vs `> +0.20`.
- **`w6_long_think` (`WARN` across all presets):** `84.6%`–`90.8%` of Moodfish game sides take a `>60 s` think vs `11.9%`–`37.2%` on Lichess `10+0`.
- **`a11_clock` (`WARN` across all presets):** `26.5%`–`36.1%` length-reweighted clock left vs `42.9%`–`58.5%` on Lichess `10+0`, and `0.0%` time losses vs `11.0%`–`13.4%`.
- **`resign` rates for `beginner` / `strong`, `premature_resign`, `hopeless_moves` (`default`/`strong`), `F3` exact CIs (`-3.4 to -8.0 pp` shortfall from F2 `<100%` execution), and `errors` minor jitter (`8/31,684` moves >1.75s in `default`, `5/28,480` in `beginner`, max `1.90 s`).**
