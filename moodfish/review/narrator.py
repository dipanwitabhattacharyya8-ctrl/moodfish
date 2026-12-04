"""The review's narrator (K3 as changed by R9): slot-filling.

The model (Qwen3.5-9B in LM Studio by default, any OpenAI-compatible local server) writes the wording only, with
placeholders such as {move} and {better}. Code fills in every move, square, number, class and pattern. The fact
check runs on the model's text before filling: a placeholder it wasn't given, or any chess fact written outside
the placeholders (a move, a square, a digit or number word, a piece, a colour, a class or pattern word), fails it,
and the moment keeps the code's plain sentence.

R9: if more than 5% of narrations fail, the narrator switches itself off (the rate is only advisory below about
100 narrations). The counts are kept in a small JSON file so the rule holds across runs.
"""

from __future__ import annotations

import json
import re
import time
import urllib.error
import urllib.request
from pathlib import Path

from moodfish.review import patterns as pat

FAIL_LIMIT = 0.05
ADVISORY_BELOW = 100

SYSTEM = """You write short, friendly explanations for a chess game review, for someone who is not a chess expert.
You never write chess facts yourself. Every move, square, piece, number, percentage, colour, move class or pattern
must come from a placeholder in curly braces, copied exactly, for example {move} or {better}. Use only the
placeholders listed for the moment. Never write a move (like Nf3), a square (like e4), a digit, a number word, a
piece name (pawn, knight, bishop, rook, queen, king), White or Black, or the words inaccuracy, mistake, blunder,
fork, pin, skewer, hanging, check or mate: use the placeholders instead. Write one to three sentences of plain
English, no lists, no quotes, no headings. Reply with the explanation only."""

EXAMPLES = [
    ({"player": "", "move": "", "class_phrase": "", "before": "", "after": "", "better": "", "pattern_phrase": "",
      "find_phrase": ""},
     "{player} played {move}, {class_phrase}: it took the winning chances from {before} down to {after}, because it "
     "{pattern_phrase}. {better} was the move to find, and {find_phrase}."),
    ({"player": "", "move": "", "class_phrase": "", "drop": "", "better": "", "better_line": "", "reply_line": ""},
     "With {move}, {player} let slip {drop} points of winning chances, which makes it {class_phrase}. After it, the "
     "game could go {reply_line}, while {better} keeps things under control, for example {better_line}."),
    ({"player": "", "move": "", "class_phrase": "", "pattern_phrase": "", "better": "", "clock": ""},
     "{move} was {class_phrase} by {player}: it {pattern_phrase}. Playing {better} instead was the safer path. "
     "{clock}"),
]

PLACEHOLDER = re.compile(r"\{([a-z_]+)\}")
FORBIDDEN = [
    ("move", re.compile(r"\b(?:[KQRBN][a-h]?[1-8]?x?[a-h][1-8]|[a-h]x[a-h][1-8]|[a-h][1-8]=?[QRBN]?|O-O(?:-O)?)\b")),
    ("square", re.compile(r"\b[a-h][1-8]\b", re.I)),
    ("number", re.compile(r"\d")),
    ("number word", re.compile(r"\b(?:zero|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|twenty|thirty|"
                               r"forty|fifty|sixty|seventy|eighty|ninety|hundred|half|quarter|percent)\b", re.I)),
    ("piece", re.compile(r"\b(?:pawns?|knights?|bishops?|rooks?|queens?|kings?|pieces?|exchange)\b", re.I)),
    ("colour", re.compile(r"\b(?:white|black)(?:'s)?\b", re.I)),
    ("class", re.compile(r"\b(?:inaccura\w*|mistakes?|blunder\w*|book)\b", re.I)),
    ("pattern", re.compile(r"\b(?:forks?|forked|forking|pins?|pinned|pinning|skewer\w*|hang\w*|en prise|mates?|mated|"
                           r"mating|checkmate\w*|checks?|stalemate\w*|castl\w*|promot\w*|captur\w*|sacrific\w*)\b", re.I)),
]


def fact_check(template: str, allowed: set[str]) -> str | None:
    """None if the template passes, else the reason it fails."""
    text = template.strip()
    if not text:
        return "empty"
    if len(text) > 700:
        return "too long"
    used = PLACEHOLDER.findall(text)
    unknown = [u for u in used if u not in allowed]
    if unknown:
        return f"placeholder not given: {unknown[0]}"
    if not used:
        return "no placeholders"
    bare = PLACEHOLDER.sub(" ", text)
    if "{" in bare or "}" in bare:
        return "broken placeholder"
    for kind, rx in FORBIDDEN:
        m = rx.search(bare)
        if m:
            return f"{kind} outside the placeholders: {m.group(0)!r}"
    return None


