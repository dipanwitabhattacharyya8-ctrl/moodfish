"""Per-game mood: form, blunder budget and tilt (BUILD_BRIEF section 4, Addenda A16 and D).

Form comes from the session (see session.py): the session's Elo offset plus a little per-game noise.
Warm-up and fatigue (cp) only widen the acceptance window. Tilt lowers the effective rating only.
"""

from __future__ import annotations

import random
from dataclasses import dataclass

from moodfish.session import SessionInfo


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

    @classmethod
    def roll(cls, cfg: dict, streams: dict[str, random.Random], info: SessionInfo | None = None) -> "Mood":
        s, b = cfg["session"], cfg["blunders"]
        noise = streams["form"].gauss(0.0, s["per_game_noise_elo"]) if s["per_game_noise_elo"] > 0 else 0.0
        form = (info.session_form_elo if info else 0.0) + noise
        rng = streams["blunder"]
        n = 0 if rng.random() < b["clean_game_chance"] else rng.randint(b["min"], b["max"])
        return cls(form_elo=form, blunders_total=n, blunders_left=n, noise_elo=noise,
                   warmup_cp=info.warmup_cp if info else 0.0, fatigue_cp=info.fatigue_cp if info else 0.0)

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
