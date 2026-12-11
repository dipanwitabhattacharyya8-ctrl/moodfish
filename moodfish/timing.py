"""Think times and the clock (Addenda A3, A4 and P).

Think times are shares of the time left, fitted from the region games' clock times (tools/fit_think_time.py writes
data/think_time.json) and scaled to the game's clock. "Time left" counts the increments still to come
(`future_increment_moves` of them), so clocks with and without an increment compare.

Each kind of move has its own log-normal share (P1, C6: log-normal jitter), fitted per time-control class (blitz,
rapid, classical) where there are enough moves, since the classes spend their time differently:
    book                 a move played from memory (in the repertoire); also the only legal move (R63)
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
MIN_BAND_CLASS_SIDES = 300   # X1: a band's own class fit needs at least this many sides, else fall back to region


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


def _select_band(bands: dict, aim: float) -> tuple[str, dict]:
    """X1: pick the band entry whose aim rating is nearest `aim`."""
    def _aim(item):
        k, v = item
        if isinstance(v, dict) and v.get("aim") is not None:
            return float(v["aim"])
        return float(k)

    key, data = min(bands.items(), key=lambda kv: (abs(_aim(kv) - aim), str(kv[0])))
    return str(key), data


def load_fit(cfg: dict, base_dir: Path | None) -> dict:
    """The timing model: config [timing] defaults, overlaid with the region fit and (X1) the band nearest aim."""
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
            region_cells = {**fit["cells"], **{k: {"mu": v["mu"], "sigma": v["sigma"]} for k, v in (data.get("cells") or {}).items()}}
            fit.update(measure=data["measure"], cuts=list(data["cuts"]), source=str(p.name),
                       cells=dict(region_cells), region_cells=region_cells)
            fit["end_fraction"] = dict(data.get("end_fraction") or {}) if data.get("end_fraction") else None
            fit["class_shift"] = {c: (v["mu_shift"] if isinstance(v, dict) else float(v))
                                  for c, v in (data.get("class_shift") or {}).items()}
            fit["class_sigma_scale"] = {c: float(v["sigma_scale"])
                                        for c, v in (data.get("class_shift") or {}).items()
                                        if isinstance(v, dict) and v.get("sigma_scale") is not None}
            fit["cells_by_class"] = {c: {k: v for k, v in cells.items() if v.get("n", 0) >= MIN_CLASS_CELL}
                                     for c, cells in (data.get("cells_by_class") or {}).items()}
            fit["future_increment_moves"] = data.get("future_increment_moves", t["future_increment_moves"])
            caps: dict[str, float] = {}
            caps_start: dict[str, float] = {}
            for c, v in (data.get("think_cap") or {}).items():
                if isinstance(v, dict):
                    if v.get("p999_start_share") is not None:
                        caps_start[c] = float(v["p999_start_share"])
                    if v.get("p99_clock_share") is not None:
                        caps[c] = float(v["p99_clock_share"])
                else:
                    caps[c] = float(v)
            fit["think_cap"] = caps
            if caps_start:
                fit["think_cap_start"] = caps_start
            fit["class_sources"] = {c: "region" for c in set(fit["cells_by_class"]) | set(fit["class_shift"]) | set(caps) | set(caps_start)}

            bands = data.get("bands") or {}
            if bands:
                aim = cfg["maia"]["base_elo"] + cfg["strength"]["ramp"]["middlegame"]
                band_key, band = _select_band(bands, aim)
                fit["band"] = band_key
                fit["band_aim"] = band.get("aim", int(band_key) if band_key.isdigit() else aim)
                if band.get("measure"):
                    fit["measure"] = band["measure"]
                if band.get("cuts"):
                    fit["cuts"] = list(band["cuts"])
                if band.get("cells"):
                    fit["cells"] = {**fit["cells"], **{k: {"mu": v["mu"], "sigma": v["sigma"]} for k, v in band["cells"].items()}}
                if "future_increment_moves" in band:
                    fit["future_increment_moves"] = band["future_increment_moves"]
                if "long_think_probability" in band:
                    fit["long_think_probability"] = float(band["long_think_probability"])

                b_sides = band.get("class_sides") or {}
                b_cells = band.get("cells_by_class") or {}
                b_shift = band.get("class_shift") or {}
                b_caps = band.get("think_cap") or {}
                b_end = band.get("end_fraction") or {}
                for cls in sorted(set(b_cells) | set(b_shift) | set(b_caps)):
                    n_sides = b_sides.get(cls)
                    if n_sides is None and isinstance(b_shift.get(cls), dict):
                        n_sides = b_shift[cls].get("sides")
                    if n_sides is None and isinstance(b_caps.get(cls), dict):
                        n_sides = b_caps[cls].get("sides")
                    if n_sides is not None and n_sides < MIN_BAND_CLASS_SIDES:
                        continue   # X1: keep region fit for classes with under 300 sides in this band
                    fit["class_sources"][cls] = f"lichess:{band_key}"
                    if cls in b_cells:
                        fit["cells_by_class"][cls] = {k: v for k, v in b_cells[cls].items() if v.get("n", 0) >= MIN_CLASS_CELL}
                    if cls in b_shift:
                        sv = b_shift[cls]
                        fit["class_shift"][cls] = sv["mu_shift"] if isinstance(sv, dict) else float(sv)
                        if isinstance(sv, dict) and sv.get("sigma_scale") is not None:
                            fit["class_sigma_scale"][cls] = float(sv["sigma_scale"])
                        else:
                            fit["class_sigma_scale"].pop(cls, None)
                    if cls in b_end:
                        if fit["end_fraction"] is None:
                            fit["end_fraction"] = {}
                        fit["end_fraction"][cls] = b_end[cls]
                    if cls in b_caps:
                        cv = b_caps[cls]
                        if isinstance(cv, dict):
                            if cv.get("p999_start_share") is not None:
                                caps_start[cls] = float(cv["p999_start_share"])
                                caps.pop(cls, None)
                            elif cv.get("p99_clock_share") is not None:
                                caps[cls] = float(cv["p99_clock_share"])
                                caps_start.pop(cls, None)
                        else:
                            caps[cls] = float(cv)
                            caps_start.pop(cls, None)
                if caps_start:
                    fit["think_cap_start"] = caps_start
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
    """U1: one move's think cap share of clock (legacy region / unit-test helper), never above `max_clock_share`."""
    caps = fit.get("think_cap") or {}
    caps_start = fit.get("think_cap_start") or {}
    for cls in ([f"{tc_class}-sd"] if inc_ms == 0 and tc_class else []) + [tc_class or "", "all"]:
        if cls in caps_start:
            return min(t["max_clock_share"], caps_start[cls])
        if cls in caps:
            return min(t["max_clock_share"], caps[cls])
    return t["max_clock_share"]


