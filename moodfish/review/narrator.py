"""The review's narrator (K3 as changed by R9): slot-filling.

The model (Qwen3.5-9B in LM Studio by default, any OpenAI-compatible local server) writes the wording only, with
placeholders such as {move} and {better}. Code fills in every move, square, number, class and pattern. The fact
check runs on the model's text before filling: a placeholder it wasn't given, or any chess fact written outside
the placeholders (a move, a square, a digit or number word, a piece, a colour, a class or pattern word), fails it.
U3: a failed narration is retried once, telling the model exactly what failed and which placeholders it may use;
if the retry fails too, the moment keeps the code's plain sentence.

R9: if more than 5% of narrations fail (U3: fail twice), the narrator switches itself off (the rate is only advisory
below about 100 narrations). The counts are kept in a small JSON file so the rule holds across runs.
"""

from __future__ import annotations

import http.client
import json
import re
import time
import urllib.error
import urllib.request
from pathlib import Path


# What a narrator call can fail with: no server, a cut-off or malformed reply, or an answer without a message.
CALL_ERRORS = (urllib.error.URLError, http.client.HTTPException, OSError, ValueError, KeyError, IndexError, TypeError)

FAIL_LIMIT = 0.05
ADVISORY_BELOW = 100
COUNT_RULE = "U3"   # failures count only when the retry fails too; counts kept under an older rule start again

SYSTEM = """You write short, friendly explanations for a chess game review, for someone who is not a chess expert.
You never write chess facts yourself. Every move, square, piece, number, percentage, colour, move class or pattern
must come from a placeholder in curly braces, copied exactly, for example {move} or {better}. Use only the
placeholders listed for the moment. Never write a move (like Nf3), a square (like e4), a digit, a number word, a
piece name (pawn, knight, bishop, rook, queen, king), White or Black, or the words inaccuracy, mistake, blunder,
fork, pin, skewer, hanging, check or mate: use the placeholders instead. Never make a chess claim of your own
either: don't use words such as threat, attack, defend, kingside, queenside, centre, material, diagonal, file, rank,
square, development, tempo, initiative, trade, endgame or opening. Write one to three sentences of plain
English, no lists, no quotes, no headings. Placeholders whose names end in _sentence, and {clock}, are complete
sentences: put each one on its own between your sentences, never inside a sentence of yours. Reply with the
explanation only."""

EXAMPLES = [
    ({"player": "", "move": "", "class_phrase": "", "before": "", "after": "", "better": "", "pattern_sentence": "",
      "find_sentence": ""},
     "{player} played {move}, {class_phrase}: it took the winning chances from {before} down to {after}. "
     "{pattern_sentence} {better} was the move to find. {find_sentence}"),
    ({"player": "", "move": "", "class_phrase": "", "drop": "", "better": "", "better_line": "", "reply_line": ""},
     "With {move}, {player} let slip {drop} points of winning chances, which makes it {class_phrase}. After it, the "
     "game could go {reply_line}, while {better} keeps things under control, for example {better_line}."),
    ({"player": "", "move": "", "class_phrase": "", "pattern_sentence": "", "better": "", "find_pct": "", "clock": ""},
     "{move} was {class_phrase} by {player}. {pattern_sentence} Playing {better} instead was the safer path, and "
     "players at this level find a good move here {find_pct} of the time. {clock}"),
]

PLACEHOLDER = re.compile(r"\{([a-z_]+)\}")
FORBIDDEN = [
    ("move", re.compile(r"\b(?:[KQRBN][a-h]?[1-8]?x?[a-h][1-8]|[a-h]x[a-h][1-8]|[a-h][1-8]=?[QRBN]?|O-O(?:-O)?)\b")),
    ("square", re.compile(r"\b[a-h][1-8]\b", re.I)),
    ("number", re.compile(r"\d")),
    ("number word", re.compile(r"\b(?:zero|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|twenty|thirty|"
                               r"forty|fifty|sixty|seventy|eighty|ninety|hundred|half|quarter|percent)\b", re.I)),
    ("piece", re.compile(r"\b(?:pawns?|knights?|bishops?|rooks?|queens?|kings?|pieces?|exchange)\b", re.I)),
    ("colour", re.compile(r"\b(?:white|black)(?:'s)?\b", re.I)),
    ("class", re.compile(r"\b(?:inaccura\w*|mistakes?|blunder\w*|book)\b", re.I)),
    # T3: chess claims the model may not make on its own.
    ("claim", re.compile(r"\b(?:threat\w*|threaten\w*|attack\w*|defen[cds]\w*|kingside|queenside|king-side|queen-side|"
                         r"cent(?:re|er|ral)\w*|material|diagonals?|files?|ranks?|squares?|develop\w*|tempo\w*|"
                         r"initiative|trad(?:e|es|ed|ing)|endgames?|end-game|openings?)\b", re.I)),
    ("pattern", re.compile(r"\b(?:forks?|forked|forking|pins?|pinned|pinning|skewer\w*|hang\w*|en prise|mates?|mated|"
                           r"mating|checkmate\w*|checks?|stalemate\w*|castl\w*|promot\w*|captur\w*|sacrific\w*)\b", re.I)),
]


