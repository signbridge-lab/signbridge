"""문장이 단계마다 걸린 시간을 남기고 표로 보여 준다 (1차 직접 호출).

1차에는 Kafka를 거치지 않으므로 metrics 토픽에 보낼 메시지를 파일에 한 줄씩 쌓는다. Kafka로
바꾼 뒤에도 같은 메시지를 쓴다. 저장소 루트에서 실행하면 지금까지 쌓인 기록으로 표를 만든다.

    python -m server.stage_times
"""

import json
import logging
from collections import defaultdict
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from statistics import median
from time import monotonic
from uuid import uuid4

from server.paths import sign_video_dir

logger = logging.getLogger(__name__)

STAGES = {"motion": "모션 만들기", "avatar": "렌더링"}


def log_path() -> Path:
    """Compose의 서버가 쓸 수 있는 폴더는 여기뿐이다. .mp4가 아니라서 앱에는 나가지 않는다."""
    return sign_video_dir() / "stage-times.jsonl"


@dataclass
class Stage:
    seconds: float = 0.0
    extra: dict = field(default_factory=dict)  # 끝났을 때 함께 남길 값


@contextmanager
def measured(stage: str, trace_id: str) -> Iterator[Stage]:
    """감싼 부분의 시작과 끝을 남긴다. 실패하면 fail을 남기고 오류는 그대로 보낸다."""
    result = Stage()
    _record(trace_id, {"stage": stage, "event": "start"})
    started = monotonic()
    try:
        yield result
    except Exception:
        _record(trace_id, {"stage": stage, "event": "fail"})
        raise
    result.seconds = monotonic() - started
    done = {"stage": stage, "event": "done"}
    done["duration_ms"] = round(result.seconds * 1000)
    if result.extra:
        done["extra"] = result.extra
    _record(trace_id, done)


def _record(trace_id: str, payload: dict) -> None:
    """측정용이라 기록하지 못해도 영상은 계속 만든다."""
    message = {
        "msg_id": str(uuid4()),
        "source": "server",
        "created_at": datetime.now(UTC).isoformat().replace("+00:00", "Z"),
        "trace_id": trace_id,
        "payload": payload,
    }
    path = log_path()
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a", encoding="utf-8") as file:
            file.write(json.dumps(message, ensure_ascii=False) + "\n")
    except OSError as error:
        logger.warning("처리 시간을 기록하지 못함: %s", error)


def report(messages: list[dict]) -> str:
    """단계마다 걸린 시간을 마크다운 표로 만든다."""
    seconds, failed = defaultdict(list), defaultdict(int)
    video_seconds = 0.0
    for message in messages:
        payload = message["payload"]
        stage = payload["stage"]
        if payload["event"] == "fail":
            failed[stage] += 1
        if payload["event"] == "done":
            seconds[stage].append(payload["duration_ms"] / 1000)
            video_seconds += payload.get("extra", {}).get("video_ms", 0) / 1000

    lines = ["| 단계 | 완료 | 실패 | 중앙값 | 최댓값 |", "| --- | --- | --- | --- | --- |"]
    for stage, name in STAGES.items():
        times = seconds[stage]
        middle, longest = (
            (f"{median(times):.2f}초", f"{max(times):.2f}초") if times else ("-", "-")
        )
        lines.append(f"| {name} | {len(times)} | {failed[stage]} | {middle} | {longest} |")
    if video_seconds:
        speed = sum(seconds["avatar"]) / video_seconds
        lines += ["", f"영상 1초를 렌더링하는 데 평균 {speed:.2f}초"]
    return "\n".join(lines)


def main() -> int:
    path = log_path()
    if not path.is_file():
        print(f"기록이 없음: {path}")
        return 1
    print(report([json.loads(line) for line in path.read_text("utf-8").splitlines()]))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
