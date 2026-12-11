"""Milestone 3.6 test runs for the game review (R tests, step 5 of the job):

1. Review Moodfish's own test games from report runs and check that the key moments catch its logged blunders
   and slips.
2. Make sample reviews from the user's own saved games (the app's and the site's), topped up with test games.

Writes everything to an output folder (default reports/reviews/<date>-samples, git-ignored: it holds the user's
games) plus a summary.json and summary.md with time per review, how often each pattern fired and the narrator's
fact-check failure rate.

    python tools/review_samples.py --config config-blended.toml [--narrator on]
"""

from __future__ import annotations

import argparse
import datetime as dt
import io
import json
import random
import sys
import time
from collections import Counter, defaultdict
from pathlib import Path

import chess
import chess.pgn

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))

from moodfish.config import load_config  # noqa: E402
from moodfish.review.cli import Reviewer, write_review  # noqa: E402
from moodfish.review.review import ReviewError  # noqa: E402

PRESET_RUNS = {  # the final revised-Q runs (4 Dec 2026)
    "Default": "20261204-224244-qrev2-default-10-0",
    "Beginner": "20261204-225449-qrev2-beginner-10-0",
    "Strong": "20261204-230947-qrev2-strong-10-0",
}
USER_GAME_DIRS = [Path(r"X:\Moodfish\play\games"), Path(r"X:\Moodfish\online\games")]
TEST_GAME_DIRS = [Path(r"X:\Moodfish\play\games\test-runs"), Path(r"X:\Moodfish\online\games\test-runs")]


def fmt_clk(ms: float) -> str:
    s = max(0.0, ms / 1000)
    h, rem = divmod(s, 3600)
    m, sec = divmod(rem, 60)
    return f"{int(h)}:{int(m):02d}:{sec:04.1f}"


def run_games(run_dir: Path, preset: str) -> list[dict]:
    """Each game of a report run as a PGN with Moodfish's level in its name and its clock times, plus its log."""
    results = json.loads((run_dir / "results.json").read_text(encoding="utf-8"))
    base = results["meta"]["config"]["maia"]["base_elo"] if isinstance(results["meta"].get("config"), dict) else None
    if base is None:
        base = {"Default": 1600, "Beginner": 1000, "Strong": 2200}[preset]
    level = base + 100  # M1: the playing-strength label is the base rating + 100
    moves_by_game: dict[int, list[dict]] = defaultdict(list)
    with open(run_dir / "moves.jsonl", encoding="utf-8") as f:
        for line in f:
            m = json.loads(line)
            moves_by_game[m["game"]].append(m)
    pgn_text = (run_dir / "games.pgn").read_text(encoding="utf-8")
    stream = io.StringIO(pgn_text)
    out = []
    for g in results["games"]:
        game = chess.pgn.read_game(stream)
        if game is None:
            break
        idx = g["index"]
        logs = {m["ply"]: m for m in moves_by_game.get(idx, [])}
        me = f"Moodfish ({preset}: about {level})"
        opp = game.headers["Black"] if g["color"] == "white" else game.headers["White"]
        game.headers["White" if g["color"] == "white" else "Black"] = me
        game.headers["White" if g["color"] != "white" else "Black"] = opp
        game.headers["Event"] = f"Moodfish test report ({run_dir.name})"
        game.headers["TimeControl"] = "600+0"
        for ply, node in enumerate(game.mainline()):
            if ply in logs and logs[ply].get("clock_remaining_ms") is not None:
                node.set_clock(logs[ply]["clock_remaining_ms"] / 1000)
        exporter = chess.pgn.StringExporter(headers=True, variations=False, comments=True)
        out.append({"index": idx, "colour": g["color"], "pgn": game.accept(exporter), "logs": logs,
                    "result": g["result"], "preset": preset, "run": run_dir.name})
    return out


