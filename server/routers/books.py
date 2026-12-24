"""Sample library data for connecting the app to the server."""

from os import getenv
from pathlib import Path
from typing import Literal

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import FileResponse
from pydantic import BaseModel

DEFAULT_MEDIA_DIR = Path(__file__).resolve().parents[1] / "media"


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

_pages = [
    Page(
        pageNo=1,
        text="A hare raced past a tortoise.",
        gloss=["RABBIT", "RUN", "TURTLE"],
    ),
    Page(
        pageNo=2,
        text="The hare slept. The tortoise won.",
        gloss=["RABBIT", "SLEEP", "TURTLE", "WIN"],
    ),
]
_book = Book(
    id="tortoise-hare",
    title="The Tortoise and the Hare",
    titleKo="토끼와 거북이",
    category="classic",
    pageCount=len(_pages),
    cover=Cover(bg="#7E9C77", fg="#F4F1EA", motif="hare"),
)


def page_video_path(book_id: str, page_no: int) -> Path:
    """쪽별 수어 영상 위치: <영상 폴더>/books/<책 ID>/<쪽 번호>.mp4"""
    media_dir = Path(getenv("SIGNBRIDGE_MEDIA_DIR") or DEFAULT_MEDIA_DIR)
    return media_dir / "books" / book_id / f"{page_no}.mp4"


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
