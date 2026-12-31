"""동요 가사를 한 줄씩 실제 모듈에 보내 수어 영상으로 만든다 (1차 직접 호출).

순서: 가사 한 줄(text.clean) → 글로스 변환 POST /gloss → 모션 워커, 렌더러(sign_pipeline.py) → 영상 저장
앞 줄의 영상을 만드는 동안 다음 줄의 글로스를 미리 받아 기다리는 시간을 줄인다.

환경 변수 GLOSS_WORKER_URL: 글로스 변환 주소. 비어 있으면 서버는 미리 만든 영상만 보여 준다.
"""

import logging
from concurrent.futures import Future, ThreadPoolExecutor
from dataclasses import dataclass
from math import ceil
from os import getenv
from time import monotonic

from server.routers.sign_videos import sign_video_path
from server.sign_pipeline import SignPipeline, SignPipelineError, call
from server.text_normalization import to_text_clean

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class Lyric:
    trace_id: str  # 가사를 만든 쪽이 정하고 영상까지 그대로 유지한다
    text: str
    start_ms: int
    end_ms: int


@dataclass(frozen=True)
class SignedLine:
    line_no: int  # 1부터 센다
    gloss: list[str]


def gloss_worker_url() -> str:
    return (getenv("GLOSS_WORKER_URL") or "").rstrip("/")


def request_gloss(lyric: Lyric) -> dict:
    """가사 한 줄을 정규화해 글로스로 바꾼다."""
    payload = {"text": lyric.text, "start_ms": lyric.start_ms, "end_ms": lyric.end_ms}
    message = to_text_clean(
        {"source": "audio", "trace_id": lyric.trace_id, "payload": payload}
    )
    gloss = call("글로스 변환", f"{gloss_worker_url()}/gloss", message)
    if gloss["trace_id"] != lyric.trace_id:
        raise SignPipelineError("글로스 변환", "응답의 trace_id가 요청과 다름")
    return gloss


def gloss_words(gloss: dict) -> list[str]:
    """앱이 보여 줄 글로스. 이름은 원고처럼 fs-PINOCCHIO로 적는다."""
    return [
        f"fs-{sign['gloss']}" if sign["type"] == "fingerspell" else sign["gloss"]
        for sign in gloss["payload"]["signs"]
    ]


class SongConversion:
    """곡 하나의 변환. run()이 뒤에서 도는 동안 다른 요청이 진행 상태를 읽는다."""

    def __init__(self, lyrics: list[Lyric]):
        self.lyrics = lyrics
        self.signed: list[SignedLine] = []
        self.gloss_ready = False
        self.seconds: float | None = None  # 접수부터 끝날 때까지 걸린 시간
        self._lines_done = 0
        self._started = self._line_done_at = monotonic()

    @property
    def failed(self) -> list[int]:
        """끝난 뒤 영상이 없는 줄 번호."""
        signed = {line.line_no for line in self.signed}
        return [no for no in range(1, len(self.lyrics) + 1) if no not in signed]

    def run(self) -> None:
        try:
            with ThreadPoolExecutor(max_workers=1) as pool:
                glosses = [pool.submit(request_gloss, lyric) for lyric in self.lyrics]
                for line_no, gloss in enumerate(glosses, start=1):
                    self._make_line(line_no, gloss)
                    self._line_done_at = monotonic()
                    self._lines_done = line_no
        finally:  # 예상하지 못한 오류로 멈춰도 앱에 계속 처리 중으로 보이지 않게 한다
            self.seconds = monotonic() - self._started

    def _make_line(self, line_no: int, future: Future[dict]) -> None:
        """한 줄을 영상으로 만든다. 실패하면 이유를 남기고 다음 줄을 계속한다."""
        trace_id = self.lyrics[line_no - 1].trace_id
        try:
            gloss = future.result()
            words = gloss_words(gloss)
            self.gloss_ready = True
            pipeline = SignPipeline()
            pipeline.make(gloss)
            pipeline.download(trace_id, sign_video_path(trace_id))
        except (SignPipelineError, LookupError, TypeError) as error:
            # LookupError, TypeError: 모듈의 응답 모양이 약속과 다를 때
            logger.warning(
                "동요 %d번째 줄 실패 (trace_id %s): %r", line_no, trace_id, error
            )
        else:
            self.signed.append(SignedLine(line_no, words))

    def seconds_left(self) -> int | None:
        """지금까지 줄마다 걸린 시간으로 남은 시간을 짐작한다. 끝난 줄이 없으면 알 수 없다."""
        done = self._lines_done
        if not done:
            return None
        per_line = (self._line_done_at - self._started) / done
        waited = monotonic() - self._line_done_at
        return max(1, ceil(per_line * (len(self.lyrics) - done) - waited))
