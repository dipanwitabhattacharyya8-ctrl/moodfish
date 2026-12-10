"""Plays test games (Moodfish vs Stockfish, and vs Maia at fixed ratings) and grades every Moodfish move.

`play_session` runs in a worker process and plays one session's games in order,
sharing a session state file that belongs to this run only (the user's real one is
never touched). Each game gets its own Moodfish process (so its dice are its own),
its own opponent and its own judge. The judge is a separate Stockfish that is never
told anything about Moodfish's choices.
"""

from __future__ import annotations

import json
import random
import subprocess
import sys
import threading
import time
from pathlib import Path

import chess
import chess.engine
import chess.pgn

from moodfish.book import Book
from moodfish.phase import detect_phase
from moodfish.config import resolve_path, app_dir, load_config
from moodfish.grader import find_stockfish
from moodfish.maia import start_maia

REPO = app_dir()
CAP = 1000  # centipawn cap, as in the brief (missing a mate = a 1000 cp loss at most)
PIECE_VALUE = {chess.PAWN: 1, chess.KNIGHT: 3, chess.BISHOP: 3, chess.ROOK: 5, chess.QUEEN: 9}
# Decision-log fields copied onto each graded move (F1, F2 and Maia diagnostics).
MOVE_TIMEOUT_S = 90.0   # an engine move that takes longer than this is a hang
RECHECK_LOSS_CP = 100   # I5: a move the quick judge (depth 12) rates as losing this much is judged again...
RECHECK_DEPTH = 20      # ...at this depth, and the deeper figure is used
LOG_FIELDS = ("blunder_roll", "blunder_fired", "blunder_reason", "blunder_note", "mate_in", "mate_find_roll",
              "mate_miss_override", "mate_miss_source", "mate_miss_blocked", "prior", "maia_p", "maia_covered",
              "own_loss_cp", "blunder_source", "blunder_maia_reason", "selection", "selection_fallback",
              "rating_base", "rating_ramp", "rating_session_form", "rating_game_noise", "rating_tilt", "rating_clamped",
              "rating_effective", "limit_table_cp", "limit_warmup_cp", "limit_fatigue_cp", "limit_tilt_cp", "limit_cp",
              # milestone 3.5 (A9 and the parts behind them)
              "in_repertoire", "repertoire_system", "book_exit_ply", "book_exit_reason", "in_book_error", "novelty_score",
              "candidate_set_size", "candidate_set", "candidate_set_source", "complexity", "complexity_level", "think_cell",
              "think_ms", "clock_before_ms", "clock_remaining_ms", "zeitnot_active", "long_think_fired",
              "limit_novelty_cp", "limit_zeitnot_cp", "slip_roll", "slip_fired", "slip_reason",
              # Addendum Q, revised: a carried-over slip roll (Q1) and misses the deeper check turned down (Q2)
              "slip_carried", "mate_miss_deep_rejected",
              # Addendum S: resign and draw-seeking (S1), blind spots (S2), misclicks (S3)
              "own_win_pct", "low_streak", "resign_roll", "resign", "draw_seek", "blind_spot", "blunder_fit", "blunder_themes",
              "misclick_roll", "misclick", "misclick_intended", "misclick_intended_kind", "misclick_loss_cp", "misclick_reason")


class MaiaOpponent:
    """A human-like opponent: samples moves from Maia at a fixed rating, with its own seeded dice."""

    def __init__(self):
        cfg = load_config(REPO / "config.toml", required=True)
        self.base_elo = cfg["maia"]["base_elo"]
        self.client = start_maia(dict(cfg, maia=dict(cfg["maia"], enabled=True)))

    def move(self, board: chess.Board, elo: int, rng: random.Random) -> chess.Move:
        probs = self.client.probabilities(board, elo, self.base_elo)
        moves = sorted(probs, key=lambda m: m.uci())
        return rng.choices(moves, weights=[probs[m] for m in moves])[0]

    def close(self):
        self.client.close()


def _popen(cmd, timeout=60.0, cwd=REPO):
    kwargs = {}
    if sys.platform == "win32":
        kwargs["creationflags"] = subprocess.CREATE_NO_WINDOW
    return chess.engine.SimpleEngine.popen_uci(cmd, timeout=timeout, cwd=str(cwd), **kwargs)


def _cp(score: chess.engine.PovScore, color: chess.Color) -> int:
    return max(-CAP, min(CAP, score.pov(color).score(mate_score=100_000)))


