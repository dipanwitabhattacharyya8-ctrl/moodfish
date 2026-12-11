"""[review.narrator] structured (Dec 11 queue, item 3; research 02 item 3): JSON-schema replies and a banned-word
check, off by default. Tested against a fake LM Studio server (OpenAI-compatible /v1/chat/completions)."""

from __future__ import annotations

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from moodfish.config import load_config
from moodfish.review import narrator as nar


class FakeLMStudio:
    """Answers each POST with the next scripted reply; keeps every request body. A reply is a string (the message
    content) or an int (that HTTP status, as LM Studio gives for a request it can't take)."""

    def __init__(self, replies):
        self.replies, self.requests = list(replies), []
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                outer.requests.append(body)
                reply = outer.replies.pop(0)
                if isinstance(reply, int):
                    data = json.dumps({"error": "response_format not supported"}).encode()
                    self.send_response(reply)
                else:
                    data = json.dumps({"choices": [{"message": {"role": "assistant", "content": reply}}]}).encode()
                    self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def log_message(self, *a):
                pass

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}/v1/chat/completions"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def close(self):
        self.server.shutdown()
        self.server.server_close()


@pytest.fixture
def lm():
    servers = []

    def make(replies):
        s = FakeLMStudio(replies)
        servers.append(s)
        return s
    yield make
    for s in servers:
        s.close()


def narrator(server, structured=True):
    cfg = dict(load_config(None)["review"]["narrator"], url=server.url, timeout_s=5)
    if structured is not None:
        cfg["structured"] = structured
    return nar.Narrator(cfg)


def moment(pattern=False):
    m = {"class": "mistake", "pattern": None, "find": None, "clock_text": None,
         "facts": {"player": "Visitor", "move_label": "13... Qf6", "san": "Qf6", "win_before": 20, "win_after": 4,
                   "drop": 16, "best": "Nxe5", "best_line": "", "after_line": ""}}
    if pattern:
        m["pattern"] = {"name": "hanging", "piece": "queen", "square": "f6", "reply": "Nxf6", "undefended": True}
    return m


def js(placeholders, text):
    return json.dumps({"placeholders": placeholders, "text": text})


GOOD = js(["player", "move", "class_phrase", "better"], "{player} played {move}, {class_phrase}. {better} was better.")


def test_off_by_default_and_requests_are_unchanged(lm):
    assert load_config(None)["review"]["narrator"]["structured"] is False
    server = lm(["{player} played {move}, {class_phrase}."])
    n = narrator(server, structured=None)
    text, _, reason = n.narrate_moment(moment())
    assert reason is None and text == "Visitor played 13... Qf6, a mistake."
    body = server.requests[0]
    assert "response_format" not in body
    assert body["messages"][0]["content"] == nar.SYSTEM
    assert "Not available" not in body["messages"][-1]["content"]


def test_structured_sends_a_schema_of_this_moments_placeholders(lm):
    server = lm([GOOD])
    n = narrator(server)
    text, template, reason = n.narrate_moment(moment())
    assert reason is None and text == "Visitor played 13... Qf6, a mistake. Nxe5 was better."
    assert template == "{player} played {move}, {class_phrase}. {better} was better."
    fmt = server.requests[0]["response_format"]
    assert fmt["type"] == "json_schema" and fmt["json_schema"]["strict"] is True
    schema = fmt["json_schema"]["schema"]
    assert schema["required"] == ["placeholders", "text"] and schema["additionalProperties"] is False
    assert schema["properties"]["placeholders"]["items"]["enum"] == sorted(nar.slots_for(moment()))