# Research 02, item 3 (Dec 11): structured output and a banned-word list, behind [review.narrator] structured.
# Every placeholder the code can give; a moment gets a subset (slots_for), and the rest are named as unavailable.
ALL_PLACEHOLDERS = ("player", "move", "class_phrase", "before", "after", "drop", "better", "better_line", "reply_line",
                    "pattern_sentence", "find_sentence", "find_pct", "clock")
# The words behind most first-try failures (Addendum U: class words); named in the prompt and checked first.
BANNED_WORDS = ("inaccuracy", "inaccuracies", "inaccurate", "mistake", "mistakes", "mistaken", "blunder", "blunders",
                "blundered", "blundering")
BANNED = re.compile(r"\b(" + "|".join(BANNED_WORDS) + r")\b", re.I)
STRUCTURED_NOTE = (
    'Reply with JSON only, with two fields: "placeholders", the placeholders your text uses (names only, chosen from '
    'those listed for the moment), and "text", the explanation with each placeholder in curly braces. Banned words, '
    "never write them yourself, in any form: inaccuracy, mistake, blunder. The placeholder {class_phrase} already says "
    "how bad the move was. "
    'Wrong: {"placeholders": ["player", "move"], "text": "{player} made a blunder with {move}."} '
    'Right: {"placeholders": ["player", "move", "class_phrase"], "text": "{player} played {move}, {class_phrase}."}')


def response_format(allowed) -> dict:
    """The JSON schema sent as the OpenAI-style `response_format` (LM Studio supports json_schema)."""
    return {"type": "json_schema", "json_schema": {"name": "narration", "strict": True, "schema": {
        "type": "object", "additionalProperties": False, "required": ["placeholders", "text"],
        "properties": {"placeholders": {"type": "array", "items": {"type": "string", "enum": sorted(allowed)}},
                       "text": {"type": "string"}}}}}


def parse_structured(content: str) -> tuple[str | None, str | None]:
    """(the text, None) from a structured reply, or (None, the reason it isn't one)."""
    raw = content.strip()
    if raw.startswith("```"):   # some models fence JSON even when asked not to
        raw = re.sub(r"^```(?:json)?\s*|\s*```$", "", raw)
    try:
        data = json.loads(raw)
    except ValueError:
        return None, "not structured"
    if not isinstance(data, dict) or not isinstance(data.get("text"), str) or not isinstance(data.get("placeholders"), list):
        return None, "not structured"
    return data["text"], None


def banned_check(template: str) -> str | None:
    """A banned word written outside the placeholders, or None."""
    m = BANNED.search(PLACEHOLDER.sub(" ", template))
    return f"banned word: {m.group(0)!r}" if m else None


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
    # T3: "no one" isn't a number; U3: nor is the plain word "one" ("this one", "one of the ..."), so it isn't listed
    for kind, rx in FORBIDDEN:
        m = rx.search(bare)
        if m:
            return f"{kind} outside the placeholders: {m.group(0)!r}"
    return None