def material(board: chess.Board, color: chess.Color) -> int:
    return sum(len(board.pieces(p, color)) * v for p, v in PIECE_VALUE.items())


def judge_move(judge, board: chess.Board, move: chess.Move, color: chess.Color, depth: int):
    """(best_cp, played_cp, quick best info, quick loss, rejudged). I5: depth 12 for every move; a move the quick
    judge rates as losing 100 cp or more is judged again at depth 20 and the deeper figures are returned."""
    best = judge.analyse(board, chess.engine.Limit(depth=depth))
    best_cp = _cp(best["score"], color)
    if best.get("pv") and best["pv"][0] == move:
        played_cp = best_cp
    else:
        played_cp = _cp(judge.analyse(board, chess.engine.Limit(depth=depth), root_moves=[move])["score"], color)
    quick = max(0, best_cp - played_cp)
    if quick < RECHECK_LOSS_CP:
        return best_cp, played_cp, best, quick, False
    deep = judge.analyse(board, chess.engine.Limit(depth=RECHECK_DEPTH))
    deep_best = _cp(deep["score"], color)
    if deep.get("pv") and deep["pv"][0] == move:
        deep_played = deep_best
    else:
        deep_played = _cp(judge.analyse(board, chess.engine.Limit(depth=RECHECK_DEPTH), root_moves=[move])["score"], color)
    return deep_best, deep_played, best, quick, True


_BOOKS: dict = {}


def book_exit(rows: list[dict], spec: dict) -> dict | None:
    """I5: the ply where the game left the book, and why: the opponent's move is not in the book, the book ran out
    (max_ply), or the line fell below the minimum-games cut-off. None if the game never left it."""
    first = next((r for r in rows if r.get("kind") != "book" and r.get("fen")), None)
    if first is None:
        return None
    logged = next((r for r in rows if r.get("book_exit_reason")), None)
    if logged is not None:   # milestone 3.5: the repertoire logs where and why it was left (A2)
        return {"ply": logged["book_exit_ply"], "kind": logged.get("kind"), "reason": logged["book_exit_reason"]}
    key = spec["config"]
    if key not in _BOOKS:
        try:
            cfg = load_config(Path(key), required=True)
            b = cfg["book"]
            _BOOKS[key] = (Book.load(resolve_path(cfg, b["path"]), b["max_ply"], b["min_games"]) if b["enabled"] else None,
                           b["max_ply"], b["min_games"])
        except Exception:
            _BOOKS[key] = (None, 0, 0)
    book, max_ply, min_games = _BOOKS[key]
    board = chess.Board(first["fen"])
    out = {"ply": board.ply(), "kind": first.get("kind")}
    if book is None:
        out["reason"] = "book_off"
    elif board.ply() >= max_ply:
        out["reason"] = "book_ran_out"
    else:
        node = book.positions.get(board.epd())
        if node is None:
            out["reason"] = "opponent_not_in_book"
        elif node.get("games", 0) < min_games:
            out["reason"] = "below_min_games"
        else:
            out["reason"] = "no_legal_book_move"
    return out


def explain_blunder(judge, board: chess.Board, move: chess.Move, color: chess.Color, depth: int) -> dict:
    """What the best move was, and what the opponent gets after the blunder."""
    best = judge.analyse(board, chess.engine.Limit(depth=depth))
    best_san = board.san(best["pv"][0]) if best.get("pv") else None
    san = board.san(move)
    before = material(board, color) - material(board, not color)
    after_board = board.copy()
    after_board.push(move)
    info = judge.analyse(after_board, chess.engine.Limit(depth=depth + 2))
    pv = list(info.get("pv", []))[:4]
    walk = after_board.copy()
    line, reply, captured = [], None, None
    for i, m in enumerate(pv):
        if i == 0:
            reply = walk.san(m)
            victim = walk.piece_at(m.to_square)
            captured = chess.piece_name(victim.piece_type) if victim else None
        line.append(walk.san(m))
        walk.push(m)
    swing = (material(walk, color) - material(walk, not color)) - before
    mate = info["score"].pov(color)
    return {
        "san": san, "best_san": best_san, "reply_san": reply, "captured": captured,
        "material_swing": swing, "line": line,
        "mate_against": mate.is_mate() and (mate.mate() or 0) < 0,
    }


