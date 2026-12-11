"""Sessions (Addendum A16, settled in D1 and D2).

A human plays in sessions: games inside one session share a form offset, and fatigue builds
up over them; a long gap starts a fresh session. In GUI play the engine tracks this itself:

    * a new game starts on `ucinewgame`, or when the position doesn't continue the previous one
      (never because of a time gap: a human can think for minutes inside one game);
    * more than `session_gap_new_minutes` since the last activity starts a new session;
    * `session_gap_break_minutes` to that counts as a break (fatigue partly recovers);
    * the state lives in a JSON file (`%APPDATA%\\moodfish\\session.json` on Windows).

The N(mean, sd) session length applies only to the test generator (`draw_session_length`).
Session form is in Elo and moves the effective rating; warm-up and fatigue are in cp and only
widen the acceptance window.
"""

from __future__ import annotations

import json
import math
import os
import random
import sys
import time
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Callable

from moodfish.seeding import session_seed, stream_rng


def default_state_path() -> Path:
    if sys.platform == "win32":
        base = os.environ.get("APPDATA") or str(Path.home() / "AppData" / "Roaming")
    else:
        base = os.environ.get("XDG_DATA_HOME") or str(Path.home() / ".local" / "share")
    return Path(base) / "moodfish" / "session.json"


def session_slip_multiplier(form_elo: float, sd_elo: float, scale: float) -> float:
    """N3: normalised log-linear session slip/blunder multiplier with E[mult] == 1 over N(0, sd_elo).
    At -1 SD (bad day), exp(+ln(scale) - 0.5*ln(scale)^2) ~ 1.5x; at +1 SD (good day), ~ 2/3x."""
    if sd_elo <= 0 or scale <= 0 or scale == 1.0:
        return 1.0
    beta = math.log(scale)
    z = form_elo / sd_elo
    return math.exp(-beta * z - 0.5 * beta * beta)


@dataclass
class SessionState:
    index: int
    last_activity: float
    games: int               # games started in this session
    session_form_elo: float
    fatigue_cp: float
    session_seed_hex: str



def _valid(st: SessionState) -> bool:
    """R64: every field has the type the model uses (bool is not a number here)."""
    def num(x):
        return isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(x)

    def whole(x):
        return isinstance(x, int) and not isinstance(x, bool)

    if not (whole(st.index) and whole(st.games) and num(st.last_activity) and num(st.session_form_elo)
            and num(st.fatigue_cp) and isinstance(st.session_seed_hex, str)):
        return False
    try:
        bytes.fromhex(st.session_seed_hex)
    except ValueError:
        return False
    return True


@dataclass
class SessionInfo:
    """What one game needs to know about its session (also the per-game labels)."""
    session_index: int
    game_in_session: int
    session_form_elo: float
    fatigue_cp: float
    warmup_cp: float
    warmup_active: bool
    after_break: bool
    new_session: bool
    session_seed_hex: str
    slip_multiplier: float = 1.0

    def labels(self) -> dict:
        d = asdict(self)
        d["session_length"] = None  # only the generator knows the planned length
        return d


def draw_session_length(cfg_session: dict, rng: random.Random) -> int:
    """Generator only: session_length ~ N(mean, sd), rounded, at least 1."""
    return max(1, round(rng.gauss(cfg_session["session_length_games_mean"], cfg_session["session_length_games_sd"])))


class SessionManager:
    def __init__(self, path: Path | str, cfg_session: dict, clock: Callable[[], float] = time.time,
                 on_save_error: Callable[[OSError], None] | None = None):
        self.path = Path(path)
        self.cfg = cfg_session
        self.clock = clock
        self.on_save_error = on_save_error   # R7: told when the file cannot be saved (play goes on)
        self.state: SessionState | None = None

    # ----- file ---------------------------------------------------------
    def _load(self) -> SessionState | None:
        try:
            st = SessionState(**json.loads(self.path.read_text(encoding="utf-8")))
        except (OSError, ValueError, TypeError):
            return None  # missing or damaged: start a fresh session
        return st if _valid(st) else None   # R64: wrong value types count as damaged too

    def _save(self) -> None:
        if self.state is None:
            return
        # R7: a temp file per process, so two engines sharing one session file never write the same temp file.
        tmp = self.path.with_name(f"{self.path.name}.{os.getpid()}.tmp")
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            tmp.write_text(json.dumps(asdict(self.state)), encoding="utf-8")
            os.replace(tmp, self.path)
        except OSError as exc:   # a read-only profile, or Windows refusing the replace: the engine keeps playing
            try:
                tmp.unlink()
            except OSError:
                pass
            if self.on_save_error is not None:
                self.on_save_error(exc)

    # ----- the model ------------------------------------------------------
    def start_game(self, master: bytes) -> SessionInfo:
        c, now = self.cfg, self.clock()
        st = self._load()
        gap_min = (now - st.last_activity) / 60 if st else float("inf")
        new_session = st is None or gap_min > c["session_gap_new_minutes"]
        after_break = False
        if new_session:
            index = (st.index + 1) if st else 1
            seed = session_seed(master, index)
            form = stream_rng(seed, "session").gauss(0.0, c["session_form_sd_elo"])
            st = SessionState(index, now, 0, form, 0.0, seed.hex())
        else:
            if st.games >= 1:
                st.fatigue_cp += c["fatigue_rate_cp_per_game"]  # the previous game wore the player down
            after_break = gap_min >= c["session_gap_break_minutes"]
            if after_break:
                st.fatigue_cp *= 1.0 - c["recovery_after_break"]
        st.games += 1
        st.last_activity = now
        warm_games = c["warmup_games"]
        warm = 0.0
        if warm_games > 0 and st.games <= warm_games:
            warm = c["warmup_penalty_cp"] * (1.0 - (st.games - 1) / warm_games)
        self.state = st
        self._save()
        mult = session_slip_multiplier(st.session_form_elo, c["session_form_sd_elo"], c.get("session_blunder_scale", 1.5))
        return SessionInfo(st.index, st.games, st.session_form_elo, st.fatigue_cp, warm,
                           warm > 0, after_break, new_session, st.session_seed_hex, round(mult, 6))

    def touch(self) -> None:
        """Record activity (every move), so a long game never looks like a gap between games."""
        if self.state is not None:
            self.state.last_activity = self.clock()
            self._save()
