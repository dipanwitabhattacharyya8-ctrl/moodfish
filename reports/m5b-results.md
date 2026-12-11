> Final verdicts: these are M5b's pre-Y verdicts; Milestone 5c's final verdicts (Addendum Y) are in the "Milestone 5c: close M5" report (HANDOFF.md now, docs/HANDOFF-archive.md once it rotates).

# Milestone 5b Results vs M5a and Lichess Targets (Addendum X)

Measured across 4 fresh seeds (`20261214`, `20261215`, `20261216`, `20261217`) × 200 games = **800 games per preset** at `10+0` (`--workers 9 --no-tests`, mate test on seed `20261214` only) after implementing X1–X5, N3, and W7:
- **Default** (aim 1700 on Maia scale): `reports/runs/pooled-default-m5b` (`config-blended.toml` extending `config.toml`; shifted by W7 from `base_elo = 1600` to `1725` after initial 4-seed `1576` was `-124` off aim)
- **Beginner** (aim 1100 on Maia scale): `reports/runs/pooled-beginner-m5b` (`config-blended-beginner.toml`; `base_elo = 1000`, initial 4-seed `1083` within `±50`)
- **Strong** (aim 2300 on Maia scale): `reports/runs/pooled-strong-m5b` (`config-blended-strong.toml`; shifted by W7 from `base_elo = 2200` to `2300` after initial 4-seed `2212` was `-88` off aim, rerun once to `2235`)

Human targets come from `reports/human-baseline.json` (Lichess `2025-09` standard rated `10+0`, within `±100` of aim, opponent within `±200`), with Maia self-play and Region OTB figures shown in parentheses for extra reference. Lookups for every row match `reports/m5a-gaps.md`.

---

## Chosen Settings (`X1–X5`, `N3`, `W7`)

### 1. Config Parameters (`base_elo`, X4 Resigning, X5 Time Trouble, N3)

| Setting | Default | Beginner | Strong | Notes |
|---|---|---|---|---|
| `maia.base_elo` | `1725` *(was `1600`)* | `1000` *(unchanged)* | `2300` *(was `2200`)* | W7 (`> 50` off aim): shifted once by nearest 25 |
| `outcome.resign_win_pct` | `12.5` *(was `3.0`)* | `13.5` *(was `3.0`)* | `11.5` *(was `3.0`)* | X4 offline replay on M5a + short live checks |
| `outcome.resign_moves` | `2` | `2` | `2` | Held at 2 consecutive moves |
| `outcome.resign_chance` | `0.68` *(was `0.85`)* | `0.54` *(was `0.85`)* | `0.78` *(was `0.85`)* | Balanced with survivorship bias against Maia |
| `clock.zeitnot_slip_chance` | `0.08` *(stays, X5)* | `0.50` *(stays, X5)* | `0.30` *(was `0.011`)* | Chosen from `5+0` short runs (`0.25` -> `1.55x`, `0.35` -> `0.92x`) |
| `session.session_blunder_scale` | `1.5` *(N3)* | `1.5` *(N3)* | `1.5` *(N3)* | Set in `config.toml` |

### 2. Per-Band Lichess Think-Time Fit (`data/think_time.json`, X1–X2)

Fitted from `X:\moodfish-downloads\lichess\2025-09` (no downloads; 130,130 cached Maia positions), preserving the Region OTB baseline at top level (`fallback_to_region` when class `< 300` sides: `classical` in `1100` with 72 sides and `2300` with 12 sides; `default-1700 classical` had 447 sides). Calibrated with `long_think_probability = 0.04` and per-class `sigma_scale` (removing pooled between-player speed variance so single-player tails match `human-baseline.json` `thinks_by_tc`):