def fill(template: str, slots: dict[str, str]) -> str:
    out = PLACEHOLDER.sub(lambda m: slots[m.group(1)], template.strip())
    out = re.sub(r"\s+([.,;:])", r"\1", re.sub(r"\s{2,}", " ", out))
    return out[0].upper() + out[1:] if out else out


PATTERN_PHRASE = {
    "into_mate": lambda p: f"walks into a forced mate in {p['mate_in']}",
    "missed_mate": lambda p: f"misses a forced mate in {p['mate_in']} that starts with {p['best']}",
    "hanging": lambda p: f"leaves the {p['piece']} on {p['square']} hanging, so {p['reply']} takes it",
    "free_piece": lambda p: f"misses a free {p['piece']} on {p['square']}, which {p['best']} would have won",
    "fork_against": lambda p: f"allows the fork {p['move']}, hitting the {p['targets'][0]} and the {p['targets'][1]}",
    "fork_missed": lambda p: f"misses the fork {p['move']} against the {p['targets'][0]} and the {p['targets'][1]}",
    "pin_against": lambda p: f"allows {p['move']}, pinning the {p['targets'][0]} to the {p['targets'][1]}",
    "pin_missed": lambda p: f"misses {p['move']}, which pins the {p['targets'][0]} to the {p['targets'][1]}",
    "skewer_against": lambda p: f"allows {p['move']}, a skewer of the {p['targets'][0]} and the {p['targets'][1]}",
    "skewer_missed": lambda p: f"misses {p['move']}, a skewer of the {p['targets'][0]} and the {p['targets'][1]}",
}


def slots_for(m: dict) -> dict[str, str]:
    """Every fact the narrator may mention, already worded by code."""
    f = m["facts"]
    article = "an" if m["class"] == "inaccuracy" else "a"
    s = {"player": f["player"], "move": f["move_label"], "class_phrase": f"{article} {m['class']}",
         "before": f"{f['win_before']}%", "after": f"{f['win_after']}%", "drop": str(f["drop"])}
    if f.get("best") and f["best"] != f["san"]:
        s["better"] = f["best"]
        if f.get("best_line"):
            s["better_line"] = f["best_line"]
    if f.get("after_line"):
        s["reply_line"] = f["after_line"]
    if m.get("pattern"):
        s["pattern_phrase"] = PATTERN_PHRASE[m["pattern"]["name"]](m["pattern"])
    if m.get("find"):
        fd = m["find"]
        s["find_phrase"] = {"most": "most players at this level find a good move here",
                            "some": "some players at this level find a good move here",
                            "few": "few players at this level find a good move here"}[fd["band"]]
        s["find_pct"] = f"{fd['pct']}%"
    if m.get("clock_text"):
        s["clock"] = m["clock_text"]
    return s


def _describe(m: dict, s: dict[str, str]) -> str:
    """The facts in plain words for the prompt, each tagged with its placeholder."""
    lines = [f"{{player}} = the player ({s['player']})", f"{{move}} = the move played ({s['move']})",
             f"{{class_phrase}} = how bad it was ({s['class_phrase']})",
             f"{{before}} and {{after}} = the player's winning chances before and after ({s['before']} -> {s['after']})",
             f"{{drop}} = how many points of winning chances were lost ({s['drop']})"]
    if "better" in s:
        lines.append(f"{{better}} = the better move ({s['better']})")
    if "better_line" in s:
        lines.append(f"{{better_line}} = how the game could go after the better move ({s['better_line']})")
    if "reply_line" in s:
        lines.append(f"{{reply_line}} = how the game goes after the move played ({s['reply_line']})")
    if "pattern_phrase" in s:
        lines.append(f"{{pattern_phrase}} = what went wrong, to follow 'it' ({s['pattern_phrase']})")
    if "find_phrase" in s:
        lines.append(f"{{find_phrase}} = how often players at this level find a good move here ({s['find_phrase']}), "
                     f"{{find_pct}} = the same as a share ({s['find_pct']})")
    if "clock" in s:
        lines.append(f"{{clock}} = a full sentence about the clock ({s['clock']})")
    return "\n".join(lines)


