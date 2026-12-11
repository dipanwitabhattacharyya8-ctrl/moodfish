"""Command line: play the games, grade them, write the report.

    python -m moodfish.report [--games 40] [--label "milestone 1"] [--open]
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import secrets
import shutil
import subprocess
import sys
import time
from concurrent.futures import ProcessPoolExecutor, as_completed
from datetime import datetime
from pathlib import Path

from moodfish.config import app_dir, load_config
from moodfish.maia import MaiaError, sidecar_command
from moodfish.report import metrics, page, quality, summary
from moodfish.report.matetest import run_mate_test
from moodfish.report.runner import play_session
from moodfish.review.judge import free_commit_mb

# R6: memory one report worker (a session: Moodfish, its opponent and the judge) asks Windows to reserve, in MB.
# PLACEHOLDER: not measured yet. Milestone 7b measures it on the Windows PC and 7c sets the real figure here.
REPORT_WORKER_COMMIT_MB = 2048
from moodfish.seeding import stream_rng
from moodfish.session import draw_session_length

REPO = app_dir()
DEFAULT_LEVELS = "1600,2000,2400"
DEFAULT_MAIA_LEVELS = "1100,1500,1900"
TESTS_TIMEOUT = 1800   # seconds; the suite takes a few minutes (R13)


def _git(*args: str, cwd: Path = REPO) -> str | None:
    exe = shutil.which("git") or r"C:\Program Files\Git\cmd\git.exe"
    try:
        out = subprocess.run([exe, *args], cwd=cwd, capture_output=True, text=True, encoding="utf-8",
                             errors="replace", timeout=20)
        return out.stdout.strip() if out.returncode == 0 else None
    except (OSError, subprocess.SubprocessError):
        return None


def _run_tests(cwd: Path = REPO) -> dict:
    flags = subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0
    try:
        p = subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider"], cwd=cwd, capture_output=True,
                           text=True, encoding="utf-8", errors="replace", timeout=TESTS_TIMEOUT, creationflags=flags)
    except subprocess.TimeoutExpired:
        return {"ok": False, "summary": f"the tests did not finish within {TESTS_TIMEOUT // 60} minutes"}
    tail = [l for l in p.stdout.strip().splitlines() if l.strip()]
    return {"ok": p.returncode == 0, "summary": tail[-1].strip(" =") if tail else "no output"}


def _previous_run(runs_dir: Path, current: Path) -> dict | None:
    for d in sorted((p for p in runs_dir.iterdir() if p.is_dir() and p != current), reverse=True):
        f = d / "results.json"
        if f.exists():
            try:
                data = json.loads(f.read_text(encoding="utf-8"))
            except ValueError:
                continue
            if "checks" in data:   # a test-report run, not another tool's folder (e.g. a Maia baseline)
                return data
    return None


def parse_clock(text: str) -> dict | None:
    """'10+0' -> {initial_ms, inc_ms, label, class}; None if unreadable. Classes as Lichess: initial + 40 x increment."""
    m = re.fullmatch(r"\s*(\d+(?:\.\d+)?)\s*\+\s*(\d+(?:\.\d+)?)\s*", text or "")
    if not m:
        return None
    initial, inc = float(m.group(1)) * 60, float(m.group(2))
    est = initial + 40 * inc
    cls = "bullet" if est < 180 else "blitz" if est < 480 else "rapid" if est < 1500 else "classical"
    return {"initial_ms": initial * 1000, "inc_ms": inc * 1000, "label": text.strip(), "class": cls}


def _engine_seed(base_seed: int, index: int) -> int:
    digest = hashlib.sha256(f"{base_seed}:{index}".encode()).digest()
    return int.from_bytes(digest[:8], "big") % 2_147_483_646 + 1


def build_sessions(args, out_dir: Path, config: Path, opponents: list, base_seed: int,
                   cfg_session: dict, engine_dir: Path = REPO) -> list[dict]:
    """The run's plan: every game, grouped into sessions with lengths and breaks drawn from the seed.
    `opponents` holds (kind, rating) pairs; a bare number means Stockfish at that rating."""
    opponents = [o if isinstance(o, (tuple, list)) else ("sf", o) for o in opponents]
    rng = stream_rng(hashlib.sha256(str(base_seed).encode()).digest(), "report-sessions")
    gap = (cfg_session["session_gap_break_minutes"] + cfg_session["session_gap_new_minutes"]) / 2
    sessions: list[dict] = []
    i = 0
    while i < args.games:
        k = len(sessions) + 1
        length = min(draw_session_length(cfg_session, rng), args.games - i)
        state_file = str(out_dir / "sessions" / f"session{k:03d}.json")
        opp_cfg = getattr(args, "opp_config", None)
        opp_state_file = str(out_dir / "sessions" / f"opp_session{k:03d}.json") if opp_cfg else None
        opp_label = getattr(args, "opp_label", None)
        games = []
        for n in range(length):
            okind, oelo = opponents[i % len(opponents)]
            g_spec = {
                "index": i + 1,
                "opp_kind": okind, "opp_elo": oelo,
                "color": "white" if (i // len(opponents)) % 2 == 0 else "black",
                "seed": _engine_seed(base_seed, i + 1),
                "session_index": k, "game_in_session": n + 1, "session_length": length,
                "break_before": n > 0 and rng.random() < cfg_session["break_probability"],
                "session_file": state_file, "engine_dir": str(engine_dir),
                "config": str(config), "movetime": args.movetime, "opp_movetime": args.opp_movetime,
                "clock": getattr(args, "clock_spec", None),
                "judge_depth": args.judge_depth, "max_plies": args.max_plies, "out_dir": str(out_dir),
            }
            if okind == "moodfish" and opp_cfg:
                g_spec.update({
                    "opp_config": str(opp_cfg),
                    "opp_label": opp_label or f"Moodfish {Path(opp_cfg).stem}",
                    "opp_session_file": opp_state_file,
                    "opp_seed": _engine_seed(base_seed + 999_983, i + 1),
                    "opp_moodfish_movetime": args.movetime,
                })
            games.append(g_spec)
            i += 1
        sess = {"session_index": k, "state_file": state_file, "break_gap_minutes": gap, "games": games}
        if opp_state_file:
            sess["opp_state_file"] = opp_state_file
        sessions.append(sess)
    return sessions


def _shown_path(path: Path, root: Path) -> str:
    """Paths as shown in saved reports: relative, so no user folder names end up in them."""
    try:
        return path.resolve().relative_to(root.resolve()).as_posix()
    except ValueError:
        return path.name


def _manifest(meta: dict, sessions: list[dict], games: list[dict]) -> dict:
    """What a replay needs (A15/A16): the seeds, and each game's place in its session."""
    done = {g["index"]: g for g in games}
    out = []
    for s in sessions:
        rows = []
        for spec in s["games"]:
            g = done.get(spec["index"], {})
            info = dict(g.get("session") or {})
            for key in ("event", "time", "config", "game"):
                info.pop(key, None)
            rows.append({"game": spec["index"], "engine_seed": spec["seed"], "color": spec["color"],
                         "opp_kind": spec["opp_kind"], "opp_elo": spec["opp_elo"], "session_index": spec["session_index"],
                         "game_in_session": spec["game_in_session"], "break_before": spec["break_before"],
                         "result": g.get("result"), "engine": info or None})
        out.append({"session_index": s["session_index"], "session_length": len(s["games"]), "games": rows})
    keep = ("label", "started", "seed", "seed_mode", "config", "opp_config", "commit", "dirty", "levels",
            "maia_levels", "movetime", "opp_movetime", "judge_depth", "clock")
    return {**{k: meta.get(k) for k in keep}, "break_gap_minutes": sessions[0]["break_gap_minutes"] if sessions else None,
            "sessions": out}