| Band (`aim`) | Class | Lichess sides | `mu_shift` | `sigma_scale` | X2 Cap (`p999_start_share`, s at 10+0) |
|---|---|---:|---:|---:|---|
| `1100` (`beginner`) | `rapid-sd` (`10+0`) | 13,461 | `+0.1205` | `0.7205` | `0.17000` (`102.0 s`) |
| `1100` (`beginner`) | `blitz-sd` / `blitz` / `rapid` | 26,995 / 16,641 / 5,331 | `+0.1700` / `+0.1711` / `+0.1843` | `0.6537` / `0.6643` / `0.7170` | `0.20556` / `0.30217` / `0.24000` |
| `1700` (`default`) | `rapid-sd` (`10+0`) | 24,334 | `+0.0674` | `0.7627` | `0.17667` (`106.0 s`) |
| `1700` (`default`) | `blitz-sd` / `blitz` / `rapid` / `classical` | 76,234 / 30,542 / 7,141 / 447 | `+0.0952` / `+0.2260` / `+0.1945` / `+0.2673` | `0.6713` / `0.5904` / `0.6818` / `0.6502` | `0.20241` / `0.35000` / `0.33667` / `0.82573` |
| `2300` (`strong`) | `rapid-sd` (`10+0`) | 1,648 | `+0.0941` | `0.7486` | `0.24000` (`144.0 s`) |
| `2300` (`strong`) | `blitz-sd` / `blitz` / `rapid` | 12,965 / 4,906 / 369 | `+0.1270` / `+0.2424` / `+0.1139` | `0.6748` / `0.6186` / `0.7557` | `0.23889` / `0.40000` / `0.36579` |

---

## Default (aim 1700, `config-blended.toml` + `config.toml` `base_elo = 1725`)

| Measure | M5a (95% interval) | M5b (95% interval) | Human / spec target (95% interval, source) | Inside or outside |
|---|---|---|---|---|
| Strength (Maia scale) | `1660` (`1614 to 1708`, n=396) | `1739` (`1692 to 1787`, n=396) *(SF `1419`, `1350 to 1475`, n=404)* | `1700` (`±50` W7 band, config aim) | **Inside** (`+39` from aim; `1700` in CI) |
| F3: games with >=1 blunder | `44.2%` (`40.8% to 47.7%`, 354/800) | `44.4%` (`39.8% to 49.0%`, 355/800) | `50.0%` (no CI, config `1 - clean_game_chance`) | **Outside exact / PASS card** (`-5.6 pp`; F2 exec `64%`; N3 session-clustered CI) |
| F1: find-roll failure rate | `14.7%` (`12.8% to 16.8%`, 179/1217) | `13.1%` (`11.5% to 14.9%`, 198/1510) *(W5 base judge-lost `8.3%`, `7.0% to 9.8%`, 126/1512)* | `15.0%` (`13.2% to 16.8%`, config `1 - find_mate_probability`) | **Inside** (CIs overlap; inside expected `[13.2%, 16.8%]` overlap) |
| Q1: logged blunder+slip ratio | `2.59x` (`2.13x to 3.15x`; `5.1%` vs `2.0%`, 117/2311) | `0.38x` (`0.05x to 2.68x`; `0.8%` vs `2.1%`, 1/124) | `> 1.50x` (no CI, A11/Q1 check; config `3.0x`) | **Outside point estimate** (`warn`; only `124` zt moves in 800g at 10+0; CI spans `2.68x`) |
| Q1: judged 150+ cp ratio (W4) | `0.52x` (`0.44x to 0.61x`; `6.5%` vs `12.5%`, 150/2311 vs 3076/24621) | `0.14x` (`0.03x to 0.54x`; `1.6%` vs `11.8%`, 2/124 vs 2751/23391) | `0.71x` (`0.48x to 1.05x`, Lichess 1700 10+0 `8.3%` vs `11.7%`) | **Inside** (CIs overlap `[0.48, 0.54]`, wide due to `n=124` zt moves) |
| Session r (`session_in`) | `-0.02` (`-0.09 to +0.06`, 661 pairs) | `+0.00` (`-0.07 to +0.08`, 658 pairs) | `> +0.20` (no CI, C18 / mood session spec) | **Outside** (`fail`) |
| Form vs loss (`form_r`) | `-0.09` (`-0.16 to -0.02`, n=800) | `-0.05` (`-0.12 to +0.02`, n=800) | `<= -0.30` (no CI, report `form` pass rule) | **Outside** (`warn`) |
| Draws (W4 vs Maia / all) | Vs Maia S1-adj: `6.5%` (`4.1% to 8.9%`); raw: `7.6%`; all: `6.6%` | Vs Maia S1-adj: `5.0%` (`2.9% to 7.1%`, n=396); raw: `6.3%` (`4.3% to 9.2%`, 25/396); all: `6.8%` (`5.2% to 8.7%`, 54/800) | `4.5%` (`4.3% to 4.8%`, Lichess 1700 10+0, 1115/24510) *(Maia `9.5%`, Region `23.2%`)* | **Inside** (S1-adj vs Maia `2.9% to 7.1%` overlaps Lichess; `+0.5 pp`) |
| Resigning (non-time losses, W4) | `75.0%` (`71.0% to 78.6%`, 369/492) | `71.1%` (`66.9% to 75.1%`, 328/461) | `72.4%` (`71.5% to 73.2%`, Lichess 1700 10+0, 7543/10425) *(Region `86.1%` incl. time)* | **Inside** (CIs overlap; `-1.3 pp` from target) |
| Premature resigns (>=10% win, W4) | `1.1%` (`0.4% to 2.8%`, 4/369) | `16.5%` (`12.8% to 20.9%`, 54/328) | `16.2%` (`11.7% to 21.9%`, Lichess 1700 judged, 32/198) | **Inside** (CIs overlap; `+0.3 pp` from target) |
| Losses on time (of all losses) | `0.0%` (`0.0% to 0.8%`, 0/492) | `0.0%` (`0.0% to 0.8%`, 0/461) | `11.0%` (`10.4% to 11.5%`, Lichess 1700 10+0) | **Outside** (time forfeits unmodelled, X7) |
| Hopeless moves (mean, all losses) | `1.05` (`0.87 to 1.24`, n=492) | `0.80` (`0.60 to 1.00`, n=461) | `0.34` (`0.21 to 0.46`, Lichess 1700 judged 300 losses) *(Region `0.30`)* | **Outside** (`+0.46` higher; bounded by failed resign rolls & mates) |
| Clock left at end (reweighted, W4) | `30.3%` (`29.2% to 31.4%`, n=800) *(raw `26.5%`)* | `54.6%` (`53.9% to 55.3%`, n=800) *(raw `54.1%`, `52.6% to 55.7%`)* | `54.2%` (`53.9% to 54.6%`, Lichess 1700 10+0, 24438 sides) *(Region `22.4%`)* | **Inside** (`+0.4 pp`, CIs overlap, `pass`) |
| Thinks >10% of start (sides, X3) | `85.2%` (`82.6% to 87.5%`, 682/800) | `19.2%` (`16.4% to 21.9%` rew.; raw `19.2%`, 154/800) | `16.4%` (`15.9% to 16.9%`, Lichess 1700 10+0, 3996/24369 sides) | **Inside** (`+2.8 pp` within `±5 pp`, CIs overlap, `pass`) |