def _read_log(path: Path) -> list[dict]:
    if not path.exists():
        return []
    rows = []
    for line in path.read_text(encoding="utf-8").splitlines():
        try:
            rows.append(json.loads(line))
        except ValueError:
            pass
    return rows


def prepare_session_file(path: Path, session_index: int) -> None:
    """A state file that makes the engine's next game open session number `session_index`."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"index": session_index - 1, "last_activity": 0.0, "games": 0,
                                "session_form_elo": 0.0, "fatigue_cp": 0.0, "session_seed_hex": ""}),
                    encoding="utf-8")


def set_gap(path: Path, minutes: float) -> None:
    """Pretend `minutes` passed since the previous game (how the generator makes breaks)."""
    try:
        state = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return  # the engine will start a new session, and the mismatch is reported
    state["last_activity"] = time.time() - minutes * 60
    path.write_text(json.dumps(state), encoding="utf-8")


def _play_with_watchdog(engine, board: chess.Board, limit: chess.engine.Limit,
                        game_token: str, label: str = "the engine"):
    """Run engine.play under MOVE_TIMEOUT_S watchdog, raising EngineError/TimeoutError on hang or failure."""
    hung = threading.Event()

    def _kill():
        hung.set()
        try:
            engine.transport.kill()
        except Exception:
            pass

    watchdog = threading.Timer(MOVE_TIMEOUT_S, _kill)
    watchdog.start()
    try:
        return engine.play(board, limit, game=game_token, info=chess.engine.INFO_ALL)
    except (chess.engine.EngineError, chess.engine.EngineTerminatedError, TimeoutError) as e:
        if hung.is_set():
            moves = " ".join(m.uci() for m in board.move_stack)
            raise TimeoutError(
                f"{label} did not answer within {MOVE_TIMEOUT_S:.0f} s (position {board.fen()}, moves {moves})"
            ) from e
        raise
    finally:
        watchdog.cancel()


def play_session(session: dict) -> list[dict]:
    """Play one session's games in order."""
    state = Path(session["state_file"])
    prepare_session_file(state, session["session_index"])
    opp_state = Path(session["opp_state_file"]) if session.get("opp_state_file") else None
    if opp_state is not None:
        prepare_session_file(opp_state, session["session_index"])
    results = []
    maia = None
    try:
        for n, spec in enumerate(session["games"]):
            if n:
                gap = session["break_gap_minutes"] if spec["break_before"] else 0.0
                set_gap(state, gap)
                if opp_state is not None:
                    set_gap(opp_state, gap)
            if spec.get("opp_kind") == "maia" and maia is None:
                maia = MaiaOpponent()
            results.append(play_game(spec, maia))
    finally:
        if maia is not None:
            maia.close()
    return results


def check_session(rec: dict, spec: dict, event: dict | None, supported: bool) -> None:
    """Did the engine's own session bookkeeping agree with what was arranged?"""
    rec["session_plan"] = {k: spec.get(k) for k in ("session_index", "game_in_session", "session_length", "break_before")}
    rec["session"] = None
    if not supported:
        return
    if event is None:
        rec["errors"].append("the engine logged no game record")
        return
    rec["session"] = dict(event, session_length=spec.get("session_length"))
    if event.get("slip_multiplier") is not None:
        rec["slip_multiplier"] = event.get("slip_multiplier")
    for key, want in (("session_index", spec["session_index"]), ("game_in_session", spec["game_in_session"]),
                      ("after_break", spec["break_before"])):
        if event.get(key) != want:
            rec["errors"].append(f"session bookkeeping: {key} is {event.get(key)!r}, expected {want!r}")


