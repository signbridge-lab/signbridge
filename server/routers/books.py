"""Sample library data for connecting the app to the server."""

from typing import Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel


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


router = APIRouter(prefix="/books", tags=["books"])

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


@router.get("")
def list_books() -> list[Book]:
    return [_book]


@router.get("/{book_id}")
def get_book(book_id: str) -> Book:
    if book_id != _book.id:
        raise HTTPException(status_code=404, detail="Book not found")
    return _book


@router.get("/{book_id}/pages")
def list_pages(book_id: str) -> list[Page]:
    get_book(book_id)
    return _pages
