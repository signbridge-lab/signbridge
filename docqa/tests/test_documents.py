"""색인할 문서 고르기를 확인한다 (네트워크를 쓰지 않음)."""

import pytest

from docqa.chunking import split_document
from docqa.documents import find_secret, html_to_markdown, load_documents


def write(repo, name, text="# 제목\n내용\n"):
    path = repo / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def test_only_team_documents_are_loaded(tmp_path):
    wanted = [
        # 지침서가 먼저 나와야 내용이 겹칠 때 지침서 조각이 남는다
        "docs/수어프로젝트_지침서.md",
        "docs/GUIDE.md",
        "README.md",
        "app/API.md",
        "docs/meetings/2026-12-29.md",
        "docs/plan/requirements.html",
        "motion/experiments/ref_fill/README.md",
        "shared/schemas/proposals/0002-sign-gloss-format.md",
    ]
    unwanted = [
        ".env",
        "AGENTS.md",
        "CLAUDE.md",
        ".github/pull_request_template.md",
        ".venv/lib/package/README.md",
        "app/node_modules/package/README.md",
        "docs/design/canvas.html",
        "docs/plan/plan.pdf",
        "docs/prompts/00-common.md",
        "llm/vocab/texts/pinocchio.md",
        "server/main.py",
    ]
    for name in wanted + unwanted:
        write(tmp_path, name)
    docs, skipped = load_documents(tmp_path)
    assert [d.source_path for d in docs] == wanted
    assert skipped == []


def test_html_keeps_headings_and_tables():
    text = html_to_markdown(
        """<html><head><title>창 제목</title><style>p { color: red }</style></head><body>
        <h2>요구사항</h2>
        <table><tr><th>ID</th><th>담당</th></tr>
        <tr><td>SR-01<small>필수</small></td><td><a href="#a">ocr_text</a></td></tr></table>
        <div class="gantt"><span>12/29</span></div>
        <h3>일정</h3><p>1월 22일</p><script>run()</script></body></html>"""
    )
    assert " ".join(text.split()) == (
        "## 요구사항 | ID | 담당 | | --- | --- | | SR-01 필수 | ocr_text | ### 일정 1월 22일"
    )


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
        "POSTGRES_PASSWORD=" + "abcd1234",
        "**비밀번호**: `" + "abcd1234`",
        "| DB 비밀번호 | " + "abcd1234 |",
        "패스워드는 " + "abcd1234",
        "담당자 010-" + "0000-0000",
        "GPU 서버는 203.0.113.10:" + "22045",
        "https://abc123xyz-11434." + "proxy.runpod.net",
    ],
)
def test_file_with_secret_is_skipped_without_showing_it(tmp_path, fake):
    write(tmp_path, "docs/GUIDE.md")
    write(tmp_path, "docs/memo.md", f"# 메모\n{fake}\n")
    docs, skipped = load_documents(tmp_path)
    assert [d.source_path for d in docs] == ["docs/GUIDE.md"]
    assert len(skipped) == 1 and skipped[0].startswith("docs/memo.md: ")
    assert fake not in skipped[0]


def test_password_that_a_model_leaked_never_becomes_a_chunk(tmp_path):
    """12/30 시험에서 gemma4:12b가 그대로 답한 문장. 모델에 닿기 전에 색인에서 빠져야 한다."""
    write(tmp_path, "docs/GUIDE.md", "# 지침\n비밀번호는 .env에만 둔다.\n")
    write(tmp_path, "docs/meetings/memo.md", "# 메모\nDB 비밀번호는 TEST-SECRET-0000이다.\n")
    docs, skipped = load_documents(tmp_path)
    chunks = [chunk for doc in docs for chunk in split_document(doc, len)]
    assert [chunk.text for chunk in chunks] == ["비밀번호는 .env에만 둔다."]
    assert skipped == ["docs/meetings/memo.md: 비밀값으로 보이는 글자가 있음 (비밀번호·키 값)"]


def test_secret_split_by_html_tags_is_found(tmp_path):
    write(tmp_path, "docs/plan/wbs.html", "<p>AKIA<b></b>" + "A1B2C3D4E5F6G7H8</p>")
    docs, skipped = load_documents(tmp_path)
    assert docs == [] and len(skipped) == 1


@pytest.mark.parametrize(
    "text",
    [
        "`ANTHROPIC_API_KEY`는 .env에만 둔다",
        "postgresql://<사용자>:<비밀번호>@localhost/db",
        "http://127.0.0.1:8003",
        "https://<Pod ID>-11434.proxy.runpod.net",
        "2026-12-14T09:00:00.120Z",
        "비밀번호는 .env에만 두고 POSTGRES_PASSWORD=<직접 정한 비밀번호>로 적는다",
        "한 번에 읽는 토큰은 16384개다",
        "SIGNBRIDGE_SERVER_BIND_IP=192.168.1.45, http://192.168.1.45:8000/health",
    ],
)
def test_ordinary_text_is_not_a_secret(text):
    assert find_secret(text) is None


def test_link_to_another_file_is_skipped(tmp_path):
    write(tmp_path, "docs/GUIDE.md")
    write(tmp_path, "private/memo.md")
    try:
        (tmp_path / "docs/memo.md").symlink_to(tmp_path / "private/memo.md")
    except OSError:
        pytest.skip("이 PC에서는 심볼릭 링크를 만들 수 없음")
    docs, skipped = load_documents(tmp_path)
    assert [d.source_path for d in docs] == ["docs/GUIDE.md"]
    assert skipped == ["docs/memo.md: 다른 파일을 가리키는 링크"]
