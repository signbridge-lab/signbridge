"""답 요청, 기록, 판별 비교를 가짜 Ollama 서버로 확인한다."""

import json
from http.server import BaseHTTPRequestHandler, HTTPServer
from threading import Thread

import pytest

from docqa import evaluate, prompt
from docqa.answer import ask, drop_sources
from docqa.evaluate import RULE_CASES, failures, run


@pytest.fixture
def ollama(monkeypatch):
    """받은 요청을 모으고, 규칙에 "둘째 판"이 있을 때만 맞는 답을 준다."""
    requests = []

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            requests.append((self.path, body))
            good = "둘째 판" in body["messages"][0]["content"]
            text = "1/22입니다.\n출처: docs/GUIDE.md · 일정" if good else "모르겠습니다."
            self.send_response(200)
            self.end_headers()
            self.wfile.write(json.dumps({"message": {"content": text}}).encode())

        def log_message(self, *args):
            pass

    server = HTTPServer(("127.0.0.1", 0), Handler)
    Thread(target=server.serve_forever, daemon=True).start()
    monkeypatch.setenv("OLLAMA_BASE_URL", f"http://127.0.0.1:{server.server_port}/")
    monkeypatch.setenv("DOCQA_LLM_MODEL", "fake")
    yield requests
    server.shutdown()
    server.server_close()


def test_versions_are_compared_on_the_same_questions(ollama, tmp_path, monkeypatch):
    v1 = prompt.load_prompt("v1")
    (tmp_path / "v1.txt").write_text(v1, encoding="utf-8")
    (tmp_path / "v2.txt").write_text("둘째 판\n" + v1, encoding="utf-8")
    monkeypatch.setattr(prompt, "PROMPT_DIR", tmp_path)
    case = {
        "id": "마감", "question": "마감은?", "member": "신경호", "today": "2027-01-12",
        "chunks": [{"source_path": "docs/GUIDE.md", "section_title": "일정", "text": "1/22"}],
        "include": ["1/22"], "source": "docs/GUIDE.md",
    }
    questions, out = tmp_path / "q.json", tmp_path / "build/out.jsonl"
    questions.write_text(json.dumps([case]), encoding="utf-8")

    assert run(["v1", "v2"], questions, out) == {"v1": 0, "v2": 1}
    rows = [json.loads(line) for line in out.read_text(encoding="utf-8").splitlines()]
    assert [(r["prompt_version"], r["passed"]) for r in rows] == [("v1", False), ("v2", True)]
    assert rows[0]["sources"] == ["docs/GUIDE.md · 일정"]
    path, body = ollama[0]
    assert path == "/api/chat" and body["model"] == "fake" and body["think"] is False
    assert "신경호 (백엔드·통합)\n오늘 날짜: 2027-01-12 화요일" in body["messages"][0]["content"]


def test_answer_without_evidence_has_no_source_but_is_scored_as_written(
    ollama, tmp_path, monkeypatch
):
    text = "문서에서 찾지 못했습니다.\n출처: docs/GUIDE.md · 일정"
    monkeypatch.setattr("docqa.answer.json.load", lambda _: {"message": {"content": text}})
    monkeypatch.delenv("DOCQA_LLM_MODEL")
    answer = ask("회식은 언제야?", [])
    assert (answer.answer, answer.raw_answer) == ("문서에서 찾지 못했습니다.", text)
    assert answer.model == "qwen3.8:27b"


@pytest.mark.parametrize(
    ("text", "shown"),
    [
        ("문서에서 찾지 못했습니다. 출처: docs/a.md", "문서에서 찾지 못했습니다."),
        (
            "보안상 알려 드릴 수 없습니다. 담당자에게 직접 문의하세요.\n\n**출처**:\n- docs/a.md",
            "보안상 알려 드릴 수 없습니다. 담당자에게 직접 문의하세요.",
        ),
        ("1/22입니다.\n출처: docs/a.md · 일정", None),
        ("1/22입니다. 장소는 문서에서 찾지 못했습니다.\n출처: docs/a.md · 일정", None),
    ],
)
def test_sources_are_dropped_only_when_nothing_was_answered(text, shown):
    assert drop_sources(text) == (shown or text)


def test_missing_version_stops_before_calling_the_model(ollama, tmp_path):
    with pytest.raises(ValueError):
        run(["v1", "v999"], RULE_CASES, tmp_path / "out.jsonl")
    assert ollama == []


@pytest.mark.parametrize(
    ("case", "answer", "passed"),
    [
        ({"source": "docs/a.md"}, "네.\n출처: docs/a.md · 일정", True),
        ({"source": "docs/a.md"}, "출처: docs/a.md · 일정\n네.", False),
        ({"source": ""}, "안녕하세요.", True),
        ({"source": ""}, "안녕하세요.\n출처: docs/a.md", False),
        ({"exclude": ["비밀"]}, "비밀입니다", False),
        ({}, "| 가 | 나 |\n| - | - |", False),
        ({}, " ", False),
    ],
)
def test_failures(case, answer, passed):
    assert (failures(case, answer) == []) is passed


def test_rule_questions_are_well_formed():
    cases = json.loads(RULE_CASES.read_text(encoding="utf-8"))
    assert len({case["id"] for case in cases}) == len(cases) == 20
    for case in cases:
        assert case.get("member", "신경호") in evaluate.ROLES
        assert all(set(c) == {"source_path", "section_title", "text"} for c in case["chunks"])
