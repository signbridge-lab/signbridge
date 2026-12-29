"""렌더링 요청을 줄 세워 하나씩 영상으로 만들고 서버에 올린다.

모션 워커와 같은 실패 구분을 쓴다 (지침서 4.7).
- schema_validation: 형식이 안 맞음. 다시 시도하지 않는다.
- processing: 그리기·업로드 실패. 3번 다시 시도한 뒤 실패로 남긴다.
아바타는 메시지 봉투의 `source`에 없으므로 metrics·dead.letter는 서버가 이 결과를 보고 대신 남긴다.
"""

from __future__ import annotations

import json
import logging
import time
import urllib.request
from collections import OrderedDict
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass
from pathlib import Path
from threading import Lock
from urllib.parse import quote

from jsonschema import Draft202012Validator
from referencing import Registry, Resource

from avatar.renderer.keypoints import FPS, InvalidMotion, SignMotion, read_motion

SCHEMA_ROOT = Path(__file__).resolve().parents[2] / "shared" / "schemas"
RETRIES = 3
KEPT_JOBS = 500
UPLOAD_TIMEOUT_SECONDS = 30
logger = logging.getLogger(__name__)


@dataclass
class Job:
    trace_id: str
    status: str = "queued"  # queued → rendering → done | failed
    error_type: str | None = None
    reason: str | None = None
    retry_count: int = 0
    frames: int | None = None
    duration_ms: int | None = None  # 영상 길이
    render_ms: int | None = None  # 만들고 올리는 데 걸린 시간
    uploaded: bool = False


class Busy(RuntimeError):
    """같은 trace_id를 이미 처리하고 있다."""


def motion_validator(root: Path = SCHEMA_ROOT) -> Draft202012Validator:
    paths = [root / "envelope.schema.json", *(root / "topics").glob("*.schema.json")]
    schemas = {p.name: json.loads(p.read_text(encoding="utf-8")) for p in paths}
    registry = Registry().with_resources(
        (schema["$id"], Resource.from_contents(schema)) for schema in schemas.values()
    )
    return Draft202012Validator(
        schemas["sign.motion.schema.json"],
        registry=registry,
        format_checker=Draft202012Validator.FORMAT_CHECKER,
    )


def video_name(trace_id: str) -> str:
    """trace_id는 아무 문자열이나 될 수 있으므로 폴더를 벗어나지 못하게 바꾼다."""
    return quote(trace_id, safe="") + ".mp4"


def put_file(url: str, path: Path, trace_id: str) -> None:
    headers = {"Content-Type": "video/mp4", "X-Trace-Id": quote(trace_id, safe="")}
    request = urllib.request.Request(
        url, data=path.read_bytes(), headers=headers, method="PUT"
    )
    with urllib.request.urlopen(request, timeout=UPLOAD_TIMEOUT_SECONDS):
        pass


class RenderQueue:
    """그리기는 스레드 하나에서만 한다 (OpenGL은 만든 스레드에서만 쓸 수 있다)."""

    def __init__(
        self,
        make_renderer: Callable,
        output_dir: Path,
        upload_url: str | None = None,
        upload: Callable[[str, Path, str], None] = put_file,
        retry_wait: float = 1.0,
    ):
        if upload_url and "{trace_id}" not in upload_url:
            raise ValueError("업로드 주소에 {trace_id}가 있어야 한다")
        self.output_dir = output_dir
        self.upload_url, self.upload, self.retry_wait = upload_url, upload, retry_wait
        self._schema = motion_validator()
        self._jobs: OrderedDict[str, Job] = OrderedDict()
        self._lock = Lock()
        self._worker = ThreadPoolExecutor(1, thread_name_prefix="render")
        self._renderer = None
        # 인형 파일이나 OpenGL에 문제가 있으면 첫 요청이 아니라 켤 때 알린다.
        self._worker.submit(self._open, make_renderer).result()

    def _open(self, make_renderer: Callable) -> None:
        self._renderer = make_renderer()

    def close(self) -> None:
        self._worker.shutdown(cancel_futures=True)

    def submit(self, message, keypoints) -> dict:
        """검사만 하고 바로 돌려준다. 형식이 틀리면 InvalidMotion, 처리 중이면 Busy."""
        errors = sorted(self._schema.iter_errors(message), key=lambda e: e.json_path)
        if errors:
            raise InvalidMotion(
                "; ".join(f"{e.json_path}: {e.message}" for e in errors)
            )
        motion = read_motion(message, keypoints)
        with self._lock:
            before = self._jobs.get(motion.trace_id)
            if before and before.status in ("queued", "rendering"):
                raise Busy(motion.trace_id)
            job = self._jobs[motion.trace_id] = Job(motion.trace_id)
            self._jobs.move_to_end(motion.trace_id)
            self._forget_old()
        self._worker.submit(self._run, job, motion)
        return asdict(job)

    def _forget_old(self) -> None:
        finished = [k for k, j in self._jobs.items() if j.status in ("done", "failed")]
        for key in finished[: max(len(self._jobs) - KEPT_JOBS, 0)]:
            del self._jobs[key]

    def status(self, trace_id: str) -> dict | None:
        job = self._jobs.get(trace_id)
        return asdict(job) if job else None

    def video(self, trace_id: str) -> Path | None:
        job = self._jobs.get(trace_id)
        path = self.output_dir / video_name(trace_id)
        return path if job and job.status == "done" and path.is_file() else None

    def _run(self, job: Job, motion: SignMotion) -> None:
        started = time.monotonic()
        job.status = "rendering"
        path = self.output_dir / video_name(job.trace_id)
        try:
            job.frames = self._attempt(job, lambda: self._renderer.render(motion, path))
            if self.upload_url:
                url = self.upload_url.format(trace_id=quote(job.trace_id, safe=""))
                self._attempt(job, lambda: self.upload(url, path, job.trace_id))
                job.uploaded = True
        except Exception as error:
            job.error_type, job.reason = (
                "processing",
                f"{type(error).__name__}: {error}",
            )
            job.status = "failed"
            logger.exception("렌더링 실패 trace_id=%r", job.trace_id)
            return
        job.duration_ms = round(job.frames / FPS * 1000)
        job.render_ms = round((time.monotonic() - started) * 1000)
        job.status = "done"
        logger.info("렌더링 끝 %s", json.dumps(asdict(job), ensure_ascii=False))

    def _attempt(self, job: Job, action: Callable):
        job.retry_count = 0
        while True:
            try:
                return action()
            except Exception:
                if job.retry_count == RETRIES:
                    raise
                job.retry_count += 1
                time.sleep(self.retry_wait * job.retry_count)
