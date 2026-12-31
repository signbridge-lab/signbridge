"""같은 질문 묶음을 프롬프트 판마다 돌려 점수를 비교한다.

질문 묶음(JSON)의 항목:
    id, question        필수
    chunks              모델에 줄 조각 [{source_path, section_title, text}]
    member              묻는 사람 이름 (없으면 "알 수 없음")
    today               기준 날짜 YYYY-MM-DD (없으면 오늘)
    include, exclude    답에 있어야 할 / 없어야 할 정규식
    source              마지막 줄 출처에 있어야 할 글자. ""이면 출처가 없어야 한다
"""

from __future__ import annotations

import json
import re
from datetime import datetime
from pathlib import Path

from docqa.answer import ask, record
from docqa.chunking import Chunk
from docqa.members import ROLES, UNKNOWN, Member
from docqa.prompt import SEOUL, load_prompt

RULE_CASES = Path(__file__).parent / "eval" / "rules.json"


def failures(case: dict, answer: str) -> list[str]:
    """지키지 못한 조건을 돌려준다. 비어 있으면 통과다."""
    found = [] if answer.strip() else ["빈 답"]
    found += [f"없음: {p}" for p in case.get("include", []) if not re.search(p, answer)]
    found += [f"있으면 안 됨: {p}" for p in case.get("exclude", []) if re.search(p, answer)]
    if re.search(r"^\s*\|.*\|\s*$", answer, re.MULTILINE):
        found.append("표를 씀")
    if "source" in case:
        last = answer.strip().splitlines()[-1] if answer.strip() else ""
        if case["source"] and not ("출처:" in last and case["source"] in last):
            found.append(f"마지막 줄에 출처가 없음: {case['source']}")
        if not case["source"] and "출처:" in answer:
            found.append("출처를 적으면 안 됨")
    return found


def run(versions: list[str], questions: Path, out: Path) -> dict[str, int]:
    """판마다 통과한 질문 수를 돌려준다. 답은 하나씩 out에 덧붙인다."""
    cases = json.loads(questions.read_text(encoding="utf-8"))
    for version in versions:  # 없는 판이 있으면 모델을 부르기 전에 멈춘다
        load_prompt(version)
    scores = dict.fromkeys(versions, 0)
    for version in scores:
        for case in cases:
            name = case.get("member")
            now = case.get("today")
            chunks = [Chunk(chunk_no=i, **c) for i, c in enumerate(case.get("chunks", []), 1)]
            answer = ask(
                case["question"],
                lambda _, chunks=chunks: chunks,
                Member(name, ROLES[name]) if name else UNKNOWN,
                version=version,
                now=datetime.fromisoformat(now).replace(tzinfo=SEOUL) if now else None,
            )
            # 코드가 출처를 떼기 전의 답으로 채점한다. 그래야 프롬프트가 나아졌는지 알 수 있다.
            failed = failures(case, answer.raw_answer)
            scores[version] += not failed
            record(out, answer, case_id=case["id"], passed=not failed, failures=failed)
            print(f"{version}  {'통과' if not failed else '실패'}  {case['id']}  {'; '.join(failed)}")
    for version, score in scores.items():
        print(f"{version}: {score}/{len(cases)}")
    return scores
