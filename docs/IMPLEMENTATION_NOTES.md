# Implementation notes (milestones 1 to 3, Addenda D, E1, I and L)

> These notes were in the engine branch's `BUILD_BRIEF.md` until the merge of 4 Dec 2026, when main's brief won. They are kept here unchanged (only the heading levels moved up by one), so the brief stays the spec and this file records how it was built. Where they disagree with the brief, the brief wins; later decisions (Addenda O and P) are in the brief.

## Status and implementation notes

**Milestone 1: done** (branch `milestone-1-core-engine`). Choices made while building it (not locked):

- **Stand-in for Maia:** until the sidecar exists, the "human" distribution is a softmax over Stockfish's
  MultiPV candidates, `exp(-loss / T)`, where the temperature `T` falls linearly from `prior.temperature_at_600`
  (200 cp) to `prior.temperature_at_2600` (25 cp). In milestone 1, the Elo only affects this temperature.
- **Glance blunders** use a second, small Stockfish process (1 MB hash, cleared before each glance). The main
  process's hash already holds the deep search, so a depth-1 search there "sees" everything and never finds a
  glance blunder. Extra keys: `blunders.glance_depth` (2), `glance_candidates` (10) and `glance_max_loss_cp` (80):
  at glance depth, the move must look within 80 cp of the best move.
- **Style weights** for now are per-phase multipliers on four move features: `capture`, `check`, `castle` and
  `pawn_push` (all 1.0). Milestone 3 replaces them with measured weights.
- **`go depth N`** caps the phase depth and never deepens it. `go wtime/btime/movetime` gives a time budget:
  75% for the main search and 20% for scoring glance moves.
