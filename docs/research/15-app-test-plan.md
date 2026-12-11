# 15. App test plan for M7c (research, 11 Dec 2026)

Report only. Steps for an agent on the PC (Windows 11, PowerShell, `X:\Moodfish`) to check the three apps end to end after M7c, with no person. Order: Next Move, then Play, then Moodfish Online, then the frozen-35 fallback. Level facts come from `docs/research/14-m7c-prep.md`; the apps are outside the repo, so their file names come from `HANDOFF.md` (Addendum AA job) and step 1 confirms them.

## Summary (for the planning chat)
1. One pass, about half a day of agent time (most of it games and reviews), one heavy job at a time; run only after "M7b pushed" and M7c's app changes, never while a report run or engine update is going.
2. Core check per level: the app's decision log must show the level's preset file, its `level-N` player and `rating_base` = that preset's `base_elo` (600 means `BaseElo 0` reached an old engine; `level - 100` means the old mapping).
3. Blunders off: the log shows budget 0 and no blunder, slip, misclick, blind spot or tilt. Blunders on: at least one fired roll across the level's games.
4. Review: narrator off, fake narrator on (plain and structured), narrator down, real LM Studio only if already running; "Why Moodfish lost" with a matching log, a lost game, a won game and no log.
5. Site: listens on 127.0.0.1 only, no tunnel started, secret key required and new per start, no eval/best move/analysis in anything a visitor receives, Full power and host routes unreachable from the visitor side, game limits enforced.
6. Frozen-35: roll `current.txt` to frozen-35, check every app, then restore it byte for byte.
7. Section 2 lists the test hooks M7c must ship for this to run unattended; without them the plan stops at that step and reports it.
8. The plan backs up and restores the user's own state (session files, narrator stats, game lists), so test games don't shift Moodfish's moods or the user's records.

