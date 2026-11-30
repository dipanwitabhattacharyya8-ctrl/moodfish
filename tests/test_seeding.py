"""Addendum A15 seeding, with the encodings pinned in A note 2 so replays match."""

from __future__ import annotations

import hashlib
import hmac
import random

from moodfish import seeding


def test_fixed_mode_hashes_the_decimal_string():
    master, mode = seeding.master_seed(12345)
    assert mode == "fixed" and master == hashlib.sha256(b"12345").digest() and len(master) == 32


def test_zero_means_entropy_and_differs_every_time():
    a, mode_a = seeding.master_seed(0)
    b, _ = seeding.master_seed(0)
    assert mode_a == "entropy" and len(a) == 32 and a != b


def test_derivations_match_the_documented_encodings():
    master = hashlib.sha256(b"7").digest()
    g = seeding.game_seed(master, 3)
    assert g == hashlib.sha256(master + (3).to_bytes(8, "big")).digest()[:16]
    s = seeding.session_seed(master, 2)
    assert s == hashlib.sha256(master + b"session" + (2).to_bytes(8, "big")).digest()[:16]
    expected = int.from_bytes(hmac.new(g, b"blunder", hashlib.sha256).digest()[:16], "big")
    assert seeding.stream_rng(g, "blunder").random() == random.Random(expected).random()


def test_streams_are_reproducible_distinct_and_independent():
    master = seeding.master_seed(99)[0]
    one, two = seeding.game_streams(master, 1), seeding.game_streams(master, 1)
    assert set(one) == set(seeding.STREAMS)
    first = {name: rng.random() for name, rng in one.items()}
    # Draining one stream must not move any other: that is the point of separate streams.
    for _ in range(100):
        two["book"].random()
    rest = {name: rng.random() for name, rng in two.items() if name != "book"}
    assert rest == {name: value for name, value in first.items() if name != "book"}
    assert len(set(first.values())) == len(first)
    assert seeding.game_streams(master, 2)["blunder"].random() != first["blunder"]
