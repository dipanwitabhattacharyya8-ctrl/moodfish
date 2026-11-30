"""The Maia sidecar: Maia-3 move probabilities over JSON lines (BUILD_BRIEF section 3).

Runs in the Maia Python environment (PyTorch and maia3), not the engine's:

    python -I maia_sidecar.py --checkpoint models/maia3-5m.pt --model maia3-5m

It imports nothing from Moodfish. Protocol, one JSON object per line:

    out  {"event": "ready", "model": ..., "load_ms": ...}
    in   {"id": 1, "fen": <position some moves ago>, "moves": [...], "self_elo": 1600, "oppo_elo": 1600}
    out  {"id": 1, "probs": {"e2e4": 0.31, ...}, "ms": 12.5}     every legal move
    out  {"id": 1, "error": "..."}
    in   {"quit": true}           (end of input also ends it)
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from collections import deque


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Maia-3 move probabilities over JSON lines.")
    ap.add_argument("--checkpoint", required=True, help="local .pt file; nothing is ever downloaded here")
    ap.add_argument("--model", default="maia3-5m", help="built-in architecture the checkpoint belongs to")
    ap.add_argument("--device", default="cpu")
    ap.add_argument("--threads", type=int, default=1)
    args = ap.parse_args(argv)

    out = sys.stdout
    sys.stdout = sys.stderr  # whatever a library prints must not corrupt the protocol

    def send(message: dict) -> None:
        out.write(json.dumps(message) + "\n")
        out.flush()

    started = time.perf_counter()
    try:
        import chess
        import torch

        torch.set_num_threads(max(1, args.threads))
        torch.set_num_interop_threads(1)
        from maia3.dataset import get_historical_tokens, get_legal_moves_mask, tokenize_board
        from maia3.uci import load_model, parse_args
        from maia3.utils import get_all_possible_moves, mirror_move

        cfg = parse_args(["--model", args.model, "--checkpoint-path", args.checkpoint,
                          "--device", args.device, "--no-use-amp"])
        model = load_model(cfg)  # loads tensors only (weights_only), never arbitrary pickles
        vocabulary = get_all_possible_moves()
        index = {m: i for i, m in enumerate(vocabulary)}
    except BaseException as e:  # includes a missing package or file
        send({"event": "error", "error": f"{type(e).__name__}: {e}"})
        return 1

    @torch.no_grad()
    def probabilities(request: dict) -> dict:
        board = chess.Board(request["fen"])
        history = deque([tokenize_board(board)], maxlen=cfg.history)
        for uci in request.get("moves", []):
            board.push_uci(uci)
            history.append(tokenize_board(board))
        legal = list(board.legal_moves)
        if not legal:
            return {}
        tokens = get_historical_tokens(history, cfg, base=0.0, inc=0.0, clk_left_before=0.0, clk_ponder=0.0)
        elo_self = torch.tensor([int(request["self_elo"])], dtype=torch.long, device=cfg.device)
        elo_oppo = torch.tensor([int(request["oppo_elo"])], dtype=torch.long, device=cfg.device)
        logits = model(tokens.unsqueeze(0).to(cfg.device), elo_self, elo_oppo)[0][0].float()
        mask = get_legal_moves_mask(board, index).to(cfg.device)
        probs = torch.softmax(logits.masked_fill(~mask, float("-inf")), dim=-1)
        result = {}
        for move in legal:
            # The model sees every position from the side to move, so Black's moves are mirrored.
            key = move.uci() if board.turn == chess.WHITE else mirror_move(move.uci())
            result[move.uci()] = float(probs[index[key]]) if key in index else 0.0
        return result

    try:
        probabilities({"fen": chess.STARTING_FEN, "self_elo": 1500, "oppo_elo": 1500})  # warm up
    except Exception as e:
        send({"event": "error", "error": f"first position failed: {type(e).__name__}: {e}"})
        return 1
    send({"event": "ready", "model": args.model, "device": args.device, "threads": args.threads,
          "torch": torch.__version__, "load_ms": round((time.perf_counter() - started) * 1000)})

    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        request = None
        try:
            request = json.loads(line)
            if request.get("quit"):
                break
            t = time.perf_counter()
            probs = probabilities(request)
            send({"id": request.get("id"), "probs": probs, "ms": round((time.perf_counter() - t) * 1000, 2)})
        except Exception as e:
            send({"id": request.get("id") if isinstance(request, dict) else None, "error": f"{type(e).__name__}: {e}"})
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