## 0. Rules for the agent
- Never start the site's tunnel (`cloudflared`), open router or firewall ports, or bind anything but `127.0.0.1`. Count `cloudflared` processes before and after: both 0.
- Never print, log or commit the site's secret key; refer to it as `<key>`. Report its length only.
- Change no app code, preset, `config*.toml` or engine folder. Failures go in the report for the M7c job to fix.
- One heavy job at a time (32 GB RAM): no two of {game batch, review with Maia, LM Studio model, report run} together. Before starting, check that no `moodfish.report`, `update_engine` or Full power (`stockfish-19*`) process is running; if one is, wait.
- Work in `$S = "$env:TEMP\m7c-app-test"`; results in `X:\Moodfish\project\reports\runs\m7c-app-test\` (gitignored). Stop every process you start, by its PID.
- Nothing needs a person. If a step needs a hook that doesn't exist, mark it BLOCKED with the missing hook and go on.

## 1. Preflight (about 20 min)
1.1 Record versions: `Get-Content X:\Moodfish\engine\current.txt`; `git -C X:\Moodfish\project log -1 --oneline`; list `X:\Moodfish\engine\*` and `X:\Moodfish\frozen-35`.
1.2 Back up the user's state to `$S\backup\`: `%APPDATA%\moodfish\session.json`, `%APPDATA%\moodfish\narrator_stats.json`, `X:\Moodfish\online\runtime\slot*\session.json`, each app's saved-games list and results files (Play: `games\`, `moodfish-games.jsonl`; others as their `AGENTS.md` says), `X:\Moodfish\engine\current.txt`. Also save a listing of every file under `X:\Moodfish\{play,next-move,online}` with size and time.
1.3 UCI probe of the current engine and frozen-35: send `uci`, `quit`; save the `option` lines. Expect `BaseElo ... default 0 min 0` on a post-PR-#14 engine; frozen-35 shows `default 1600 min 600` and no `Player` (record what it shows).
1.4 Each preset the five levels use (14, section 1, final M7b names) exists in the current engine folder and loads: `& "$e\.venv\Scripts\python.exe" -c "from moodfish.config import load_config; c=load_config(r'<file>', required=True); print(c['maia']['base_elo'])"`. Record each `base_elo` as the expected base for section 3.
1.5 Read `AGENTS.md`, `README.txt` and `tests\` in each app folder; list the hooks found against section 2.
1.6 Baseline: run each app's own tests as HANDOFF ran them (Next Move: engine venv `python -m pytest -q -p no:cacheprovider tests`; Play: `tests\test_results.py`, `test_moodfish_clock.py`, `smoke_play.py`; Online: `.venv\Scripts\python.exe -B -m unittest tests\test_online.py -v`, `smoke_online.py`). All must pass before the rest; record counts.

## 2. Hooks M7c must provide
Each app needs a way, without clicks, to:
- H1 list its level choices as shown (label, level, preset file, player, blunders setting);
- H2 start a game at a level with blunders on or off, playing a given side, with a chosen `LogFile` and `SessionFile` (so tests write to `$S`), feed the opponent's moves, finish the game, and save the PGN;
- H3 run its Review on a saved game with narrator off / on and a chosen narrator URL and stats file, with or without the decision log, and return the HTML and JSON paths;
- H4 (Online) start and stop the server on test ports with tunnel off, printing the visitor link to a file in `$S` that only the test reads.
Next Move's `MOODFISH_SELFTEST`, Play's `smoke_play.py` / `run_app_games.py` and Online's HTTP API and `smoke_online.py` may already cover parts; extend them rather than adding new tools.

## 3. Fixtures (save in `$S`)
3.1 Expected levels table, filled from 1.4 and M7c's final labels:

| Level | Label (M7c) | Preset file | Player | Expected `rating_base` |
|---|---|---|---|---|
| 1100 | | beginner | level-1000 | beginner `base_elo` |
| 1700 | | default | level-1600 | default `base_elo` |
| 2000 | | (M7b) | level-2000 | |
| 2300 | | strong | level-2200 | strong `base_elo` |
| 2500 | | master | level-2400 | master `base_elo` |

(Use the names M7c chose if they differ from 14's recommendation.)

3.2 `check_log.py`: checks one decision log against its level. Tested on a sample log here. With blunders off use the blunders-off file's name as `--config-name`; where the app writes a level TOML (no `Player` option), use that TOML's name.

```python
"""Usage: python check_log.py LOG --config-name config-blended-beginner.toml --player level-1000 --base 1000 [--blunders-off]"""
import argparse, json, sys
ap = argparse.ArgumentParser()
ap.add_argument("log"); ap.add_argument("--config-name", required=True); ap.add_argument("--player", required=True)
ap.add_argument("--base", type=float, required=True); ap.add_argument("--blunders-off", action="store_true")
a = ap.parse_args()
recs = [json.loads(l) for l in open(a.log, encoding="utf-8-sig") if l.strip().startswith("{")]
games = [r for r in recs if r.get("event") == "game"]
moves = [r for r in recs if "fen" in r and "move" in r]
fails = []
def check(ok, what):
    print(("PASS " if ok else "FAIL ") + what)
    if not ok: fails.append(what)
check(bool(games), f"{len(games)} game record(s)")
check(bool(moves), f"{len(moves)} move record(s)")
for g in games:
    cfgp = (g.get("config") or "").replace("\\", "/")
    check(cfgp.endswith("/" + a.config_name) or cfgp.endswith(a.config_name), f"game {g.get('game')}: config {cfgp}")
    check(g.get("player") == a.player, f"game {g.get('game')}: player {g.get('player')}")
bases = {r["rating_base"] for r in moves if r.get("rating_base") is not None}
check(bool(bases) and all(abs(b - a.base) < 0.6 for b in bases), f"rating_base values {sorted(bases)} (want {a.base:g}; 600 = BaseElo 0 on an old engine)")
if a.blunders_off:
    check(all(g.get("budget") == 0 for g in games), "blunder budget 0 in every game")
    check(all(g.get("blind_spot") in (None, "") for g in games), "no blind spot")
    kinds = sorted({r.get("kind") for r in moves})
    check(not ({"blunder", "slip"} & set(kinds)), f"no blunder or slip moves (kinds {kinds})")
    check(not any(r.get("misclick") for r in moves), "no misclick")
    check(not any((r.get("tilt") or 0) > 0 for r in moves), "no tilt")
