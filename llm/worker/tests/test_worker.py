"""글로스 워커를 확인한다 (진짜 LLM 호출 없음). 평가 100문장은 예시로 쓰지 않는다."""

import json
from contextlib import contextmanager
from http.client import HTTPConnection
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread
from time import monotonic, sleep

import pytest
import uvicorn

from llm.prompt_poc.compare_prompts import MODEL, PROMPTS
from llm.worker.app import create_app
from llm.worker.claude import claude_from_env
from llm.worker.service import GlossWorker, TemporaryError, TextClean, Translation

EXAMPLES = Path(__file__).resolve().parents[3] / "shared" / "schemas" / "examples"


def text_clean(**payload):
    return {
        "msg_id": "3e9b9d85-4c7a-4f6c-9daa-8a5f2b6c4d04",
        "source": "server",
        "created_at": "2027-01-01T09:00:01Z",
        "trace_id": "song-1-line-2",
        "payload": {"text": "Test line.", "start_ms": 12400, "end_ms": 15800} | payload,
    }


def handle(message, **options):
    return GlossWorker(**options).handle(json.dumps(message).encode())


def answer(*signs):
    signs = [{"gloss": gloss, "type": kind} for gloss, kind in signs]
    return json.dumps({"signs": signs, "sentence_type": "statement"})


GOOD = answer(("BOY", "word"), ("HAPPY", "word"))
BAD = answer(("BOY", "word"), ("RABBIT", "word"))


class Script:
    """정해 둔 답을 차례로 준다. 예외를 넣으면 그 예외를 낸다. 마지막 것은 되풀이한다."""

    def __init__(self, *steps, clock=None, takes=0):
        self.steps, self.clock, self.takes = steps, clock, takes
        self.calls = []

    def __call__(self, text, rejected, seconds):
        self.calls.append(([(r.answer, r.reason) for r in rejected], seconds))
        if self.clock:
            self.clock.now += self.takes
        step = self.steps[min(len(self.calls), len(self.steps)) - 1]
        if isinstance(step, Exception):
            raise step
        return step


class Clock:
    """기다리지 않고 시간만 흐르게 한다."""

    now = 0.0

    def __init__(self):
        self.waits = []

    def sleep(self, seconds):
        self.waits.append(seconds)
        self.now += seconds


@pytest.fixture(autouse=True)
def clock(monkeypatch):
    clock = Clock()
    monkeypatch.setattr("llm.worker.service.monotonic", lambda: clock.now)
    monkeypatch.setattr("llm.worker.service.sleep", clock.sleep)
    return clock


def test_answer_keeps_trace_id_and_times():
    outcome = handle(text_clean())
    assert outcome.ok
    message = outcome.message
    assert message.keys() == {"msg_id", "source", "created_at", "trace_id", "payload"}
    assert (message["source"], message["trace_id"]) == ("llm", "song-1-line-2")
    assert message["msg_id"] != text_clean()["msg_id"]
    assert message["payload"] == {
        "signs": [{"gloss": g, "type": "word"} for g in ("SHINE", "SMALL", "STAR")],
        "sentence_type": "statement",
        "start_ms": 12400,
        "end_ms": 15800,
    }


def test_shared_text_example_is_accepted():
    raw = (EXAMPLES / "valid" / "text.clean.text.json").read_bytes()
    assert GlossWorker().handle(raw).ok


def test_book_text_with_page_is_accepted():
    page = {"book_id": "b-1", "page_no": 1, "region_no": 1}
    assert handle(text_clean(start_ms=0, end_ms=0, page=page)).ok


@pytest.mark.parametrize("path", sorted((EXAMPLES / "valid").glob("sign.gloss*.json")))
def test_our_rules_accept_shared_gloss_examples(path):
    payload = json.loads(path.read_text(encoding="utf-8"))["payload"]
    Translation(signs=payload["signs"], sentence_type=payload["sentence_type"])


@pytest.mark.parametrize(
    "name", ["bad_sentence_type", "fingerspell_hyphen", "lowercase_gloss"]
)
def test_our_rules_reject_shared_bad_gloss_examples(name):
    path = EXAMPLES / "invalid" / f"sign.gloss.{name}.json"
    payload = json.loads(path.read_text(encoding="utf-8"))["payload"]
    with pytest.raises(ValueError):
        Translation(signs=payload["signs"], sentence_type=payload["sentence_type"])


@pytest.mark.parametrize(
    ("change", "word"),
    [
        ({"text": "  "}, "text"),
        ({"start_ms": 9, "end_ms": 5}, "start_ms > end_ms"),
        ({"start_ms": -1}, "start_ms"),
        ({"end_ms": "15800"}, "end_ms"),
        ({"extra": 1}, "extra"),
    ],
)
def test_bad_payload_is_rejected_with_reason(change, word):
    outcome = handle(text_clean(**change))
    assert not outcome.ok and outcome.error_type == "schema_validation"
    failure = outcome.message["payload"]
    assert word in failure["reason"]
    assert outcome.message["trace_id"] == failure["original_trace_id"] == "song-1-line-2"
    assert failure["original_topic"] == "text.clean"


