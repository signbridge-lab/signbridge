"""찾은 조각을 모델에 넘기고 답을 다듬는 과정을 가짜 Ollama 서버로 확인한다."""

import json
import sys
from types import SimpleNamespace

import httpx
import pytest

from docqa import __main__ as cli
from docqa.answer import ask, drop_sources
from docqa.chunking import Chunk

CHUNKS = [Chunk("docs/GUIDE.md", 1, "일정", "1/22"), Chunk("README.md", 2, "목표", "1차")]


def test_found_chunks_reach_the_model(ollama):
    asked = []
    answer = ask("마감은?", lambda question: asked.append(question) or CHUNKS)
    assert asked == ["마감은?"]
    assert answer.answer == "1/22입니다.\n출처: docs/GUIDE.md · 일정"
    assert answer.sources == ["docs/GUIDE.md · 일정", "README.md · 목표"]
    [(path, body)] = ollama.requests
    assert (path, body["model"], body["think"]) == ("/api/chat", "fake", False)
    assert body["options"] == {"temperature": 0, "num_ctx": 16384, "num_predict": 1024}
    system, user = body["messages"]
    assert (system["role"], user["role"]) == ("system", "user")
    assert "docs/GUIDE.md · 일정\n1/22\n\n---\n\nREADME.md · 목표\n1차" in user["content"]


def test_answer_without_evidence_has_no_source(ollama, monkeypatch):
    text = "문서에서 찾지 못했습니다.\n출처: docs/GUIDE.md · 일정"
    ollama.reply = staticmethod(lambda rules: text)
    monkeypatch.delenv("DOCQA_LLM_MODEL")
    answer = ask("회식은 언제야?", lambda _: CHUNKS)
    assert (answer.answer, answer.raw_answer) == ("문서에서 찾지 못했습니다.", text)
    assert answer.model == "qwen3.8:27b"


@pytest.mark.parametrize("down", ["연결 안 됨", "오류 응답"])
def test_sources_are_shown_when_the_server_is_down(ollama, monkeypatch, down):
    if down == "연결 안 됨":
        monkeypatch.setenv("OLLAMA_BASE_URL", "http://127.0.0.1:9")
    else:
        ollama.status = 503
    answer = ask("마감은?", lambda _: CHUNKS, sources_if_down=True)
    assert answer.raw_answer == ""
    assert answer.answer.splitlines()[1:] == ["docs/GUIDE.md · 일정", "README.md · 목표"]


def test_evaluation_stops_when_the_server_is_down(ollama, monkeypatch):
    monkeypatch.setenv("OLLAMA_BASE_URL", "http://127.0.0.1:9")
    with pytest.raises(httpx.ConnectError):
        ask("마감은?", lambda _: CHUNKS)


def test_command_prints_and_records_the_answer(ollama, monkeypatch, tmp_path, capsys):
    monkeypatch.setattr("sys.argv", ["docqa", "ask", "내 마감은?", "--member", "신경호"])
    monkeypatch.setattr(cli, "ANSWERS", tmp_path / "answers.jsonl")
    monkeypatch.setattr(cli, "connect", lambda: None)
    monkeypatch.setattr(cli, "search", lambda client, question, embed: CHUNKS)
    # 임베딩 모델은 이 테스트 환경에 설치하지 않는다
    monkeypatch.setitem(sys.modules, "llm.rag.embedding", SimpleNamespace(embed_query=None))
    assert cli.main() == 0
    assert "1/22입니다." in capsys.readouterr().out
    assert "묻는 사람: 신경호 (백엔드·통합)" in ollama.requests[0][1]["messages"][0]["content"]
    [row] = (tmp_path / "answers.jsonl").read_text("utf-8").splitlines()
    assert json.loads(row)["question"] == "내 마감은?"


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
