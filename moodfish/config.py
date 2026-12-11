"""Loading config.toml (with `extends` presets) on top of built-in defaults."""

from __future__ import annotations

import copy
import sys
import tomllib
from pathlib import Path
from typing import Any

PHASES = ("opening", "middlegame", "endgame")
THEMES = ("king_safety", "loose_pieces", "forks", "pawn_greed")   # Addendum S2's blind-spot themes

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
        "sample_power": 1.0,             # Z6: raise Maia's chances to this power before drawing candidates
        "startup_timeout_s": 60,
        "move_timeout_s": 10,
    },
    # A5: how many moves a human considers (I3/L1), and the novelty widening of the limit (A5, A6).
    "selection": {"candidate_set_size": 3, "novelty_penalty_cp": 40, "novelty_threshold": 0.6},
    # A2, drawn from the blended book (J3). The player name seeds the repertoire, so it is the same in every game.
    "repertoire": {
        "enabled": True,
        "player": "moodfish",
        "white_systems": [1, 3],         # how many systems the player knows, drawn once per player
        "black_defenses": [1, 2],
        "consistent": True,              # true: always the first system of each colour
        "in_book_error_rate": 0.05,
        "depth_range": [6, 15],          # memory depth of each line, in plies from the start
        "novelty_scale": 8,              # A6: pawn squares away from the nearest repertoire position for novelty 1
    },
    # A3, scaled to the game's clock (P4). The clock itself comes from `go wtime/btime`; without one there is
    # no think time and no time trouble.
    "clock": {
        "zeitnot_share": 0.1,            # time trouble below this share of (starting clock + 40 increments)
        "zeitnot_quality_penalty_cp": 60,
        "zeitnot_blunder_multiplier": 1.8,   # Q1: the target, time-trouble moves blunder about this many times an average move...
        "zeitnot_slip_chance": 0.08,         # ...reached by this slip chance per time-trouble move, outside the per-game count.
                                             # A roll that finds no move carries over to the next time-trouble move. Set by
                                             # replaying the Q runs' time-trouble moves: about 20% of fresh rolls find a move,
                                             # but only about 5% of carried-over attempts do (the position rarely changes enough).
        "zeitnot_cap_share": 0.15,       # A4: in time trouble, think at most this share of the clock...
        "zeitnot_jitter": 0.3,           # ...and the jitter collapses to this fraction
    },
    # A4 with P2-P4. `file` is the fit from the region games' clock times (tools/fit_think_time.py); the values
    # here are rough hand-set stand-ins used when there is no fit. Cells: mu and sigma of the log share of time left.
    "timing": {
        "file": "",
        "complexity_elo": 2000,          # complexity is read from Maia at this rating, for both sides (P2)
        "complexity_measure": "entropy",
        "complexity_cuts": [1.2, 1.9],
        "future_increment_moves": 20,    # time left counts this many increments still to come
        "exit_moves": 3,                 # A4's out-of-book transition: this many own moves after leaving the book
        "long_think_probability": 0.04,
        "min_think_ms": 100,
        "max_clock_share": 0.5,          # never more than this share of the clock on one move
        "max_start_share": 0.4,          # Y5: never more than this share of the starting clock on one move
        "cells": {
            "book": {"mu": -5.5, "sigma": 1.0},
            "exit": {"mu": -3.3, "sigma": 1.2},
            "opening-low": {"mu": -4.6, "sigma": 1.3}, "opening-mid": {"mu": -3.9, "sigma": 1.3},
            "opening-high": {"mu": -3.4, "sigma": 1.3},
            "middlegame-low": {"mu": -3.9, "sigma": 1.3}, "middlegame-mid": {"mu": -3.4, "sigma": 1.3},
            "middlegame-high": {"mu": -3.0, "sigma": 1.3},
            "endgame-low": {"mu": -4.4, "sigma": 1.3}, "endgame-mid": {"mu": -3.7, "sigma": 1.3},
            "endgame-high": {"mu": -3.1, "sigma": 1.3},
        },
    },
    # F1: the chance of playing a forced mate that is on the board.
    # Q2: a deliberate miss is searched again at this depth (the report judge's deep depth; 0 turns the check off).
    "mate": {"find_mate_probability": 0.85, "miss_check_depth": 20, "miss_check_time_s": 1.0},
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
        "session_blunder_scale": 1.5,    # N3: -1 SD bad day multiplies blunder chance (~1.5x before normalisation); +1 SD is 1/scale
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
    # Addendum S1: resigning hopeless games and leaning towards level moves in balanced ones.
    "outcome": {
        "resign_enabled": True,
        "resign_win_pct": 3.0,           # Moodfish's own win% (Lichess's formula on its own search) at or below this...
        "resign_moves": 2,               # ...for this many of its moves in a row...
        "resign_chance": 0.85,           # ...resigns with this chance (one roll per game; a failed roll plays the game out)
        "resign_min_ply": 12,            # never before this ply, and never while either side has a forced mate
        "draw_win_pct": [40.0, 60.0],    # draw-seeking: at a win% in this range with no forced win...
        "draw_level_cp": 30,             # ...moves that keep the eval within this many cp of level...
        "draw_weight": 1.3,              # ...get this weight multiplier when the considered set is drawn
    },
    # Addendum S2: some games have a blind spot. A fired blunder (or slip) prefers a losing move that fits the theme,
    # judged from the opponent's main reply; otherwise the usual pick. The blunder count is unchanged.
    "blind_spot": {
        "game_chance": 0.6,
        "themes": ["king_safety", "loose_pieces", "forks", "pawn_greed"],
    },
    # Addendum S3: a misclick plays a legal neighbouring move by the same piece instead of the intended one.
    "misclick": {
        "chance_per_move": 0.0015,
        "fast_multiplier": 3.0,          # x this when the think time is under fast_think_ms
        "fast_think_ms": 2000,
        "min_ply": 4,
        "max_per_game": 1,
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
    # Milestone 3.6, game review (Addenda K and R).
    "review": {
        "depth": 20,                     # R5: one depth-20 search per position
        "workers": 0,                    # K2: 0 = one single-threaded Stockfish per CPU core
        "book_path": "data/blend_book.json",   # R1: moves in the blended book count as book...
        "openings_path": "data/openings.json", # ...as do positions in the app's opening-name list (Lichess, CC0)
        "opponent_rating": 0,            # R4: the non-Moodfish side; 0 = the level of the Moodfish it played, else 1500
        "findability_mass": 0.95,        # R6: Maia's moves are judged until they cover this much of its probability...
        "findability_max_moves": 10,     # ...or this many moves
        "findability_depth": 18,         # U2: depth of findability's candidate searches (20 took over 30 s for the app's 10+0 game)
        "findability_hash_mb": 64,       # U2: hash per findability engine (as many engines as the main search)
        # K3/R9: the narrator, an OpenAI-compatible local server (LM Studio). Off = the code's plain sentences.
        "narrator": {
            "enabled": False,
            "url": "http://127.0.0.1:1234/v1/chat/completions",
            "model": "qwen3.5-9b",
            "timeout_s": 120,
            "temperature": 0.4,
            "structured": False,         # research 02 item 3: JSON-schema reply + banned-word check; off = plain text as before
            "api_key": "",               # sent as "Authorization: Bearer <key>" when set (LM Studio's API-key mode); empty = no header
            "stats_file": "",            # R9's running fact-check counts; empty = %APPDATA%\moodfish\narrator_stats.json
        },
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
    except OSError as e:   # a folder, or a file Windows won't let us read: report it, don't stop the engine
        raise ConfigError(f"cannot read config file {path}: {e}") from None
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
    except (tomllib.TOMLDecodeError, UnicodeDecodeError, OSError) as e:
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
    if not 0 <= cfg["mate"]["miss_check_depth"] <= 60:
        problems.append("mate.miss_check_depth must be between 0 and 60")
    if not 0 < cfg["mate"]["miss_check_time_s"] <= 30:
        problems.append("mate.miss_check_time_s must be above 0 and at most 30")
    r = cfg["repertoire"]
    if not (1 <= r["white_systems"][0] <= r["white_systems"][1] and 1 <= r["black_defenses"][0] <= r["black_defenses"][1]):
        problems.append("repertoire.white_systems and black_defenses must be [low, high] counts of at least 1")
    if not 0 < r["depth_range"][0] <= r["depth_range"][1]:
        problems.append("repertoire.depth_range must be [low, high] plies")
    if not 0.0 <= r["in_book_error_rate"] <= 1.0:
        problems.append("repertoire.in_book_error_rate must be between 0 and 1")
    if not 0.0 <= cfg["clock"]["zeitnot_slip_chance"] <= 1.0:
        problems.append("clock.zeitnot_slip_chance must be between 0 and 1")
    o = cfg["outcome"]
    if not 0.0 <= o["resign_chance"] <= 1.0:
        problems.append("outcome.resign_chance must be between 0 and 1")
    if not 0.0 <= o["resign_win_pct"] <= 50.0 or o["resign_moves"] < 1:
        problems.append("outcome.resign_win_pct must be between 0 and 50 and outcome.resign_moves at least 1")
    if not (len(o["draw_win_pct"]) == 2 and 0 <= o["draw_win_pct"][0] <= o["draw_win_pct"][1] <= 100) or o["draw_weight"] <= 0:
        problems.append("outcome.draw_win_pct must be [low, high] win% and outcome.draw_weight above 0")
    bs = cfg["blind_spot"]
    if not 0.0 <= bs["game_chance"] <= 1.0:
        problems.append("blind_spot.game_chance must be between 0 and 1")
    if not bs["themes"] or any(x not in THEMES for x in bs["themes"]):
        problems.append(f"blind_spot.themes must be a list drawn from {', '.join(THEMES)}")
    mc = cfg["misclick"]
    if not 0.0 <= mc["chance_per_move"] <= 1.0 or mc["fast_multiplier"] < 0 or mc["max_per_game"] < 0:
        problems.append("misclick.chance_per_move must be between 0 and 1, fast_multiplier and max_per_game not negative")
    if cfg["timing"]["complexity_measure"] not in ("top", "entropy"):
        problems.append("timing.complexity_measure must be 'top' or 'entropy'")
    if not 0.0 < cfg["timing"]["max_clock_share"] <= 1.0 or not 0.0 < cfg["timing"]["max_start_share"] <= 1.0:
        problems.append("timing.max_clock_share and timing.max_start_share must be above 0 and at most 1")
    if cfg["selection"]["candidate_set_size"] < 1:
        problems.append("selection.candidate_set_size must be at least 1")
    if cfg["maia"]["threads"] < 1:
        problems.append("maia.threads must be at least 1")
    if cfg["maia"]["sample_power"] <= 0:
        problems.append("maia.sample_power must be positive")
    if cfg["veto"]["candidates"] < 1:
        problems.append("veto.candidates must be at least 1")
    s = cfg["session"]
    if not 0.0 <= cfg["consult"]["consult_rate"] <= 1.0:
        problems.append("consult.consult_rate must be between 0 and 1")
    if not 0.0 <= s["recovery_after_break"] <= 1.0:
        problems.append("session.recovery_after_break must be between 0 and 1")
    if s["session_gap_break_minutes"] > s["session_gap_new_minutes"]:
        problems.append("session.session_gap_break_minutes must not exceed session_gap_new_minutes")
    if s["session_blunder_scale"] <= 0:
        problems.append("session.session_blunder_scale must be above 0")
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
