"""Seeding, replay and cross-game independence (Addendum A15, with note 2's encodings).

    master seed  : 32 bytes. Entropy mode draws them from the OS; fixed mode uses sha256(decimal string).
    game seed    : sha256(master || game_index as 8 bytes big-endian), first 16 bytes
    session seed : sha256(master || b"session" || session_index as 8 bytes big-endian), first 16 bytes
    stream seed  : HMAC-SHA256(game or session seed, stream name as UTF-8); each PRNG is seeded
                   from the first 16 bytes of that output, so no two streams share entropy.
"""

from __future__ import annotations

import hashlib
import hmac
import random
import secrets

# The game streams from A15, plus `mate` for F1's find roll and deliberate miss, `slip` for Q1's time-trouble slips, and
# Addendum S's `resign` (S1), `blind_spot` (S2) and `misclick` (S3).
# Each stream is seeded from its own name, so adding one leaves the others unchanged.
STREAMS = ("form", "blunder", "tilt", "book", "maia", "rejection", "timing", "consult", "mate", "slip",
           "resign", "blind_spot", "misclick")


def master_seed(option_value: int) -> tuple[bytes, str]:
    """UCI `Seed` 0 = entropy; any other N = fixed. Returns (master, mode)."""
    if option_value == 0:
        return secrets.token_bytes(32), "entropy"
    return hashlib.sha256(str(option_value).encode()).digest(), "fixed"


def game_seed(master: bytes, game_index: int) -> bytes:
    return hashlib.sha256(master + game_index.to_bytes(8, "big")).digest()[:16]


def session_seed(master: bytes, session_index: int) -> bytes:
    return hashlib.sha256(master + b"session" + session_index.to_bytes(8, "big")).digest()[:16]


def stream_rng(seed: bytes, name: str) -> random.Random:
    digest = hmac.new(seed, name.encode("utf-8"), hashlib.sha256).digest()
    return random.Random(int.from_bytes(digest[:16], "big"))


def game_streams(master: bytes, game_index: int) -> dict[str, random.Random]:
    seed = game_seed(master, game_index)
    return {name: stream_rng(seed, name) for name in STREAMS}
