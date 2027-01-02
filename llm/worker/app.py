"""글로스 워커 HTTP 주소 (이슈 #98. 최종 단계에서는 Kafka 컨슈머가 같은 함수를 부른다).

- POST /gloss: 본문 = text.clean 메시지, 응답 = sign.gloss 메시지.
  실패하면 본문 = dead.letter 메시지. 받은 메시지 문제는 422, 글로스를 못 만들면 503.
- GET /health: 살아 있는지, 글로스를 만드는 방법(fake면 가짜 답)

환경 변수
- GLOSS_TRANSLATOR: fake(기본, 비용 0) 또는 claude(문장마다 비용이 듦)
- LLM_API_KEY: claude일 때 필요. 저장소 루트 .env에 있으면 거기서 읽는다

실행 (레포 루트에서):
    python -m uvicorn llm.worker.app:app --port 8004
"""

from __future__ import annotations

import logging
from os import getenv

from fastapi import FastAPI, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse

from llm.worker.service import GlossWorker, fake_translate

STATUS = {"schema_validation": 422, "processing": 503}


logger = logging.getLogger(__name__)


def translator_from_env():
    name = getenv("GLOSS_TRANSLATOR") or "fake"
    if name == "claude":
        from llm.worker.claude import claude_from_env  # 가짜 답만 쓸 때는 필요 없다

        return name, claude_from_env()
    if name != "fake":
        raise RuntimeError(f"GLOSS_TRANSLATOR는 fake나 claude여야 한다: {name!r}")
    logger.warning("가짜 답을 돌려준다. 진짜 번역은 GLOSS_TRANSLATOR=claude")
    return name, fake_translate


def create_app() -> FastAPI:
    logging.basicConfig(level="INFO")
    name, translate = translator_from_env()
    worker = GlossWorker(translate)
    app = FastAPI(title="SignBridge gloss worker")

    @app.get("/health")
    def health() -> dict:
        return {"status": "ok", "translator": name}

    @app.post("/gloss")
    async def gloss(request: Request) -> JSONResponse:
        body = await request.body()
        # LLM 호출은 오래 걸리므로 따로 돌려 그동안 다른 요청도 받는다
        outcome = await run_in_threadpool(worker.handle, body)
        status = 200 if outcome.ok else STATUS[outcome.error_type]
        return JSONResponse(outcome.message, status_code=status)

    return app


app = create_app()