sys.exit(1 if fails else 0)
```

3.3 `fake_narrator.py`: an OpenAI-compatible stand-in on `127.0.0.1`. Tested here against `moodfish/review/narrator.py` in plain and structured mode (both narrate; a closed port gives "no answer from the narrator").

```python
"""Usage: python fake_narrator.py PORT [ok|401|500|slow]"""
import json, sys, time
from http.server import BaseHTTPRequestHandler, HTTPServer
PORT, MODE = int(sys.argv[1]), (sys.argv[2] if len(sys.argv) > 2 else "ok")
TEXT = "{player} played {move}, {class_phrase}."
class H(BaseHTTPRequestHandler):
    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))) or b"{}")
        if MODE == "401": return self._send(401, {"error": "unauthorized"})
        if MODE == "500": return self._send(500, {"error": "server error"})
        if MODE == "slow": time.sleep(600)
        content = (json.dumps({"placeholders": ["player", "move", "class_phrase"], "text": TEXT})
                   if "response_format" in body else TEXT)
        self._send(200, {"choices": [{"message": {"role": "assistant", "content": content}}]})
    def do_GET(self): self._send(200, {"data": [{"id": "fake"}]})
    def _send(self, code, obj):
        data = json.dumps(obj).encode()
        self.send_response(code); self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data))); self.end_headers(); self.wfile.write(data)
    def log_message(self, *a): pass
HTTPServer(("127.0.0.1", PORT), H).serve_forever()
```

3.4 Opponent: python-chess driving Stockfish (the engine folder's `engines\` copy) at `movetime 0.05`. At full strength it beats every level, which gives the lost games Review needs; for a Moodfish win, use Stockfish `UCI_LimitStrength true`, `UCI_Elo 1320` against the 2500 level, retrying up to 3 games.

## 4. Next Move (first)
- N1 Levels and labels (H1): exactly Full power, the five levels with M7c's labels in rising order, and custom strength only if M7c kept it. Default choice as M7c set it. Labels show the level number.
- N2 Each level, blunders off then on (H2): 2 games per level per setting against 3.4's opponent at full strength, `LogFile` and `SessionFile` in `$S`. Pass: `check_log.py` passes for every game (`--blunders-off` for off); every move legal and answered; across the level's blunders-on games at least one fired roll (game `budget` > 0 or a `blunder`/`slip` kind). 20 games; about 1 h.
- N3 Full power: one game; no Moodfish game record in the log (it is Stockfish), the blunders setting has no effect, the label says Stockfish 19.
- N4 Custom strength, if kept: 3 values (one below, one between, one above the levels). The log's `rating_base` equals the formula M7c chose (14 recommends preset base + offset), clamped 600-2600.
- N5 Review (H3) on an N2 lost game at 1100 with its log:
  - narrator off: HTML has "Why Moodfish lost" with at least one item; JSON `why_lost.found` true, `outcome` "lost"; `narrator.used` false, reason "the narrator is off";
  - fake narrator `ok` (plain, then `structured = true`), stats file in `$S`: `narrator.used` true, `narrated` > 0, no failures;
  - fake narrator `401` and `500`, then a closed port: the review still finishes with plain sentences, `narrator.used` false, the app shows no traceback;
  - `slow` with the app's narrator timeout lowered for the test (if the hook allows): the review finishes within timeout x moments + 60 s;
  - real LM Studio: only if `http://127.0.0.1:1234/v1/models` already answers; run once with narrator on. Never start, install or load a model.
- N6 "Why Moodfish lost" edge cases: a won game (from 3.4) shows the title "Moodfish's human moments"; a review without a log shows no such section; a log from another game shows "The decision log has no moves from this game."; a blunders-off lost game shows no blunder, slip, misclick or blind-spot items.
- N7 Legacy web page: confirm the desktop shortcut starts the app, not `server.py`/`index.html`; if the legacy page still runs, record that it uses retired `frozen-l5` (14, section 3).

## 5. Play
- P1 Levels and labels (H1): Full power plus the five levels, labels as in N1, default as M7c set it.
- P2 Each level (H2), blunders on and off if Play gets the setting: as N2 (2 games per level per setting). Also check the saved PGN headers name the level and the clock is shown and runs.
- P3 Full power: one game; Stockfish 19, no Moodfish log.
- P4 Review, if Play gets it: N5 and N6 on one Play game each (narrator off, fake `ok`, closed port; log present and absent).
- P5 Results list: test games are removed or restored from backup at the end (section 8), and the app's results view shows the user's own games unchanged.

