"""Reading big PGN files fast: split into games, read headers, check the moves (section 5.2).

Only games with a region player are replayed move by move (that is the slow part). Games are dropped
when they are shorter than 10 moves, are variants or start from a set-up position, or contain an
illegal move.
"""

from __future__ import annotations

import hashlib
import re
import zlib
from dataclasses import dataclass
from pathlib import Path
from typing import Iterator

import chess

MIN_PLIES = 20            # "Drop games shorter than 10 moves"
GAME_START = re.compile(rb"(?m)^\[Event \"")
HEADER = re.compile(r'\[(\w+) "(.*)"\]')
COMMENT = re.compile(r"\{[^}]*\}|;[^\n]*")
NAG = re.compile(r"\$\d+")
MOVE_NUMBER = re.compile(r"\d+\.(?:\.\.)?")
RESULTS = {"1-0", "0-1", "1/2-1/2", "*"}
SUFFIX = re.compile(r"[+#?!]+$")


@dataclass
class Header:
    tags: dict[str, str]
    movetext: str


def split_games(data: bytes) -> Iterator[bytes]:
    """Every game in a block of PGN text (a block that starts at a game start)."""
    starts = [m.start() for m in GAME_START.finditer(data)]
    for a, b in zip(starts, starts[1:] + [len(data)]):
        yield data[a:b]


def byte_ranges(size: int, task_bytes: int) -> list[tuple[int, int]]:
    return [(a, min(size, a + task_bytes)) for a in range(0, size, task_bytes)]


def first_game_start(f, start: int) -> int | None:
    """Offset of the first game that begins at or after `start`, or None."""
    if start <= 0:
        f.seek(0)
        window = f.read(1 << 20)
        m = GAME_START.search(window)
        return m.start() if m else None
    base = start - 1                  # include the byte before, so a game exactly at `start` is seen
    f.seek(base)
    window = b""
    search_from = 0
    while True:
        more = f.read(1 << 22)
        if not more:
            return None
        window += more
        while True:
            m = GAME_START.search(window, search_from)
            if m is None:
                search_from = max(0, len(window) - 16)
                break
            if base + m.start() >= start and (m.start() == 0 or window[m.start() - 1:m.start()] == b"\n"):
                return base + m.start()
            search_from = m.end()


def read_range(path: Path, start: int, end: int, block: int = 1 << 26) -> Iterator[bytes]:
    """Games that START inside [start, end) of a big PGN file. A game that begins before `end` is read
    to its finish even if that is past `end`; one that begins before `start` belongs to the previous range."""
    with open(path, "rb") as f:
        pos = first_game_start(f, start)
        if pos is None or pos >= end:
            return
        f.seek(pos)
        buf, offset, eof = b"", pos, False
        while True:
            if not eof:
                chunk = f.read(block)
                eof = not chunk
                buf += chunk
            starts = [m.start() for m in GAME_START.finditer(buf)]
            complete = len(starts) if eof else len(starts) - 1
            bounds = list(zip(starts, starts[1:] + [len(buf)]))
            for a, b in bounds[:max(complete, 0)]:
                if offset + a >= end:
                    return
                yield buf[a:b]
            if eof:
                return
            if starts:
                keep = starts[-1]
                offset += keep
                buf = buf[keep:]


def split_header(blob: bytes) -> Header:
    text = blob.decode("utf-8", "replace").replace("\r\n", "\n")
    head_end = text.find("\n\n")
    if head_end < 0:
        head, body = text, ""
    else:
        head, body = text[:head_end], text[head_end + 2:]
    tags = {m.group(1): m.group(2) for m in HEADER.finditer(head)}
    return Header(tags, body)


def clean_movetext(body: str) -> list[str]:
    """SAN tokens of the main line: comments, variations, NAGs, move numbers and the result removed."""
    text = COMMENT.sub(" ", body)
    prev = None
    while prev != text:               # nested variations
        prev = text
        text = re.sub(r"\([^()]*\)", " ", text)
    text = NAG.sub(" ", text)
    tokens = []
    for tok in text.split():
        if tok in RESULTS:
            continue
        tok = MOVE_NUMBER.sub("", tok)
        if not tok or tok in RESULTS:
            continue
        tokens.append(SUFFIX.sub("", tok))
    return tokens


TOKEN = re.compile(r"\{[^}]*\}|;[^\n]*|\(|\)|[^\s{}();]+")
CLOCK = re.compile(r"\[%clk\s+(\d+):(\d+):(\d+(?:\.\d+)?)\]")


def move_clocks(body: str) -> list[float | None]:
    """The `[%clk h:mm:ss]` time (seconds left after the move) for each main-line move, in the same order as
    clean_movetext's tokens; None where a move has no clock comment. Comments inside variations are ignored."""
    out: list[float | None] = []
    depth = 0
    for tok in TOKEN.findall(body):
        if tok == "(":
            depth += 1
        elif tok == ")":
            depth = max(0, depth - 1)
        elif depth:
            continue
        elif tok[0] in "{;":
            m = CLOCK.search(tok)
            if m and out and out[-1] is None:
                out[-1] = int(m.group(1)) * 3600 + int(m.group(2)) * 60 + float(m.group(3))
        else:
            tok = NAG.sub("", tok)
            if not tok or tok in RESULTS:
                continue
            tok = MOVE_NUMBER.sub("", tok)
            if tok and tok not in RESULTS:
                out.append(None)
    return out


def replay(tokens: list[str]) -> list[str] | None:
    """UCI moves of a legal game from the standard start, or None if a move is illegal."""
    board = chess.Board()
    out = []
    try:
        for tok in tokens:
            if tok in ("--", "Z0", "0000"):
                return None
            move = board.push_san(tok)
            out.append(move.uci())
    except (ValueError, AssertionError):
        return None
    return out


def standard_game(tags: dict[str, str]) -> bool:
    variant = tags.get("Variant", "").lower()
    if variant and variant not in ("standard", "chess", "normal"):
        return False
    if tags.get("SetUp") == "1" or "FEN" in tags:
        return False
    return True


def int_or_none(value: str | None) -> int | None:
    try:
        v = int(value or "")
        return v if v > 0 else None
    except ValueError:
        return None


def clean_date(value: str | None) -> str:
    m = re.match(r"(\d{4})\.(\d{2}|\?\?)\.(\d{2}|\?\?)", value or "")
    return f"{m.group(1)}.{m.group(2)}.{m.group(3)}" if m else ""


def game_key(white_key: str, black_key: str, date: str, moves: str) -> str:
    """The duplicate key: same players, year and moves (sources disagree about month and day)."""
    h = hashlib.md5(f"{white_key}|{black_key}|{date[:4]}|{moves}".encode()).hexdigest()
    return h[:16]


def sample_bucket(white: str, black: str, date: str, round_: str, buckets: int) -> int:
    """A stable pseudo-random bucket for taking a fixed share of games as the baseline sample."""
    return zlib.crc32(f"{white}|{black}|{date}|{round_}".encode("utf-8", "replace")) % buckets
