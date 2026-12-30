"""찾은 문서 조각으로 Ollama에 답을 요청하고, 프롬프트 판 번호와 함께 기록한다."""

from __future__ import annotations

import json
import os
import time
import urllib.request
from collections.abc import Sequence
from dataclasses import asdict, dataclass
from datetime import datetime
from pathlib import Path

from docqa.chunking import Chunk
from docqa.members import UNKNOWN, Member
from docqa.prompt import DEFAULT_VERSION, SEOUL, build_messages

# 12/30 측정에 쓴 설정. 생각하기를 끄면 qwen3.8:27b의 답이 약 1.6초에 나온다.
OPTIONS = {"temperature": 0, "num_ctx": 16384, "num_predict": 1024}
TIMEOUT_SECONDS = 120  # 모델을 올린 뒤 첫 답은 30초를 넘을 수 있다
# SSH 터널(127.0.0.1)로 바로 연결한다. 회사 프록시 설정을 따르면 연결되지 않는다.
OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))


@dataclass(frozen=True)
class Answer:
    created_at: str
    prompt_version: str
    model: str
    question: str
    answer: str
    sources: list[str]  # 모델에 준 조각. 답에 적힌 출처와 다를 수 있다
    seconds: float


def ask(
    question: str,
    chunks: Sequence[Chunk],
    member: Member = UNKNOWN,
    *,
    version: str = DEFAULT_VERSION,
    now: datetime | None = None,
) -> Answer:
    base_url, model = os.getenv("OLLAMA_BASE_URL"), os.getenv("DOCQA_LLM_MODEL")
    if not base_url or not model:
        raise RuntimeError("OLLAMA_BASE_URL과 DOCQA_LLM_MODEL을 설정해야 함")
    now = now or datetime.now(SEOUL)
    body = {
        "model": model,
        "stream": False,
        "think": False,
        "messages": build_messages(question, chunks, member, version=version, now=now),
        "options": OPTIONS,
    }
    request = urllib.request.Request(
        base_url.rstrip("/") + "/api/chat",
        json.dumps(body).encode(),
        {"Content-Type": "application/json"},
    )
    started = time.perf_counter()
    with OPENER.open(request, timeout=TIMEOUT_SECONDS) as response:
        text = json.load(response)["message"]["content"].strip()
    return Answer(
        created_at=now.isoformat(timespec="seconds"),
        prompt_version=version,
        model=model,
        question=question,
        answer=text,
        sources=[f"{c.source_path} · {c.section_title}" for c in chunks],
        seconds=round(time.perf_counter() - started, 2),
    )


def record(path: Path, answer: Answer, **extra) -> None:
    """답 하나를 JSONL 한 줄로 덧붙인다. 묻는 사람과 텔레그램 아이디는 남기지 않는다."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8", newline="\n") as f:
        f.write(json.dumps(asdict(answer) | extra, ensure_ascii=False) + "\n")
