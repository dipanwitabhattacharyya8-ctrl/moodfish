"""Think times and the clock (Addenda A3, A4 and P).

Think times are shares of the time left, fitted from the region games' clock times (tools/fit_think_time.py writes
data/think_time.json) and scaled to the game's clock. "Time left" counts the increments still to come
(`future_increment_moves` of them), so clocks with and without an increment compare.

Each kind of move has its own log-normal share (P1, C6: log-normal jitter), fitted per time-control class (blitz,
rapid, classical) where there are enough moves, since the classes spend their time differently:
    book                 a move played from memory (in the repertoire)
    exit                 the first `exit_moves` own moves after leaving the repertoire
    <phase>-<level>      any other move, by phase and complexity level (low / mid / high, P2)

Complexity (P2) comes from Maia's move chances at a fixed reference rating, so it is a property of the position:
`top` = 1 - the top move's chance, `entropy` = the spread of the chances. The fit picks whichever predicts real
think times better, and cuts it into three levels holding a third of the region games' positions each.
"""

from __future__ import annotations

import json
import math
import random
from dataclasses import dataclass
from pathlib import Path
from statistics import NormalDist

LEVELS = ("low", "mid", "high")
MIN_CLASS_CELL = 200   # a time-control class's own cell is used only with at least this many moves behind it


def clock_class(start_ms: float, inc_ms: float) -> str:
    """Lichess's classes by estimated game time (initial + 40 x increment): 10+0 is rapid."""
    est = (start_ms + 40 * inc_ms) / 1000
    return "bullet" if est < 180 else "blitz" if est < 480 else "rapid" if est < 1500 else "classical"
_NORMAL = NormalDist()


def complexity_value(probs: dict, measure: str) -> float:
    """Higher = more complicated. `top`: 1 - Maia's top chance; `entropy`: the spread of Maia's chances (nats)."""
    ps = [p for p in probs.values() if p > 0]
    if not ps:
        return 0.0
    if measure == "entropy":
        total = sum(ps)
        return -sum(p / total * math.log(p / total) for p in ps)
    return 1.0 - max(ps)


def complexity_level(value: float, cuts: list[float]) -> str:
    if value < cuts[0]:
        return "low"
    if value < cuts[1]:
        return "mid"
    return "high"


def load_fit(cfg: dict, base_dir: Path | None) -> dict:
    """The timing model: config [timing] defaults, overlaid with the fitted file if there is one."""
    t = cfg["timing"]
    fit = {"measure": t["complexity_measure"], "cuts": list(t["complexity_cuts"]), "cells": dict(t["cells"]),
           "source": "config"}
    path = t.get("file") or ""
    if path:
        p = Path(path)
        if not p.is_absolute():
            p = base_dir / p if base_dir is not None else None   # no base folder: never guess from the current folder
        if p is not None and p.exists():
            data = json.loads(p.read_text(encoding="utf-8"))
            fit.update(measure=data["measure"], cuts=list(data["cuts"]), source=str(p.name))
            fit["cells"] = {**fit["cells"], **{k: {"mu": v["mu"], "sigma": v["sigma"]} for k, v in data["cells"].items()}}
            fit["end_fraction"] = data.get("end_fraction")
            fit["class_shift"] = {c: v["mu_shift"] for c, v in (data.get("class_shift") or {}).items()}
            fit["cells_by_class"] = {c: {k: v for k, v in cells.items() if v.get("n", 0) >= MIN_CLASS_CELL}
                                     for c, cells in (data.get("cells_by_class") or {}).items()}
            fit["future_increment_moves"] = data.get("future_increment_moves", t["future_increment_moves"])
            fit["think_cap"] = {c: v["p99_clock_share"] for c, v in (data.get("think_cap") or {}).items()}
    return fit


@dataclass
class Think:
    ms: int
    cell: str
    long_think: bool
    zeitnot: bool
    effective_ms: float
    share: float


def zeitnot_threshold_ms(k: dict, start_ms: float, inc_ms: float) -> float:
    """A3, scaled to the clock (P4): time trouble starts below `zeitnot_share` of the game's whole time
    (the starting clock plus 40 moves' increments)."""
    return k["zeitnot_share"] * (start_ms + 40 * inc_ms)


def think_cap_share(t: dict, fit: dict, tc_class: str | None, inc_ms: float) -> float:
    """U1: one move's think is at most this share of the clock: the region players' 99th-percentile think for the
    game's class (sudden death first, as for the cells; else all classes), and never above `max_clock_share`."""
    caps = fit.get("think_cap") or {}
    for cls in ([f"{tc_class}-sd"] if inc_ms == 0 else []) + [tc_class or "", "all"]:
        if cls in caps:
            return min(t["max_clock_share"], caps[cls])
    return t["max_clock_share"]


def think_ms_for(cfg: dict, fit: dict, cell: str, clock_ms: float, inc_ms: float, zeitnot: bool,
                 rng: random.Random, allow_long: bool, tc_class: str | None = None) -> Think:
    """A4: think_ms = share x time left (incl. increments to come), the share drawn from the cell's log-normal.
    Long think (A4): with `long_think_probability`, the share comes from the top decile instead.
    Cap (U1): at most `think_cap_share` of the clock, long thinks included.
    Time trouble (A3): at most `zeitnot_cap_share` of the clock, and the jitter shrinks by `zeitnot_jitter`."""
    t, k = cfg["timing"], cfg["clock"]
    by_class = fit.get("cells_by_class") or {}
    shifts = fit.get("class_shift") or {}
    c, shift = None, 0.0
    for cls in ([f"{tc_class}-sd"] if inc_ms == 0 else []) + [tc_class or ""]:   # sudden death first, then the class
        if c is None and (by_class.get(cls, {}).get(cell) or cls in shifts):
            c, shift = by_class.get(cls, {}).get(cell), shifts.get(cls, 0.0)
    c = c or fit["cells"].get(cell) or fit["cells"]["middlegame-mid"]
    mu, sigma = c["mu"] + shift, c["sigma"]   # the class's calibration: players pace themselves to the clock
    effective = clock_ms + fit.get("future_increment_moves", t["future_increment_moves"]) * inc_ms
    long_think = allow_long and not zeitnot and rng.random() < t["long_think_probability"]
    if long_think:
        z = _NORMAL.inv_cdf(0.9 + 0.1 * min(0.999999, max(1e-9, rng.random())))
    else:
        z = rng.gauss(0.0, 1.0)
        if zeitnot:
            z *= k["zeitnot_jitter"]
    share = math.exp(mu + sigma * z)
    ms = share * effective
    ms = min(ms, think_cap_share(t, fit, tc_class, inc_ms) * clock_ms)
    if zeitnot:
        ms = min(ms, k["zeitnot_cap_share"] * clock_ms)
    ms = max(ms, t["min_think_ms"])
    return Think(int(round(ms)), cell, long_think, zeitnot, effective, share)
