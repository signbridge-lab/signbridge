"""Local document QA contract and mock answerer."""

from collections.abc import Callable
from os import getenv
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, StringConstraints

router = APIRouter(tags=["document QA"])

MOCK_QUESTION = "1차 프로토타입의 범위는 무엇인가요?"
NO_EVIDENCE = "팀 문서에서 답을 찾지 못했습니다."

NonBlankText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
Question = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1000)]


class QaRequest(BaseModel):
    question: Question


class QaSource(BaseModel):
    source_path: NonBlankText
    section_title: NonBlankText


class QaAnswered(BaseModel):
    status: Literal["answered"] = "answered"
    answer: NonBlankText
    sources: Annotated[list[QaSource], Field(min_length=1)]


class QaNotFound(BaseModel):
    status: Literal["not_found"] = "not_found"
    answer: NonBlankText = NO_EVIDENCE
    sources: Annotated[list[QaSource], Field(max_length=0)] = Field(default_factory=list)


QaResult = Annotated[QaAnswered | QaNotFound, Field(discriminator="status")]
QaAnswerer = Callable[[str], QaAnswered | QaNotFound]


def mock_answer(question: str) -> QaAnswered | QaNotFound:
    if question != MOCK_QUESTION:
        return QaNotFound()

    return QaAnswered(
        answer="라이브러리 동화 1권을 책장 넘기며 수어로 재생하고 유튜브 동요 1곡을 재생합니다.",
        sources=[QaSource(source_path="docs/GUIDE.md", section_title="일정과 마일스톤")],
    )


def get_qa_answerer() -> QaAnswerer:
    if getenv("SIGNBRIDGE_QA_MOCK") != "1":
        raise HTTPException(status_code=503, detail="Document QA is not configured")
    return mock_answer


@router.post(
    "/qa",
    response_model=QaResult,
    responses={503: {"description": "Document QA is not configured"}},
)
def ask_document_qa(
    request: QaRequest,
    answerer: Annotated[QaAnswerer, Depends(get_qa_answerer)],
) -> QaResult:
    return answerer(request.question)