def play_game(spec: dict, maia: MaiaOpponent | None = None) -> dict:
    """Play and grade one game. Never raises: problems go into the result's `errors`."""
    started = time.perf_counter()
    gid = spec["index"]
    our_color = chess.WHITE if spec["color"] == "white" else chess.BLACK
    out_dir = Path(spec["out_dir"])
    log_path = out_dir / "logs" / f"game{gid:03d}.jsonl"
    log_path.parent.mkdir(parents=True, exist_ok=True)
    log_path.unlink(missing_ok=True)

    rec: dict = {
        "index": gid, "color": spec["color"], "opp_kind": spec.get("opp_kind", "sf"), "opp_elo": spec["opp_elo"],
        "seed": spec["seed"],
        "errors": [], "slow_moves": 0, "max_move_s": 0.0, "moves": [],
    }
    sf = find_stockfish(None)
    if sf is None:
        rec.update(result="error", termination="stockfish not found")
        rec["errors"].append("Stockfish not found")
        return rec

    me = opp = judge = None
    sessions_supported = False
    board = chess.Board()
    ours: list[tuple[int, str, chess.Move, str, int]] = []  # ply, fen, move, san, move number
    theirs: list[tuple[int, str, chess.Move, int]] = []     # Maia opponent's moves (I5: judged too): ply, fen, move, number
    try:
        me = _popen([sys.executable, "-m", "moodfish"], timeout=60, cwd=spec.get("engine_dir") or REPO)
        options = {"ConfigFile": spec["config"], "Seed": spec["seed"], "LogFile": str(log_path)}
        sessions_supported = "SessionFile" in me.options  # older engine versions have no sessions
        clock = spec.get("clock")   # P4: a simulated clock; Moodfish thinks as usual but is told not to wait
        if clock and "SimulateTime" in me.options:
            options["SimulateTime"] = True
        elif clock:
            clock = None
        if sessions_supported and spec.get("session_file"):
            options["SessionFile"] = spec["session_file"]
        me.configure(options)
        me.ping()  # `isready` makes the engine start Stockfish and Maia now, not inside the first timed move
        maia_rng = random.Random(f"maia-opponent:{spec['seed']}")
        if rec["opp_kind"] == "sf":
            opp = _popen(str(sf))
            opp.configure({"Threads": 1, "Hash": 32, "UCI_LimitStrength": True, "UCI_Elo": spec["opp_elo"]})
        elif rec["opp_kind"] == "moodfish":
            opp_log_path = out_dir / "logs" / f"opp_game{gid:03d}.jsonl"
            opp_log_path.unlink(missing_ok=True)
            opp = _popen([sys.executable, "-m", "moodfish"], timeout=60, cwd=spec.get("engine_dir") or REPO)
            opp_opts = {"ConfigFile": spec["opp_config"], "Seed": spec["opp_seed"], "LogFile": str(opp_log_path)}
            if clock and "SimulateTime" in opp.options:
                opp_opts["SimulateTime"] = True
            if "SessionFile" in opp.options and spec.get("opp_session_file"):
                opp_opts["SessionFile"] = spec["opp_session_file"]
            opp.configure(opp_opts)
            opp.ping()
        game_token = f"game{gid}"
        limit_me = chess.engine.Limit(time=spec["movetime"])
        limit_opp = chess.engine.Limit(time=spec["opp_movetime"])
        opp_mf_movetime = spec.get("opp_moodfish_movetime", spec["movetime"])
        my_ms = opp_ms = float(clock["initial_ms"]) if clock else None
        inc_ms = float(clock["inc_ms"]) if clock else 0.0
        log_pos = 0
        opp_log_pos = 0
        while not board.is_game_over(claim_draw=True) and board.ply() < spec["max_plies"]:
            if board.turn == our_color:
                fen, number = board.fen(), board.fullmove_number
                t = time.perf_counter()
                if clock:
                    w, b_ = (my_ms, opp_ms) if our_color == chess.WHITE else (opp_ms, my_ms)
                    limit_me = chess.engine.Limit(time=spec["movetime"], white_clock=w / 1000, black_clock=b_ / 1000,
                                                  white_inc=inc_ms / 1000, black_inc=inc_ms / 1000)
                try:
                    res = _play_with_watchdog(me, board, limit_me, game_token, "the engine")
                except (chess.engine.EngineError, chess.engine.EngineTerminatedError, TimeoutError) as e:
                    rec["errors"].append(f"ply {board.ply()}: {e}" if isinstance(e, TimeoutError)
                                         else f"ply {board.ply()}: {type(e).__name__}: {e}")
                    rec["termination"] = "engine error"
                    break
                dt = time.perf_counter() - t
                rec["max_move_s"] = max(rec["max_move_s"], dt)
                note = res.info.get("string") or ""
                if "error" in note.lower() and note not in rec["errors"]:
                    rec["errors"].append(note)  # Moodfish's own "info string error: ..."
                if dt > spec["movetime"] * 3 + 1.0:
                    rec["slow_moves"] += 1
                if note.strip() == "resign":   # S1: Moodfish resigns instead of playing the move it sent
                    rec["termination"] = "resignation"
                    rec["resign_ply"], rec["resign_fen"] = board.ply(), board.fen()
                    break
                move = res.move
                if move is None or move not in board.legal_moves:
                    rec["errors"].append(f"ply {board.ply()}: illegal or missing move {move}")
                    rec["termination"] = "illegal move"
                    break
                ours.append((board.ply(), fen, move, board.san(move), number))
                board.push(move)
                if clock:   # take the think time Moodfish logged off its simulated clock
                    row, log_pos = _last_row(log_path, log_pos, fen)
                    my_ms = my_ms - float((row or {}).get("think_ms") or 0) + inc_ms
                    if my_ms <= 0:
                        rec["termination"] = "time forfeit"
                        break
            elif rec["opp_kind"] == "maia":
                their_fen, their_number, their_ply = board.fen(), board.fullmove_number, board.ply()
                their_move = maia.move(board, spec["opp_elo"], maia_rng)
                theirs.append((their_ply, their_fen, their_move, their_number))
                board.push(their_move)
            elif rec["opp_kind"] == "moodfish":
                opp_fen = board.fen()
                if clock:
                    w, b_ = (my_ms, opp_ms) if our_color == chess.WHITE else (opp_ms, my_ms)
                    opp_lim = chess.engine.Limit(time=opp_mf_movetime, white_clock=w / 1000, black_clock=b_ / 1000,
                                                 white_inc=inc_ms / 1000, black_inc=inc_ms / 1000)
                else:
                    opp_lim = chess.engine.Limit(time=opp_mf_movetime)
                try:
                    opp_res = _play_with_watchdog(opp, board, opp_lim, game_token, "opponent Moodfish")
                except (chess.engine.EngineError, chess.engine.EngineTerminatedError, TimeoutError) as e:
                    rec["errors"].append(f"opp ply {board.ply()}: {e}" if isinstance(e, TimeoutError)
                                         else f"opp ply {board.ply()}: {type(e).__name__}: {e}")
                    rec["termination"] = "engine error"
                    break
                opp_note = opp_res.info.get("string") or ""
                if "error" in opp_note.lower():
                    msg = f"opp: {opp_note}"
                    if msg not in rec["errors"]:
                        rec["errors"].append(msg)
                if opp_note.strip() == "resign":
                    rec["result"] = "win"
                    rec["termination"] = "opponent resignation"
                    break
                opp_mv = opp_res.move
                if opp_mv is None or opp_mv not in board.legal_moves:
                    rec["errors"].append(f"opp ply {board.ply()}: illegal or missing move {opp_mv}")
                    rec["termination"] = "illegal move"
                    break
                board.push(opp_mv)
                if clock:
                    opp_row, opp_log_pos = _last_row(opp_log_path, opp_log_pos, opp_fen)
                    opp_ms = opp_ms - float((opp_row or {}).get("think_ms") or 0) + inc_ms
                    if opp_ms <= 0:
                        rec["result"] = "win"
                        rec["termination"] = "opponent time forfeit"
                        break
            else:
                t_opp = time.perf_counter()
                board.push(opp.play(board, limit_opp, game=game_token).move)
                if clock:
                    opp_ms = max(1.0, opp_ms - 1000 * (time.perf_counter() - t_opp) + inc_ms)

        if clock:
            rec["clock"] = {"initial_ms": clock["initial_ms"], "inc_ms": clock["inc_ms"], "end_ms": max(0.0, my_ms),
                            "flagged": rec.get("termination") == "time forfeit"}
        judge = _popen(str(sf))
        judge.configure({"Threads": 1, "Hash": 64})
        _finish_result(rec, board, our_color, spec, judge)
    except Exception as e:  # a crashed engine must not take the whole report down
        rec["errors"].append(f"{type(e).__name__}: {e}")
        rec.setdefault("result", "error")
        rec.setdefault("termination", "crash")
    finally:
        for engine in (me, opp):
            if engine is not None:
                try:
                    engine.quit()
                except Exception:
                    try:
                        engine.close()
                    except Exception:
                        pass

    rows = _read_log(log_path)
    if spec.get("session_index") is not None and ours:
        check_session(rec, spec, next((r for r in rows if r.get("event") == "game"), None), sessions_supported)

    try:
        if judge is not None:
            move_rows = [r for r in rows if "fen" in r]
            rec["moves"] = _grade_moves(rec, ours, our_color, judge, spec, move_rows)
            rec["book_exit"] = book_exit(move_rows, spec)
            rec["opp_moves"] = _grade_opponent(theirs, not our_color, judge, spec)
            if rec.get("resign_fen"):   # S1: how lost was the position Moodfish resigned, by the judge?
                info = judge.analyse(chess.Board(rec["resign_fen"]), chess.engine.Limit(depth=spec["judge_depth"]))
                rec["resign_eval_cp"] = _cp(info["score"], our_color)
    except Exception as e:
        rec["errors"].append(f"grading: {type(e).__name__}: {e}")
    finally:
        if judge is not None:
            try:
                judge.quit()
            except Exception:
                pass

    rec["pgn"] = _pgn(board, rec, spec)
    rec["plies"] = board.ply()
    rec["duration_s"] = round(time.perf_counter() - started, 1)
    return rec


