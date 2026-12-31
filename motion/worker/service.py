"""sign.gloss 메시지 하나를 sign.motion으로 바꾼다. HTTP와 (나중에) Kafka가 같이 쓰는 함수.

순서: 검사 → 단어 동작 읽기 → 이어 붙이기 → Redis 저장 → sign.motion 만들기.
좌표는 여기서 바꾸지 않는다. 클립 폴더가 이미 내보낼 좌표로 만들어져 있고(`build_pack.py --coords`),
그 폴더에 적힌 좌표 이름을 문서의 `coords`·`version`에 그대로 적는다.

실패는 버리지 않고 dead.letter 모양으로 돌려준다 (지침서 4.7).
- schema_validation: JSON이 아님, 스키마에 안 맞음, 어휘에 없는 word 글로스. 다시 시도하지 않는다.
- processing: 클립을 못 읽음, Redis 저장 실패 등. 3번 다시 시도한 뒤 실패로 남긴다.

1차(지문자 데이터 없음): type=fingerspell인 단어는 건너뛰고 metrics의 extra에 남긴다.
"""

from __future__ import annotations

import json
import logging
import time
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

from jsonschema import Draft202012Validator
from referencing import Registry, Resource

from motion.worker.clips import ClipStore
from motion.worker.concat import concatenate, gap_frames
from motion.worker.keystore import KeyStore, key_for
from motion.worker.transform import VERSIONS, check_coords

SCHEMA_ROOT = Path(__file__).resolve().parents[2] / "shared" / "schemas"
INPUT, OUTPUT, FAILURES, METRICS = "sign.gloss", "sign.motion", "dead.letter", "metrics"
STAGE = "motion"
RETRIES = 3
DEFAULT_GAP_SECONDS = 0.2
logger = logging.getLogger(__name__)


def validators(schema_root: Path = SCHEMA_ROOT) -> dict[str, Draft202012Validator]:
    paths = [
        schema_root / "envelope.schema.json",
        *(schema_root / "topics").glob("*.schema.json"),
    ]
    schemas = {p.name: json.loads(p.read_text(encoding="utf-8")) for p in paths}
    registry = Registry().with_resources(
        (schema["$id"], Resource.from_contents(schema)) for schema in schemas.values()
    )
    return {
        topic: Draft202012Validator(
            schemas[f"{topic}.schema.json"],
            registry=registry,
            format_checker=Draft202012Validator.FORMAT_CHECKER,
        )
        for topic in (INPUT, OUTPUT, FAILURES, METRICS)
    }


def now() -> str:
    return datetime.now(UTC).isoformat().replace("+00:00", "Z")


def envelope(trace_id: str, payload: dict) -> dict:
    return {
        "msg_id": str(uuid4()),
        "source": STAGE,
        "created_at": now(),
        "trace_id": trace_id,
        "payload": payload,
    }


def reject_non_json_number(value):
    raise ValueError(f"JSON에 없는 숫자: {value}")


def dead_letter(
    message, raw_text: str, error_type: str, reason: str, retry_count: int
) -> dict:
    """실패 기록. 원본 trace_id를 쓸 수 있으면 그대로, 아니면 새 uuid (shared/schemas/README.md)."""
    msg_id = message.get("msg_id") if isinstance(message, dict) else None
    trace_id = message.get("trace_id") if isinstance(message, dict) else None
    msg_id = msg_id if isinstance(msg_id, str) else None
    trace_id = trace_id if isinstance(trace_id, str) and trace_id else None
    return envelope(
        trace_id or str(uuid4()),
        {
            "reason": reason,
            "error_type": error_type,
            "original_topic": INPUT,
            "original_message": raw_text,
            "original_msg_id": msg_id,
            "original_trace_id": trace_id,
            "retry_count": retry_count,
            "failed_stage": STAGE,
        },
    )


@dataclass
class Outcome:
    """ok면 message는 sign.motion, 아니면 dead.letter. metrics는 이 요청이 남긴 지표 메시지들."""

    ok: bool
    message: dict
    error_type: str | None = None
    metrics: list[dict] = field(default_factory=list)