def fill(template: str, slots: dict[str, str]) -> str:
    out = PLACEHOLDER.sub(lambda m: slots[m.group(1)], template.strip())
    out = re.sub(r"\s+([.,;:])", r"\1", re.sub(r"\s{2,}", " ", out))
    out = out.replace("%%", "%")                                  # the model often writes "{find_pct}%"
    out = re.sub(r"(?<=[A-Za-z)])\.\.(?!\.)", ".", out)           # "{pattern_sentence}." (not "8... Qxc6")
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
        phrase = PATTERN_PHRASE[m["pattern"]["name"]](m["pattern"])
        s["pattern_sentence"] = f"It {phrase}."
    if m.get("find"):
        fd = m["find"]
        s["find_sentence"] = {"most": "Most players at this level find a good move here.",
                              "some": "Some players at this level find a good move here.",
                              "few": "Few players at this level find a good move here."}[fd["band"]]
        s["find_pct"] = f"{fd['pct']}%"
    if m.get("clock_text"):
        s["clock"] = m["clock_text"]
    return s


SEVERITY = {"inaccuracy": "a small slip", "mistake": "a costly error", "blunder": "a very costly error"}
def _describe(m: dict, s: dict[str, str]) -> str:
    """What each placeholder means, in plain words with no chess facts in them: the model sees no move, square,
    number or class word it could copy (the facts reach the reader only through the placeholders)."""
    lines = ["{player} = the player's name", "{move} = the move played",
             f"{{class_phrase}} = how bad it was, with its article (here: {SEVERITY[m['class']]})",
             "{before} and {after} = the player's winning chances before and after the move",
             "{drop} = how many points of winning chances were lost"]
    if "better" in s:
        lines.append("{better} = the better move")
    if "better_line" in s:
        lines.append("{better_line} = how the game could go after the better move")
    if "reply_line" in s:
        lines.append("{reply_line} = how the game goes after the move played")
    if "pattern_sentence" in s:
        lines.append("{pattern_sentence} = a complete sentence saying what went wrong")
    if "find_sentence" in s:
        lines.append("{find_sentence} = a complete sentence saying how many players at this level find a good move here; "
                     "{find_pct} = how often players at this level play a good move here, already with its per cent sign")
    if "clock" in s:
        lines.append("{clock} = a complete sentence about the clock")
    return "\n".join(lines)


def retry_prompt(reason: str, s: dict[str, str], structured: bool = False) -> str:
    """U3: what failed, in the model's terms, and the placeholders it may use."""
    allowed = ", ".join("{" + k + "}" for k in s)
    if reason.startswith("placeholder not given: "):
        name = reason.split(": ", 1)[1]
        what = f"you used the placeholder {{{name}}}, which you were not given for this moment"
    elif " outside the placeholders: " in reason:
        kind, word = reason.split(" outside the placeholders: ", 1)
        what = (f"you wrote {word} yourself (a {kind} word). Chess facts and claims may only come from the "
                f"placeholders, so leave it out or use a placeholder instead")
    elif reason.startswith("banned word: "):
        word = reason.split(": ", 1)[1]
        what = f"you wrote the banned word {word} yourself. Use {{class_phrase}} to say how bad the move was"
    else:
        what = {"not structured": 'your answer was not the JSON asked for, with "placeholders" and "text"',
                "empty": "your answer was empty", "too long": "your answer was too long (keep it to three sentences)",
                "no placeholders": "you used no placeholders",
                "broken placeholder": "a placeholder was broken (each one is a name in curly braces, copied exactly)",
                }.get(reason, reason)
    return (f"That failed the fact check: {what}. Write it again. Use only these placeholders: {allowed}. "
            + ('Reply with the JSON only.' if structured else "Reply with the explanation only."))