@pytest.mark.parametrize("field", sorted(TextClean.model_fields))
def test_missing_field_is_rejected(field):
    message = text_clean()
    del message[field]
    outcome = handle(message)
    assert outcome.error_type == "schema_validation"
    assert field in outcome.message["payload"]["reason"]
    assert outcome.message["trace_id"]


@pytest.mark.parametrize("raw", [b"", b"{", b"\xff\xfe", b"[]", b"null", b'"text"'])
def test_unreadable_body_is_rejected(raw):
    outcome = GlossWorker().handle(raw)
    assert outcome.error_type == "schema_validation"
    assert outcome.message["payload"]["original_trace_id"] is None


def test_camera_image_is_rejected_and_not_kept():
    message = text_clean() | {"payload": {"type": "image_text", "image_b64": "SECRET"}}
    outcome = handle(message)
    assert outcome.error_type == "schema_validation"
    assert "image_text" in outcome.message["payload"]["reason"]
    assert "SECRET" not in json.dumps(outcome.message)


def test_fingerspelled_name_may_be_outside_vocabulary():
    assert handle(text_clean(), translate=Script(answer(("ANNA", "fingerspell")))).ok


def test_good_answer_is_not_asked_again():
    script = Script(GOOD)
    assert handle(text_clean(), translate=script).ok
    assert script.calls == [([], 20)]


def test_wrong_answers_are_sent_back_with_reasons(clock):
    script = Script(BAD, "BOY HAPPY", GOOD)
    outcome = handle(text_clean(), translate=script)
    assert outcome.ok
    assert [s["gloss"] for s in outcome.message["payload"]["signs"]] == ["BOY", "HAPPY"]
    first, second, third = (rejected for rejected, _ in script.calls)
    assert first == []
    [(sent, reason)] = second
    assert sent == BAD and "RABBIT" in reason and "BOY" not in reason
    assert third[0] == second[0] and third[1][0] == "BOY HAPPY"
    assert clock.waits == [0, 0]


def test_wrong_answer_is_never_returned_after_three_retries():
    script = Script(BAD)
    outcome = handle(text_clean(), translate=script)
    assert not outcome.ok and outcome.error_type == "processing"
    failure = outcome.message["payload"]
    assert "RABBIT" in failure["reason"] and failure["retry_count"] == 3
    assert len(script.calls) == 4


def test_temporary_error_waits_then_retries(clock):
    script = Script(TemporaryError("busy"), TemporaryError("busy"), GOOD)
    assert handle(text_clean(), translate=script).ok
    assert clock.waits == [1, 2]
    assert script.calls[-1][0] == []  # 답이 틀린 것이 아니므로 돌려보낸 답이 없다


def test_other_errors_are_not_retried():
    script = Script(ValueError("refusal"))
    outcome = handle(text_clean(), translate=script)
    assert "refusal" in outcome.message["payload"]["reason"]
    assert outcome.message["payload"]["retry_count"] == 0
    assert len(script.calls) == 1


def test_retries_stop_before_the_server_gives_up(clock):
    script = Script(TemporaryError("timeout"), clock=clock, takes=20)
    outcome = handle(text_clean(), translate=script)
    # 20초 + 쉼 1 + 20초 + 쉼 2 = 43초, 세 번째는 남은 7초만 기다린다
    assert [seconds for _, seconds in script.calls] == [20, 20, 7]
    failure = outcome.message["payload"]
    assert "timeout" in failure["reason"] and "시간이 모자라" in failure["reason"]
    assert failure["retry_count"] == 2


class FakeClaude(BaseHTTPRequestHandler):
    """Claude API 대신 답한다. 실제 SDK가 보내는 요청을 그대로 남긴다."""

    requests: list
    status: int
    delay = 0.0
    stop_reason: str
    answer: str
    answers: list  # 차례로 줄 답. 다 쓰면 answer

    def do_POST(self):
        cls = type(self)
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        cls.requests.append((self.path, body))
        answer = cls.answers.pop(0) if cls.answers else self.answer
        reply = {
            "id": "msg_1", "type": "message", "role": "assistant", "model": body["model"],
            "content": [{"type": "text", "text": answer}],
            "stop_reason": self.stop_reason, "stop_sequence": None,
            "usage": {"input_tokens": 10, "output_tokens": 5},
        }
        if self.status != 200:
            reply = {"type": "error", "error": {"type": "api_error", "message": "busy"}}
        data = json.dumps(reply).encode()
        sleep(self.delay)
        self.send_response(self.status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *args):
        pass