def _last_row(path: Path, pos: int, fen: str) -> tuple[dict | None, int]:
    """The decision-log row for the move just played (read from where the last read stopped)."""
    try:
        with open(path, encoding="utf-8") as f:
            f.seek(pos)
            text = f.read()
            pos = f.tell()
    except OSError:
        return None, pos
    found = None
    for line in text.splitlines():
        try:
            r = json.loads(line)
        except ValueError:
            continue
        if r.get("fen") == fen:
            found = r
    return found, pos


def _finish_result(rec, board, our_color, spec, judge) -> None:
    if rec.get("termination") in ("engine error", "illegal move"):
        rec["result"] = "error"
        return
    if rec.get("result") in ("win", "draw", "loss"):
        rec.setdefault("adjudicated", False)
        return
    if rec.get("termination") == "resignation":
        rec["result"], rec["adjudicated"] = "loss", False
        return
    if rec.get("termination") == "time forfeit":   # a flag loses unless the opponent cannot mate (FIDE rule; not checked here)
        rec["result"], rec["adjudicated"] = "loss", False
        return
    outcome = board.outcome(claim_draw=True)
    if outcome is not None:
        rec["termination"] = outcome.termination.name.lower().replace("_", " ")
        if outcome.winner is None:
            rec["result"] = "draw"
        else:
            rec["result"] = "win" if outcome.winner == our_color else "loss"
        rec["adjudicated"] = False
        return
    # Move limit reached: let the judge call it (clearly ahead = win, else draw).
    info = judge.analyse(board, chess.engine.Limit(depth=spec["judge_depth"]))
    cp = info["score"].pov(our_color).score(mate_score=100_000)
    rec["adjudicated"] = True
    rec["termination"] = "move limit (judged)"
    rec["result"] = "win" if cp >= 300 else "loss" if cp <= -300 else "draw"


