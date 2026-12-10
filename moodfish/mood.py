"""Per-game mood: form, blunder budget and tilt (BUILD_BRIEF section 4, Addenda A16 and D).

Form comes from the session (see session.py): the session's Elo offset plus a little per-game noise.
Warm-up and fatigue (cp) only widen the acceptance window. Tilt lowers the effective rating only.
"""

from __future__ import annotations

from functools import lru_cache
import math
import random
from dataclasses import dataclass
from statistics import NormalDist

from moodfish.session import SessionInfo

_NORMAL = NormalDist()
_Z_GRID = tuple(_NORMAL.inv_cdf((k + 0.5) / 2000) for k in range(2000))


@lru_cache(maxsize=64)
def _truncated_scale_factor(base_prob: float, beta: float) -> float:
    """N3: factor c >= 1 such that E_Z[min(1, c * base_prob * exp(-beta*Z - 0.5*beta^2))] == base_prob,
    keeping expected blundering-game share at 1 - clean_game_chance even when base_prob * mult clips at 1."""
    if base_prob <= 0.0:
        return 0.0
    if base_prob >= 1.0 or beta == 0.0:
        return 1.0
    shift = 0.5 * beta * beta
    mults = [math.exp(-beta * z - shift) for z in _Z_GRID]
    lo, hi = 1.0, 1.0 / base_prob + 5.0
    for _ in range(45):
        mid = 0.5 * (lo + hi)
        if sum(min(1.0, mid * base_prob * m) for m in mults) / len(mults) < base_prob:
            lo = mid
        else:
            hi = mid
    return 0.5 * (lo + hi)


@dataclass
class Mood:
    form_elo: float
    blunders_total: int
    blunders_left: int
    warmup_cp: float = 0.0
    fatigue_cp: float = 0.0
    tilt_length: int = 0
    tilt_left: int = 0
    noise_elo: float = 0.0   # the game's own wobble inside form_elo (form_elo = session form + this); logged on every move (L3)
    slip_multiplier: float = 1.0
    blunder_prob: float = 0.0

    @classmethod
    def roll(cls, cfg: dict, streams: dict[str, random.Random], info: SessionInfo | None = None) -> "Mood":
        s, b = cfg["session"], cfg["blunders"]
        noise = streams["form"].gauss(0.0, s["per_game_noise_elo"]) if s["per_game_noise_elo"] > 0 else 0.0
        form = (info.session_form_elo if info else 0.0) + noise
        mult = getattr(info, "slip_multiplier", 1.0) if info is not None else 1.0
        base_prob = max(0.0, min(1.0, 1.0 - b["clean_game_chance"]))
        scale = s.get("session_blunder_scale", 1.5)
        beta = math.log(scale) if (info is not None and s["session_form_sd_elo"] > 0 and scale > 0 and scale != 1.0) else 0.0
        c = _truncated_scale_factor(round(base_prob, 8), round(beta, 8))
        if base_prob >= 1.0:
            eff_prob = 1.0
        elif base_prob <= 0.0:
            eff_prob = 0.0
        else:
            eff_prob = min(1.0, max(0.0, c * base_prob * mult)) if info is not None else base_prob
        rng = streams["blunder"]
        n = rng.randint(b["min"], b["max"]) if rng.random() < eff_prob else 0
        return cls(form_elo=form, blunders_total=n, blunders_left=n, noise_elo=noise,
                   warmup_cp=info.warmup_cp if info else 0.0, fatigue_cp=info.fatigue_cp if info else 0.0,
                   slip_multiplier=mult, blunder_prob=eff_prob)

    @property
    def tilting(self) -> bool:
        return self.tilt_left > 0

    def tilt_factor(self) -> float:
        """1.0 on the first move after the trigger, falling linearly to 0."""
        if self.tilt_left <= 0 or self.tilt_length <= 0:
            return 0.0
        return self.tilt_left / self.tilt_length

    def start_tilt(self, cfg: dict, rng: random.Random) -> None:
        t = cfg["tilt"]
        self.tilt_length = self.tilt_left = rng.randint(t["min_moves"], t["max_moves"])

    def advance_tilt(self) -> None:
        if self.tilt_left > 0:
            self.tilt_left -= 1
