"""SignBridge FastAPI 진입점."""

import os

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from server.routers.books import router as books_router
from server.routers.health import router as health_router
from server.routers.qa import router as qa_router
from server.routers.sign_videos import router as sign_videos_router
from server.routers.song_jobs import router as song_jobs_router

# 독서대 화면(Pi의 http.server 8080)과 개발용 Expo 웹(8081)의 주소
DEFAULT_WEB_ORIGINS = "http://localhost:8080,http://localhost:8081"


def web_origins() -> list[str]:
    """서버를 부를 수 있는 웹 화면 주소. SIGNBRIDGE_WEB_ORIGINS가 비어 있으면 기본값을 쓴다."""
    value = os.environ.get("SIGNBRIDGE_WEB_ORIGINS", "").strip() or DEFAULT_WEB_ORIGINS
    return [origin.strip().rstrip("/") for origin in value.split(",") if origin.strip()]


app = FastAPI(title="SignBridge API")
app.add_middleware(
    CORSMiddleware,
    allow_origins=web_origins(),
    allow_methods=["GET", "POST"],
    allow_headers=["Content-Type"],
)
app.include_router(health_router)
app.include_router(books_router)
app.include_router(qa_router)
app.include_router(song_jobs_router)
app.include_router(sign_videos_router)