def logged_errors(g: dict) -> list[dict]:
    return [m for m in g["logs"].values() if m["kind"] in ("blunder", "slip")]


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", type=Path, default=REPO / "config-blended.toml")
    ap.add_argument("--out", type=Path, default=None)
    ap.add_argument("--narrator", choices=["on", "off"], default="off")
    ap.add_argument("--seed", type=int, default=20261204)
    ap.add_argument("--checks", type=int, default=10, help="Moodfish test games checked against their logs")
    ap.add_argument("--samples", type=int, default=20)
    args = ap.parse_args(argv)
    cfg = load_config(args.config)
    out = args.out or REPO / "reports" / "reviews" / f"{dt.date.today():%Y%m%d}-samples"
    out.mkdir(parents=True, exist_ok=True)
    if args.narrator == "on":
        cfg["review"]["narrator"]["stats_file"] = str(out / "narrator_stats.json")
        (out / "narrator_stats.json").unlink(missing_ok=True)
    rng = random.Random(args.seed)
    reviewer = Reviewer(cfg, narrator=args.narrator == "on", log=lambda s: print(s, file=sys.stderr))
    try:   # R9: the reviewer's engines are closed even when a step fails
        summary: dict = {"started": dt.datetime.now().isoformat(timespec="seconds"), "config": str(args.config),
                         "narrator": args.narrator, "checks": [], "samples": [], "refused": []}
        pattern_counts: Counter = Counter()
        key_pattern_counts: Counter = Counter()
        times: list[float] = []
        narr_failures: list[dict] = []
        narr_first_failures: list[dict] = []

        def do_review(pgn: str, stem: str, folder: Path, source: str) -> dict | None:
            t = time.perf_counter()
            try:
                rv = reviewer.review(pgn, source=source)
            except ReviewError as e:
                summary["refused"].append({"source": source, "reason": str(e)})
                print(f"refused {source}: {e}", file=sys.stderr)
                return None
            rv["timing"]["with_narrator_s"] = round(time.perf_counter() - t, 1)
            times.append(rv["timing"]["with_narrator_s"])
            write_review(rv, folder, stem)
            for m in rv["moves"]:
                for p in m["patterns"]:
                    pattern_counts[p["name"]] += 1
            for c in rv["key_moments"]:
                for ply in rv["key_moments"][c]:
                    m = rv["moves"][ply]
                    if m.get("pattern"):
                        key_pattern_counts[m["pattern"]["name"]] += 1
                    if m.get("narrator_fail") and m.get("narrator_template"):
                        narr_failures.append({"review": stem, "move": m["facts"]["move_label"],
                                              "reason": m["narrator_fail"], "template": m["narrator_template"],
                                              "first_reason": m.get("narrator_first_fail")})
                    if m.get("narrator_first_fail"):   # U3: every first-try failure, retried or not
                        narr_first_failures.append({"review": stem, "move": m["facts"]["move_label"],
                                                    "reason": m["narrator_first_fail"],
                                                    "template": m.get("narrator_first_template"),
                                                    "retry_passed": not m.get("narrator_fail")})
            print(f"{stem}: {rv['timing']['with_narrator_s']} s", file=sys.stderr)
            return rv

        # 1. Moodfish's own test games, checked against their logs.
        all_games = {p: run_games(REPO / "reports" / "runs" / r, p) for p, r in PRESET_RUNS.items()}
        per_preset = {"Default": 4, "Beginner": 3, "Strong": 3}
        chosen = []
        for preset, n in per_preset.items():
            pool = [g for g in all_games[preset] if logged_errors(g)]
            chosen += rng.sample(pool, min(n, len(pool)))
        chosen = chosen[:args.checks]
        used = {(g["run"], g["index"]) for g in chosen}
        for g in chosen:
            stem = f"check-{g['preset'].lower()}-game{g['index']:03d}"
            rv = do_review(g["pgn"], stem, out / "checks", f"{g['run']} game {g['index']}")
            if rv is None:
                continue
            key_plies = set(rv["key_moments"][g["colour"]])
            rows = []
            for m in logged_errors(g):
                mv = rv["moves"][m["ply"]]
                rows.append({"ply": m["ply"], "move": f"{m['number']}{'.' if g['colour'] == 'white' else '...'} {m['san']}",
                             "kind": m["kind"], "logged_loss_cp": m.get("loss"), "class": mv["class"], "drop": mv["drop"],
                             "key_moment": m["ply"] in key_plies,
                             "win_before": mv["win_before"], "pattern": mv["pattern"]["name"] if mv.get("pattern") else None})
            summary["checks"].append({"review": stem, "preset": g["preset"], "game": g["index"], "colour": g["colour"],
                                      "result": g["result"], "logged": rows,
                                      "key_moments": len(key_plies), "seconds": rv["timing"]["with_narrator_s"]})

        # 2. Samples: the user's own finished games first, then test games.
        samples: list[tuple[str, str, str]] = []
        for d in USER_GAME_DIRS:
            for p in sorted(d.glob("*.pgn")):
                samples.append(("own", str(p), p.read_text(encoding="utf-8-sig")))
        tests = []
        for d in TEST_GAME_DIRS:
            for p in sorted(d.glob("*.pgn")):
                text = p.read_text(encoding="utf-8-sig")
                game = chess.pgn.read_game(io.StringIO(text))
                if game and game.headers.get("Result") in ("1-0", "0-1", "1/2-1/2") and len(list(game.mainline())) >= 30:
                    tests.append(("app/site test game", str(p), text))
        rng.shuffle(tests)
        report_pool = [g for p in all_games for g in all_games[p] if (g["run"], g["index"]) not in used]
        rng.shuffle(report_pool)
        k = 0
        for kind, src, text in samples + tests:
            if len([s for s in summary["samples"]]) >= args.samples:
                break
            k += 1
            rv = do_review(text, f"sample-{k:02d}-{Path(src).stem}", out / "samples", src)
            if rv is not None:
                summary["samples"].append({"review": f"sample-{k:02d}-{Path(src).stem}", "kind": kind, "source": src,
                                           "plies": len(rv["moves"]), "seconds": rv["timing"]["with_narrator_s"],
                                           "search_s": rv["timing"]["search_s"]})
        for g in report_pool:
            if len(summary["samples"]) >= args.samples:
                break
            k += 1
            stem = f"sample-{k:02d}-{g['preset'].lower()}-game{g['index']:03d}"
            rv = do_review(g["pgn"], stem, out / "samples", f"{g['run']} game {g['index']}")
            if rv is not None:
                summary["samples"].append({"review": stem, "kind": "report test game", "source": f"{g['run']} game {g['index']}",
                                           "plies": len(rv["moves"]), "seconds": rv["timing"]["with_narrator_s"],
                                           "search_s": rv["timing"]["search_s"]})
    finally:
        reviewer.close()

    logged = [r for c in summary["checks"] for r in c["logged"]]
    summary["catch"] = {
        "logged": len(logged),
        "key_moment": sum(r["key_moment"] for r in logged),
        "classed": sum(r["class"] in ("inaccuracy", "mistake", "blunder") for r in logged),
        "by_kind": {k: {"logged": sum(r["kind"] == k for r in logged),
                        "key_moment": sum(r["kind"] == k and r["key_moment"] for r in logged),
                        "classed": sum(r["kind"] == k and r["class"] in ("inaccuracy", "mistake", "blunder") for r in logged)}
                    for k in ("blunder", "slip")},
    }
    summary["times"] = {"n": len(times), "mean_s": round(sum(times) / len(times), 1) if times else None,
                        "max_s": max(times) if times else None, "min_s": min(times) if times else None}
    summary["patterns_all_classed_moves"] = dict(pattern_counts)
    summary["patterns_key_moments"] = dict(key_pattern_counts)
    n = reviewer.narrator
    if n is not None:
        summary["narrator_stats"] = {**n.stats, "fail_rate": n.fail_rate(), "switched_off": n.switched_off(),
                                     "mean_call_s": round(sum(n.call_s) / len(n.call_s), 2) if n.call_s else None}
        a = n.stats["attempts"]
        summary["narrator_stats"]["first_try_fail_rate"] = round(n.stats["first_try_failures"] / a, 4) if a else None
        summary["narrator_failures"] = narr_failures
        summary["narrator_first_try_failures"] = narr_first_failures
    summary["finished"] = dt.datetime.now().isoformat(timespec="seconds")
    (out / "summary.json").write_text(json.dumps(summary, indent=1), encoding="utf-8")
    print(json.dumps({k: summary[k] for k in ("catch", "times", "patterns_all_classed_moves", "patterns_key_moments")}
                     | ({"narrator": summary["narrator_stats"]} if n else {}), indent=1))
    print(out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
