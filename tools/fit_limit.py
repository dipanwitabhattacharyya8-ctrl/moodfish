"""I3 fitting helper: play Moodfish at a base rating against Maia at the same rating with a trial limit table,
and print the score (win = 1, draw = 0.5). Used to fit the `[veto.max_loss_cp.*]` anchors so that base 1500 scores
about even against Maia 1500.

    python tools\\fit_limit.py --scale 1.5 [--games 100] [--rating 1500] [--tables "opening=1100:300,1700:140,2300:60;..."]

`--scale` multiplies every anchor of the config's tables. Output also gives the loss per move by phase and the share of
ordinary moves losing 150+ cp, so the effect on play is visible next to the score. Needs no other process running.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import tempfile
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))
from moodfish.config import load_config  # noqa: E402


def trial_config(rating: int, scale: float, tables: dict | None, extra: str = "") -> Path:
    cfg = load_config(REPO / "config.toml", required=True)
    lines = [f"extends = '{(REPO / 'config.toml').as_posix()}'", "", "[maia]", f"base_elo = {rating}", ""]
    for phase, table in (tables or cfg["veto"]["max_loss_cp"]).items():
        lines.append(f"[veto.max_loss_cp.{phase}]")
        for k, v in table.items():
            lines.append(f"{k} = {round(float(v) * scale, 1)}")
        lines.append("")
    if extra:
        lines.append(extra)
    path = Path(tempfile.mkdtemp(prefix="fit-")) / "trial.toml"
    path.write_text("\n".join(lines), encoding="utf-8")
    return path


def parse_tables(text: str) -> dict:
    out = {}
    for part in text.split(";"):
        phase, rest = part.split("=", 1)
        out[phase.strip()] = {a.split(":")[0]: float(a.split(":")[1]) for a in rest.split(",")}
    return out


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--rating", type=int, default=1500, help="Moodfish's base rating")
    ap.add_argument("--opp", type=int, default=0, help="Maia opponent's rating (default: the same as --rating)")
    ap.add_argument("--scale", type=float, default=1.0)
    ap.add_argument("--games", type=int, default=100)
    ap.add_argument("--tables", default="")
    ap.add_argument("--seed", type=int, default=20261201)
    ap.add_argument("--label", default="")
    ap.add_argument("--extra", default="", help="extra TOML appended to the trial config")
    args = ap.parse_args()
    config = trial_config(args.rating, args.scale, parse_tables(args.tables) if args.tables else None, args.extra)
    label = args.label or f"fit {args.rating} x{args.scale}"
    out = REPO / "reports" / "runs"
    cmd = [sys.executable, "-m", "moodfish.report", "--games", str(args.games), "--seed", str(args.seed), "--levels=",
           "--maia-levels", str(args.opp or args.rating), "--workers", "8", "--no-tests", "--no-mate-test", "--config", str(config),
           "--label", label]
    subprocess.run(cmd, cwd=REPO, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                   timeout=12 * 3600)   # a generous cap so a hung run ends (R13)
    run = sorted(out.glob(f"*{label.lower().replace(' ', '-').replace('.', '-')}*"))[-1]
    r = json.loads((run / "results.json").read_text(encoding="utf-8"))
    lv = r["metrics"]["levels"]
    for x in lv:
        score = (x["win"] + 0.5 * x["draw"]) / max(1, x["win"] + x["draw"] + x["loss"])
        print(f"{label}: vs {x['label']}: {x['win']} won, {x['draw']} drawn, {x['loss']} lost: score {score:.1%}")
    ph = r["metrics"].get("phase_all") or {}
    print("phase loss:", {k: round(v["mean"] or 0) for k, v in ph.items()} if ph else "n/a", "| run", run.name)


if __name__ == "__main__":
    main()