def test_structured_prompt_names_banned_words_and_unavailable_placeholders(lm):
    server = lm([GOOD])
    narrator(server).narrate_moment(moment())
    msgs = server.requests[0]["messages"]
    assert msgs[0]["content"].startswith(nar.SYSTEM) and "Banned words" in msgs[0]["content"]
    assert "inaccuracy, mistake, blunder" in msgs[0]["content"] and "Wrong:" in msgs[0]["content"]
    last = msgs[-1]["content"]
    assert "Not available for this moment, never use: " in last
    assert "{pattern_sentence}" in last.split("Not available")[1] and "{clock}" in last.split("Not available")[1]
    assert "{better}" not in last.split("Not available")[1]
    examples = [json.loads(m["content"]) for m in msgs[1:-1] if m["role"] == "assistant"]
    assert examples and all(set(e) == {"placeholders", "text"} for e in examples)
    assert all(set(e["placeholders"]) == set(nar.PLACEHOLDER.findall(e["text"])) for e in examples)


def test_given_placeholders_are_not_listed_as_unavailable(lm):
    server = lm([GOOD])
    narrator(server).narrate_moment(moment(pattern=True))
    unavailable = server.requests[0]["messages"][-1]["content"].split("Not available")[1]
    assert "{pattern_sentence}" not in unavailable


def test_a_banned_word_fails_first_and_the_retry_names_it(lm):
    server = lm([js(["player", "move"], "{player} made a blunder with {move}."), GOOD])
    n = narrator(server)
    m = moment()
    text, _, reason = n.narrate_moment(m)
    assert reason is None and text.startswith("Visitor played 13... Qf6")
    assert m["narrator_first_fail"] == "banned word: 'blunder'"
    retry = server.requests[1]["messages"]
    assert retry[-2] == {"role": "assistant", "content": js(["player", "move"], "{player} made a blunder with {move}.")}
    assert "banned word 'blunder'" in retry[-1]["content"] and "{class_phrase}" in retry[-1]["content"]
    assert retry[-1]["content"].endswith("Reply with the JSON only.")
    assert n.stats["first_try_failures"] == 1 and n.stats["retries_passed"] == 1 and n.stats["failures"] == 0


def test_a_reply_that_is_not_the_json_is_retried(lm):
    server = lm(["{player} played {move}, {class_phrase}.", GOOD])
    m = moment()
    text, _, reason = narrator(server).narrate_moment(m)
    assert reason is None and m["narrator_first_fail"] == "not structured"
    assert 'not the JSON asked for' in server.requests[1]["messages"][-1]["content"]


@pytest.mark.parametrize("reply", ['{"text": "{move}"}', '{"placeholders": [], "text": 3}', "[1, 2]", "{"])
def test_malformed_json_is_not_structured(reply):
    assert nar.parse_structured(reply) == (None, "not structured")


def test_fenced_json_is_accepted():
    assert nar.parse_structured("```json\n" + GOOD + "\n```")[0].startswith("{player} played")


def test_the_fact_check_still_runs_on_the_text(lm):
    server = lm([js(["move", "clock"], "{move} cost time. {clock}"), js(["move", "clock"], "{move} cost time. {clock}")])
    n = narrator(server)
    text, _, reason = n.narrate_moment(moment())
    assert text is None and reason == "placeholder not given: clock"
    assert n.stats["failures"] == 1


def test_banned_words_inside_placeholders_are_fine():
    assert nar.banned_check("{player} played {move}, {class_phrase}.") is None
    assert nar.banned_check("A Mistaken idea by {player}.") == "banned word: 'Mistaken'"


def test_a_server_that_refuses_the_schema_is_an_error_not_a_failure(lm):
    server = lm([400])
    n = narrator(server)
    text, template, reason = n.narrate_moment(moment())
    assert text is None and template is None and reason.startswith("no answer from the narrator")
    assert n.stats["errors"] == 1 and n.stats["failures"] == 0 and n.stats["attempts"] == 0


def test_a_whole_review_with_structured_replies(lm):
    server = lm([GOOD, GOOD])
    n = narrator(server)
    rv = {"key_moments": {"white": [0], "black": [1]}, "moves": [moment(), moment()]}
    n.narrate_review(rv)
    assert rv["narrator"]["narrated"] == 2 and rv["narrator"]["used"]
    assert all("response_format" in b for b in server.requests)
