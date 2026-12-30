"""프롬프트 파일(prompts/<판>.txt)을 읽어 질문마다 필요한 값을 채운다.

문구를 고칠 때는 있던 파일을 바꾸지 말고 다음 판(v2.txt)을 새로 만든다. 그래야 기록에 남은
판 번호로 어떤 문구가 만든 답인지 알 수 있고, 판끼리 점수를 비교할 수 있다.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from datetime import datetime, timedelta, timezone
from pathlib import Path

from docqa.chunking import Chunk
from docqa.members import UNKNOWN, Member

PROMPT_DIR = Path(__file__).parent / "prompts"
DEFAULT_VERSION = "v1"
FIELDS = ("이름", "역할", "날짜", "지난 대화", "문서 조각", "질문")
# 이 줄부터는 질문마다 달라지는 자료라서 규칙(system)과 나눠 user 메시지로 보낸다.
DATA_START = "\n[지난 대화]\n"
# 한국은 서머타임이 없다. Windows에는 시간대 자료가 없을 수 있어 고정값을 쓴다.
SEOUL = timezone(timedelta(hours=9))
WEEKDAYS = "월화수목금토일"


def load_prompt(version: str = DEFAULT_VERSION) -> str:
    path = PROMPT_DIR / f"{version}.txt"
    if not re.fullmatch(r"v\d+", version) or not path.is_file():
        raise ValueError(f"프롬프트 판을 찾을 수 없음: {version}")
    text = path.read_text(encoding="utf-8")
    missing = [name for name in FIELDS if f"{{{name}}}" not in text]
    if missing or text.count(DATA_START) != 1:
        raise ValueError(f"프롬프트 {version}의 형식이 맞지 않음 (빠진 값: {missing})")
    return text


def format_date(now: datetime | None = None) -> str:
    """서울 기준 날짜. 예: 2026-12-30 수요일"""
    day = (now or datetime.now(SEOUL)).astimezone(SEOUL)
    return f"{day:%Y-%m-%d} {WEEKDAYS[day.weekday()]}요일"


def format_chunks(chunks: Iterable[Chunk]) -> str:
    """조각마다 파일 경로와 절 제목을 앞에 붙인다. 모델이 이 줄을 출처로 옮겨 적는다."""
    parts = [f"{c.source_path} · {c.section_title}\n{c.text}" for c in chunks]
    return "\n\n---\n\n".join(parts) or "없음"


def build_messages(
    question: str,
    chunks: Iterable[Chunk],
    member: Member = UNKNOWN,
    *,
    version: str = DEFAULT_VERSION,
    now: datetime | None = None,
    history: str = "없음",
) -> list[dict[str, str]]:
    """Ollama에 보낼 메시지를 만든다. 지난 대화는 텔레그램을 연결할 때 채운다."""
    values = {
        "이름": member.name,
        "역할": member.role,
        "날짜": format_date(now),
        "지난 대화": history,
        "문서 조각": format_chunks(chunks),
        "질문": question,
    }
    rules, data = load_prompt(version).split(DATA_START)

    # 한 번에 바꾼다. 차례로 바꾸면 문서나 질문에 든 "{질문}" 같은 글자까지 바뀐다.
    def fill(text: str) -> str:
        return re.sub(r"\{(" + "|".join(FIELDS) + r")\}", lambda m: values[m[1]], text)

    return [
        {"role": "system", "content": fill(rules).strip()},
        {"role": "user", "content": fill(DATA_START + data).strip()},
    ]
