"""Loading config.toml (with `extends` presets) on top of built-in defaults."""

from __future__ import annotations

import copy
import sys
import tomllib
from pathlib import Path
from typing import Any

PHASES = ("opening", "middlegame", "endgame")

DEFAULTS: dict[str, Any] = {
    "engine": {
        "stockfish_path": "",
        "threads": 1,
        "hash_mb": 64,
        "move_overhead_ms": 50,
    },
    "maia": {
        "enabled": True,                 # off = the milestone 1 stand-in prior (see [prior])
        "python": ".venv-maia/Scripts/python.exe",
        "model": "maia3-23m",            # E2: 23M answers in ~25 ms on one CPU core, far under 0.5 s
        "checkpoint": "",                # empty = models/<model>.pt
        "device": "cpu",                 # the GPU is not used for play (E2)
        "threads": 1,                    # 1 keeps seeded games reproducible
        "base_elo": 1600,
        "opponent_elo": 0,               # 0 = the same as base_elo
        "startup_timeout_s": 60,
        "move_timeout_s": 10,
    },
    # A5/F1: how many moves a human "considers"; used by the deliberate mate miss.
    "selection": {"candidate_set_size": 3},
    # F1: the chance of playing a forced mate that is on the board.
    "mate": {"find_mate_probability": 0.85},
    "book": {
        "enabled": True,
        "path": "data/sample_book.json",
        "max_ply": 30,
        "min_games": 3,
    },
    "phases": {
        "endgame_material": 8,
        "opening_last_move": 12,
        "depth": {"opening": 12, "middlegame": 14, "endgame": 18},
    },
    "strength": {
        "ramp": {"opening": 0, "middlegame": 100, "endgame": 500},
    },
    # Addendum A16 with D1/D2: session form is in Elo and moves the rating; warm-up and
    # fatigue are in cp and only widen the acceptance window.
    "session": {
        "state_file": "",                  # empty = %APPDATA%\moodfish\session.json
        "session_form_sd_elo": 100,
        "per_game_noise_elo": 20,
        "session_length_games_mean": 6,    # generator only
        "session_length_games_sd": 2,      # generator only
        "warmup_games": 1,
        "warmup_penalty_cp": 30,
        "fatigue_rate_cp_per_game": 8,
        "recovery_after_break": 0.5,
        "session_gap_new_minutes": 30,
        "session_gap_break_minutes": 5,
        "break_probability": 0.15,         # generator only
        "learning_cp_per_session": 0,      # generator only; 0 = sessions are independent
    },
    # D5: stand-in for M6's random policy. 1.0 = always check the engine (the old behaviour).
    "consult": {"consult_rate": 1.0},
    # Stand-in used only when Maia is off or unavailable: a softmax over Stockfish's
    # candidates, with a temperature (in centipawns) that falls as the Elo rises.
    "prior": {
        "temperature_at_600": 200.0,
        "temperature_at_2600": 25.0,
    },
    "veto": {
        "candidates": 6,
        "best_move_weight": 1.0,
        # I3: a number (the same limit at every rating) or a table {"1100": cp, "1700": cp, "2300": cp} of anchor ratings,
        # interpolated linearly and held flat beyond the ends.
        "max_loss_cp": {"opening": 80, "middlegame": 100, "endgame": 40},
    },
    "blunders": {
        "clean_game_chance": 0.5,
        "min": 1,
        "max": 2,
        "chance_per_move": 0.05,
        "first_move": 8,
        "min_loss_cp": 150,
        "max_loss_cp": 500,
        "phase_weight": {"opening": 0.3, "middlegame": 1.0, "endgame": 0.05},
        "maia_min_prob": 0.02,       # H3: a move must be at least this likely for Maia to be a blunder source
        "glance_depth": 2,
        "glance_candidates": 10,
        "glance_max_loss_cp": 80,
    },
    "tilt": {
        "min_moves": 3,
        "max_moves": 6,
        "elo_penalty": 250,          # tilt lowers the effective rating...
        "veto_extra_cp": 60,         # ...and (H1) widens the veto window, fading out with the penalty
        "on_eval_drop": False,
        "eval_drop_cp": 200,
    },
    "style": {
        phase: {"capture": 1.0, "check": 1.0, "castle": 1.0, "pawn_push": 1.0}
        for phase in PHASES
    },
    "output": {
        "log_file": "",
        "debug": False,
    },
}


class ConfigError(Exception):
    pass


def app_dir() -> Path:
    """Folder that holds config.toml: next to the .exe when frozen, else the repo root."""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent


def default_config_path() -> Path:
    return app_dir() / "config.toml"


def deep_merge(base: dict, override: dict) -> dict:
    out = copy.deepcopy(base)
    for key, value in override.items():
        if isinstance(value, dict) and isinstance(out.get(key), dict):
            out[key] = deep_merge(out[key], value)
        else:
            out[key] = copy.deepcopy(value)
    return out