---

## Beginner (aim 1100, `config-blended-beginner.toml`, `base_elo = 1000`)

| Measure | M5a (95% interval) | M5b (95% interval) | Human / spec target (95% interval, source) | Inside or outside |
|---|---|---|---|---|
| Strength (Maia scale) | `1073` (`1031 to 1114`, n=480) | `1083` (`1041 to 1125`, n=480) *(SF `1036`, `954 to 1095`, n=320)* | `1100` (`±50` W7 band, config aim) | **Inside** (`-17` from aim; `1100` in CI) |
| F3: games with >=1 blunder | `72.0%` (`68.8% to 75.0%`, 576/800) | `69.8%` (`65.8% to 73.7%`, 558/800) | `80.0%` (no CI, config `1 - clean_game_chance`) | **Outside** (`fail`, `-10.2 pp`; F2 exec `62%` plus shorter resigned losses) |
| F1: find-roll failure rate | `31.2%` (`29.0% to 33.6%`, 479/1533) | `29.4%` (`27.1% to 31.7%`, 431/1468) *(W5 base judge-lost `18.6%`, `16.7% to 20.7%`, 275/1476)* | `30.0%` (`27.7% to 32.3%`, config `1 - find_mate_probability`) | **Inside** |
| Q1: logged blunder+slip ratio | `3.87x` (`3.47x to 4.32x`; `20.3%` vs `5.2%`, 342/1686) | `0.73x` (`0.28x to 1.92x`; `3.8%` vs `5.2%`, 4/104) | `> 1.50x` (no CI, A11/Q1 check; config `3.0x`) | **Outside point estimate** (`warn`; only `104` zt moves at 10+0; CI covers `1.92x`) |
| Q1: judged 150+ cp ratio (W4) | `0.60x` (`0.52x to 0.68x`; `11.3%` vs `18.9%`, 190/1686 vs 4180/22131) | `0.22x` (`0.09x to 0.58x`; `3.8%` vs `17.3%`, 4/104 vs 3709/21500) | `0.69x` (`0.45x to 1.08x`, Lichess 1100 10+0 `10.7%` vs `15.5%`) | **Inside** (CIs overlap at `0.45x to 0.58x`) |
| Session r (`session_in`) | `+0.01` (`-0.07 to +0.09`, 661 pairs) | `-0.01` (`-0.09 to +0.06`, 658 pairs) | `> +0.20` (no CI, C18 / mood session spec) | **Outside** (`fail`) |
| Form vs loss (`form_r`) | `-0.15` (`-0.22 to -0.08`, n=800) | `-0.07` (`-0.14 to -0.00`, n=800) | `<= -0.30` (no CI, report `form` pass rule) | **Outside** (`warn`) |
| Draws (W4 vs Maia / all) | Vs Maia S1-adj: `4.8%` (`3.0% to 6.5%`); raw: `9.4%`; all: `7.6%` | Vs Maia S1-adj: `6.7%` (`4.5% to 8.9%`, n=480); raw: `9.4%` (`7.1% to 12.3%`, 45/480); all: `9.0%` (`7.2% to 11.2%`, 72/800) | `4.2%` (`3.9% to 4.5%`, Lichess 1100 10+0, 610/14523) *(Maia `10.5%`, Region `9.0%`)* | **Inside (borderline)** (S1-adj CI `4.5% to 8.9%` touches `4.5%`, `+2.5 pp`; all-games higher) |
| Resigning (non-time losses, W4) | `78.8%` (`75.0% to 82.1%`, 401/509) | `61.2%` (`56.8% to 65.3%`, 307/502) | `56.7%` (`55.5% to 58.0%`, Lichess 1100 10+0, 3489/6151) *(Region `57.0%` incl. time)* | **Inside** (CIs overlap at `56.8% to 58.0%`) |
| Premature resigns (>=10% win, W4) | `1.5%` (`0.7% to 3.2%`, 6/401) | `16.9%` (`13.2% to 21.5%`, 52/307) | `12.2%` (`7.8% to 18.4%`, Lichess 1100 judged, 18/148) | **Inside** (CIs overlap) |
| Losses on time (of all losses) | `0.0%` (`0.0% to 0.7%`, 0/509) | `0.0%` (`0.0% to 0.8%`, 0/502) | `12.1%` (`11.3% to 12.8%`, Lichess 1100 10+0) | **Outside** (time forfeits unmodelled, X7) |
| Hopeless moves (mean, all losses) | `0.98` (`0.82 to 1.15`, n=509) | `1.54` (`1.20 to 1.87`, n=502) | `1.03` (`0.72 to 1.33`, Lichess 1100 judged 300 losses) *(Region `1.11`)* | **Inside** (CIs overlap at `1.20 to 1.33`) |
| Clock left at end (reweighted, W4) | `36.1%` (`34.9% to 37.3%`, n=800) *(raw `31.6%`)* | `59.7%` (`58.9% to 60.5%`, n=800) *(raw `56.3%`, `54.8% to 57.9%`)* | `58.5%` (`58.0% to 58.9%`, Lichess 1100 10+0, 14491 sides) *(Region `22.4%`)* | **Inside** (`+1.2 pp`, CIs overlap at `58.9%`, `pass`) |
| Thinks >10% of start (sides, X3) | `84.6%` (`82.0% to 87.0%`, 677/800) | `9.6%` (`7.6% to 11.6%` rew.; raw `10.1%`, 81/800) | `11.9%` (`11.4% to 12.5%`, Lichess 1100 10+0, 1717/14391 sides) | **Inside** (`-2.3 pp` within `±5 pp`, CIs overlap, `pass`) |

