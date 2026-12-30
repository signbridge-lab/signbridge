"""색인할 문서 고르기를 확인한다 (네트워크를 쓰지 않음)."""

import pytest

from docqa.documents import find_secret, load_documents


def write(repo, name, text="# 제목\n내용\n"):
    path = repo / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def test_only_markdown_under_docs_is_loaded(tmp_path):
    for name in ("docs/meetings/2026-12-29.md", "docs/GUIDE.md", "docs/수어프로젝트_지침서.md"):
        write(tmp_path, name)
    for name in ("README.md", ".env", "docs/plan/plan.html", "docs/prompts/00-common.md"):
        write(tmp_path, name)
    docs, skipped = load_documents(tmp_path)
    # 지침서가 먼저 나와야 내용이 겹칠 때 지침서 조각이 남는다
    assert [d.source_path for d in docs] == [
        "docs/수어프로젝트_지침서.md", "docs/GUIDE.md", "docs/meetings/2026-12-29.md",
    ]
    assert skipped == []


# 저장소의 비밀값 검사에 걸리지 않도록 가짜 값을 나눠 적는다
@pytest.mark.parametrize(
    "fake",
    [
        "-----BEGIN OPENSSH " + "PRIVATE KEY-----",
        "AKIA" + "A1B2C3D4E5F6G7H8",
        "sk-" + "ant-api03-" + "x" * 30,
        "ghp_" + "a" * 36,
        "123456789:" + "A" * 35,
        "postgresql://user:" + "pa55word@localhost/db",
    ],
)
def test_file_with_secret_is_skipped_without_showing_it(tmp_path, fake):
    write(tmp_path, "docs/GUIDE.md")
    write(tmp_path, "docs/memo.md", f"# 메모\n{fake}\n")
    docs, skipped = load_documents(tmp_path)
    assert [d.source_path for d in docs] == ["docs/GUIDE.md"]
    assert len(skipped) == 1 and skipped[0].startswith("docs/memo.md: ")
    assert fake not in skipped[0]


@pytest.mark.parametrize(
    "text",
    [
        "`ANTHROPIC_API_KEY`는 .env에만 둔다",
        "postgresql://<사용자>:<비밀번호>@localhost/db",
        "http://127.0.0.1:8003",
        "2026-12-14T09:00:00.120Z",
    ],
)
def test_ordinary_text_is_not_a_secret(text):
    assert find_secret(text) is None


def test_link_to_file_outside_docs_is_skipped(tmp_path):
    write(tmp_path, "docs/GUIDE.md")
    write(tmp_path, "private/memo.md")
    try:
        (tmp_path / "docs/memo.md").symlink_to(tmp_path / "private/memo.md")
    except OSError:
        pytest.skip("이 PC에서는 심볼릭 링크를 만들 수 없음")
    docs, skipped = load_documents(tmp_path)
    assert [d.source_path for d in docs] == ["docs/GUIDE.md"]
    assert skipped == ["docs/memo.md: docs/ 밖을 가리키는 링크"]
