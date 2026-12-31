"""모션 워커 HTTP 주소 (1차 프로토타입, 1/25부터는 Kafka 컨슈머가 같은 함수를 부른다).

- POST /motion: 본문 = sign.gloss 메시지, 응답 = sign.motion 메시지.
  실패하면 본문 = dead.letter 메시지. 형식 문제는 422, 처리 실패(3번 다시 시도한 뒤)는 503.
- GET /health: 살아 있는지, 읽은 클립 수, 클립 폴더의 좌표 이름.

환경 변수
- MOTION_PACK_DIR: `build_pack.py`가 만든 클립 폴더 (필수). 내보내는 좌표는 이 폴더에 적힌 것을 따른다
- REDIS_URL: 없으면 메모리에만 저장한다 (혼자 돌려 볼 때만)
- MOTION_GAP_SECONDS: 단어 사이 빈 구간, 기본 0.2
- MOTION_KEY_TTL_SECONDS: Redis 보관 시간, 기본 86400(24시간)
- LOG_LEVEL: 기본 INFO. metrics·dead.letter 기록이 로그에 한 줄씩 남는다

실행 (레포 루트에서):
    uvicorn motion.worker.app:app --port 8001
"""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from os import getenv

from fastapi import FastAPI, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse

from motion.worker.clips import PackClipStore
from motion.worker.keystore import DEFAULT_TTL_SECONDS, MemoryKeyStore, RedisKeyStore
from motion.worker.service import DEFAULT_GAP_SECONDS, MotionWorker

STATUS = {"schema_validation": 422, "processing": 503}
logger = logging.getLogger(__name__)


def worker_from_env() -> MotionWorker:
    logging.basicConfig(level=getenv("LOG_LEVEL") or "INFO")
    pack_dir = getenv("MOTION_PACK_DIR")
    if not pack_dir:
        raise RuntimeError(
            "MOTION_PACK_DIR을 정해야 한다 (build_pack.py가 만든 클립 폴더)"
        )
    redis_url = getenv("REDIS_URL")
    if redis_url:
        ttl = int(getenv("MOTION_KEY_TTL_SECONDS") or DEFAULT_TTL_SECONDS)
        keystore = RedisKeyStore.from_url(redis_url, ttl)
    else:
        logger.warning("REDIS_URL이 없어 키포인트를 메모리에만 저장한다")
        keystore = MemoryKeyStore()
    gap = float(getenv("MOTION_GAP_SECONDS") or DEFAULT_GAP_SECONDS)
    return MotionWorker(PackClipStore(pack_dir), keystore, gap)


def create_app(worker: MotionWorker | None = None) -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI):
        app.state.worker = worker or worker_from_env()
        yield

    app = FastAPI(title="SignBridge motion worker", lifespan=lifespan)

    @app.get("/health")
    def health(request: Request) -> dict:
        worker = request.app.state.worker
        return {
            "status": "ok",
            "clips": len(worker.clips.glosses()),
            "coords": worker.coords,
        }

    @app.post("/motion")
    async def motion(request: Request) -> JSONResponse:
        body = await request.body()
        outcome = await run_in_threadpool(request.app.state.worker.handle, body)
        status = 200 if outcome.ok else STATUS[outcome.error_type]
        return JSONResponse(outcome.message, status_code=status)

    return app


app = create_app()
