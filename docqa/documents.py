"""색인할 팀 문서를 고르고, 마크다운으로 읽는다.

넣는 것은 INCLUDED에 있다. 아래는 넣지 않는다.
- AI용 지시문(docs/prompts/, CLAUDE.md, AGENTS.md): 지침을 옮긴 글이라 내용이 겹친다.
- PDF: docs/plan/의 HTML을 인쇄한 것이라 내용이 같다.
- 비밀값으로 보이는 글자가 든 파일: 파일 전체를 빼고 이유만 알린다(값은 출력하지 않는다).
"""

from __future__ import annotations

import os
import re
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

from bs4 import BeautifulSoup
from markdownify import MarkdownConverter

REPO = Path(__file__).resolve().parents[1]
INCLUDED = re.compile(
    r"docs/(?!prompts/).+\.md"  # 지침, 회의록(docs/meetings/)
    r"|docs/plan/[^/]+\.html"  # 기획서, 요구사항 정의서, WBS
    r"|(.+/)?README\.md"
    r"|app/API\.md"
    r"|shared/schemas/proposals/[^/]+\.md"
)
# 내려받은 라이브러리에도 README.md가 있다. 점으로 시작하는 폴더(.git, .venv)도 보지 않는다.
SKIPPED_FOLDERS = {"node_modules", "site-packages", "venv", "build", "dist"}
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
    # "비밀번호는 abcd1234이다", "DB_PASSWORD=abcd1234", 표의 칸. 영문과 숫자가 섞인 8자 이상만 값으로
    # 본다. 그래야 "비밀번호는 .env에 둔다"가 걸리지 않는다. 대신 영문이나 숫자만으로 된 값은 놓친다.
    "비밀번호·키 값": (
        r"(?i)(?:비밀\s?번호|패스워드|암호|토큰|password|passwd|secret|token|api[ _-]?(?:key|키))"
        r"[\"'`*]*\s*(?:은|는|이|가|:|=|\|)\s*[\"'`*]*"
        r"(?=[^\s가-힣]*\d)(?=[^\s가-힣]*[a-z])[a-z0-9!@#$%^&*_+./-]{8,}"
    ),
    "휴대폰 번호": r"(?<!\d)01[016-9][-. ]?\d{3,4}[-. ]?\d{4}(?!\d)",
    # 사설망·로컬 주소는 실행 방법에 나오는 예시라 넣어도 된다.
    "공인 서버 주소": (
        r"(?<![\d.])(?!(?:0|10|127)\.|192\.168\.|172\.(?:1[6-9]|2\d|3[01])\.)"
        r"\d{1,3}(?:\.\d{1,3}){3}:\d{2,5}\b"
    ),
    "RunPod 서버 주소": r"(?i)\b[a-z0-9]+-\d{2,5}\.proxy\.runpod\.net",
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


def html_to_markdown(html: str) -> str:
    """제목과 표를 살려 마크다운으로 바꾼다. 그래야 마크다운과 같은 규칙으로 나눌 수 있다."""
    page = BeautifulSoup(html, "html.parser")
    # 간트 차트는 글자만 남으면 날짜가 뜻 없이 늘어선다. 같은 일정이 표에도 있다.
    for tag in page.select("head, script, style, svg, img, .gantt"):
        tag.decompose()
    for tag in page.select("small"):  # 화면에서는 다음 줄에 나오는 글자라 띄어 준다
        tag.insert_before(" ")
    convert = MarkdownConverter(
        heading_style="ATX", strip=["a"], escape_asterisks=False, escape_underscores=False
    )
    return convert.convert_soup(page)


def _names(repo: Path) -> Iterator[str]:
    """INCLUDED에 맞는 파일의 경로를 레포 루트 기준으로 돌려준다."""
    for folder, subfolders, files in os.walk(repo):
        subfolders[:] = [
            name for name in subfolders if name[0] != "." and name not in SKIPPED_FOLDERS
        ]
        for file in files:
            name = Path(folder, file).relative_to(repo).as_posix()
            if INCLUDED.fullmatch(name):
                yield name


def load_documents(repo: Path = REPO) -> tuple[list[Document], list[str]]:
    """색인할 문서와, 빼놓은 파일의 이유를 돌려준다."""
    docs, skipped = [], []
    repo = repo.resolve()
    for name in _names(repo):
        path = repo / name
        if path.resolve() != path:
            skipped.append(f"{name}: 다른 파일을 가리키는 링크")
            continue
        source = text = path.read_text(encoding="utf-8-sig")
        if path.suffix == ".html":
            text = html_to_markdown(source)
        if kind := find_secret(source) or find_secret(text):
            skipped.append(f"{name}: 비밀값으로 보이는 글자가 있음 ({kind})")
            continue
        docs.append(Document(name, text))
    order = {name: i for i, name in enumerate(FIRST_DOCUMENTS)}
    docs.sort(key=lambda d: (order.get(d.source_path, len(order)), d.source_path))
    return docs, sorted(skipped)
