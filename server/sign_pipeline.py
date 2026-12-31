"""글로스 한 문장을 모션 워커와 렌더러에 차례로 보내 수어 영상 하나를 만든다 (1차 직접 호출).

순서: sign.gloss → 모션 워커 POST /motion → Redis의 키포인트 → 렌더러 POST /render → 완성까지 기다리기.
메시지 모양은 shared/schemas와 같아서, Kafka로 바꿀 때는 보내고 받는 부분만 바꾼다.
키포인트는 ASL Citizen에서 나온 값이라 메모리로만 전달하고 파일로 남기지 않는다.

환경 변수 (비워 두면 이 컴퓨터의 기본 포트)
- MOTION_WORKER_URL: 모션 워커 주소
- AVATAR_RENDERER_URL: 렌더러 주소
- REDIS_URL: 모션 워커가 키포인트를 저장하는 Redis. 워커와 같은 값이어야 한다
"""

import json
import os
import shutil
from dataclasses import dataclass
from datetime import UTC, datetime
from http.client import HTTPException
from os import getenv
from pathlib import Path
from time import monotonic, sleep
from urllib.error import HTTPError
from urllib.parse import quote
from urllib.request import Request, urlopen
from uuid import uuid4

import redis

from server.stage_times import measured

DEFAULT_MOTION_URL = "http://127.0.0.1:8001"
DEFAULT_RENDERER_URL = "http://127.0.0.1:8002"
DEFAULT_REDIS_URL = "redis://127.0.0.1:6379/0"
HTTP_TIMEOUT_SECONDS = 60
RENDER_TIMEOUT_SECONDS = 600
POLL_SECONDS = 0.25


class SignPipelineError(RuntimeError):
    """어느 단계에서 왜 실패했는지 담는다."""

    def __init__(self, stage: str, reason: str):
        super().__init__(f"{stage}: {reason}")
        self.stage, self.reason = stage, reason


@dataclass(frozen=True)
class SignVideo:
    trace_id: str
    motion_seconds: float  # 글로스를 보내고 키포인트를 받을 때까지
    render_seconds: float  # 렌더러에 보내고 영상이 완성될 때까지
    video_seconds: float  # 완성된 영상의 길이


def sign(gloss: str) -> dict:
    """원고에서 이름은 fs-PINOCCHIO처럼 적는다. 메시지에는 철자만 넣고 지문자라고 표시한다."""
    if gloss.startswith("fs-"):
        return {"gloss": gloss.removeprefix("fs-"), "type": "fingerspell"}
    return {"gloss": gloss, "type": "word"}


def gloss_message(
    glosses: list[str],
    start_ms: int = 0,
    end_ms: int = 0,
    sentence_type: str = "statement",
) -> dict:
    """LLM 워커가 보낼 sign.gloss와 같은 모양의 메시지를 만든다."""
    return {
        "msg_id": str(uuid4()),
        "source": "llm",
        "created_at": datetime.now(UTC).isoformat().replace("+00:00", "Z"),
        "trace_id": str(uuid4()),
        "payload": {
            "signs": [sign(gloss) for gloss in glosses],
            "sentence_type": sentence_type,
            "start_ms": start_ms,
            "end_ms": end_ms,
        },
    }


def read_keypoints(key: str) -> dict:
    url = getenv("REDIS_URL") or DEFAULT_REDIS_URL
    try:
        with redis.Redis.from_url(url, socket_timeout=HTTP_TIMEOUT_SECONDS) as client:
            value = client.get(key)
    except redis.RedisError as error:
        raise SignPipelineError("Redis", str(error)) from error
    if value is None:
        raise SignPipelineError(
            "Redis", f"{key}가 없음. 모션 워커와 REDIS_URL이 같은지 확인"
        )
    return json.loads(value)


def failure_reason(error: HTTPError) -> str:
    """dead.letter(모션 워커), reason(렌더러), detail(FastAPI) 가운데 있는 이유를 꺼낸다."""
    try:
        body = json.load(error)
        reason = body.get("payload", body).get("reason") or body.get("detail")
    except (ValueError, AttributeError):
        reason = None
    return f"HTTP {error.code} {reason or error.reason}"


def open_url(stage: str, url: str, body: dict | None = None):
    data = None if body is None else json.dumps(body, ensure_ascii=False).encode()
    request = Request(url, data=data, headers={"Content-Type": "application/json"})
    try:
        return urlopen(request, timeout=HTTP_TIMEOUT_SECONDS)
    except HTTPError as error:
        raise SignPipelineError(stage, failure_reason(error)) from error
    except (OSError, HTTPException) as error:
        raise SignPipelineError(stage, f"{url}에 연결할 수 없음 ({error})") from error


def call(stage: str, url: str, body: dict | None = None) -> dict:
    with open_url(stage, url, body) as response:
        try:
            return json.load(response)
        except (OSError, HTTPException, ValueError) as error:
            raise SignPipelineError(stage, f"응답을 읽을 수 없음 ({error})") from error


class SignPipeline:
    def __init__(self):
        self.motion_url = (getenv("MOTION_WORKER_URL") or DEFAULT_MOTION_URL).rstrip(
            "/"
        )
        self.renderer_url = (
            getenv("AVATAR_RENDERER_URL") or DEFAULT_RENDERER_URL
        ).rstrip("/")

    def make(self, gloss: dict) -> SignVideo:
        """sign.gloss 메시지 하나를 영상으로 만든다. 실패하면 SignPipelineError."""
        trace_id = gloss["trace_id"]
        with measured("motion", trace_id) as moving:
            motion = call("모션 워커", f"{self.motion_url}/motion", gloss)
            keypoints = read_keypoints(motion["payload"]["keypoints_key"])
        with measured("avatar", trace_id) as rendering:
            call(
                "렌더러",
                f"{self.renderer_url}/render",
                {"motion": motion, "keypoints": keypoints},
            )
            job = self._wait(trace_id)
            rendering.extra["video_ms"] = job["duration_ms"]
        return SignVideo(
            trace_id=trace_id,
            motion_seconds=moving.seconds,
            render_seconds=rendering.seconds,
            video_seconds=job["duration_ms"] / 1000,
        )

    def download(self, trace_id: str, path: Path) -> None:
        """완성된 영상을 저장한다. 다 받은 뒤에 바꾸므로 끊겨도 전에 있던 영상이 남는다."""
        path.parent.mkdir(parents=True, exist_ok=True)
        part = path.with_suffix(".part")
        try:
            url = f"{self._job_url(trace_id)}/video"
            with open_url("영상 받기", url) as response, part.open("wb") as file:
                shutil.copyfileobj(response, file)
                expected = int(response.headers["Content-Length"])
            if part.stat().st_size != expected:
                raise SignPipelineError("영상 받기", "전송이 중간에 끊김")
            os.replace(part, path)
        except (OSError, HTTPException) as error:
            raise SignPipelineError("영상 받기", str(error)) from error
        finally:
            part.unlink(missing_ok=True)

    def _job_url(self, trace_id: str) -> str:
        return f"{self.renderer_url}/render/{quote(trace_id, safe='')}"

    def _wait(self, trace_id: str) -> dict:
        deadline = monotonic() + RENDER_TIMEOUT_SECONDS
        while monotonic() < deadline:
            job = call("렌더러", self._job_url(trace_id))
            if job["status"] == "done":
                return job
            if job["status"] == "failed":
                raise SignPipelineError("렌더러", job["reason"])
            sleep(POLL_SECONDS)
        raise SignPipelineError(
            "렌더러", f"{RENDER_TIMEOUT_SECONDS}초 안에 끝나지 않음"
        )
