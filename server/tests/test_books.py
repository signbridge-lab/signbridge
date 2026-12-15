import pytest
from fastapi.testclient import TestClient

from server.main import app


def test_library_to_reader_flow():
    with TestClient(app) as client:
        shelf = client.get("/books")
        assert shelf.status_code == 200
        (book,) = shelf.json()

        detail = client.get(f"/books/{book['id']}")
        pages = client.get(f"/books/{book['id']}/pages")

    assert detail.status_code == pages.status_code == 200
    assert detail.json() == book
    assert book["titleKo"] and set(book["cover"]) == {"bg", "fg", "motif"}
    assert [page["pageNo"] for page in pages.json()] == list(
        range(1, book["pageCount"] + 1)
    )
    assert all(
        page["text"] and page["gloss"] and page["videoUrl"] is None
        for page in pages.json()
    )


@pytest.mark.parametrize("path", ["/books/unknown", "/books/unknown/pages"])
def test_unknown_book_returns_404(path):
    with TestClient(app) as client:
        response = client.get(path)

    assert response.status_code == 404
    assert response.json() == {"detail": "Book not found"}
