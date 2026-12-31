"""Sample library data for connecting the app to the server."""

import json
from pathlib import Path
from typing import Literal

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from server.paths import DATA_DIR, media_dir


class Cover(BaseModel):
    bg: str
    fg: str
    motif: Literal["houses", "sun-moon", "bird", "forest", "hare", "star"]


class Book(BaseModel):
    id: str
    title: str
    titleKo: str
    category: Literal["classic", "folk", "mine"]
    pageCount: int
    cover: Cover


class Page(BaseModel):
    pageNo: int
    text: str
    gloss: list[str]
    videoUrl: str | None = None


router = APIRouter(tags=["books"])


class Sentence(BaseModel):
    """수어 영상을 만드는 단위. 종류에 따라 아바타 표정이 달라진다."""

    type: Literal["statement", "yn_question", "wh_question", "negation"]
    gloss: list[str] = Field(min_length=1)


class BookPage(Page):
    """책 파일의 쪽. 앱에는 Page의 칸만 보낸다."""

    sentences: list[Sentence] = Field(min_length=1)


def load_book(path: Path) -> tuple[Book, list[BookPage]]:
    """책 JSON을 읽어 책 정보와 쪽 목록으로 나눈다. 쪽의 글로스는 문장 글로스를 이은 것이다."""
    data = json.loads(path.read_text(encoding="utf-8"))
    pages = [
        BookPage(**page, gloss=[word for s in page["sentences"] for word in s["gloss"]])
        for page in data.pop("pages")
    ]
    return Book(**data, pageCount=len(pages)), pages


_book, _pages = load_book(DATA_DIR / "pinocchio.json")


def page_video_path(book_id: str, page_no: int) -> Path:
    """쪽별 수어 영상 위치: <영상 폴더>/books/<책 ID>/<쪽 번호>.mp4"""
    return media_dir() / "books" / book_id / f"{page_no}.mp4"


@router.get("/books")
def list_books() -> list[Book]:
    return [_book]


@router.get("/books/{book_id}")
def get_book(book_id: str) -> Book:
    if book_id != _book.id:
        raise HTTPException(status_code=404, detail="Book not found")
    return _book


@router.get("/books/{book_id}/pages")
def list_pages(book_id: str, request: Request) -> list[Page]:
    get_book(book_id)
    pages = []
    for page in _pages:
        video_url = None
        if page_video_path(book_id, page.pageNo).is_file():
            video_url = str(
                request.url_for("page_video", book_id=book_id, page_no=page.pageNo)
            )
        pages.append(page.model_copy(update={"videoUrl": video_url}))
    return pages


@router.get("/media/books/{book_id}/{page_no}.mp4", name="page_video")
def get_page_video(book_id: str, page_no: int) -> FileResponse:
    # 등록된 책의 영상만 내보낸다. 주소에 넣은 임의 경로로 다른 파일을 읽지 못하게 한다.
    get_book(book_id)
    video = page_video_path(book_id, page_no)
    if not video.is_file():
        raise HTTPException(status_code=404, detail="Page video not found")
    return FileResponse(video, media_type="video/mp4")