def think_cap_ms(t: dict, fit: dict, clock_ms: float, start_ms: float | None, tc_class: str | None, inc_ms: float) -> float:
    """Y5 / X2 / U1: cap think time at max_start_share (0.40) of start_ms and max_clock_share (0.50) of clock_ms,
    plus the band's 99.9th-percentile start share (when fitted) or region U1 p99_clock_share * clock_ms."""
    caps_start = fit.get("think_cap_start") or {}
    caps = fit.get("think_cap") or {}
    base_start = float(start_ms) if start_ms is not None and start_ms > 0 else clock_ms
    cap = min(t["max_clock_share"] * clock_ms, t.get("max_start_share", 0.4) * base_start)
    for cls in ([f"{tc_class}-sd"] if inc_ms == 0 and tc_class else []) + [tc_class or "", "all"]:
        if cls in caps_start:
            return min(cap, float(caps_start[cls]) * base_start)
        if cls in caps:
            return min(cap, float(caps[cls]) * clock_ms)
    return cap


def think_ms_for(cfg: dict, fit: dict, cell: str, clock_ms: float, inc_ms: float, zeitnot: bool,
                 rng: random.Random, allow_long: bool, tc_class: str | None = None,
                 start_ms: float | None = None) -> Think:
    """A4: think_ms = share x time left (incl. increments to come), the share drawn from the cell's log-normal.
    Long think (A4): with `long_think_probability`, the share comes from the top decile instead.
    Cap (Y5 / X2 / U1): at most max_start_share (0.40) and the band's 99.9th-pct share of start_ms, plus max_clock_share of clock_ms.
    Time trouble (A3): at most `zeitnot_cap_share` of the clock, and the jitter shrinks by `zeitnot_jitter`."""
    t, k = cfg["timing"], cfg["clock"]
    by_class = fit.get("cells_by_class") or {}
    shifts = fit.get("class_shift") or {}
    sigma_scales = fit.get("class_sigma_scale") or {}
    sources = fit.get("class_sources") or {}
    c, shift, sigma_scale, used_cls = None, 0.0, 1.0, None
    for cls in ([f"{tc_class}-sd"] if inc_ms == 0 and tc_class else []) + [tc_class or ""]:   # sudden death first, then the class
        if c is None and (by_class.get(cls, {}).get(cell) or cls in shifts):
            c, shift, sigma_scale, used_cls = (
                by_class.get(cls, {}).get(cell), shifts.get(cls, 0.0), sigma_scales.get(cls, 1.0), cls
            )
    if c is None:
        if used_cls and sources.get(used_cls) == "region" and fit.get("region_cells"):
            c = fit["region_cells"].get(cell) or fit["region_cells"].get("middlegame-mid")
        c = c or fit["cells"].get(cell) or fit["cells"]["middlegame-mid"]
    mu, sigma = c["mu"] + shift, c["sigma"] * sigma_scale   # the class's calibration: players pace themselves to the clock
    effective = clock_ms + fit.get("future_increment_moves", t["future_increment_moves"]) * inc_ms
    lt_prob = fit.get("long_think_probability", t["long_think_probability"])
    long_think = allow_long and not zeitnot and rng.random() < lt_prob
    if long_think:
        z = _NORMAL.inv_cdf(0.9 + 0.1 * min(0.999999, max(1e-9, rng.random())))
    else:
        z = rng.gauss(0.0, 1.0)
        if zeitnot:
            z *= k["zeitnot_jitter"]
    share = math.exp(mu + sigma * z)
    ms = share * effective
    ms = min(ms, think_cap_ms(t, fit, clock_ms, start_ms, tc_class, inc_ms))
    if zeitnot:
        ms = min(ms, k["zeitnot_cap_share"] * clock_ms)
    ms = max(ms, t["min_think_ms"])
    return Think(int(round(ms)), cell, long_think, zeitnot, effective, share)
