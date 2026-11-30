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
from moodfish.report import metrics, page, summary
from moodfish.report.runner import play_session
from moodfish.seeding import stream_rng
from moodfish.session import draw_session_length

REPO = app_dir()
DEFAULT_LEVELS = "1600,2000,2400"


def _git(*args: str, cwd: Path = REPO) -> str | None:
    exe = shutil.which("git") or r"C:\Program Files\Git\cmd\git.exe"
    try:
        out = subprocess.run([exe, *args], cwd=cwd, capture_output=True, text=True, timeout=20)
        return out.stdout.strip() if out.returncode == 0 else None
    except (OSError, subprocess.SubprocessError):
        return None


def _run_tests(cwd: Path = REPO) -> dict:
    flags = subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0
    p = subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider"], cwd=cwd,
                       capture_output=True, text=True, creationflags=flags)
    tail = [l for l in p.stdout.strip().splitlines() if l.strip()]
    return {"ok": p.returncode == 0, "summary": tail[-1].strip(" =") if tail else "no output"}


def _previous_run(runs_dir: Path, current: Path) -> dict | None:
    for d in sorted((p for p in runs_dir.iterdir() if p.is_dir() and p != current), reverse=True):
        f = d / "results.json"
        if f.exists():
            try:
                return json.loads(f.read_text(encoding="utf-8"))
            except ValueError:
                continue
    return None


def _engine_seed(base_seed: int, index: int) -> int:
    digest = hashlib.sha256(f"{base_seed}:{index}".encode()).digest()
    return int.from_bytes(digest[:8], "big") % 2_147_483_646 + 1