---

## Strong (aim 2300, `config-blended-strong.toml`, `base_elo = 2300` after W7)

| Measure | M5a (95% interval) | M5b (95% interval) | Human / spec target (95% interval, source) | Inside or outside |
|---|---|---|---|---|
| Strength (Maia scale) | `2275` (`2233 to 2316`, n=396) | `2235` (`2192 to 2276`, n=396) *(SF `1753`, `1673 to 1814`, n=404)* | `2300` (`±50` W7 band, config aim) | **Outside point / CI `-65` off aim** (even after W7 shift `2200 -> 2300`; see note) |
| F3: games with >=1 blunder | `21.6%` (`18.9% to 24.6%`, 173/800) | `18.0%` (`15.2% to 20.8%`, 144/800) | `25.0%` (no CI, config `1 - clean_game_chance`) | **Outside exact / PASS card** (`-7.0 pp`; F2 exec `59%`; card passes via `±10 pp` rule) |
| F1: find-roll failure rate | `4.5%` (`3.4% to 6.0%`, 44/969) | `4.0%` (`2.9% to 5.5%`, 36/902) *(W5 base judge-lost `3.2%`, `2.2% to 4.6%`, 29/905)* | `5.0%` (`3.6% to 6.4%`, config `1 - find_mate_probability`) | **Inside** |
| Q1: logged blunder+slip ratio | `1.41x` (`0.96x to 2.07x`; `0.8%` vs `0.5%`, 30/3944) | `14.81x` (`10.52x to 20.85x`; `8.3%` vs `0.6%`, 39/469) | `> 1.50x` (no CI, A11/Q1 check; config `3.0x`) | **Inside** (`pass`) |
| Q1: judged 150+ cp ratio (W4) | `0.57x` (`0.50x to 0.66x`; `5.2%` vs `9.1%`, 205/3944 vs 2549/28129) | `0.64x` (`0.45x to 0.92x`; `6.2%` vs `9.6%`, 29/469 vs 2426/25184) | `1.25x` (`0.96x to 1.61x`, Lichess 2300 10+0 thin `8.8%` vs `7.1%`) | **Outside** (`0.45 to 0.92` below `0.96 to 1.61`; see X5 note) |
| Session r (`session_in`) | `+0.05` (`-0.03 to +0.12`, 661 pairs) | `+0.01` (`-0.06 to +0.09`, 658 pairs) | `> +0.20` (no CI, C18 / mood session spec) | **Outside** (`fail`) |
| Form vs loss (`form_r`) | `-0.10` (`-0.17 to -0.03`, n=800) | `-0.04` (`-0.11 to +0.03`, n=800) | `<= -0.30` (no CI, report `form` pass rule) | **Outside** (`warn`) |
| Draws (W4 vs Maia / all) | Vs Maia S1-adj: `4.9%` (`2.8% to 7.0%`); raw: `5.6%`; all: `7.8%` | Vs Maia S1-adj: `6.4%` (`4.0% to 8.8%`, n=396); raw: `6.8%` (`4.7% to 9.7%`, 27/396); all: `6.4%` (`4.9% to 8.3%`, 51/800) | `9.7%` (`8.3% to 11.2%`, Lichess 2300 10+0 thin, 160/1653) *(Maia `14.5%`, Region `34.8%`)* | **Inside (S1-adj CI overlaps)** (`4.0% to 8.8%` overlaps `8.3% to 11.2%`; `-3.3 pp`) |
| Resigning (non-time losses, W4) | `68.5%` (`64.3% to 72.3%`, 358/523) | `79.3%` (`75.8% to 82.5%`, 438/552) | `82.5%` (`79.3% to 85.3%`, Lichess 2300 10+0 thin, 505/612) *(Region `97.4%` incl. time)* | **Inside** (CIs overlap; `-3.2 pp` from target) |
| Premature resigns (>=10% win, W4) | `2.2%` (`1.1% to 4.3%`, 8/358) | `17.8%` (`14.5% to 21.7%`, 78/438) | `27.0%` (`21.5% to 33.4%`, Lichess 2300 judged, 57/211) | **Inside (edge overlap)** (`14.5% to 21.7%` overlaps `21.5% to 33.4%`; `-9.2 pp`) |
| Losses on time (of all losses) | `0.0%` (`0.0% to 0.7%`, 0/523) | `0.0%` (`0.0% to 0.7%`, 0/552) | `13.4%` (`11.1% to 16.1%`, Lichess 2300 10+0 thin) | **Outside** (time forfeits unmodelled, X7) |
| Hopeless moves (mean, all losses) | `1.04` (`0.87 to 1.20`, n=523) | `0.47` (`0.33 to 0.61`, n=552) | `0.63` (`0.34 to 0.92`, Lichess 2300 judged 300 losses) *(Region `0.02`)* | **Inside** (CIs overlap; `-0.16` from target) |
| Clock left at end (reweighted, W4) | `26.5%` (`25.4% to 27.7%`, n=800) *(raw `20.4%`)* | `41.1%` (`40.4% to 41.9%`, n=800) *(raw `42.4%`, `40.9% to 44.0%`)* | `42.9%` (`41.5% to 44.2%`, Lichess 2300 10+0 thin, 1652 sides) *(Region `22.4%`)* | **Inside** (`-1.7 pp`, CIs overlap, `pass`) |
| Thinks >10% of start (sides, X3) | `90.8%` (`88.5% to 92.6%`, 726/800) | `41.2%` (`37.8% to 44.6%` rew.; raw `40.4%`, 323/800) | `37.2%` (`34.9% to 39.5%`, Lichess 2300 10+0 thin, 613/1649 sides) | **Inside** (`+4.0 pp` within `±5 pp`, CIs overlap, `pass`) |

