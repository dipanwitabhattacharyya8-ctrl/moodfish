"""tools/human_tempo.py (research 19): parsing, obvious-move flags and the correlation maths on made-up data."""

import random

from tools import human_tempo as ht


def _row(movetext, elo=1700):
    return {"Event": "Rated Rapid game", "Result": "1-0", "WhiteElo": elo, "BlackElo": elo + 50,
            "Termination": "Normal", "TimeControl": "600+0", "movetext": movetext}


GAME = ("1. e4 { [%clk 0:10:00] } 1... d5 { [%clk 0:10:00] } 2. exd5 { [%clk 0:09:55] } 2... Qxd5 { [%clk 0:09:55] } "
        "3. Nc3 { [%clk 0:09:50] } 3... Qa5 { [%clk 0:09:40] } 4. d4 { [%clk 0:09:45] } 4... Nf6 { [%clk 0:09:30] } "
        "5. Nf3 { [%clk 0:09:40] } 5... Bf5 { [%clk 0:09:20] } 6. Bc4 { [%clk 0:09:30] } 6... e6 { [%clk 0:09:10] } 1-0")


def test_parse_and_flags():
    sans, clocks = ht.parse_movetext(GAME)
    assert sans[:4] == ["e4", "d5", "exd5", "Qxd5"] and clocks[2] == 595.0
    g = ht.game_moves(_row(GAME))
    assert g and g["bands"] == {True: "1700", False: "1700"}
    plies = g["plies"]
    assert plies[3]["recapture"] and not plies[2]["recapture"]     # Qxd5 takes back on d5
    assert plies[3]["think"] == 5.0 and plies[3]["clock_before"] == 600.0
    assert plies[0]["think"] is None                                  # first move of each side has no think


def test_filters():
    assert ht.game_moves({**_row(GAME), "TimeControl": "300+0"}) is None
    assert ht.game_moves(_row(GAME, elo=1520)) is None                 # 1520 and 1570 are in no band (+-100)
    assert ht.band_of(2450, 2300) == "2500" and ht.band_of(2450, 2200) is None


def test_lag1_recovers_ar1():
    rng = random.Random(3)
    seqs = []
    for _ in range(400):
        x, seq = 0.0, []
        for own in range(11, 51):
            x = 0.5 * x + rng.gauss(0, 1)
            seq.append((own, x))
        seqs.append(seq)
    means = {b: 0.0 for b in range(len(ht.MOVE_BINS))}
    tot = [sum(c) for c in zip(*(ht.side_moments(s, means, 1, "binned") for s in seqs))]
    assert abs(ht.pearson(tot) - 0.5) < 0.05
