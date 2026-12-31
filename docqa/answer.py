"""질문에 맞는 문서 조각을 찾아 Ollama에 답을 요청하고, 프롬프트 판 번호와 함께 기록한다."""

from __future__ import annotations

import json
import logging
import os
import re
import time
from collections.abc import Callable, Sequence
from dataclasses import asdict, dataclass
from datetime import datetime
from pathlib import Path

from httpx import HTTPError
from langchain_core.output_parsers import StrOutputParser
from langchain_core.runnables import RunnableLambda, RunnablePassthrough
from langchain_ollama import ChatOllama
from ollama import ResponseError

from docqa.chunking import Chunk
from docqa.members import UNKNOWN, Member
from docqa.prompt import DEFAULT_VERSION, SEOUL, build_messages

logger = logging.getLogger(__name__)

DEFAULT_MODEL = "qwen3.8:27b"  # 예비는 gemma4:12b. DOCQA_LLM_MODEL로 바꾼다
NOT_FOUND = "문서에서 찾지 못했습니다"
REFUSAL = "보안상 알려 드릴 수 없습니다"
SOURCES_ONLY = "LLM 서버에서 답을 받지 못해 찾은 문서만 알려 드립니다."
# 12/30 측정에 쓴 설정. 생각하기를 끄면 qwen3.8:27b의 답이 약 1.6초에 나온다.
OPTIONS = {"temperature": 0, "num_ctx": 16384, "num_predict": 1024}
TIMEOUT_SECONDS = 300  # 모델을 올린 뒤 첫 답은 2분을 넘을 수 있다 (RTX A6000에서 약 122초)


@dataclass(frozen=True)
class Answer:
    created_at: str
    prompt_version: str
    model: str
    question: str
    answer: str  # 사용자에게 보여 줄 답
    raw_answer: str  # 모델이 쓴 그대로의 답. 프롬프트 판을 비교할 때 쓴다
    sources: list[str]  # 모델에 준 조각. 답에 적힌 출처와 다를 수 있다
    seconds: float  # 검색부터 답이 나올 때까지


def drop_sources(text: str) -> str:
    """찾지 못했다는 답과 보안 거절에서 출처를 뗀다. 그 문서에 답이 있는 것처럼 보이지 않게 한다.

    일부만 찾은 답("마감은 1/22입니다. 장소는 문서에서 찾지 못했습니다.")의 출처는 남긴다.
    """
    body = re.split(r"\s*\**출처\**\s*[:：]", text, maxsplit=1)[0].strip()
    return body if body.rstrip(".") == NOT_FOUND or body.startswith(REFUSAL) else text


def chat_model() -> ChatOllama:
    base_url = os.getenv("OLLAMA_BASE_URL")
    if not base_url:
        raise RuntimeError("OLLAMA_BASE_URL을 설정해야 함")
    return ChatOllama(
        model=os.getenv("DOCQA_LLM_MODEL") or DEFAULT_MODEL,
        base_url=base_url,
        reasoning=False,  # 생각하기 끄기
        # SSH 터널(127.0.0.1)로 바로 연결한다. 회사 프록시 설정을 따르면 연결되지 않는다.
        client_kwargs={"timeout": TIMEOUT_SECONDS, "trust_env": False},
        **OPTIONS,
    )


def ask(
    question: str,
    find: Callable[[str], Sequence[Chunk]],
    member: Member = UNKNOWN,
    *,
    version: str = DEFAULT_VERSION,
    now: datetime | None = None,
    sources_if_down: bool = False,
) -> Answer:
    """find로 찾은 조각을 근거로 답한다. 검색 → 프롬프트 → 모델 → 글자를 LangChain으로 잇는다.

    sources_if_down이면 LLM 서버가 답하지 못할 때 오류 대신 찾은 문서의 목록을 돌려준다.
    """
    now = now or datetime.now(SEOUL)
    model = chat_model()

    def messages(found: dict) -> list[dict[str, str]]:
        return build_messages(question, found["chunks"], member, version=version, now=now)

    write = RunnableLambda(messages) | model | StrOutputParser()
    if sources_if_down:
        write = write.with_fallbacks(
            [RunnableLambda(_no_answer)],
            exceptions_to_handle=(HTTPError, ResponseError),
            exception_key="error",
        )
    chain = RunnablePassthrough.assign(chunks=lambda asked: find(asked["question"])).assign(
        text=write
    )
    started = time.perf_counter()
    found = chain.invoke({"question": question})
    text = found["text"].strip()
    sources = [f"{c.source_path} · {c.section_title}" for c in found["chunks"]]
    return Answer(
        created_at=now.isoformat(timespec="seconds"),
        prompt_version=version,
        model=model.model,
        question=question,
        answer=drop_sources(text) if text else "\n".join([SOURCES_ONLY, *sources]),
        raw_answer=text,
        sources=sources,
        seconds=round(time.perf_counter() - started, 2),
    )


def _no_answer(found: dict) -> str:
    logger.warning("LLM 서버가 답하지 못함: %r", found["error"])
    return ""


def record(path: Path, answer: Answer, **extra) -> None:
    """답 하나를 JSONL 한 줄로 덧붙인다. 묻는 사람과 텔레그램 아이디는 남기지 않는다."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8", newline="\n") as f:
        f.write(json.dumps(asdict(answer) | extra, ensure_ascii=False) + "\n")
