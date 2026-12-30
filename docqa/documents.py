"""색인할 팀 문서를 고른다.

docs/ 아래의 마크다운만 모은다. 아래 파일은 넣지 않는다.
- docs/prompts/: 지침을 영어로 옮긴 AI용 지시문이라 내용이 겹치고, 사람이 찾는 문서가 아니다.
- 비밀값으로 보이는 글자가 든 파일: 파일 전체를 빼고 이유만 알린다(값은 출력하지 않는다).
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
SKIPPED_FOLDERS = ("docs/prompts",)
# 내용이 겹치면 먼저 나온 문서의 조각을 남긴다. 문서끼리 다르면 지침서가 기준이다(CLAUDE.md).
FIRST_DOCUMENTS = ("docs/수어프로젝트_지침서.md", "docs/GUIDE.md")
SECRET_PATTERNS = {
    "개인 키": r"-----BEGIN [A-Z ]*PRIVATE KEY-----",
    "AWS 키": r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b",
    "LLM API 키": r"\bsk-[A-Za-z0-9_-]{20,}",
    "GitHub 토큰": r"\b(?:gh[pousr]_[A-Za-z0-9]{36}|github_pat_[A-Za-z0-9_]{40,})",
    "Slack 토큰": r"\bxox[abprs]-[A-Za-z0-9-]{10,}",
    "텔레그램 봇 토큰": r"\b\d{8,10}:[A-Za-z0-9_-]{35}\b",
    "비밀번호가 든 접속 주소": r"\b[a-z][a-z0-9+]*://[^\s:/@<>]+:[^\s:/@<>$]+@",
}


@dataclass(frozen=True)
class Document:
    source_path: str  # 레포 루트 기준 경로 (예: docs/GUIDE.md)
    text: str


def find_secret(text: str) -> str | None:
    """비밀값으로 보이는 글자가 있으면 종류만 돌려준다."""
    for kind, pattern in SECRET_PATTERNS.items():
        if re.search(pattern, text):
            return kind
    return None


def load_documents(repo: Path = REPO) -> tuple[list[Document], list[str]]:
    """색인할 문서와, 빼놓은 파일의 이유를 돌려준다."""
    docs, skipped = [], []
    base = (repo / "docs").resolve()
    for path in base.rglob("*.md"):
        name = path.relative_to(base.parent).as_posix()
        if name.startswith(tuple(f"{folder}/" for folder in SKIPPED_FOLDERS)):
            continue
        if not path.resolve().is_relative_to(base):
            skipped.append(f"{name}: docs/ 밖을 가리키는 링크")
            continue
        text = path.read_text(encoding="utf-8-sig")
        if kind := find_secret(text):
            skipped.append(f"{name}: 비밀값으로 보이는 글자가 있음 ({kind})")
            continue
        docs.append(Document(name, text))
    order = {name: i for i, name in enumerate(FIRST_DOCUMENTS)}
    docs.sort(key=lambda d: (order.get(d.source_path, len(order)), d.source_path))
    return docs, sorted(skipped)
