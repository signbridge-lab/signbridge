"""SignBridge FastAPI 진입점."""

from fastapi import FastAPI

from server.routers.health import router as health_router

app = FastAPI(title="SignBridge API")
app.include_router(health_router)