## 6. Moodfish Online
Start with H4 on the usual ports (8765, 8766) with the tunnel off.
- O1 Listening sockets: `Get-NetTCPConnection -State Listen -OwningProcess <server PID>`: every `LocalAddress` is `127.0.0.1`; none is `0.0.0.0` or `::`. `cloudflared` count 0.
- O2 Secret key: the visitor link holds a key of at least 22 URL-safe characters (128 bits); a request with no key, a wrong key, or the key with one character changed is refused (403 or 404) on every route, static pages included; stop and start the server: the new key differs and the old one is refused. The key never appears in `server.log` lines written by visitor requests (report yes/no only).
- O3 Levels and labels: the visitor's level list (`options()` / dropdown) shows the levels M7c chose for visitors, labels as N1; `/api/moodfish/new` accepts each listed level and refuses any other number.
- O4 Each visitor level: one game per level through the visitor API; the slot's log passes `check_log.py` for that level (Online's slot `SessionFile` stays per slot). If M7c lets visitors turn blunders off, one blunders-off game per level too.
- O5 No engine help: save every response body the visitor side returns in O3-O4 (JSON, HTML, JS, CSS, WebSocket or event-stream frames). Pass: no JSON key named `eval`, `score`, `cp`, `pv`, `bestmove`, `depth`, `mate`, `analysis`, `best`, `hint`, `review` or `win_pct` (any case, any nesting), no UCI line (`info `, `bestmove `), and no number that changes with the position other than clocks and move counts. List every whole-word hit of those words in text with its route and judge it (a label such as "best of three" is not engine help). A position-setup attempt (a FEN, or a move list starting from a custom position) is refused. No Review route answers on the visitor side (Addendum N1: no analysis for visitors).
- O6 Host only: from the visitor side (visitor port and visitor key), every host route (`/api/host/*`, Full power, Play-a-friend engine choice, shutdown) answers 403 or 404, also with `X-Forwarded-For`, `CF-Connecting-IP` and `Host` headers set to look local or like the tunnel. Full power appears only on the host page.
- O7 Game limits: read the limits in `server.py` and `README.txt` (slots `runtime\slot{0,1,2}`, games per key, game length, idle time-out, move rate). Test each boundary: one more game than slots is refused with a clear message; a slot frees after a game ends or times out; an over-long or idle game ends as documented.
- O8 Shutdown: `/api/host/shutdown` from the host side stops it; afterwards no process from the test listens on 8765/8766, and no Stockfish, Moodfish or Maia process the server started remains.

## 7. Frozen-35 fallback
7.1 Roll back: `X:\Moodfish\project\.venv\Scripts\python tools\update_engine.py --use frozen-35` (no app running). Restart each app.
7.2 Each app: list levels (H1). Pass: levels whose preset is missing in frozen-35 (master, any 2000 preset) are hidden or marked unavailable, as 14 recommends or as M7c chose; no level sends `BaseElo 0` (`check_log.py` never shows 600); where frozen-35 has no `Player` option, the game record's config is the app's level TOML and its player is the level's name. One game per available level per app (blunders on), Review once with narrator off (no crash if the old log lacks fields).
7.3 Broken engine: write a missing folder path into `current.txt`, start each app: it either falls back to frozen-35 and says so, or shows a clear error and plays nothing. Record which; no app may hang or crash silently.
7.4 Restore: `update_engine.py --use <original name from 1.1>`; compare `current.txt` with the backup byte for byte; restart the apps and play one move each.

## 8. Cleanup and report
8.1 Stop every process started (fake narrator, servers, engines, Stockfish); check 8765, 8766 and the fake narrator port are free; `cloudflared` 0.
8.2 Restore the backups from 1.2 (session files, narrator stats, results files); move test PGNs, logs and reviews from the app folders to `$S\games\`; compare the file listing with 1.2: only expected files differ.
8.3 Report in `reports\runs\m7c-app-test\report.md` (not committed), opening with a summary of at most 10 lines: counts of PASS / FAIL / BLOCKED, every FAIL in one line with its test id, and hooks missing. Then one table row per test id: result, evidence path, one-line note. Paste nothing that contains the site key.

## Sources
- `docs/research/14-m7c-prep.md`; `HANDOFF.md` (app files, tests, ports, slots, Full power, legacy page); `BUILD_BRIEF.md` Addenda N1 (site rules), V2-V3 (`current.txt`, `--use`, frozen-35), AA (folders).
- Code at `90411b6`: `moodfish/uci.py` (log records, options), `moodfish/decide.py` (`rating_base`, kinds, misclick, tilt), `moodfish/review/cli.py`, `review/narrator.py` (request and reply format, fallbacks), `review/whylost.py` (titles, notes).
