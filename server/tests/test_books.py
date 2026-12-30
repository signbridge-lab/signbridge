import pytest
from fastapi.testclient import TestClient

from server.main import app


@pytest.fixture(autouse=True)
def media_dir(monkeypatch, tmp_path):
    monkeypatch.setenv("SIGNBRIDGE_MEDIA_DIR", str(tmp_path))
    return tmp_path


def add_page_video(media_dir, page_no, content):
    video = media_dir / "books" / "pinocchio" / f"{page_no}.mp4"
    video.parent.mkdir(parents=True, exist_ok=True)
    video.write_bytes(content)


def test_library_to_reader_flow():
    with TestClient(app) as client:
        shelf = client.get("/books")
        assert shelf.status_code == 200
        (book,) = shelf.json()

        detail = client.get(f"/books/{book['id']}")
        pages = client.get(f"/books/{book['id']}/pages")

    assert detail.status_code == pages.status_code == 200
    assert detail.json() == book
    assert (book["id"], book["pageCount"]) == ("pinocchio", 18)
    assert book["titleKo"] and set(book["cover"]) == {"bg", "fg", "motif"}
    assert [page["pageNo"] for page in pages.json()] == list(
        range(1, book["pageCount"] + 1)
    )
    assert all(
        page["text"] and page["gloss"] and page["videoUrl"] is None
        for page in pages.json()
    )
    # 문장 구분은 영상을 만들 때만 쓰고, 앱에는 이어 붙인 글로스를 보낸다
    assert set(pages.json()[0]) == {"pageNo", "text", "gloss", "videoUrl"}
    assert pages.json()[9]["gloss"][:6] == [
        "YOUR",
        "MONEY",
        "WHERE",
        "SAY",
        "WOMAN",
        "fs-PINOCCHIO",
    ]


@pytest.mark.parametrize("path", ["/books/unknown", "/books/unknown/pages"])
def test_unknown_book_returns_404(path):
    with TestClient(app) as client:
        response = client.get(path)

    assert response.status_code == 404
    assert response.json() == {"detail": "Book not found"}


def test_pages_link_only_to_ready_videos(media_dir):
    add_page_video(media_dir, 1, b"page one video")

    with TestClient(app) as client:
        first, second, *_ = client.get("/books/pinocchio/pages").json()
        video = client.get(first["videoUrl"])

    assert first["videoUrl"] == "http://testserver/media/books/pinocchio/1.mp4"
    assert second["videoUrl"] is None
    assert video.status_code == 200
    assert video.headers["content-type"] == "video/mp4"
    assert video.content == b"page one video"


def test_page_video_supports_partial_download(media_dir):
    add_page_video(media_dir, 1, b"0123456789")

    with TestClient(app) as client:
        response = client.get(
            "/media/books/pinocchio/1.mp4", headers={"Range": "bytes=2-5"}
        )

    assert response.status_code == 206
    assert response.headers["content-range"] == "bytes 2-5/10"
    assert response.content == b"2345"


@pytest.mark.parametrize(
    "path",
    [
        "/media/books/pinocchio/2.mp4",
        "/media/books/pinocchio/99.mp4",
        "/media/books/unknown/1.mp4",
        "/media/books/%2E%2E/1.mp4",
        "/media/books/..%5C..%5Csecret/1.mp4",
    ],
)
def test_missing_or_unknown_page_video_returns_404(media_dir, path):
    add_page_video(media_dir, 1, b"page one video")
    (media_dir / "1.mp4").write_bytes(b"outside the books folder")

    with TestClient(app) as client:
        response = client.get(path)

    assert response.status_code == 404
