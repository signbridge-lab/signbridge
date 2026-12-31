"""판별 비교와 채점을 가짜 Ollama 서버로 확인한다."""

import json

import pytest

from docqa import evaluate, prompt
from docqa.evaluate import RULE_CASES, failures, run


def test_versions_are_compared_on_the_same_questions(ollama, tmp_path, monkeypatch):
    v1 = prompt.load_prompt("v1")
    (tmp_path / "v1.txt").write_text(v1, encoding="utf-8")
    (tmp_path / "v2.txt").write_text("둘째 판\n" + v1, encoding="utf-8")
    monkeypatch.setattr(prompt, "PROMPT_DIR", tmp_path)
    ollama.reply = staticmethod(
        lambda rules: "1/22입니다.\n출처: docs/GUIDE.md · 일정"
        if rules.startswith("둘째 판")
        else "모르겠습니다."
    )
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
    body = ollama.requests[0][1]
    assert "신경호 (백엔드·통합)\n오늘 날짜: 2027-01-12 화요일" in body["messages"][0]["content"]


def test_missing_version_stops_before_calling_the_model(ollama, tmp_path):
    with pytest.raises(ValueError):
        run(["v1", "v999"], RULE_CASES, tmp_path / "out.jsonl")
    assert ollama.requests == []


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