- **Tilt on the opponent's eval swing** (`tilt.on_eval_drop`) is implemented but off by default.
- Stockfish is found via `engine.stockfish_path`, then `engines\`, `PATH`, then a winget install.
- Config files may carry a UTF-8 BOM (Notepad / PowerShell 5.1 add one).
- The book is `data/sample_book.json`, a placeholder of 12 hand-written lines built by `tools/make_sample_book.py`.

**Milestone 1.5: done.** The test report is `python -m moodfish.report` (code in `moodfish/report/`). Choices made (not locked):

- **How it works:** each game runs Moodfish (its own process, so its own dice) against Stockfish limited to a `UCI_Elo`
  (default 1600, 2000 and 2400, alternating colours, 0.25 s per Moodfish move, 0.1 s per opponent move). A separate judge
  Stockfish (depth 12) grades every Moodfish move by comparing it with the best move; loss is in centipawns, capped at 1000.
  Games over 240 plies are judged: ahead by 300 cp or more = win. Runs are saved under `reports/runs/` (git-ignored); a
  chosen baseline is committed under `reports/baseline-*`.
- **Accuracy statistics leave out** book moves, forced moves and forced-mate conversions (`mate`), which cannot lose anything.
- **Checks beyond the brief's list**, added because the data showed they matter: unit tests, "unplanned big mistakes"
  (ordinary moves that lose 150+ cp), and whether the form roll changes play (correlation of the form roll with a game's average loss).
- **Thresholds** are in `TARGETS` in `moodfish/report/metrics.py` and shown under each check. The 10-point rule for
  blunder-free games is applied with an allowance for luck in small batches (40 games is a smoke test; use `--games 200`).
- **The decision log gained** `budget` and `form_elo` on every row, and `glance_cp`, `glance_best_cp`,
  `best_cp` and `played_cp` on blunders, so the report can say why a blunder looked fine.
- **Opponents:** Stockfish only until Maia exists (milestone 2); then add Maia at fixed ratings.
- **Run it after every milestone** (CLAUDE.md) and summarise it in plain English.

**Addendum D work order: done.** Choices made while building it (not locked):

- **Superseded by Addendum D:** `strength.form_elo`, `strength.form_veto` and `tilt.veto_extra_cp` are gone. The settings
  are now in `[session]` and `[consult]`.
- **Seeding (A15):** `moodfish/seeding.py` uses note 2's encodings; the PRNG is Python's `random.Random` seeded from the first
  16 bytes of each stream's HMAC. `Seed` 0 draws entropy once per engine process; the hex goes into the log's game record.
- **New game (D2):** counted when a move is first requested, so a repeated `ucinewgame` adds no phantom game. A
  position with a different start FEN still continues the game if it is reachable from the previous position in two moves
  (for GUIs that send only the current FEN).
- **Fatigue:** +`fatigue_rate_cp_per_game` for each earlier game of the session; a break (5-30 min) then removes
  `recovery_after_break` of it. Warm-up fades linearly over `warmup_games`.
- **Consult (D5):** with `consult` false the veto window is not applied; everything else is unchanged.
- **Log:** one `"event": "game"` record per game (seeds, session labels, blunder budget), then one record per move. The A9
  fields whose modules arrive at milestone 3.5 are present as `null`. `session_length` is only known to the test generator.
- **Reproducibility** now needs the same `Seed` and the same session state (use a fresh `SessionFile`).
- **Not built:** `learning_cp_per_session` (belongs to `moodfish-rt generate`), and `moodfish-rt replay`.
- **Report:** plays games in sessions drawn from N(6, 2) with `break_probability` breaks, writes `manifest.json`, and adds
  the missed-mate, session-correlation and game-to-game autocorrelation checks plus a "not yet built" list (D7).
  A correlation that should be zero but is within chance for the sample size is reported as "not enough data".
  With about 33 sessions per 200 games, the across-session check cannot be settled.
- **Tilt measurement:** forced and book moves log no tilt value but use up a tilt move; the report counts them.
- **First comparison** (200 games each, seed 20261201; the milestone 1 engine is saved in `reports/baseline-milestone-1/`).
  Tilt's extra loss fell from +16 to +7 cp (D4 removed the window widening), and the link between form and loss went
  from -0.21 to +0.02 (D1 moved form from the window to the rating, which the stand-in barely responds to). Both should
  be re-checked once Maia is in. Planned blunders still often go unspent (82% blunder-free in both runs, target 50%).
- **Parallel games:** keep `--workers 8` on the 16-core machine. In a benchmark, 16 engines thinking at once got only
  82% of the positions per move that 8 got, so timed results would change.

**E1 (download list and script): done.** `tools/DOWNLOADS.md` is the list; `tools/fetch_downloads.py` fetches it into
`moodfish-downloads` on the repository's drive (about 5.4 GB). Found while checking the sources (1 Dec 2026):

- **Maia-2 needs Python 3.10–3.12 and PyTorch 2.8**, so the fallback includes the Python 3.12.10 installer and its own
  wheel folder (`wheels/py312`). Maia-3 runs on the project's Python 3.13 (`wheels/py313`).
- **Maia-3** is not on PyPI: the script takes the source at a pinned commit, plus the 5M, 23M and 79M checkpoints
  (79M is a spare; E2 plans 5M and 23M).
- **Lumbra's Gigabase** (OTB Complete) has a consent step and an automation check, so the user downloads it in the
  browser; the script only verifies it.
- **Licences to respect:** Lumbra CC BY-NC 4.0 and TWIC "personal use only" (no commercial use); FIDE lists are not to be
  republished; Lichess broadcasts are CC BY-SA 4.0; Maia-3's code is AGPL-3.0.

**Milestone 2: done** (1 Dec 2026, overnight session; Addenda E, F and H applied). Choices made while building it (not locked):

- **Maia (E2):** the 23M model on one CPU core is the default: 25 ms a position, start-up 1.4 s (5M: 10 ms). The sidecar
  (`moodfish/maia_sidecar.py`, JSON lines, run by `.venv-maia\Scripts\python.exe -I`) starts on the first `isready`; if it cannot
  start or stops, the engine says so with an `info string` and plays with the milestone 1 stand-in (each move's log row says which).
  Set up offline by `tools/setup_maia.py`. Maia-3 only: no Maia-2 fallback (H5).
- **Normal moves (D4):** Stockfish's top 6 inside the veto window, weighted by Maia's probability at the current rating
  (base + ramp + session form - tilt), damped on the engine's #1 move. Maia does not propose moves outside Stockfish's candidates until 3.5.
- **Blunders (H3, replaces the glance-only rule until 3.5):** when the roll fires, play the move Maia rates most likely among the
  moves that lose 150-500 cp and that Maia gives at least `blunders.maia_min_prob` (0.01); only if none qualifies, the "looks fine
  at a glance" candidates (depth 2, 20 candidates, within 200 cp at glance depth), again taking Maia's favourite. Never a move that
  allows a forced mate; a fired roll with nothing suitable is logged with a reason and not caught up (D4). Logged: `blunder_source`
  (`maia` or `glance`), `blunder_maia_reason`. In the final default run 116 of 136 blunders came from Maia and 20 from the glance fallback.
- **F1 mate finding:** `mate.find_mate_probability` (0.85 default, 0.70 beginner, 0.95 strong: the two presets are guesses). A miss is
  drawn from Maia's top `selection.candidate_set_size` non-mating moves over **all legal moves** (H2), never from Stockfish's candidate
  list and never one that allows mate; a blocked miss plays the mate (`mate_miss_blocked`). The F1 test (`python -m moodfish.report.matetest`)
  finds 85.6% (mate in 2) and 84.9% (mate in 3) of 800 trials each, with no unsafe miss. In games the report judges the engine's find roll
  (15.1% failures against 15.2% expected); the judge-confirmed miss rate is lower (about 11%) because a deliberate miss sometimes still
  keeps a mate that only a deeper search sees, and F1 counts such a move as finding the mate.
- **F2 logging:** every roll is logged (`blunder_roll`, `blunder_fired`, `blunder_reason`: `no_move_in_range`, `allows_mate`, `other`),
  and `own_loss_cp` (the engine's own loss estimate, H4) on every move it searched.
- **Re-tune (F2-F3), 1 Dec 2026:** on 400 saved positions the share of fired rolls that find a blunder (phase-weighted) was 23% with the old
  glance settings, 48% with Maia first (0.02), 55% (0.01), 64% with the wider glance fallback. `tools/tune_blunders.py` repeats this. The loss
  band stays 150-500. Roll rates (`chance_per_move`): default 0.18, beginner 0.16, strong 0.15. Games with a blunder, against 1 - `clean_game_chance`:
  default 48% of 200 games (target 50%), beginner 79% (80%), strong 21% (25%); execution 73%, 71%, 56%. D4's no-catch-up is kept.
- **Tilt widening (H1):** `tilt.veto_extra_cp` = 60 now widens the veto window while tilting, fading with the rating penalty. Tilt's extra
  loss was +8 cp with it on and +6 cp rating-only (200 games each; the milestone 1.5 value was +7, before D4 removed the widening): no clear
  difference. Tilted moves that lose 150+ cp are counted as tilt mistakes, apart from the unexplained ones.
- **E5 and H4:** unplanned big mistakes were 1.4% of ordinary moves at 0.25 s, 1.1% at 1 s and 1.2% at 1 s with the depth caps raised to 16/18/22:
  search depth does not explain them. About half of them are moves where the engine's own search also saw a loss below 75 cp. Re-judged at depth 20
  (`tools/rejudge_mistakes.py`) only 19-26% of them are still 150+ cp: most were the depth-12 judge's noise, so the real rate is near 0.2-0.3%. Not tuned (H4).
- **Report (milestone 2 additions):** `--maia-levels` (default 1100,1500,1900), F3 blunder checks, the F2 roll section with sources, the F1 mate
  check and mate test, E4 intervals for across-session independence, the H4 within-session interval, time odds beside the strength estimate, and
  own-loss beside the judge's loss for unplanned mistakes. The runner now pings the engine before the first timed move, so start-up no longer
  shows up as a slow move. `tests/test_integration.py` has the H4 determinism test (same `Seed`, fresh session, one thread, fixed depth:
  identical moves and decision logs).
- **Not working as the brief hoped:** a game's form roll and tilt hardly show in play (form vs loss r -0.02, tilt +6 to +8 cp), and Moodfish plays far
  above the 1700 the config aims for (about 2480 on Stockfish's scale, 2430 on Maia's, winning 98-99% against Maia 1100/1500/1900). Maia only re-weights
  Stockfish's top 6 inside a quality window, so a lower rating barely changes the move. Levers for milestone 5 or earlier: let Maia propose beyond
  Stockfish's candidates (A5, milestone 3.5), larger `tilt.elo_penalty` and `session_form_sd_elo`, lower `base_elo`, more `veto.candidates`.

**Milestone 3: done** (1 Dec 2026, overnight session; Addenda G and H5 applied). Run it with `python tools\build_corpus.py unpack|extract|book|style|report|all`
(code in `moodfish/corpus/`). Nothing it writes is committed (Addendum G): `data/region_games.jsonl`, `baseline_games.jsonl`, `blend_book.json`,
`style.toml`, `style.habits.json`, `corpus_stats.json`, `corpus_report.md` and a cached player index are all git-ignored. Choices made (not locked):

- **Who counts (5.1):** a game is matched by the FIDE ID in the PGN when it has one, else by name. FIDE federation FRA, CHN, SGP, MAS, KOR, JPN and BAN
  (Bangladesh = the second half of Bengal) give the region; West Bengal players are the hand-made `data/players_west_bengal.csv` (FIDE IDs read from the
  FIDE list and checked against titles and birth years; sourced on thebridge.in's state list, Wikipedia and aicf.in). Historical players are
  `data/players_historical.csv` (Philidor, La Bourdonnais, Alekhine, Bannerjee, Ghatak, with the spellings the sources use). A name counts only if it is
  unambiguous in the FIDE list (the same normalised name under another federation or region is skipped) and has at least two words.
- **Players who changed federation:** `data/players_exceptions.csv` (ID or name, region or none, years). Outside any listed range the player's
  current federation counts, so a player who moved in is over-counted for the years before the move unless listed. Listed so far: Firouzja, Kamsky,
  Tkachiev, Skripchenko and Zhang Zhong. Many other foreign-born players are not checked (FIDE's own transfer list could not be fetched by script).
  The three small hand-made CSVs are committed (names, public FIDE IDs, sources).
- **Games (5.2):** read from Lumbra's Gigabase (unpacked once from the 7z, about 12.3 GB), the TWIC weekly files, Lichess broadcasts and PGN Mentor,
  plus any PGN in `data/hand_games/`. Dropped: shorter than 10 moves, variants and set-up positions, games with an illegal move (checked by replaying every
  region game). Duplicates across sources are removed (same players, year and moves), and the two spellings of a historical player count as one name.
  A baseline sample (1 game in 100 where both players are 2300+, stable by hash) is kept for the style comparison.
- **Bannerjee and Ghatak (G's check):** the Gigabase already holds them, as "Bonnerjee, Mohishunder" and "Mahescandra" (the same games under two names) and as
  "Somacarana" (chessgames.com: aka Somacarana Guttock). No separate download was needed.
- **Blended book (5.3, H5):** EPD-keyed, only the region player's moves, up to ply 30, at least 3 games per position. At a position each region contributes
  its own move distribution scaled by `n / (n + 5)` (n = that region's games there), all regions with equal weight (`region_weights`). The file keeps every
  region's raw move counts per position (`regions`) for milestone 3.5; `moves` holds the blended weights; the engine's `Book` class reads it unchanged.
  Where regions overlap the split follows from those rules, but a thin region is absent from most deep positions (its voice there is zero), so France and
  China dominate the average and Korea, Japan and Singapore are heard mostly near the start. Milestone 3.5's per-player repertoires will draw on the per-region counts.
- **Style (5.3):** the engine applies four per-phase move features (`capture`, `check`, `castle`, `pawn_push`). For each, a region's propensity is how
  often it played the feature divided by how often a random legal move would have; its weight is that divided by the baseline's, the log shrunk by `n / (n + 50)`, limited to
  0.6-1.6, geometric mean over regions. Only region players rated 2300+ are compared, because the baseline is 2300+ masters (a weaker, older region sample would
  measure skill, which Maia already models). Result: weights between about 0.96 and 1.07: at that level these regions differ little from the baseline on these
  four features. Other habits (castling timing, queen trades by move 25, pawn storms, trades when ahead or behind by material, open and closed centres, game length,
  endgame reach) are measured per region in `style.habits.json` and only describe the games. **Not measured:** sacrifices (needs Stockfish evals).
- **Use:** `config-blended.toml` points the book at `data/blend_book.json` and `[style] file` at `data/style.toml` (the config loader merges that file's
  `[style.<phase>]` values; a missing file is ignored). `config.toml` itself still uses the placeholder sample book, so the tests do not depend on `data/`.
- **Report:** `corpus_report.md` gives games and players per region and era, sources, top openings by the actual first six plies (the sources' ECO tags are
  unreliable), the Bengal before 1900 check, each region's share of the book and what was dropped, with credits. It is for the user only.

**Addendum I: done** (1 Dec 2026, overnight session; milestone 3.5 not started). Choices made while building it (not locked):

- **I2, Maia's rating knob (`tools/maia_rating_probe.py`, 1,000 positions):** it is weak between neighbouring ratings. Maia at 1500, 1600, 1700, 1800 and 1900 differ by about 0.03 total variation distance and change their top move in 3-4%
  of positions; 1100 vs 1500 and 1900 vs 2300 are about 0.12 apart (17-18%). Expected Stockfish loss of Maia's move falls only about 2.5 cp per 100 rating points (77 cp at 1100, 63 at 1500, 53 at 1900, 45 at 2300).
- **I3, Maia proposes (`moodfish/decide.py`):** K = `selection.candidate_set_size` distinct moves are sampled from Maia at the effective rating with the seeded `maia` stream and scored by Stockfish; the ones inside the limit
  are chosen by Maia probability x style weight, Stockfish's top move damped by `best_move_weight`; if none is inside, Maia's next most likely move inside the limit (`selection_fallback` = `maia_list`), else Stockfish's best move
  (`stockfish_best`). `veto.max_loss_cp` is a per-phase table of anchor ratings (1100, 1700, 2300), interpolated and flat beyond the ends; the stand-in prior (no Maia) keeps the old rule. `tilt.veto_extra_cp` is 0.
  **The fit to "base 1500 about even with Maia 1500" is not reachable by the limit alone** (`tools/fit_limit.py`; 100 games each): first-guess anchors 94.5%, three times looser 83%, effectively no limit 75%, no limit and no phase ramp 66.5%,
  no limit and K=1 60%, no limit, K=1 and no ramp 47.5%. Sampling three moves and then weighting by probability sharpens Maia's distribution (about +13 points) and the +500 endgame ramp adds about +9. The anchors in `config.toml` are the
  x2 set; with them base 1100 / 1500 / 1900 score 71% / 86.5% / 94.5% against Maia 1500, so the rating is a working lever. Ordinary moves may lose 150 cp or more at low ratings and are reported apart from the dice blunders.
- **I4, re-baseline:** roll rates default 0.20, beginner 0.24, strong 0.15 (games with a blunder 48%, 74%, 20% against 50%, 80%, 25%; 200 games each). The default run is committed as `reports/baseline-before-3.5`. Against the milestone 2 final run:
  strength about 1890 (was 2480) on Stockfish's scale, middlegame loss 53 cp (was 29), ordinary 150+ cp mistakes 5.5% of moves (was about 1%), tilt's extra loss +19 cp without any window widening (was +8). Form and session effects still do not
  reach play (form vs loss r -0.14 to +0.02; neighbouring games in a session r +0.03, interval -0.13 to +0.18).
- **I5, report:** session checks judged on play with 95% intervals; judge depth 12 with a depth-20 re-check of every move rated 100 cp or worse; Maia's own moves judged as a human yardstick; book exit ply and reason; every warning and failure
  named in the summary; mate misses labelled `mate_kept` / `mate_lost` at depth 20; the mate test compares Moodfish's fastest / slower / no-mate split with Maia's at the same rating (report only). The harness has a 90 s watchdog per engine move.
- **I6, attribution:** no source records the federation at game time; team tags that name another country's national team drop the region label; `tools/audit_players.py` flags region players whose FIDE ID block belongs to another federation
  (a likely transfer), and the busiest players and a random sample were checked by web lookups, with exceptions added. Remaining error on the sample: France 0.4% confirmed (upper bound 1.8%), Singapore 0%, Japan 0% confirmed (upper bound 12%), South Korea 3.9%
  confirmed before one player was fixed (upper bound 14%).
- **I7:** `find_mate_probability` is the chance of playing a mating move that Moodfish's own search sees; a miss is chosen from Maia's top non-mating moves, so it may leave a slower mate. The birth-year column is gone from the West Bengal list;
  the milestone 3 summary is committed in `reports/`; the preset mate settings stay until milestone 5.


## L6. Implementation notes (1 Dec 2026, from building L1-L5)

- **L1:** built as written in `decide.maia_proposes`. The draw weight is Maia's probability x the style weight (x `best_move_weight`, now 1.0). `details.selection` says `intended` or `backup`; fallbacks as in I3.
- **L2:** the limit can only make play stronger, never weaker than Maia at the same rating, so after L1 the preset strengths come mostly from Maia's rating plus the phase ramp. Anchors are now 700 / 1100 / 1700 / 2300; the 700 anchor is loose (3000 / 3400 / 2600) and the limits above 1700 are flat
  (1120 / 1280 / 800 per phase), 1100 is 2400 / 2800 / 2000, and 1700 is 1120 / 1280 / 800. Fit points (100 games vs Maia at the base rating): base 1000 71%, base 1500 64%, base 2200 67.5% (target about 64%); the final 200-game runs put the presets at 1131 / 1647 / 2423 on Maia's scale (aims 1100 / 1700 / 2300).
  Maia's own knob is stronger below 1100 (about 5 cp of loss per 100 rating points, against about 2.3 above); see `reports/l2-maia-low-rating-probe.md`.
- **L3:** every decision-log row (and `moves.jsonl`) carries `rating_base`, `rating_ramp`, `rating_session_form`, `rating_game_noise`, `rating_tilt`, `rating_clamped`, `rating_effective`, `limit_table_cp`, `limit_warmup_cp`, `limit_fatigue_cp`, `limit_tilt_cp`, `limit_cp`.
  `session_form_sd_elo` is 100. Over 600 games form reached the logged rating (r +0.66) and limit (r -0.57), but not play: within-session r +0.06 at spread 100 and +0.02 at 150 (target above 0.2). **To settle with the user:** let form show by a tighter limit table around the playing range (stronger play, so lower base ratings or ramp), or give form another channel.
- **L4:** exception rows for Japan and South Korea were added from web lookups (FIDE's transfer list was not reachable); remaining flagged players are listed in `data/players_exceptions.csv`. Upper-bound error: Japan 1.6%, South Korea 3.7%.
- **L5:** blunder roll rates: default 0.30, beginner 0.42, strong 0.15. The default run is `reports/baseline-before-3.5`. To settle with the user: strong measures 2423 against an aim of 2300 (lever: lower base or the endgame ramp, milestone 5).


## Milestone 3.5 (4 Dec 2026): how it was built

Built as Addendum J3 keeps it, with Addendum P's decisions. Choices made while building (the user reviews them):

- **Repertoire (A2), `moodfish/repertoire.py`.** A system is a line tree inside the blended book: at the player's own
  moves one memorised move (picked once per player and position, weighted by the region players' counts), at the
  opponent's moves every book reply. White's systems start with different first moves. The player seed comes from
  `repertoire.player` (default "moodfish"), not from the game seed, so the same player keeps its repertoire in every
  game and every app start. `consistent = true` (the default) always uses the first system of each colour. Each line's
  memory depth (6-15 plies from the start) is fixed per player and named by the game's first four plies.
  - In-book errors (`in_book_error_rate` 5%) start from each side's second move: nobody forgets their first move, and
    A11's "the first move as White is identical" would fail otherwise.
  - Leaving the repertoire is logged as `deviation` (the opponent's move is not in the book), `memory_end` (the line's
    depth is reached) or `memory_slip` (the player's own in-book error left the line). The third reason is new.
- **Novelty (A6, J3).** Only the distance from the repertoire lines: the fewest pawn squares (white and black pawns)
  that differ from any position on the player's lines for this game's system, divided by 8 (`novelty_scale`), at most 1.
- **Complexity (P2).** Read from Maia at a fixed reference rating (2000, both sides), so it is a property of the position and
  the three levels hold a third of the region games' positions in play too. Costs one extra Maia call per move out of book.
- **Think times (A4, P4).** A share of "time left", which counts the increments still to come (20 moves' worth) and any
  time-control bonus still to come, so classical clocks with increments transfer to 10+0. One log-normal per cell:
  `book`, `exit` (the first 3 own moves after leaving the repertoire), and phase x complexity level. A4's eval-swing term
  is not used (the fit does not include it). A long think (4%) draws from the top decile and then plays the least likely
  move of the considered set that is inside the limit.
- **The fit (`tools/fit_think_time.py`, `data/think_time.json`).** 300 games per region and per kind of clock (blitz,
  rapid, classical, and blitz and rapid without increment, "sudden death"), half of each game's moves read by Maia;
  Maia's answers are cached in `data/think_time_cache.json`, so a refit takes about 10 minutes. Moves made in time trouble
  are left out of the cells (time trouble has its own rule in play). Play uses the cells of the game's kind of clock
  (10+0 is sudden-death rapid), else the overall ones.
  - **Calibration:** drawing each move's share on its own ignores that players pace themselves to the clock, so it spends
    more than they did (a 10+0 replay of the region players' own games left 14.5% of the clock; they left 21%). Each kind
    of clock gets one shift of every log share, chosen so that replaying its own games with play's think-time function
    (long thinks and time trouble included) leaves the same share as the players did. Sudden-death rapid: -0.24.
  - Sudden-death rapid has 819 games, mostly from France and China (Korea 2, Japan 13), so it is not region-balanced.
- **Clock (A3).** Time trouble below 10% of (the starting clock + 40 increments), scaled to the clock rather than A8's fixed
  60 s; then the think is capped at 15% of the clock, the jitter shrinks to 30%, the limit widens by 60 cp and the
  blunder chance is multiplied by 1.8. A8's `long_think_threshold_ms` is not used: the top decile scales with the clock.
  A7's post-exit blunder spike is not built (J3 does not list it).
- **Candidate set (A5, D4, I3, L1).** Drawn before the blunder roll. A blunder is a losing move inside the set first;
  otherwise Maia's most likely losing move (H3), then a glance candidate, swapped in for the set's least likely move
  (`candidate_set_source`: `maia`, `maia_swap` or `glance_swap`; D4 named only `maia` and `glance_swap`). A11's
  "chosen move in the set" covers normal moves and blunders; book moves, forced moves, forced mates, F1's mate misses
  (still Maia's top non-mating moves, H2) and I3's fallbacks are counted apart.
- **Search time.** Stockfish's budget is never longer than 80% of the think time, so a quick move gets a quick search.
- **Real time (P4).** With `go wtime/btime`, the engine waits until the think time is up (`stop` sends the move at once);
  the UCI option `SimulateTime` turns that off. The test report sets it and keeps the clock itself (`--clock 10+0`);
  a flag (clock at 0) loses the game.


## Addendum Q (4 Dec 2026): how it was built

- **Q1, time-trouble slips.** In time trouble, when the per-game blunder roll did not fire, a second roll (its own seeded
  `slip` stream) with `clock.zeitnot_slip_chance` looks for a losing move exactly as a blunder does (the set first, then
  Maia's likeliest losing move, then a glance move, swapped into the set). A slip starts tilt like a blunder but does not
  use up the game's blunder count; its kind is `slip`, and F3's checks count only `blunder`. A3's multiplier on the
  per-game dice is gone (it is now Q1's target). The chances: 1.8 x the average move's blunder rate (per judged move),
  divided by the share of fired slip rolls that find a move in time trouble. A first try used the middlegame blunder
  rolls' share (about 0.4-0.6) and undershot (time-trouble moves blundered 0.7-0.8 x an average move), because time
  trouble is mostly endgames, where only 21-30% of slip rolls find a move. Measured again from those runs: default 0.10
  (1.8 x 1.56% / 0.27), beginner 0.25 (4.27% / 0.30), strong 0.035 (0.41% / 0.21). A11's time-trouble check now compares with the average move's blunder rate, as Q1 does.
- **Q2.** A deliberate mate miss is never a move Moodfish's own search scores at -1000 cp or worse (`MISS_FLOOR_CP`).
  If no considered move is safe, the mate is played and the block is logged as `all_unsafe`.


## Addendum Q revised (4 Dec 2026, second round): how it was built

- **Q1, carry-over.** A fired slip roll that finds no move sets `Game.slip_pending`; the next time-trouble move then tries
  again without a new roll (no draw from the `slip` stream while one is pending), until a slip is found or the game ends.
  A move out of time trouble, or one where the per-game blunder roll fired, leaves it pending. The log has `slip_carried`;
  the report counts a roll once, where it fired, and lists every attempt that found nothing.
- **Q1, the chances.** Q1's target is (per-game blunders in time trouble + slips) / time-trouble moves = 1.8 x the
  per-game blunders per judged move. The first Q runs (`*-q2-*`) give each preset's time-trouble moves, game by game,
  and the share of slip attempts that found a move (default 0.20, beginner 0.21, strong 0.47). Replaying those games'
  time-trouble moves with the carry-over gives the chance that reaches the target: default 0.04 (about 30 slips over
  1,042 moves), beginner 0.11 (about 88 over 1,174), strong 0.007 (about 11 over 1,519).
- **Q2.** The floor is -500 cp (`MISS_FLOOR_CP`). The chosen miss is then searched again, on its own, at
  `mate.miss_check_depth` (20, the report judge's deep depth), with no time limit so a short think can't skip it. If that
  search shows the opponent mating, or -5 pawns or worse, the move is dropped and another is drawn from the rest; with
  none left the mate is played (`mate_miss_blocked = deep_check_unsafe`). A slower mate that only the deeper search
  sees is still a fine miss (the report's `mate_kept`). The move keeps its first score, so the logged loss is measured
  as before. Turned-down moves are logged in `mate_miss_deep_rejected`. A depth of 0 turns the check off.
- **Q4, the `Player` option.** A UCI string option; empty means the config's `repertoire.player`. It only changes the
  repertoire (its seed is the player name), so each game's own seed and dice stay as they were (entropy unless `Seed`
  is set). The game record in the log carries `player`.


## Addendum S (5 Dec 2026): how it was built

- **Win%** is Lichess's formula, `50 + 50 * (2 / (1 + exp(-0.00368208 * cp)) - 1)`, with the score capped at +-1000 cp
  as Lichess does (`decide.win_pct`). With the cap it never goes below about 2.5 except for a mate, so S5's "win% 2 or
  less" is read as the floor: the judge's -1000 (10 pawns or more down, or mated).
- **S1, resigning.** Moodfish's own win% is its main search's best score (`own_win_pct` in the log). `Game.low_streak`
  counts its searched moves in a row at or below `resign_win_pct` (a mate against counts as 0%; book and forced moves
  leave it as it is). When it reaches `resign_moves`, from `resign_min_ply`, with no mate on the board for either side,
  the game's one resign roll is drawn from the new `resign` stream: a pass resigns, a fail plays the game out (a
  per-game roll, so "0.85" is the share of hopeless games resigned). The move is still chosen as usual; the UCI front
  end sends `info string resign` just before `bestmove`, once a game. The test report ends the game there as a loss
  ("resignation") and judges the resigned position (`resign_eval_cp`).
- **S1, draw-seeking.** At an own win% inside `draw_win_pct` with no forced win, the moves the main search scored within
  `draw_level_cp` of 0 weigh `draw_weight` more when the considered set is drawn (and in the stand-in prior). Moves the
  main search didn't score (outside its top 6) are unknown and keep their weight. Logged as `draw_seek` (how many).
- **S2, blind spots.** The `blind_spot` stream draws twice at the start of each game: themed or not (`game_chance`), and
  which theme. A fired blunder or slip looks for a fitting losing move first in the considered set, then among Maia's
  likely moves (`maia_min_prob`), and only then makes the usual pick; the glance stage, used only when Maia has
  nothing, prefers a fitting move too. Whether a move is found doesn't change, so neither does the blunder count (F3).
  Fit (`blunder_themes`) is judged from the move and the opponent's main reply in the search line: `king_safety` (the
  reply checks, or the move is a shelter pawn), `loose_pieces` (the reply takes an undefended piece), `forks` (the
  replying piece then attacks two or more of our pieces other than pawns, the king included), `pawn_greed` (the move
  takes a pawn). Logged: `blind_spot` on every move, `blunder_fit` and `blunder_themes` on blunders and slips.
- **S3, misclicks.** After the decision (so the think time is known), on book, normal and fallback moves from
  `min_ply`, the `misclick` stream rolls `chance_per_move` (x`fast_multiplier` under `fast_think_ms`; without a clock,
  the plain chance). A hit plays a legal neighbouring move by the same piece: a knight's other jump nearest the
  intended square, the square before or after it on a slider's line, one pawn step instead of two (kings, castling and
  other pawn moves have none). The neighbour is scored by Stockfish and never lets the opponent mate. Kind `misclick`,
  with `misclick_intended`; at most `max_per_game`. Logged: `misclick_roll` (None when not eligible). A misclick
  doesn't start tilt.
- **S5.** `moodfish/report/tells.py` computes the figures for any graded games; the test report adds S1-S3 check cards
  from it and logs the judge's first choice per move (`judge_best`). `tools/maia_baseline.py` plays Maia at a preset's
  aim against Maia at that preset's report opponents and judges it the same way; `tools/region_resign_baseline.py`
  takes resigning from the region games; `tools/human_tells.py` writes `reports/human-tells.md`.


## Addendum T (5 Dec 2026): how it was built

- **T1.** `review.classify_move` follows lila's `Advice.scala`: with both scores in centipawns, the drop in uncapped
  win% (5 / 10 / 15 points, `win_uncapped`); otherwise its mate rules (MateCreated: walking into a mate, by the score
  before; MateLost: throwing one away, by the score after, a mate against counting as 0 cp; a slower mate or a
  position already being mated: no class). The engine's own first choice is still never classed (unchanged). A move's
  `win_before`, `win_after` and `drop` are the class's win% (`class_win`: a forced mate is 100% or 0%), which also
  ranks key moments. Accuracy (R2) keeps the capped win%. Findability (R6) is unchanged (capped win%).
- **T2.** `_book_set` still takes the opening's name from a trap or mate line (`Trap|Mate` in the name, 16 positions
  under 15 names in the current list), but such a position doesn't count as book.
- **T3.** A `claim` entry in the narrator's forbidden words (threat, attack, defend, kingside, queenside, centre or
  center, central, material, diagonal, file, rank, square, development, tempo, initiative, trade, endgame, opening and
  their forms); "no one" and "no-one" are removed before the checks. The system prompt lists the words.
- **T4.** `_Ctx.started` marks when the move's thinking began; `deliberate_miss` gives each deeper check
  min(`miss_check_time_s`, think time - time spent so far) and returns `deep_check_timeout` without a search when that
  is under `MIN_CHECK_S` (0.1 s). Without a think time (no clock and no `go` time) it is as before.
- **T5.** `tools/make_openings.py` copies the app's list (the default) or builds from Lichess's chess-openings TSV
  files; it checks every position and ECO code. Run on 5 Dec it reproduced `data/openings.json` exactly.