def _mate_check(judge, board, move, color, best, row, depth) -> dict:
    """Was a forced checkmate on offer, did Moodfish see it, and was it kept?"""
    mate = best["score"].pov(color).mate()
    available = mate is not None and mate > 0
    saw = bool(row) and (row.get("kind") in ("mate", "mate_miss") or row.get("mate_in") is not None
                         or any(cp > 90_000 for _, cp in row.get("candidates", [])))
    if not (available or saw):
        return {"mate_pos": False, "saw_mate": False, "mate_kept": None, "allows_mate": None}
    after = board.copy()
    after.push(move)
    # "mate" = Moodfish played the forced mate it had proven; the judge may need far deeper to confirm it.
    kept = after.is_checkmate() or (bool(row) and row.get("kind") == "mate")
    if not kept:
        kept = available and bool(best.get("pv")) and best["pv"][0] == move
    allows = False
    for d in (depth, depth + 8):
        if kept:
            break
        score = judge.analyse(board, chess.engine.Limit(depth=d, time=5.0), root_moves=[move])["score"].pov(color)
        kept = score.is_mate() and score.score(mate_score=100_000) > 0
        allows = score.is_mate() and score.score(mate_score=100_000) < 0
    return {"mate_pos": True, "saw_mate": saw, "mate_kept": kept, "allows_mate": allows and not kept}