def default_workers(games: int) -> int:
    """3 sessions per 8 CPU threads (Q / P1), never more than the games, and (R6) no more than half the free commit
    allows at REPORT_WORKER_COMMIT_MB each, as review.judge.default_workers does for review engines."""
    n = max(1, min(games, (os.cpu_count() or 4) * 3 // 8))
    commit = free_commit_mb()
    if commit is not None:
        n = min(n, max(1, int(commit * 0.5 / REPORT_WORKER_COMMIT_MB)))
    return n


def lower_priority(priority: str = "below_normal") -> None:
    """Run a report worker at below-normal priority on Windows. The engines it starts (Moodfish, Stockfish, Maia)
    inherit the priority class, so the user's other apps stay responsive during a run."""
    if priority != "below_normal" or sys.platform != "win32":
        return
    import ctypes
    BELOW_NORMAL_PRIORITY_CLASS = 0x00004000
    kernel32 = ctypes.windll.kernel32
    kernel32.SetPriorityClass(kernel32.GetCurrentProcess(), BELOW_NORMAL_PRIORITY_CLASS)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="moodfish-report", description="Play test games and write the Moodfish test report.")
    ap.add_argument("--games", type=int, default=40, help="number of games (default 40; the brief's acceptance run is 200)")
    ap.add_argument("--levels", default=None, help="Stockfish UCI_Elo opponents, comma separated ('' for none)")
    ap.add_argument("--maia-levels", default=None,
                    help=f"Maia opponents at these ratings (default {DEFAULT_MAIA_LEVELS} when Maia is set up; '' for none)")
    ap.add_argument("--opp-config", default=None, help="second Moodfish config file for 10+0 head-to-head games (alternating colours)")
    ap.add_argument("--no-quality-maia", action="store_true", help="skip post-run Maia-3 band annotation for Z3 quality measures")
    ap.add_argument("--no-mate-test", action="store_true", help="skip F1's repeated-trials mate test")
    ap.add_argument("--label", default=None, help="name for this run, e.g. 'milestone 1'")
    ap.add_argument("--config", default=None, help="Moodfish config file (default: config.toml)")
    ap.add_argument("--engine-dir", default=None, help="test the Moodfish code in another checkout (e.g. a git worktree of an older version)")
    ap.add_argument("--compare-to", default=None, help="run folder to compare with (default: the latest earlier run)")
    ap.add_argument("--movetime", type=float, default=0.25, help="seconds per Moodfish move (its search; think times are simulated)")
    ap.add_argument("--clock", default="", help="a simulated clock for Moodfish, minutes+increment seconds, e.g. 10+0 (P4: think times "
                    "are taken off it, but nothing waits); empty = no clock, as before 3.5")
    ap.add_argument("--opp-movetime", type=float, default=0.1, help="seconds per opponent move")
    ap.add_argument("--judge-depth", type=int, default=12, help="depth of the judging Stockfish")
    ap.add_argument("--max-plies", type=int, default=240, help="game length limit; longer games are judged")
    ap.add_argument("--priority", choices=["below_normal", "normal"], default="below_normal",
                    help="the workers' priority (and so the engines they start); below normal keeps other apps responsive")
    ap.add_argument("--workers", type=int, default=0, help="games at a time (default: 3 per 8 CPU threads, 12 on a 32-thread PC, fewer if free memory is short)")
    ap.add_argument("--seed", type=int, default=None, help="master seed (default: random, and saved in the report)")
    ap.add_argument("--out", default=str(REPO / "reports" / "runs"), help="folder that keeps every run")
    ap.add_argument("--no-tests", action="store_true", help="skip running the pytest suite")
    ap.add_argument("--open", action="store_true", help="open the finished report in the default browser")
    args = ap.parse_args(argv)

    opp_config = Path(args.opp_config).resolve() if args.opp_config else None
    if opp_config and not args.clock:
        args.clock = "10+0"
    args.clock_spec = parse_clock(args.clock) if args.clock else None
    if args.clock and args.clock_spec is None:
        ap.error("--clock wants minutes+seconds, for example 10+0 or 5+3")
    engine_dir = Path(args.engine_dir).resolve() if args.engine_dir else REPO
    config = Path(args.config).resolve() if args.config else engine_dir / "config.toml"
    cfg = load_config(config, required=bool(args.config))
    levels_text = args.levels if args.levels is not None else ("" if opp_config else DEFAULT_LEVELS)
    levels = [int(x) for x in levels_text.split(",") if x.strip()]
    try:
        sidecar_command(load_config(REPO / "config.toml"))
        maia_ready = True
    except MaiaError:
        maia_ready = False
    maia_text = args.maia_levels if args.maia_levels is not None else ("" if opp_config else (DEFAULT_MAIA_LEVELS if maia_ready else ""))
    maia_levels = [int(x) for x in maia_text.split(",") if x.strip()]
    if maia_levels and not maia_ready:
        ap.error("Maia opponents need Maia: run tools/setup_maia.py, or pass --maia-levels ''")
    opponents = [("sf", x) for x in levels] + [("maia", x) for x in maia_levels]
    if opp_config:
        opp_cfg = load_config(opp_config, required=True)
        args.opp_config = opp_config
        args.opp_label = f"Moodfish {opp_config.stem}"
        opponents.append(("moodfish", int(opp_cfg["maia"]["base_elo"])))
    if not opponents:
        ap.error("no opponents: give --levels, --maia-levels or --opp-config")
    # Q / P1 (C9): 3 sessions per 8 CPU threads (12 on the 32-thread PC). 8 used a quarter of the CPU; 12 ran a 200-game
    # report about 38% faster with at least 7 GB of memory still free.
    workers = args.workers or default_workers(args.games)
    base_seed = args.seed if args.seed is not None else secrets.randbelow(2**31 - 1)
    label = args.label or f"run {datetime.now():%Y-%m-%d %H:%M}"
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    slug = re.sub(r"[^a-z0-9]+", "-", label.lower()).strip("-")[:40]
    runs_dir = Path(args.out)
    out_dir = runs_dir / f"{stamp}-{slug}"
    out_dir.mkdir(parents=True, exist_ok=True)

    started = time.time()
    started_iso = datetime.now().isoformat(timespec="seconds")
    tests = None
    if not args.no_tests:
        print("Running the unit tests first...", flush=True)
        tests = _run_tests(engine_dir)
        print(f"  {'ok' if tests['ok'] else 'FAILED'}: {tests['summary']}", flush=True)

    sessions = build_sessions(args, out_dir, config, opponents, base_seed, cfg["session"], engine_dir)
    workers = min(workers, len(sessions))
    print(f"Playing {args.games} games in {len(sessions)} sessions, {workers} sessions at a time, "
          f"vs Stockfish {levels or 'none'}, Maia {maia_levels or 'none'}"
          + (f", Moodfish {_shown_path(opp_config, engine_dir)}" if opp_config else "") + " ...", flush=True)
    games: list[dict] = []
    with ProcessPoolExecutor(max_workers=workers, initializer=lower_priority, initargs=(args.priority,)) as pool:
        # Longest sessions first, so one long session does not run alone at the end.
        futures = {pool.submit(play_session, s): s
                   for s in sorted(sessions, key=lambda s: -len(s["games"]))}
        for fut in as_completed(futures):
            session = futures[fut]
            try:
                done = fut.result()
            except Exception as e:  # a worker died hard; keep going and report it
                done = [{"index": s["index"], "color": s["color"], "opp_kind": s["opp_kind"], "opp_elo": s["opp_elo"],
                         "seed": s["seed"],
                         "result": "error", "termination": "worker crashed", "errors": [f"{type(e).__name__}: {e}"],
                         "slow_moves": 0, "max_move_s": 0.0, "moves": [], "plies": 0, "pgn": ""}
                        for s in session["games"]]
            for g in done:
                games.append(g)
                print(f"  [{len(games)}/{args.games}] session {session['session_index']} game {g['index']} as {g['color']} "
                      f"vs {metrics.opponent_label(g.get('opp_kind', 'sf'), g['opp_elo'])}: {g.get('result')} ({g.get('termination')}) in {g.get('duration_s', 0)} s"
                      + (f"  ERRORS: {g['errors'][:2]}" if g["errors"] else ""), flush=True)
    games.sort(key=lambda g: g["index"])

    mate_test = None
    if not args.no_mate_test and not args.engine_dir and cfg["maia"]["enabled"]:
        if maia_ready:
            print("Running the F1 mate test...", flush=True)
            try:
                mate_test = run_mate_test(cfg, trials=400)
            except Exception as e:
                mate_test = {"skipped": f"{type(e).__name__}: {e}"}
        else:
            mate_test = {"skipped": "Maia is not set up"}

    if maia_ready and not args.no_quality_maia and not args.engine_dir and cfg["maia"]["enabled"]:
        n_ann = quality.annotate_games_band_maia(games, cfg, workers=min(workers, 4))
        if n_ann:
            print(f"Scored {n_ann:,} Z3 moves with Maia-3 at band {quality.band_aim_for_config(cfg)}.", flush=True)

    meta = {
        "label": label, "started": started_iso, "duration_s": round(time.time() - started, 1),
        "games": args.games, "levels": levels, "maia_levels": maia_levels,
        "opp_config": _shown_path(opp_config, engine_dir) if opp_config else None,
        "movetime": args.movetime,
        "opp_movetime": args.opp_movetime, "mate_test": mate_test, "clock": args.clock_spec,
        "judge_depth": args.judge_depth, "workers": workers, "seed": base_seed,
        "seed_mode": "fixed" if args.seed is not None else "entropy",
        "sessions": len(sessions), "config": _shown_path(config, engine_dir),
        "commit": _git("rev-parse", "--short", "HEAD", cwd=engine_dir),
        # Only changes to the engine or its settings matter here, not notes or documents.
        "dirty": bool(_git("status", "--porcelain", "--", "moodfish", "data", "*.toml", cwd=engine_dir)),
        "branch": _git("rev-parse", "--abbrev-ref", "HEAD", cwd=engine_dir), "tests": tests,
    }
    results = metrics.analyse(games, cfg, meta, human_quality=quality.load_human_quality())
    results["meta"] = meta
    results["verdict"] = metrics.verdict(results["checks"])

    if args.compare_to:
        previous = json.loads((Path(args.compare_to) / "results.json").read_text(encoding="utf-8"))
    else:
        previous = _previous_run(runs_dir, out_dir)
    (out_dir / "manifest.json").write_text(json.dumps(_manifest(meta, sessions, games), indent=1), encoding="utf-8")
    (out_dir / "results.json").write_text(json.dumps(results, indent=1), encoding="utf-8")
    (out_dir / "games.pgn").write_text("\n\n".join(g["pgn"] for g in games if g.get("pgn")) + "\n", encoding="utf-8")
    with open(out_dir / "moves.jsonl", "w", encoding="utf-8") as f:
        for g in games:
            for m in g["moves"]:
                f.write(json.dumps({"game": g["index"], **m}) + "\n")
    (out_dir / "report.html").write_text(page.render(results, previous), encoding="utf-8")
    text = summary.plain_summary(results, previous)
    (out_dir / "summary.txt").write_text(text, encoding="utf-8")

    print()
    print(text)
    print(f"Report: {out_dir / 'report.html'}")
    if args.open:
        os.startfile(out_dir / "report.html")  # type: ignore[attr-defined]
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