class Narrator:
    def __init__(self, cfg: dict, stats_path: Path | None = None):
        self.url = cfg["url"]
        self.model = cfg["model"]
        self.timeout = cfg.get("timeout_s", 120)
        self.temperature = cfg.get("temperature", 0.4)
        self.stats_path = stats_path
        self.stats = {"attempts": 0, "failures": 0, "errors": 0}
        if stats_path and stats_path.exists():
            try:
                self.stats.update(json.loads(stats_path.read_text(encoding="utf-8")))
            except (OSError, ValueError):
                pass
        self.failures_log: list[dict] = []
        self.call_s: list[float] = []

    # -- the R9 switch ------------------------------------------------------------------------------------
    def fail_rate(self) -> float | None:
        a = self.stats["attempts"]
        return self.stats["failures"] / a if a else None

    def switched_off(self) -> str | None:
        rate = self.fail_rate()
        if rate is not None and self.stats["attempts"] >= ADVISORY_BELOW and rate > FAIL_LIMIT:
            return (f"switched off: {self.stats['failures']} of {self.stats['attempts']} narrations failed the fact check "
                    f"({100 * rate:.1f}%, limit 5%)")
        return None

    def _save(self):
        if self.stats_path:
            self.stats_path.parent.mkdir(parents=True, exist_ok=True)
            self.stats_path.write_text(json.dumps(self.stats), encoding="utf-8")

    # -- the model ----------------------------------------------------------------------------------------
    def _chat(self, messages: list[dict]) -> str:
        body = {"model": self.model, "messages": messages, "temperature": self.temperature, "max_tokens": 400,
                "stream": False, "chat_template_kwargs": {"enable_thinking": False}}
        req = urllib.request.Request(self.url, data=json.dumps(body).encode("utf-8"),
                                     headers={"Content-Type": "application/json"})
        t = time.perf_counter()
        with urllib.request.urlopen(req, timeout=self.timeout) as r:
            data = json.loads(r.read().decode("utf-8"))
        self.call_s.append(time.perf_counter() - t)
        text = data["choices"][0]["message"].get("content") or ""
        return re.sub(r"<think>.*?</think>", "", text, flags=re.S).strip()

    def messages_for(self, m: dict, s: dict[str, str]) -> list[dict]:
        msgs = [{"role": "system", "content": SYSTEM}]
        for ex_slots, ex_text in EXAMPLES:
            msgs.append({"role": "user", "content": "Placeholders you may use: " + ", ".join("{" + k + "}" for k in ex_slots)})
            msgs.append({"role": "assistant", "content": ex_text})
        msgs.append({"role": "user", "content": "The facts of this moment, with the placeholder for each:\n"
                     + _describe(m, s) + "\n\nPlaceholders you may use: " + ", ".join("{" + k + "}" for k in s)})
        return msgs

    def narrate_moment(self, m: dict) -> tuple[str | None, str | None, str | None]:
        """(filled narration or None, the model's template, the failure reason or None)."""
        s = slots_for(m)
        try:
            template = self._chat(self.messages_for(m, s))
        except (urllib.error.URLError, OSError, ValueError, KeyError) as e:
            self.stats["errors"] += 1
            return None, None, f"no answer from the narrator ({type(e).__name__})"
        self.stats["attempts"] += 1
        reason = fact_check(template, set(s))
        if reason:
            self.stats["failures"] += 1
            self.failures_log.append({"move": m["facts"]["move_label"], "template": template, "reason": reason})
            return None, template, reason
        return fill(template, s), template, None

    def narrate_review(self, rv: dict) -> None:
        off = self.switched_off()
        if off:
            rv["narrator"] = {"used": False, "reason": f"the narrator is {off}", "model": self.model}
            return
        done = failed = errors = 0
        for colour in ("white", "black"):
            for ply in rv["key_moments"][colour]:
                m = rv["moves"][ply]
                text, template, reason = self.narrate_moment(m)
                m["narrator_template"] = template
                m["narrator_fail"] = reason
                if text:
                    m["narration"] = text
                    done += 1
                elif template is None:
                    errors += 1
                else:
                    failed += 1
        self._save()
        rate = self.fail_rate()
        rv["narrator"] = {"used": done > 0, "model": self.model, "narrated": done, "failed_check": failed,
                          "errors": errors, "running_fail_rate": round(rate, 4) if rate is not None else None,
                          "running_attempts": self.stats["attempts"],
                          "advisory": self.stats["attempts"] < ADVISORY_BELOW,
                          "reason": None if done else ("no answer from the narrator" if errors else
                                                       "every narration failed the fact check")}
