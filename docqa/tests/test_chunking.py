"""절 단위로 나누는 규칙을 확인한다. 토큰 대신 글자 수로 재서 모델 파일이 필요 없다."""

from docqa.chunking import MAX_TOKENS, Chunk, drop_repeats, split_document
from docqa.documents import Document, load_documents


def split(text, path="docs/GUIDE.md"):
    return split_document(Document(path, text), len)


def test_each_section_becomes_a_chunk_with_its_title_path():
    chunks = split("# 지침\n머리말\n\n## 일정\n### 1주\n착수\n\n### 2주\n설계\n")
    assert [(c.chunk_no, c.section_title) for c in chunks] == [
        (1, "지침"), (2, "지침 > 일정 > 1주"), (3, "지침 > 일정 > 2주"),
    ]
    assert [c.text for c in chunks] == ["머리말", "착수", "설계"]
    assert chunks[1].source_path == "docs/GUIDE.md"


def test_table_of_contents_is_skipped():
    assert [c.section_title for c in split("# 지침\n## 목차\n- 일정\n\n## 일정\n착수\n")] == ["지침 > 일정"]


def test_code_and_nested_list_keep_indentation():
    body = "- 가\n  - 나\n\n```python\n# 제목이 아님\n\ndef f():\n    return 1\n```\n\n끝"
    chunks = split(f"# 지침\n## 예시\n{body}\n")
    assert len(chunks) == 1
    assert chunks[0].text == body


def test_long_section_is_split_at_paragraphs_within_the_limit():
    paragraphs = [f"{i}번째 문단. " + "가" * 150 for i in range(6)]
    chunks = split("# 지침\n## 설명\n" + "\n\n".join(paragraphs))
    assert len(chunks) == 2
    assert all(len(c.text) <= MAX_TOKENS for c in chunks)
    assert "\n\n".join(c.text for c in chunks) == "\n\n".join(paragraphs)


def test_split_table_repeats_its_header_and_keeps_every_row():
    header = "| 이름 | 역할 |\n| --- | --- |"
    rows = [f"| 팀원{i} | {'나' * 60} |" for i in range(20)]
    chunks = split("# 지침\n## 담당\n" + "\n".join([header, *rows]))
    assert len(chunks) > 1
    found = []
    for chunk in chunks:
        assert chunk.text.startswith(header + "\n")
        assert len(chunk.text) <= MAX_TOKENS
        found += chunk.text.splitlines()[2:]
    assert found == rows


def test_one_line_longer_than_the_limit_is_still_split():
    chunks = split("# 지침\n## 긴 줄\n" + "다" * 1000)
    assert all(len(c.text) <= MAX_TOKENS for c in chunks)
    assert sum(c.text.count("다") for c in chunks) == 1000


def test_repeats_are_dropped_only_from_copied_documents():
    def chunk(path, body):
        return Chunk(path, 1, "절", body)

    original = chunk("docs/수어프로젝트_지침서.md", "일정은 [공통 규칙](#공통-규칙)을 본다")
    copied = chunk("docs/guides/03-backend-integration.md", "일정은 [공통 규칙](../GUIDE.md)을 본다")
    changed = chunk("docs/GUIDE.md", "일정은 바뀌었다")
    meetings = [chunk(f"docs/meetings/{day}.md", "없음") for day in ("2026-12-28", "2026-12-29")]
    kept, dropped = drop_repeats([original, copied, changed, *meetings])
    assert kept == [original, changed, *meetings]
    assert dropped == 1


def test_team_documents_can_be_split():
    docs, skipped = load_documents()
    assert skipped == []
    chunks = [c for doc in docs for c in split_document(doc, len)]
    assert max(len(c.text) for c in chunks) <= MAX_TOKENS
    assert len({(c.source_path, c.chunk_no) for c in chunks}) == len(chunks)
