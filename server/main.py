"""SignBridge FastAPI 진입점."""

from fastapi import FastAPI

from server.routers.books import router as books_router
from server.routers.health import router as health_router
from server.routers.qa import router as qa_router

app = FastAPI(title="SignBridge API")
app.include_router(health_router)
app.include_router(books_router)
app.include_router(qa_router)