def _grade_moves(rec, ours, our_color, judge, spec, rows) -> list[dict]:
    depth = spec["judge_depth"]
    j = 0
    moves = []
    for ply, fen, move, san, number in ours:
        board = chess.Board(fen)
        # Match this move to its decision-log row (rows are in order; tolerate a missing one).
        row = None
        for k in range(j, min(j + 3, len(rows))):
            if rows[k].get("fen") == fen:
                row, j = rows[k], k + 1
                break
        if row is None:
            rec["errors"].append(f"ply {ply}: no decision-log row for {san}")
        elif row.get("move") != move.uci():
            rec["errors"].append(f"ply {ply}: log says {row.get('move')} but {move.uci()} was played")

        mate_info = {"mate_pos": False, "saw_mate": False, "mate_kept": None, "allows_mate": None}
        loss12, rejudged = 0, False
        judge_best = None
        if board.legal_moves.count() == 1:
            best_cp = played_cp = 0
        else:
            best_cp, played_cp, best, loss12, rejudged = judge_move(judge, board, move, our_color, depth)
            judge_best = best["pv"][0].uci() if best.get("pv") else None
            mate_info = _mate_check(judge, board, move, our_color, best, row, depth)
        # I5: every moment Moodfish saw a forced mate is labelled by the depth-20 verdict on the move it played.
        mate_label = (("mate_kept" if mate_info["mate_kept"] else "mate_lost")
                      if mate_info["mate_pos"] and mate_info["saw_mate"] else None)
        entry = {
            **mate_info, "mate_label": mate_label, "loss12": loss12, "rejudged": rejudged,
            "ply": ply, "number": number, "san": san, "uci": move.uci(), "fen": fen,
            "best_cp": best_cp, "played_cp": played_cp, "loss": max(0, best_cp - played_cp),
            "judge_best": judge_best,
            "kind": row.get("kind") if row else None,
            "phase": row.get("phase") if row else None,
            "tilt": row.get("tilt", 0.0) if row else 0.0,
            "elo": row.get("elo") if row else None,
            "window": row.get("window") if row else None,
            "budget": row.get("budget") if row else None,
            "form_elo": row.get("form_elo") if row else None,
            **{k: row.get(k) if row else None for k in LOG_FIELDS},
            "maia_top_in_candidates": (any(row["maia_top"][0] == u for u, _ in row.get("candidates", []))
                                       if row and row.get("maia_top") else None),
        }
        if entry["kind"] in ("blunder", "slip"):
            entry["engine"] = {k: row.get(k) for k in ("glance_cp", "glance_best_cp", "best_cp", "played_cp", "loss_cp")}
            try:
                entry["why"] = explain_blunder(judge, board, move, our_color, depth)
            except Exception as e:
                entry["why"] = {"error": str(e)}
        moves.append(entry)
    if moves:
        first = next((m for m in moves if m["budget"] is not None), None)
        if first:
            rec["budget"], rec["form_elo"] = first["budget"], first["form_elo"]
    return moves


def _grade_opponent(theirs, color, judge, spec) -> list[dict]:
    """I5: the Maia opponent's moves, judged the same way as Moodfish's, as a human yardstick."""
    out = []
    depth = spec["judge_depth"]
    for ply, fen, move, number in theirs:
        board = chess.Board(fen)
        if board.legal_moves.count() == 1:
            continue
        best_cp, played_cp, best, quick, rejudged = judge_move(judge, board, move, color, depth)
        out.append({"ply": ply, "number": number, "phase": detect_phase(board), "loss": max(0, best_cp - played_cp),
                    "loss12": quick, "rejudged": rejudged, "best_cp": best_cp,
                    "is_mate": bool(best["score"].is_mate())})
    return out


def _pgn(board: chess.Board, rec: dict, spec: dict) -> str:
    game = chess.pgn.Game.from_board(board)
    me = "Moodfish"
    if spec.get("opp_kind") == "moodfish":
        them = spec.get("opp_label") or f"Moodfish {spec['opp_elo']}"
    else:
        them = f"{'Maia' if spec.get('opp_kind') == 'maia' else 'Stockfish'} {spec['opp_elo']}"
    white, black = (me, them) if spec["color"] == "white" else (them, me)
    score = {"win": 1.0, "draw": 0.5, "loss": 0.0}.get(rec.get("result"))
    if score is None:
        pgn_result = "*"
    elif spec["color"] == "white":
        pgn_result = {1.0: "1-0", 0.5: "1/2-1/2", 0.0: "0-1"}[score]
    else:
        pgn_result = {1.0: "0-1", 0.5: "1/2-1/2", 0.0: "1-0"}[score]
    game.headers.update({"Event": "Moodfish test report", "Round": str(spec["index"]),
                         "White": white, "Black": black, "Result": pgn_result,
                         "Termination": str(rec.get("termination", ""))})
    return str(game)