---

## N3 Session Behaviour (`session_in`, `form_r`, and Multiplier Mechanics)

| Preset | `session_in` (M5a -> M5b) | `form_r` (M5a -> M5b) | `within_form_r` | `r(slip_multiplier, blundered)` | Blundering-game rate (good day `<0.8x` -> bad day `>1.2x`) | Game-to-game `autocorr` (blunder boolean) |
|---|---|---|---|---|---|---|
| **Default** | `-0.02 -> +0.00` (`-0.07 to +0.08`) | `-0.09 -> -0.05` (`-0.12 to +0.02`) | `+0.954` | `+0.359` | `27.4%` (`87/317`) -> `69.1%` (`132/191`) | `+0.11` (`fail`, target `±0.10`) |
| **Beginner** | `+0.01 -> -0.01` (`-0.09 to +0.06`) | `-0.15 -> -0.07` (`-0.14 to -0.00`) | `+0.954` | `+0.322` | `51.7%` (`164/317`) -> `86.4%` (`165/191`) | `+0.12` (`fail`, target `±0.10`) |
| **Strong** | `+0.05 -> +0.01` (`-0.06 to +0.09`) | `-0.10 -> -0.04` (`-0.11 to +0.03`) | `+0.954` | `+0.197` | `11.0%` (`35/317`) -> `24.1%` (`46/191`) | `+0.03` (`pass`, target `±0.10`) |