class MotionWorker:
    def __init__(
        self,
        clips: ClipStore,
        keystore: KeyStore,
        gap_seconds: float = DEFAULT_GAP_SECONDS,
        schema_root: Path = SCHEMA_ROOT,
    ):
        self.clips = clips
        self.coords = check_coords(clips.coords)
        self.keystore = keystore
        self.gap = gap_frames(gap_seconds, clips.fps)
        self.schema = validators(schema_root)

    def handle(self, raw: bytes | str | dict) -> Outcome:
        started = time.monotonic()
        if isinstance(raw, dict):
            message, raw_text = raw, json.dumps(raw, ensure_ascii=False)
        else:
            try:
                raw_text = raw.decode("utf-8") if isinstance(raw, bytes) else raw
                message = json.loads(raw_text, parse_constant=reject_non_json_number)
            except (ValueError, RecursionError):
                raw_text = "<omitted: input is not valid UTF-8 JSON>"
                return self._fail(
                    None, raw_text, "schema_validation", "JSON으로 읽을 수 없음", 0
                )

        errors = self._input_errors(message)
        if errors:
            return self._fail(
                message, raw_text, "schema_validation", "; ".join(errors), 0
            )

        trace_id, payload = message["trace_id"], message["payload"]
        metrics = [self._metric(trace_id, "start")]
        words = [s["gloss"] for s in payload["signs"] if s["type"] == "word"]
        skipped = [s["gloss"] for s in payload["signs"] if s["type"] == "fingerspell"]
        if not words:
            reason = "지문자뿐이라 만들 동작이 없음 (1차는 지문자 동작 없음)"
            return self._fail(message, raw_text, "processing", reason, 0, metrics)

        for attempt in range(RETRIES + 1):
            try:
                output, extra = self._build(trace_id, payload["sentence_type"], words)
            except Exception as error:  # noqa: BLE001 - 어떤 실패든 3번 뒤 dead.letter로 남긴다
                logger.warning(
                    "sign.motion 만들기 실패 (%d번째): %r", attempt + 1, error
                )
                if attempt == RETRIES:
                    reason = f"{type(error).__name__}: {error}"
                    return self._fail(
                        message, raw_text, "processing", reason, RETRIES, metrics
                    )
            else:
                break

        if skipped:
            extra["skipped_fingerspell"] = skipped
        duration_ms = round((time.monotonic() - started) * 1000)
        metrics.append(
            self._metric(trace_id, "done", duration_ms=duration_ms, extra=extra)
        )
        return Outcome(True, output, metrics=metrics)

    def _input_errors(self, message) -> list[str]:
        errors = [
            f"{e.json_path}: {e.message}"
            for e in sorted(
                self.schema[INPUT].iter_errors(message), key=lambda e: e.json_path
            )
        ]
        if errors:
            return errors
        payload = message["payload"]
        if payload["start_ms"] > payload["end_ms"]:
            errors.append("start_ms > end_ms")
        known = self.clips.glosses()
        for sign in payload["signs"]:
            if sign["type"] == "word" and sign["gloss"] not in known:
                errors.append(f"{sign['gloss']}: 모션 DB에 없는 word 글로스")
        return errors

    def _build(
        self, trace_id: str, sentence_type: str, words: list[str]
    ) -> tuple[dict, dict]:
        clips = [self.clips.get(gloss) for gloss in words]
        frames, segments = concatenate(clips, self.gap)
        document = {
            "version": VERSIONS[self.coords],
            "trace_id": trace_id,
            "fps": self.clips.fps,
            "frame_count": len(frames),
            "coords": self.coords,
            "frames": frames,
        }
        key, size = self.keystore.put(trace_id, document)
        output = envelope(
            trace_id,
            {
                "fps": self.clips.fps,
                "sentence_type": sentence_type,
                "segments": segments,
                "keypoints_key": key,
            },
        )
        self.schema[OUTPUT].validate(output)
        if key != key_for(trace_id):
            raise ValueError("keypoints_key != motion:<trace_id>")
        return output, {"frames": len(frames), "keypoints_bytes": size}

    def _metric(self, trace_id: str, event: str, **more) -> dict:
        metric = envelope(trace_id, {"stage": STAGE, "event": event, **more})
        logger.info("metrics %s", json.dumps(metric, ensure_ascii=False))
        return metric

    def _fail(
        self, message, raw_text, error_type, reason, retry_count, metrics=None
    ) -> Outcome:
        failure = dead_letter(message, raw_text, error_type, reason, retry_count)
        logger.warning("dead.letter %s", json.dumps(failure, ensure_ascii=False))
        metrics = [*(metrics or []), self._metric(failure["trace_id"], "fail")]
        return Outcome(False, failure, error_type, metrics)
