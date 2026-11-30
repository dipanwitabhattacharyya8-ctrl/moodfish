"""Command line: play the games, grade them, write the report.

    python -m moodfish.report [--games 40] [--label "milestone 1"] [--open]
"""

from __future__ import annotations

import argparse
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

from moodfish.config import app_dir, default_config_path, load_config
from moodfish.report import metrics, page, summary
from moodfish.report.runner import play_game

REPO = app_dir()
DEFAULT_LEVELS = "1600,2000,2400"


def _git(*args: str) -> str | None:
    exe = shutil.which("git") or r"C:\Program Files\Git\cmd\git.exe"
    try:
        out = subprocess.run([exe, *args], cwd=REPO, capture_output=True, text=True, timeout=20)
        return out.stdout.strip() if out.returncode == 0 else None
    except (OSError, subprocess.SubprocessError):
        return None


def _run_tests() -> dict:
    flags = subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0
    p = subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider"], cwd=REPO,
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


def build_specs(args, out_dir: Path, config: Path, levels: list[int], base_seed: int) -> list[dict]:
    specs = []
    for i in range(args.games):
        specs.append({
            "index": i + 1,
            "opp_elo": levels[i % len(levels)],
            "color": "white" if (i // len(levels)) % 2 == 0 else "black",
            "seed": (base_seed + i * 7919) % 2_147_483_646 + 1,
            "config": str(config), "movetime": args.movetime, "opp_movetime": args.opp_movetime,
            "judge_depth": args.judge_depth, "max_plies": args.max_plies, "out_dir": str(out_dir),
        })
    return specs


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="moodfish-report", description="Play test games and write the Moodfish test report.")
    ap.add_argument("--games", type=int, default=40, help="number of games (default 40; the brief's acceptance run is 200)")
    ap.add_argument("--levels", default=DEFAULT_LEVELS, help="Stockfish UCI_Elo opponents, comma separated")
    ap.add_argument("--label", default=None, help="name for this run, e.g. 'milestone 1'")
    ap.add_argument("--config", default=None, help="Moodfish config file (default: config.toml)")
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

    config = Path(args.config) if args.config else default_config_path()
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
        tests = _run_tests()
        print(f"  {'ok' if tests['ok'] else 'FAILED'}: {tests['summary']}", flush=True)

    print(f"Playing {args.games} games, {workers} at a time, vs Stockfish {levels} ...", flush=True)
    specs = build_specs(args, out_dir, config, levels, base_seed)
    games: list[dict] = []
    with ProcessPoolExecutor(max_workers=workers) as pool:
        futures = {pool.submit(play_game, s): s for s in specs}
        for fut in as_completed(futures):
            s = futures[fut]
            try:
                g = fut.result()
            except Exception as e:  # a worker died hard; keep going and report it
                g = {"index": s["index"], "color": s["color"], "opp_elo": s["opp_elo"], "seed": s["seed"],
                     "result": "error", "termination": "worker crashed", "errors": [f"{type(e).__name__}: {e}"],
                     "slow_moves": 0, "max_move_s": 0.0, "moves": [], "plies": 0, "pgn": ""}
            games.append(g)
            print(f"  [{len(games)}/{args.games}] game {g['index']} as {g['color']} vs {g['opp_elo']}: "
                  f"{g.get('result')} ({g.get('termination')}) in {g.get('duration_s', 0)} s"
                  + (f"  ERRORS: {g['errors'][:2]}" if g["errors"] else ""), flush=True)
    games.sort(key=lambda g: g["index"])

    meta = {
        "label": label, "started": started_iso, "duration_s": round(time.time() - started, 1),
        "games": args.games, "levels": levels, "movetime": args.movetime, "opp_movetime": args.opp_movetime,
        "judge_depth": args.judge_depth, "workers": workers, "seed": base_seed, "config": str(config),
        "commit": _git("rev-parse", "--short", "HEAD"), "dirty": bool(_git("status", "--porcelain")),
        "branch": _git("rev-parse", "--abbrev-ref", "HEAD"), "tests": tests,
    }
    results = metrics.analyse(games, cfg, meta)
    results["meta"] = meta
    results["verdict"] = metrics.verdict(results["checks"])

    previous = _previous_run(runs_dir, out_dir)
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