def build_sessions(args, out_dir: Path, config: Path, levels: list[int], base_seed: int,
                   cfg_session: dict, engine_dir: Path = REPO) -> list[dict]:
    """The run's plan: every game, grouped into sessions with lengths and breaks drawn from the seed."""
    rng = stream_rng(hashlib.sha256(str(base_seed).encode()).digest(), "report-sessions")
    gap = (cfg_session["session_gap_break_minutes"] + cfg_session["session_gap_new_minutes"]) / 2
    sessions: list[dict] = []
    i = 0
    while i < args.games:
        k = len(sessions) + 1
        length = min(draw_session_length(cfg_session, rng), args.games - i)
        state_file = str(out_dir / "sessions" / f"session{k:03d}.json")
        games = []
        for n in range(length):
            games.append({
                "index": i + 1,
                "opp_elo": levels[i % len(levels)],
                "color": "white" if (i // len(levels)) % 2 == 0 else "black",
                "seed": _engine_seed(base_seed, i + 1),
                "session_index": k, "game_in_session": n + 1, "session_length": length,
                "break_before": n > 0 and rng.random() < cfg_session["break_probability"],
                "session_file": state_file, "engine_dir": str(engine_dir),
                "config": str(config), "movetime": args.movetime, "opp_movetime": args.opp_movetime,
                "judge_depth": args.judge_depth, "max_plies": args.max_plies, "out_dir": str(out_dir),
            })
            i += 1
        sessions.append({"session_index": k, "state_file": state_file, "break_gap_minutes": gap, "games": games})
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
                         "opp_elo": spec["opp_elo"], "session_index": spec["session_index"],
                         "game_in_session": spec["game_in_session"], "break_before": spec["break_before"],
                         "result": g.get("result"), "engine": info or None})
        out.append({"session_index": s["session_index"], "session_length": len(s["games"]), "games": rows})
    keep = ("label", "started", "seed", "seed_mode", "config", "commit", "dirty", "levels", "movetime",
            "opp_movetime", "judge_depth")
    return {**{k: meta.get(k) for k in keep}, "break_gap_minutes": sessions[0]["break_gap_minutes"] if sessions else None,
            "sessions": out}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="moodfish-report", description="Play test games and write the Moodfish test report.")
    ap.add_argument("--games", type=int, default=40, help="number of games (default 40; the brief's acceptance run is 200)")
    ap.add_argument("--levels", default=DEFAULT_LEVELS, help="Stockfish UCI_Elo opponents, comma separated")
    ap.add_argument("--label", default=None, help="name for this run, e.g. 'milestone 1'")
    ap.add_argument("--config", default=None, help="Moodfish config file (default: config.toml)")
    ap.add_argument("--engine-dir", default=None, help="test the Moodfish code in another checkout (e.g. a git worktree of an older version)")
    ap.add_argument("--compare-to", default=None, help="run folder to compare with (default: the latest earlier run)")
    ap.add_argument("--movetime", type=float, default=0.25, help="seconds per Moodfish move")
    ap.add_argument("--opp-movetime", type=float, default=0.1, help="seconds per opponent move")
    ap.add_argument("--judge-depth", type=int, default=12, help="depth of the judging Stockfish")
    ap.add_argument("--max-plies", type=int, default=240, help="game length limit; longer games are judged")
    ap.add_argument("--workers", type=int, default=0, help="games at a time (default: CPU threads / 4)")
    ap.add_argument("--seed", type=int, default=None, help="master seed (default: random, and saved in the report)")
    ap.add_argument("--out", default=str(REPO / "reports" / "runs"), help="folder that keeps every run")
    ap.add_argument("--no-tests", action="store_true", help="skip running the pytest suite")
    ap.add_argument("--open", action="store_true", help="open the finished report in the default browser")
    args = ap.parse_args(argv)

    engine_dir = Path(args.engine_dir).resolve() if args.engine_dir else REPO
    config = Path(args.config).resolve() if args.config else engine_dir / "config.toml"
    cfg = load_config(config, required=bool(args.config))
    levels = [int(x) for x in args.levels.split(",") if x.strip()]
    workers = args.workers or max(1, min(args.games, (os.cpu_count() or 4) // 4))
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

    sessions = build_sessions(args, out_dir, config, levels, base_seed, cfg["session"], engine_dir)
    workers = min(workers, len(sessions))
    print(f"Playing {args.games} games in {len(sessions)} sessions, {workers} sessions at a time, "
          f"vs Stockfish {levels} ...", flush=True)
    games: list[dict] = []
    with ProcessPoolExecutor(max_workers=workers) as pool:
        # Longest sessions first, so one long session does not run alone at the end.
        futures = {pool.submit(play_session, s): s
                   for s in sorted(sessions, key=lambda s: -len(s["games"]))}
        for fut in as_completed(futures):
            session = futures[fut]
            try:
                done = fut.result()
            except Exception as e:  # a worker died hard; keep going and report it
                done = [{"index": s["index"], "color": s["color"], "opp_elo": s["opp_elo"], "seed": s["seed"],
                         "result": "error", "termination": "worker crashed", "errors": [f"{type(e).__name__}: {e}"],
                         "slow_moves": 0, "max_move_s": 0.0, "moves": [], "plies": 0, "pgn": ""}
                        for s in session["games"]]
            for g in done:
                games.append(g)
                print(f"  [{len(games)}/{args.games}] session {session['session_index']} game {g['index']} as {g['color']} "
                      f"vs {g['opp_elo']}: {g.get('result')} ({g.get('termination')}) in {g.get('duration_s', 0)} s"
                      + (f"  ERRORS: {g['errors'][:2]}" if g["errors"] else ""), flush=True)
    games.sort(key=lambda g: g["index"])

    meta = {
        "label": label, "started": started_iso, "duration_s": round(time.time() - started, 1),
        "games": args.games, "levels": levels, "movetime": args.movetime, "opp_movetime": args.opp_movetime,
        "judge_depth": args.judge_depth, "workers": workers, "seed": base_seed,
        "seed_mode": "fixed" if args.seed is not None else "entropy",
        "sessions": len(sessions), "config": _shown_path(config, engine_dir),
        "commit": _git("rev-parse", "--short", "HEAD", cwd=engine_dir),
        # Only changes to the engine or its settings matter here, not notes or documents.
        "dirty": bool(_git("status", "--porcelain", "--", "moodfish", "data", "*.toml", cwd=engine_dir)),
        "branch": _git("rev-parse", "--abbrev-ref", "HEAD", cwd=engine_dir), "tests": tests,
    }
    results = metrics.analyse(games, cfg, meta)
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
    (out_dir / "report.html").write_text(page.render(results, games, previous), encoding="utf-8")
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
