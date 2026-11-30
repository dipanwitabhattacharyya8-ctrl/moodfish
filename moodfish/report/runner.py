"""Plays one test game (Moodfish vs Stockfish) and grades every Moodfish move.

`play_game` runs in a worker process. Each game gets its own Moodfish process
(so its dice are its own), its own opponent and its own judge. The judge is a
separate Stockfish that is never told anything about Moodfish's choices.
"""

from __future__ import annotations

import json
import subprocess
import sys
import time
from pathlib import Path

import chess
import chess.engine
import chess.pgn

from moodfish.config import app_dir
from moodfish.grader import find_stockfish

REPO = app_dir()
CAP = 1000  # centipawn cap, as in the brief (missing a mate = a 1000 cp loss at most)
PIECE_VALUE = {chess.PAWN: 1, chess.KNIGHT: 3, chess.BISHOP: 3, chess.ROOK: 5, chess.QUEEN: 9}


def _popen(cmd, timeout=60.0):
    kwargs = {}
    if sys.platform == "win32":
        kwargs["creationflags"] = subprocess.CREATE_NO_WINDOW
    return chess.engine.SimpleEngine.popen_uci(cmd, timeout=timeout, cwd=str(REPO), **kwargs)


def _cp(score: chess.engine.PovScore, color: chess.Color) -> int:
    return max(-CAP, min(CAP, score.pov(color).score(mate_score=100_000)))


def material(board: chess.Board, color: chess.Color) -> int:
    return sum(len(board.pieces(p, color)) * v for p, v in PIECE_VALUE.items())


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


def play_game(spec: dict) -> dict:
    """Play and grade one game. Never raises: problems go into the result's `errors`."""
    started = time.perf_counter()
    gid = spec["index"]
    our_color = chess.WHITE if spec["color"] == "white" else chess.BLACK
    out_dir = Path(spec["out_dir"])
    log_path = out_dir / "logs" / f"game{gid:03d}.jsonl"
    log_path.parent.mkdir(parents=True, exist_ok=True)
    log_path.unlink(missing_ok=True)

    rec: dict = {
        "index": gid, "color": spec["color"], "opp_elo": spec["opp_elo"], "seed": spec["seed"],
        "errors": [], "slow_moves": 0, "max_move_s": 0.0, "moves": [],
    }
    sf = find_stockfish(None)
    if sf is None:
        rec.update(result="error", termination="stockfish not found")
        rec["errors"].append("Stockfish not found")
        return rec

    me = opp = judge = None
    board = chess.Board()
    ours: list[tuple[int, str, chess.Move, str, int]] = []  # ply, fen, move, san, move number
    try:
        me = _popen([sys.executable, "-m", "moodfish"], timeout=60)
        me.configure({"ConfigFile": spec["config"], "Seed": spec["seed"], "LogFile": str(log_path)})
        opp = _popen(str(sf))
        opp.configure({"Threads": 1, "Hash": 32, "UCI_LimitStrength": True, "UCI_Elo": spec["opp_elo"]})
        game_token = f"game{gid}"
        limit_me = chess.engine.Limit(time=spec["movetime"])
        limit_opp = chess.engine.Limit(time=spec["opp_movetime"])
        while not board.is_game_over(claim_draw=True) and board.ply() < spec["max_plies"]:
            if board.turn == our_color:
                fen, number = board.fen(), board.fullmove_number
                t = time.perf_counter()
                try:
                    res = me.play(board, limit_me, game=game_token, info=chess.engine.INFO_ALL)
                except (chess.engine.EngineError, chess.engine.EngineTerminatedError, TimeoutError) as e:
                    rec["errors"].append(f"ply {board.ply()}: {type(e).__name__}: {e}")
                    rec["termination"] = "engine error"
                    break
                dt = time.perf_counter() - t
                rec["max_move_s"] = max(rec["max_move_s"], dt)
                note = res.info.get("string") or ""
                if "error" in note.lower() and note not in rec["errors"]:
                    rec["errors"].append(note)  # Moodfish's own "info string error: ..."
                if dt > spec["movetime"] * 3 + 1.0:
                    rec["slow_moves"] += 1
                move = res.move
                if move is None or move not in board.legal_moves:
                    rec["errors"].append(f"ply {board.ply()}: illegal or missing move {move}")
                    rec["termination"] = "illegal move"
                    break
                ours.append((board.ply(), fen, move, board.san(move), number))
                board.push(move)
            else:
                board.push(opp.play(board, limit_opp, game=game_token).move)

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

    try:
        if judge is not None:
            rec["moves"] = _grade_moves(rec, ours, our_color, judge, spec, log_path)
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


def _finish_result(rec, board, our_color, spec, judge) -> None:
    if rec.get("termination") in ("engine error", "illegal move"):
        rec["result"] = "error"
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


def _grade_moves(rec, ours, our_color, judge, spec, log_path) -> list[dict]:
    rows = _read_log(log_path)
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

        if board.legal_moves.count() == 1:
            best_cp = played_cp = 0
        else:
            best = judge.analyse(board, chess.engine.Limit(depth=depth))
            best_cp = _cp(best["score"], our_color)
            if best.get("pv") and best["pv"][0] == move:
                played_cp = best_cp
            else:
                one = judge.analyse(board, chess.engine.Limit(depth=depth), root_moves=[move])
                played_cp = _cp(one["score"], our_color)
        entry = {
            "ply": ply, "number": number, "san": san, "uci": move.uci(), "fen": fen,
            "best_cp": best_cp, "played_cp": played_cp, "loss": max(0, best_cp - played_cp),
            "kind": row.get("kind") if row else None,
            "phase": row.get("phase") if row else None,
            "tilt": row.get("tilt", 0.0) if row else 0.0,
            "elo": row.get("elo") if row else None,
            "window": row.get("window") if row else None,
            "budget": row.get("budget") if row else None,
            "form_elo": row.get("form_elo") if row else None,
        }
        if entry["kind"] == "blunder":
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


def _pgn(board: chess.Board, rec: dict, spec: dict) -> str:
    game = chess.pgn.Game.from_board(board)
    me, them = "Moodfish", f"Stockfish {spec['opp_elo']}"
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
