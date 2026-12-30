"""마크다운 문서를 제목(절) 단위의 조각으로 나눈다.

- 절 하나가 조각 하나다. MAX_TOKENS보다 긴 절만 문단·표·코드 단위로 더 나눈다.
- 표를 나누면 조각마다 머리글 행을 다시 붙인다. 머리글이 없으면 칸의 뜻을 알 수 없다.
- 절 제목 경로는 본문과 따로 둔다. 붙여서 임베딩해도 검색이 나아지지 않았고, LLM에 넣을 때는
  "완료 기준"이 누구의 것인지 알 수 있게 함께 준다.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from itertools import groupby

from langchain_text_splitters import (
    ExperimentalMarkdownSyntaxTextSplitter,
    RecursiveCharacterTextSplitter,
)

from docqa.documents import Document

# multilingual-e5-small은 512토큰까지만 읽는다. 임베딩 때 붙는 "passage: "와 앞뒤 기호 자리를 남긴다.
MAX_TOKENS = 500
HEADERS = [("#" * level, f"h{level}") for level in range(1, 7)]
# 지침서를 옮겨 적은 문서. 지침서와 같은 조각은 빼고, 다른 내용만 남긴다.
COPIED_DOCUMENTS = ("docs/GUIDE.md", "docs/guides/")
# 목차는 여러 질문에 1등으로 걸려 검색을 방해한다(llm/embedding_poc/README.md).
SKIPPED_SECTIONS = {"목차"}

CountTokens = Callable[[str], int]


@dataclass(frozen=True)
class Chunk:
    source_path: str
    chunk_no: int  # 문서 안의 순서 (1부터)
    section_title: str  # 문서 제목부터의 경로. 예: 팀 지침서 > 1. 전체 구상 > 1.12 RAG 파이프라인
    text: str


def split_document(
    doc: Document, count_tokens: CountTokens, max_tokens: int = MAX_TOKENS
) -> list[Chunk]:
    """문서 하나를 조각으로 나눈다. 어떤 조각도 max_tokens를 넘지 않는다."""
    chunks: list[Chunk] = []
    for titles, body in _sections(doc.text):
        if not body or SKIPPED_SECTIONS & set(titles):
            continue
        section = " > ".join(titles) or doc.source_path
        for part in _fit(body, count_tokens, max_tokens):
            chunks.append(Chunk(doc.source_path, len(chunks) + 1, section, part))
    return chunks


def drop_repeats(chunks: Iterable[Chunk]) -> tuple[list[Chunk], int]:
    """지침서를 옮긴 문서에서, 앞에 나온 조각과 본문이 같은 것을 뺀다. 남긴 조각과 뺀 개수를 돌려준다.

    그대로 두면 검색 결과 5개가 같은 글로 채워진다. 링크 주소와 띄어쓰기 차이는 무시한다.
    회의록 같은 다른 문서는 "없음"처럼 짧은 글이 같아도 뜻이 다르므로 빼지 않는다.
    """
    seen, kept, dropped = set(), [], 0
    for chunk in chunks:
        plain = " ".join(re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", chunk.text).split())
        if plain in seen and chunk.source_path.startswith(COPIED_DOCUMENTS):
            dropped += 1
            continue
        seen.add(plain)
        kept.append(chunk)
    return kept, dropped


def _sections(text: str) -> Iterable[tuple[list[str], str]]:
    """(제목 경로, 본문)을 차례로 돌려준다."""
    # MarkdownHeaderTextSplitter는 줄 앞 공백을 지워 코드와 목록의 들여쓰기가 사라진다.
    # 이 클래스는 공백을 남기는 대신 코드 블록을 따로 떼므로, 같은 절끼리 다시 잇는다.
    splitter = ExperimentalMarkdownSyntaxTextSplitter(HEADERS, strip_headers=True)
    pieces = splitter.split_text(text)

    def titles(piece) -> list[str]:
        return [piece.metadata[key] for _, key in HEADERS if key in piece.metadata]

    for path, group in groupby(pieces, key=titles):
        yield path, "".join(piece.page_content for piece in group).strip()


def _fit(body: str, count_tokens: CountTokens, limit: int) -> list[str]:
    """limit을 넘으면 문단·표·코드 단위로 나누되, 들어가는 만큼 한 조각에 모은다."""
    if count_tokens(body) <= limit:
        return [body]
    parts, current = [], ""
    for block in _blocks(body):
        joined = f"{current}\n\n{block}" if current else block
        if count_tokens(joined) <= limit:
            current = joined
            continue
        if current:
            parts.append(current)
        if count_tokens(block) <= limit:
            current = block
        else:
            *full, current = _split_block(block, count_tokens, limit)
            parts += full
    return [*parts, current] if current else parts


def _blocks(body: str) -> list[str]:
    """빈 줄로 나눈다. 코드 블록 안의 빈 줄에서는 나누지 않는다."""
    blocks, lines, fence = [], [], ""
    for line in [*body.splitlines(), ""]:
        mark = re.match(r"\s*(`{3,}|~{3,})", line)
        if mark and not fence:
            fence = mark[1]
        elif mark and line.strip() == fence:
            fence = ""
        if line.strip() or fence:
            lines.append(line)
        elif lines:
            blocks.append("\n".join(lines))
            lines = []
    return [*blocks, "\n".join(lines)] if lines else blocks


def _split_block(block: str, count_tokens: CountTokens, limit: int) -> list[str]:
    lines = block.splitlines()
    is_table = len(lines) > 2 and re.fullmatch(r"\s*\|?[\s:|-]*-[\s:|-]*", lines[1])
    head = "\n".join(lines[:2]) + "\n" if is_table else ""
    room = limit - count_tokens(head) if head else limit
    if room < limit // 2:  # 머리글이 너무 길면 반복하지 않는다
        head, room = "", limit
    splitter = RecursiveCharacterTextSplitter(
        separators=["\n", ". ", " ", ""],
        chunk_size=room,
        chunk_overlap=0,
        length_function=count_tokens,
        keep_separator="end",
    )
    rows = "\n".join(lines[2:]) if head else block
    return [head + part for part in splitter.split_text(rows)]
