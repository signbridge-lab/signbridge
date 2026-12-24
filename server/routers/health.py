"""서버 프로세스의 응답 상태를 확인한다."""

from typing import Literal

from fastapi import APIRouter
from pydantic import BaseModel


class HealthResponse(BaseModel):
    status: Literal["ok"] = "ok"


router = APIRouter(tags=["health"])


@router.get("/health")
def get_health() -> HealthResponse:
    """외부 서비스 연결과 무관하게 API 프로세스의 응답 여부를 반환한다."""
    return HealthResponse()
