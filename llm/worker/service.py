"""text.clean 메시지 하나를 sign.gloss로 바꾼다. HTTP와 (나중에) Kafka가 같이 쓰는 함수.

순서: 받은 메시지 검사 → 글로스 만들기(translate) → 결과 검사 → sign.gloss 만들기.
translate는 가짜 답(fake_translate, 비용 0)이나 Claude(claude.py) 가운데 하나다.

실패는 버리지 않고 dead.letter 모양으로 돌려준다 (모션 워커와 같은 방식).
- schema_validation: 받은 메시지가 잘못됨. 다시 보내도 같으므로 다시 시도하지 않는다.
- processing: 글로스를 만들지 못했거나 만든 글로스가 규칙에 맞지 않음.
"""

from __future__ import annotations

import json
import logging
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Annotated, Any, Literal
from uuid import UUID, uuid4

from pydantic import (
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    ValidationError,
    model_validator,
)

from llm.vocab.check_vocab import load_vocab

logger = logging.getLogger(__name__)


class Strict(BaseModel):
    """shared/schemas처럼 모르는 필드와 다른 타입("100" 같은 글자 숫자)을 받지 않는다."""

    model_config = ConfigDict(extra="forbid", strict=True)


class TextSegment(Strict):
    text: str
    start_ms: Annotated[int, Field(ge=0)]
    end_ms: Annotated[int, Field(ge=0)]
    page: dict[str, Any] | None = None  # 책 위치. 서버가 이미 검사했고 여기서는 쓰지 않는다

    @model_validator(mode="after")
    def check(self):
        if not self.text.strip():
            raise ValueError("text가 비어 있음")
        if self.start_ms > self.end_ms:
            raise ValueError("start_ms > end_ms")
        return self


class TextClean(Strict):
    msg_id: UUID
    source: Literal["server"]
    created_at: AwareDatetime
    trace_id: Annotated[str, Field(min_length=1)]
    payload: TextSegment


class Sign(Strict):
    gloss: Annotated[str, StringConstraints(pattern=r"^[A-Z][A-Z0-9-]*$")]
    type: Literal["word", "fingerspell"]

    @model_validator(mode="after")
    def check(self):
        if self.type == "fingerspell" and not self.gloss.isalpha():
            raise ValueError(f"{self.gloss}: 지문자는 영어 대문자만 쓸 수 있음")
        return self


class Translation(Strict):
    """translate가 돌려주는 글로스 한 문장."""

    signs: Annotated[list[Sign], Field(min_length=1)]
    sentence_type: Literal["statement", "yn_question", "wh_question", "negation"]


def fake_translate(text: str) -> Translation:
    """어떤 문장이 와도 같은 답을 준다. 서버 연결을 시험하는 용도이고 번역이 아니다."""
    words = ("SHINE", "SMALL", "STAR")
    return Translation(
        signs=[Sign(gloss=word, type="word") for word in words],
        sentence_type="statement",
    )


@dataclass(frozen=True)
class Outcome:
    """ok면 message는 sign.gloss, 아니면 dead.letter."""

    ok: bool
    message: dict
    error_type: str | None = None


def envelope(trace_id: str, payload: dict) -> dict:
    return {
        "msg_id": str(uuid4()),
        "source": "llm",
        "created_at": datetime.now(UTC).isoformat().replace("+00:00", "Z"),
        "trace_id": trace_id,
        "payload": payload,
    }


def reasons(error: ValidationError) -> str:
    """검사 오류를 "payload.end_ms: Field required; ..." 한 줄로 만든다. 받은 값은 넣지 않는다."""
    return "; ".join(
        ": ".join(filter(None, (".".join(map(str, e["loc"])), e["msg"])))
        for e in error.errors()
    )


class GlossWorker:
    def __init__(self, translate: Callable[[str], Translation] = fake_translate):
        self.translate = translate
        rows, _ = load_vocab()
        self.vocab = {row["gloss"] for row in rows}

    def handle(self, raw: bytes) -> Outcome:
        try:
            original = json.loads(raw)
        except (ValueError, RecursionError):
            return self._fail(None, "schema_validation", "JSON으로 읽을 수 없음")

        payload = original.get("payload") if isinstance(original, dict) else None
        if isinstance(payload, dict) and payload.get("type") == "image_text":
            reason = "카메라 이미지(image_text)는 아직 처리하지 않음"
            return self._fail(original, "schema_validation", reason)
        try:
            message = TextClean.model_validate_json(raw)
        except ValidationError as error:
            return self._fail(original, "schema_validation", reasons(error))

        try:
            translation = self.translate(message.payload.text)
            self._check_vocab(translation)
        except ValidationError as error:  # LLM의 답이 약속한 모양이 아님
            return self._fail(original, "processing", f"글로스 모양 오류: {reasons(error)}")
        except Exception as error:  # noqa: BLE001 - 어떤 실패든 이유를 서버에 돌려준다
            return self._fail(
                original, "processing", f"{type(error).__name__}: {error}"
            )

        times = {key: getattr(message.payload, key) for key in ("start_ms", "end_ms")}
        return Outcome(
            True, envelope(message.trace_id, translation.model_dump() | times)
        )

    def _check_vocab(self, translation: Translation) -> None:
        """word 글로스는 어휘 100개 안에 있어야 한다. 밖이면 모션 워커가 동작을 찾지 못한다."""
        unknown = [
            sign.gloss
            for sign in translation.signs
            if sign.type == "word" and sign.gloss not in self.vocab
        ]
        if unknown:
            raise ValueError(f"어휘 100개에 없는 글로스: {', '.join(unknown)}")

    def _fail(self, original: Any, error_type: str, reason: str) -> Outcome:
        """실패 기록. 원본 trace_id를 쓸 수 있으면 그대로, 아니면 새 uuid (shared/schemas/README.md)."""
        fields = original if isinstance(original, dict) else {}
        msg_id, trace_id = fields.get("msg_id"), fields.get("trace_id")
        trace_id = trace_id if isinstance(trace_id, str) and trace_id else None
        payload = fields.get("payload")
        if isinstance(payload, dict) and "image_b64" in payload:  # 이미지는 남기지 않는다
            original = fields | {"payload": payload | {"image_b64": "<removed>"}}
        failure = envelope(
            trace_id or str(uuid4()),
            {
                "reason": reason,
                "error_type": error_type,
                "original_topic": "text.clean",
                "original_message": "<omitted: input is not valid UTF-8 JSON>"
                if original is None
                else json.dumps(original, ensure_ascii=False),
                "original_msg_id": msg_id if isinstance(msg_id, str) else None,
                "original_trace_id": trace_id,
                "retry_count": 0,
                "failed_stage": "llm",
            },
        )
        logger.warning("글로스 실패 (trace_id %s): %s", failure["trace_id"], reason)
        return Outcome(False, failure, error_type)