class Narrator:
    def __init__(self, cfg: dict, stats_path: Path | None = None):
        self.url = cfg["url"]
        self.model = cfg["model"]
        self.timeout = cfg.get("timeout_s", 120)
        self.temperature = cfg.get("temperature", 0.4)
        self.api_key = str(cfg.get("api_key") or "").strip()
        self.structured = bool(cfg.get("structured", False))   # research 02 item 3; off = as before
        self.stats_path = stats_path
        self.stats = {"rule": COUNT_RULE, "attempts": 0, "failures": 0, "first_try_failures": 0, "retries_passed": 0,
                      "errors": 0}
        if stats_path and stats_path.exists():
            try:
                old = json.loads(stats_path.read_text(encoding="utf-8"))
                if old.get("rule") == COUNT_RULE:
                    self.stats.update(old)
                else:   # counted under the old rule (every first-try failure): start again, keep them for the record
                    self.stats["before_" + COUNT_RULE] = {k: v for k, v in old.items() if not k.startswith("before_")}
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
            try:
                self.stats_path.parent.mkdir(parents=True, exist_ok=True)
                self.stats_path.write_text(json.dumps(self.stats), encoding="utf-8")
            except OSError:
                pass   # the counts are advisory; a review is never lost over them

    # -- the model ----------------------------------------------------------------------------------------
    def _chat(self, messages: list[dict], fmt: dict | None = None) -> str:
        body = {"model": self.model, "messages": messages, "temperature": self.temperature, "max_tokens": 400,
                "stream": False, "reasoning_effort": "none",   # LM Studio: no thinking (Qwen3.5 thinks by default)
                "chat_template_kwargs": {"enable_thinking": False}}
        if fmt is not None:
            body["response_format"] = fmt
        headers = {"Content-Type": "application/json"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        req = urllib.request.Request(self.url, data=json.dumps(body).encode("utf-8"), headers=headers)
        t = time.perf_counter()
        with urllib.request.urlopen(req, timeout=self.timeout) as r:
            data = json.loads(r.read().decode("utf-8"))
        self.call_s.append(time.perf_counter() - t)
        text = data["choices"][0]["message"].get("content") or ""
        return re.sub(r"<think>.*?</think>", "", text, flags=re.S).strip()

    def messages_for(self, m: dict, s: dict[str, str]) -> list[dict]:
        st = self.structured
        msgs = [{"role": "system", "content": SYSTEM + ("\n\n" + STRUCTURED_NOTE if st else "")}]
        for ex_slots, ex_text in EXAMPLES:
            msgs.append({"role": "user", "content": "Placeholders you may use: " + ", ".join("{" + k + "}" for k in ex_slots)})
            reply = (json.dumps({"placeholders": list(dict.fromkeys(PLACEHOLDER.findall(ex_text))), "text": ex_text})
                     if st else ex_text)
            msgs.append({"role": "assistant", "content": reply})
        user = ("The facts of this moment, with the placeholder for each:\n" + _describe(m, s)
                + "\n\nPlaceholders you may use: " + ", ".join("{" + k + "}" for k in s))
        if st:
            missing = [k for k in ALL_PLACEHOLDERS if k not in s]
            if missing:
                user += "\nNot available for this moment, never use: " + ", ".join("{" + k + "}" for k in missing)
        msgs.append({"role": "user", "content": user})
        return msgs

    def _ask(self, msgs: list[dict], s: dict[str, str]) -> tuple[str, str, str | None]:
        """(the raw reply, the template to fill, the failure reason or None). Structured: the JSON's text, checked
        for banned words before the fact check."""
        raw = self._chat(msgs, response_format(s)) if self.structured else self._chat(msgs)
        if not self.structured:
            return raw, raw, fact_check(raw, set(s))
        text, reason = parse_structured(raw)
        if reason:
            return raw, raw, reason
        return raw, text, banned_check(text) or fact_check(text, set(s))

    def narrate_moment(self, m: dict) -> tuple[str | None, str | None, str | None]:
        """(filled narration or None, the model's template, the failure reason or None). U3: a failed first try is
        retried once with the exact failure; `m["narrator_first_fail"]` keeps the first try's reason."""
        s = slots_for(m)
        msgs = self.messages_for(m, s)
        m["narrator_first_fail"] = m["narrator_first_template"] = None
        try:
            raw, template, reason = self._ask(msgs, s)
        except CALL_ERRORS as e:
            self.stats["errors"] += 1
            return None, None, f"no answer from the narrator ({type(e).__name__})"
        if reason:
            self.stats["first_try_failures"] += 1
            m["narrator_first_fail"], m["narrator_first_template"] = reason, template
            retry = msgs + [{"role": "assistant", "content": raw},
                            {"role": "user", "content": retry_prompt(reason, s, self.structured)}]
            try:
                raw, template, reason = self._ask(retry, s)
            except CALL_ERRORS as e:   # R47: a server error, not a failed fact check, so not toward the switch-off
                self.stats["errors"] += 1
                return None, None, f"no answer to the retry ({type(e).__name__})"
            if not reason:
                self.stats["retries_passed"] += 1
        self.stats["attempts"] += 1   # counted once the outcome is known
        if reason:
            self.stats["failures"] += 1
            self.failures_log.append({"move": m["facts"]["move_label"], "template": template, "reason": reason,
                                      "first_reason": m["narrator_first_fail"]})
            return None, template or m["narrator_first_template"], reason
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
