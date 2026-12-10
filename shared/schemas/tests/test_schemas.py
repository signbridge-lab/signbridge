"""shared/schemas 검증 테스트.

- 스키마 파일이 JSON Schema 2020-12 문법에 맞는지
- examples/valid/ 의 예시는 통과하고, examples/invalid/ 의 예시는 떨어지는지
- 스키마로 표현하기 어려운 규칙(trace_id와 Redis 키 일치, 구간 순서)을 따로 확인

예시 파일 이름은 "<토픽>.<설명>.json" 이다. 앞부분 토픽 이름으로 검사할 스키마를 고른다.
실행: pip install -r shared/schemas/requirements.txt && pytest shared/schemas
"""

import json
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator
from referencing import Registry, Resource

ROOT = Path(__file__).resolve().parent.parent
TOPICS = [
    "input.raw",
    "text.clean",
    "sign.gloss",
    "sign.motion",
    "metrics",
    "dead.letter",
]


def _load(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def _schema_files() -> list[Path]:
    return [
        ROOT / "envelope.schema.json",
        *sorted((ROOT / "topics").glob("*.schema.json")),
    ]


def _registry() -> Registry:
    resources = [Resource.from_contents(_load(p)) for p in _schema_files()]
    return Registry().with_resources((r.id(), r) for r in resources)


REGISTRY = _registry()


def validator_for(topic: str) -> Draft202012Validator:
    schema = _load(ROOT / "topics" / f"{topic}.schema.json")
    return Draft202012Validator(
        schema, registry=REGISTRY, format_checker=Draft202012Validator.FORMAT_CHECKER
    )


def topic_of(path: Path) -> str:
    matches = [t for t in TOPICS if path.name.startswith(t + ".")]
    assert matches, f"{path.name}: 파일 이름이 토픽 이름으로 시작해야 한다"
    return max(matches, key=len)


VALID = sorted((ROOT / "examples" / "valid").glob("*.json"))
INVALID = sorted((ROOT / "examples" / "invalid").glob("*.json"))


def test_date_time_format_is_checked():
    # rfc3339-validator가 없으면 jsonschema가 date-time 검사를 조용히 건너뛴다
    assert "date-time" in Draft202012Validator.FORMAT_CHECKER.checkers, (
        "pip install -r shared/schemas/requirements.txt"
    )


def test_every_topic_has_a_schema():
    for topic in TOPICS:
        assert (ROOT / "topics" / f"{topic}.schema.json").exists(), topic


@pytest.mark.parametrize("path", _schema_files(), ids=lambda p: p.name)
def test_schema_is_valid_json_schema(path):
    Draft202012Validator.check_schema(_load(path))


def test_every_topic_has_a_valid_example():
    covered = {topic_of(p) for p in VALID}
    assert covered == set(TOPICS)


@pytest.mark.parametrize("path", VALID, ids=lambda p: p.name)
def test_valid_examples_pass(path):
    errors = list(validator_for(topic_of(path)).iter_errors(_load(path)))
    assert not errors, [e.message for e in errors]


@pytest.mark.parametrize("path", INVALID, ids=lambda p: p.name)
def test_invalid_examples_fail(path):
    assert not validator_for(topic_of(path)).is_valid(_load(path))


@pytest.mark.parametrize("path", VALID, ids=lambda p: p.name)
def test_extra_rules(path):
    """JSON Schema로 표현하기 어려운 규칙."""
    msg = _load(path)
    payload = msg["payload"]
    if "start_ms" in payload:
        assert payload["start_ms"] <= payload["end_ms"]
    if topic_of(path) == "sign.motion":
        assert payload["keypoints_key"] == f"motion:{msg['trace_id']}"
        for seg in payload["segments"]:
            assert seg["start_frame"] <= seg["end_frame"]