@pytest.fixture
def claude(monkeypatch):
    class Handler(FakeClaude):
        requests, answers, status, stop_reason = [], [], 200, "end_turn"
        answer = json.dumps(
            {
                "signs": [
                    {"gloss": "ANNA", "type": "fingerspell"},
                    {"gloss": "HAPPY", "type": "word"},
                ],
                "sentence_type": "yn_question",
            }
        )

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    Thread(target=server.serve_forever, args=(0.02,), daemon=True).start()
    monkeypatch.setenv("ANTHROPIC_BASE_URL", f"http://127.0.0.1:{server.server_port}")
    monkeypatch.setenv("LLM_API_KEY", "test-key")
    monkeypatch.setenv("GLOSS_TRANSLATOR", "claude")
    yield Handler
    server.shutdown()
    server.server_close()


def claude_outcome():
    return handle(text_clean(text="Is Anna happy?"), translate=claude_from_env())


def test_claude_answer_becomes_sign_gloss(claude):
    outcome = claude_outcome()
    assert outcome.ok
    assert outcome.message["payload"] == json.loads(claude.answer) | {
        "start_ms": 12400,
        "end_ms": 15800,
    }


def test_claude_gets_the_tested_prompt_and_vocabulary(claude):
    claude_outcome()
    [(path, body)] = claude.requests
    assert path.startswith("/v1/messages")
    assert body["model"] == MODEL
    assert body["system"] == PROMPTS["C_order"]
    [message] = body["messages"]
    assert message["content"].endswith("English: Is Anna happy?")
    assert "WAKE-UP" in message["content"]


def test_claude_is_told_what_was_wrong(claude):
    claude.answers = [BAD]
    assert claude_outcome().ok
    first, second = (body["messages"][0]["content"] for _, body in claude.requests)
    assert second.startswith(first)
    assert BAD in second[len(first) :] and "RABBIT" in second[len(first) :]


def test_slow_claude_is_a_temporary_error(claude, monkeypatch):
    monkeypatch.setattr("llm.worker.service.CALL_SECONDS", 0.2)
    monkeypatch.setattr(claude, "delay", 0.6)
    outcome = claude_outcome()
    assert "APITimeoutError" in outcome.message["payload"]["reason"]
    assert len(claude.requests) == 4


@pytest.mark.parametrize(
    ("change", "word", "calls"),
    [
        ({"status": 529}, "busy", 4),
        ({"status": 429}, "busy", 4),
        ({"answer": "BOY HAPPY"}, "글로스 모양 오류", 4),
        ({"answer": '{"signs": [], "sentence_type": "statement"}'}, "signs", 4),
        ({"status": 401}, "busy", 1),
        ({"stop_reason": "refusal", "answer": ""}, "refusal", 1),
        ({"stop_reason": "max_tokens"}, "max_tokens", 1),
    ],
)
def test_claude_failure_is_reported(claude, change, word, calls):
    for name, value in change.items():
        setattr(claude, name, value)
    outcome = claude_outcome()
    assert outcome.error_type == "processing"
    assert word in outcome.message["payload"]["reason"]
    assert "test-key" not in json.dumps(outcome.message)
    assert len(claude.requests) == calls


def test_claude_needs_a_key(monkeypatch):
    monkeypatch.setattr("llm.worker.claude.load_env_key", lambda: None)
    with pytest.raises(RuntimeError, match="LLM_API_KEY"):
        claude_from_env()


def test_unknown_translator_is_refused(monkeypatch):
    monkeypatch.setenv("GLOSS_TRANSLATOR", "claud")
    with pytest.raises(RuntimeError, match="claud"):
        create_app()


@contextmanager
def running_app():
    """지금 환경 변수로 앱을 만들어 실제 HTTP로 띄운다."""
    server = uvicorn.Server(uvicorn.Config(create_app(), port=0, log_level="warning"))
    thread = Thread(target=server.run, daemon=True)
    thread.start()
    deadline = monotonic() + 10
    while not server.started:
        assert thread.is_alive() and monotonic() < deadline, "서버가 켜지지 않음"
        sleep(0.02)
    port = server.servers[0].sockets[0].getsockname()[1]

    def send(method, path, body=None):
        connection = HTTPConnection("127.0.0.1", port, timeout=10)
        try:
            connection.request(method, path, body)
            response = connection.getresponse()
            return response.status, json.load(response)
        finally:
            connection.close()

    try:
        yield send
    finally:
        server.should_exit = True
        thread.join(timeout=10)


def test_http_gives_fake_answers_by_default(monkeypatch):
    monkeypatch.delenv("GLOSS_TRANSLATOR", raising=False)
    with running_app() as send:
        assert send("GET", "/health") == (200, {"status": "ok", "translator": "fake"})
        status, body = send("POST", "/gloss", json.dumps(text_clean()))
        assert status == 200 and body["source"] == "llm"
        status, body = send("POST", "/gloss", "{")
        assert status == 422 and body["payload"]["reason"]


def test_http_with_claude(claude):
    with running_app() as send:
        assert send("GET", "/health")[1]["translator"] == "claude"
        status, body = send("POST", "/gloss", json.dumps(text_clean()))
        assert status == 200 and body["payload"]["sentence_type"] == "yn_question"
        claude.status = 500
        status, body = send("POST", "/gloss", json.dumps(text_clean()))
        assert status == 503 and body["payload"]["reason"]
