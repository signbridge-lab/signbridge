import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from server.main import app
from server.routers.qa import QaAnswered, QaSource, get_qa_answerer


def test_qa_returns_answer_with_source(monkeypatch):
    monkeypatch.setenv("SIGNBRIDGE_QA_MOCK", "1")
    with TestClient(app) as client:
        response = client.post("/qa", json={"question": "  1차 프로토타입의 범위는 무엇인가요?  "})

    assert response.status_code == 200
    assert response.json() == {
        "status": "answered",
        "answer": "라이브러리 동화 1권을 책장 넘기며 수어로 재생하고 유튜브 동요 1곡을 재생합니다.",
        "sources": [{"source_path": "docs/GUIDE.md", "section_title": "일정과 마일스톤"}],
    }


def test_qa_without_evidence_returns_not_found(monkeypatch):
    monkeypatch.setenv("SIGNBRIDGE_QA_MOCK", "1")
    with TestClient(app) as client:
        response = client.post("/qa", json={"question": "팀 작업실의 의자는 몇 개인가요?"})

    assert response.status_code == 200
    assert response.json() == {
        "status": "not_found",
        "answer": "팀 문서에서 답을 찾지 못했습니다.",
        "sources": [],
    }


@pytest.mark.parametrize("body", [{}, {"question": " \t "}, {"question": "a" * 1001}])
def test_qa_rejects_invalid_question(monkeypatch, body):
    monkeypatch.setenv("SIGNBRIDGE_QA_MOCK", "1")
    with TestClient(app) as client:
        response = client.post("/qa", json=body)

    assert response.status_code == 422


def test_qa_is_unavailable_when_mock_is_disabled(monkeypatch):
    monkeypatch.delenv("SIGNBRIDGE_QA_MOCK", raising=False)
    with TestClient(app) as client:
        response = client.post("/qa", json={"question": "1차 프로토타입의 범위는 무엇인가요?"})

    assert response.status_code == 503
    assert response.json() == {"detail": "Document QA is not configured"}


def test_qa_passes_the_question_to_an_injected_answerer(monkeypatch):
    questions = []

    def answer(question):
        questions.append(question)
        return QaAnswered(
            answer="연동 테스트 답변",
            sources=[QaSource(source_path="docs/GUIDE.md", section_title="RAG 파이프라인")],
        )

    monkeypatch.setitem(app.dependency_overrides, get_qa_answerer, lambda: answer)
    with TestClient(app) as client:
        response = client.post("/qa", json={"question": " 어떤 문서를 사용하나요? "})

    assert questions == ["어떤 문서를 사용하나요?"]
    assert response.status_code == 200
    assert response.json()["answer"] == "연동 테스트 답변"


def test_qa_answered_requires_at_least_one_source():
    with pytest.raises(ValidationError):
        QaAnswered(answer="출처 없는 답변", sources=[])