N3 clearly drives per-game blundering by `2.2x–2.5x` between good-day and bad-day sessions (creating `+0.11`/`+0.12` adjacent-game blunder correlation in `default` and `beginner`). Even so, `1`–`2` per-game blunders (`~5–10 cp` averaged over `~40` moves) are small compared to normal game-to-game tactical noise (`~40–60 cp/move` SD), so `session_in` remains near zero (`+0.00`, `-0.01`, `+0.01`) and `form_r` near `-0.05` (`X6`: kept as written).

---

## Diagnostic Notes on Remaining Gaps

- **Strong `base_elo` (`2235`, `-65` from `2300`):** Raising `resign_win_pct` from `3.0%` to `11.5%` forfeited marginal `-500 cp` positions against Maia `1900–2500` (`2275 -> 2212`); the single allowed W7 shift (`2200 -> 2300`) gained `+23` Elo to `2235` because Maia-3 policy + fixed `1700` veto flatten near `2250–2350` (`config.toml`).
- **Strong `Q1 judged 150+` (`0.64x` vs `1.25x [0.96, 1.61]`):** `zeitnot_slip_chance = 0.30` raised `Q1 logged` from `1.41x WARN` to `14.81x PASS` (`39` slips in `511` zeitnot moves = `7.6%`), and `24/39` (`62%`) of those slips lost `>= 150 cp` by depth-12 Stockfish. However, `94%+` of `strong`'s `10+0` zeitnot moves happen in deep endgames (`+500` endgame ramp) where non-slip `150+ cp` losses are only `1.1%` (`5/472`), keeping total zeitnot `150+` at `6.2%` (`29/469`) against `9.6%` (`2426/25184`) for normal middlegame/opening play (`0.64x`).
- **Beginner `F3` (`69.8%` vs `80.0%`, `-10.2 pp`):** `-0.2 pp` past F3's `±10 pp` rule in `M5b` (M5a had `72.0%`), reflecting `62%` F2 blunder execution combined with earlier `13.5%` resignations cutting short late middlegames (`202` vs `242` clean games).
- **Zero crashes/errors across 2,400 confirmation games:** `errors`, `a11_clock`, `w6_long_think`, `s1_resign`, `mates` (F1), `blind_spot` (S2), `misclicks` (S3), and `c18_lognormal` all passed on all 3 pooled presets.
