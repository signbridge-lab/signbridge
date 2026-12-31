"""렌더러 HTTP 주소 (1차 프로토타입 제안, 이슈 #98. 1/15까지 서버 담당과 확정).

- POST /render: 본문 = {"motion": sign.motion 메시지, "keypoints": Redis 키포인트 문서}.
  검사만 하고 202로 바로 답한다. 형식이 틀리면 422, 같은 trace_id를 처리 중이면 409.
- GET /render/{trace_id}: 진행 상태. GET /render/{trace_id}/video: 완성된 MP4.
- GET /health

환경 변수
- AVATAR_OUTPUT_DIR: 영상을 두는 폴더, 기본 avatar/out
- AVATAR_UPLOAD_URL: 완성된 MP4를 PUT으로 올릴 서버 주소. {trace_id} 자리가 있어야 한다.
  예: http://localhost:8000/sign-videos/{trace_id}. 없으면 올리지 않고 폴더에만 둔다.

실행 (레포 루트에서):
    uvicorn avatar.renderer.app:app --port 8002
"""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from os import getenv
from pathlib import Path
from typing import Annotated

from fastapi import Body, FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse

from avatar.renderer.keypoints import InvalidMotion
from avatar.renderer.service import Busy, RenderQueue

DEFAULT_OUTPUT = Path(__file__).resolve().parents[1] / "out"


def queue_from_env() -> RenderQueue:
    from avatar.renderer.pipeline import Renderer  # OpenGL은 실제로 그릴 때만 필요하다

    logging.basicConfig(level=getenv("LOG_LEVEL") or "INFO")
    output = Path(getenv("AVATAR_OUTPUT_DIR") or DEFAULT_OUTPUT)
    return RenderQueue(Renderer, output, getenv("AVATAR_UPLOAD_URL") or None)


def create_app(make_queue=queue_from_env) -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI):
        app.state.queue = make_queue()
        yield
        app.state.queue.close()

    app = FastAPI(title="SignBridge avatar renderer", lifespan=lifespan)

    @app.get("/health")
    def health() -> dict:
        return {"status": "ok"}

    @app.post("/render", status_code=202)
    def render(
        request: Request,
        motion: Annotated[dict, Body()],
        keypoints: Annotated[dict, Body()],
    ) -> JSONResponse:
        try:
            job = request.app.state.queue.submit(motion, keypoints)
        except InvalidMotion as error:
            body = {"error_type": "schema_validation", "reason": str(error)}
            return JSONResponse(body, status_code=422)
        except Busy:
            raise HTTPException(409, "같은 trace_id를 처리하고 있음") from None
        return JSONResponse(job, status_code=202)

    @app.get("/render/{trace_id}")
    def status(trace_id: str, request: Request) -> dict:
        job = request.app.state.queue.status(trace_id)
        if job is None:
            raise HTTPException(404, "모르는 trace_id")
        return job

    @app.get("/render/{trace_id}/video")
    def video(trace_id: str, request: Request) -> FileResponse:
        path = request.app.state.queue.video(trace_id)
        if path is None:
            raise HTTPException(404, "완성된 영상이 없음")
        return FileResponse(path, media_type="video/mp4")

    return app


app = create_app()