def _load_file(path: Path, seen: set[Path]) -> dict:
    path = path.resolve()
    if path in seen:
        raise ConfigError(f"'extends' loop at {path}")
    seen.add(path)
    try:
        # utf-8-sig: Windows editors (and PowerShell 5.1) often add a BOM, which TOML rejects.
        data = tomllib.loads(path.read_bytes().decode("utf-8-sig"))
    except FileNotFoundError:
        raise ConfigError(f"config file not found: {path}") from None
    except (tomllib.TOMLDecodeError, UnicodeDecodeError) as e:
        raise ConfigError(f"{path}: {e}") from None
    parent = data.pop("extends", None)
    if parent:
        data = deep_merge(_load_file(path.parent / parent, seen), data)
    return data


def load_config(path: Path | str | None = None, required: bool = False) -> dict:
    """Defaults, overlaid with `path` (and whatever it extends).

    A missing file is an error only when `required` (the user named it).
    """
    cfg = copy.deepcopy(DEFAULTS)
    base_dir = app_dir()
    if path is not None:
        path = Path(path)
        if path.exists() or required:
            cfg = deep_merge(cfg, _load_file(path, set()))
            base_dir = path.resolve().parent
    cfg["_base_dir"] = str(base_dir)
    _apply_style_file(cfg)
    validate(cfg)
    return cfg


def _apply_style_file(cfg: dict) -> None:
    """`[style] file = 'data/style.toml'` (milestone 3's measured weights) replaces the per-phase multipliers.
    A missing file is ignored, so a config can name it before the pipeline has run."""
    name = cfg["style"].pop("file", "")
    if not name:
        return
    path = resolve_path(cfg, name)
    if path is None or not path.exists():
        return
    try:
        measured = tomllib.loads(path.read_bytes().decode("utf-8-sig")).get("style", {})
    except (tomllib.TOMLDecodeError, UnicodeDecodeError) as e:
        raise ConfigError(f"{path}: {e}") from None
    for phase in PHASES:
        if phase in measured:
            cfg["style"][phase] = {**cfg["style"][phase], **measured[phase]}


def resolve_path(cfg: dict, value: str | None) -> Path | None:
    """Relative paths in the config are relative to the config file's folder; if nothing is
    there (a preset kept elsewhere that extends config.toml), the program's folder is tried."""
    if not value:
        return None
    p = Path(value)
    if p.is_absolute():
        return p
    here = Path(cfg["_base_dir"]) / p
    if not here.exists() and (app_dir() / p).exists():
        return app_dir() / p
    return here


def validate(cfg: dict) -> None:
    b = cfg["blunders"]
    t = cfg["tilt"]
    problems = []
    if not 0.0 <= b["clean_game_chance"] <= 1.0:
        problems.append("blunders.clean_game_chance must be between 0 and 1")
    if not 0 <= b["min"] <= b["max"]:
        problems.append("blunders.min must be between 0 and blunders.max")
    if not 0 <= b["min_loss_cp"] <= b["max_loss_cp"]:
        problems.append("blunders.min_loss_cp must be <= blunders.max_loss_cp")
    if not 0.0 <= b["maia_min_prob"] <= 1.0:
        problems.append("blunders.maia_min_prob must be between 0 and 1")
    if t["veto_extra_cp"] < 0:
        problems.append("tilt.veto_extra_cp must not be negative")
    if not 0 < t["min_moves"] <= t["max_moves"]:
        problems.append("tilt.min_moves must be between 1 and tilt.max_moves")
    if not 0.0 <= cfg["mate"]["find_mate_probability"] <= 1.0:
        problems.append("mate.find_mate_probability must be between 0 and 1")
    if cfg["selection"]["candidate_set_size"] < 1:
        problems.append("selection.candidate_set_size must be at least 1")
    if cfg["maia"]["threads"] < 1:
        problems.append("maia.threads must be at least 1")
    if cfg["veto"]["candidates"] < 1:
        problems.append("veto.candidates must be at least 1")
    s = cfg["session"]
    if not 0.0 <= cfg["consult"]["consult_rate"] <= 1.0:
        problems.append("consult.consult_rate must be between 0 and 1")
    if not 0.0 <= s["recovery_after_break"] <= 1.0:
        problems.append("session.recovery_after_break must be between 0 and 1")
    if s["session_gap_break_minutes"] > s["session_gap_new_minutes"]:
        problems.append("session.session_gap_break_minutes must not exceed session_gap_new_minutes")
    if min(s["session_form_sd_elo"], s["per_game_noise_elo"], s["warmup_games"], s["warmup_penalty_cp"],
           s["fatigue_rate_cp_per_game"]) < 0:
        problems.append("session values must not be negative")
    for phase, limit in cfg["veto"]["max_loss_cp"].items():
        if isinstance(limit, dict):
            try:
                ok = bool(limit) and all(float(k) > 0 and float(v) >= 0 for k, v in limit.items())
            except (TypeError, ValueError):
                ok = False
            if not ok:
                problems.append(f"veto.max_loss_cp.{phase} must map anchor ratings to limits in cp, for example 1100 = 300")
        elif not isinstance(limit, (int, float)) or limit < 0:
            problems.append(f"veto.max_loss_cp.{phase} must be a number of cp or a table of anchor ratings")
    for section in ("phases.depth", "strength.ramp", "veto.max_loss_cp", "blunders.phase_weight"):
        a, k = section.split(".")
        missing = [p for p in PHASES if p not in cfg[a][k]]
        if missing:
            problems.append(f"{section} is missing {', '.join(missing)}")
    if problems:
        raise ConfigError("; ".join(problems))
