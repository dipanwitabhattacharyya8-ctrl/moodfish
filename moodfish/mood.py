"""Per-game mood: form roll, blunder budget and tilt (BUILD_BRIEF section 4)."""

from __future__ import annotations

import random
from dataclasses import dataclass


@dataclass
class Mood:
    form_elo: float
    veto_scale: float
    blunders_total: int
    blunders_left: int
    tilt_length: int = 0
    tilt_left: int = 0

    @classmethod
    def roll(cls, cfg: dict, rng: random.Random) -> "Mood":
        s = cfg["strength"]
        b = cfg["blunders"]
        spread = float(s["form_elo"])
        offset = rng.uniform(-spread, spread) if spread > 0 else 0.0
        # Good form: higher Elo and a tighter veto window; bad form: the reverse.
        veto_scale = 1.0 - s["form_veto"] * (offset / spread) if spread > 0 else 1.0
        if rng.random() < b["clean_game_chance"]:
            n = 0
        else:
            n = rng.randint(b["min"], b["max"])
        return cls(form_elo=offset, veto_scale=veto_scale, blunders_total=n, blunders_left=n)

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
