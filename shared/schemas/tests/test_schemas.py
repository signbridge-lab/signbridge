"""shared/schemas 검증 테스트.

- 스키마 파일이 JSON Schema 2020-12 문법에 맞는지
- examples/valid/ 의 예시는 통과하고, examples/invalid/ 의 예시는 떨어지는지
- examples/invalid-runtime/ 의 예시는 스키마는 통과하지만 실행 시 검사(extra_rule_errors)에서 떨어지는지
- 스키마로 표현하기 어려운 규칙(trace_id와 Redis 키 일치, 구간 순서, 어휘 100개, dead.letter trace_id)을 따로 확인

예시 파일 이름은 "<토픽>.<설명>.json" 이다. 앞부분 토픽 이름으로 검사할 스키마를 고른다.
실행: pip install -r shared/schemas/requirements.txt && pytest shared/schemas
"""

import csv
import json
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator
from referencing import Registry, Resource

ROOT = Path(__file__).resolve().parent.parent
# 어휘 100개 기준 파일 (박은서·황유민). 위치가 바뀌면 여기만 고친다
VOCAB_CSV = ROOT.parent.parent / "llm" / "vocab" / "vocab_100.csv"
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
        ROOT / "motion-keypoints.schema.json",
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


def keypoints_document(**change) -> dict:
    """값을 모두 0으로 채운 키포인트 문서. 실제 키포인트는 레포에 넣지 않는다."""
    sizes = {"pose": 132, "pose_world": 99, "blendshapes": 52}
    hands = ["left_hand", "right_hand", "left_hand_world", "right_hand_world"]
    frame = {name: [0.0] * size for name, size in sizes.items()}
    frame |= {name: [0.0] * 63 if "right" in name else None for name in hands}
    document = {"version": 0, "coords": "mediapipe-raw", "trace_id": "a", "fps": 30}
    return document | {"frame_count": 2, "frames": [frame, None]} | change


@pytest.mark.parametrize(
    ("change", "ok"),
    [
        ({}, True),
        ({"coords": "shoulder-v1", "version": 1}, True),
        ({"coords": "shoulder-v1"}, False),
        ({"version": 1}, False),
        ({"coords": "shoulder", "version": 1}, False),
        ({"fps": 25}, False),
        ({"frames": [{"pose": [0.0]}, None]}, False),
    ],
)
def test_keypoints_document(change, ok):
    schema = _load(ROOT / "motion-keypoints.schema.json")
    assert Draft202012Validator(schema).is_valid(keypoints_document(**change)) == ok


def load_vocab(path: Path = VOCAB_CSV) -> frozenset[str]:
    with path.open(encoding="utf-8-sig", newline="") as f:
        return frozenset(row["gloss"].strip() for row in csv.DictReader(f))


VOCAB = load_vocab()


def test_vocab_has_100_unique_glosses():
    with VOCAB_CSV.open(encoding="utf-8-sig", newline="") as f:
        glosses = [row["gloss"].strip() for row in csv.DictReader(f)]
    assert len(glosses) == 100
    assert len(set(glosses)) == 100


def extra_rule_errors(msg: dict) -> list[str]:
    """JSON Schema로 표현하기 어려운 규칙. 서버·워커도 스키마 검사 뒤에 같은 검사를 해야 한다."""
    errors = []
    payload = msg["payload"]
    if "start_ms" in payload and payload["start_ms"] > payload["end_ms"]:
        errors.append("start_ms > end_ms")
    if (
        "keypoints_key" in payload
        and payload["keypoints_key"] != f"motion:{msg['trace_id']}"
    ):
        errors.append("keypoints_key != motion:<trace_id>")
    for seg in payload.get("segments", []):
        if seg["start_frame"] > seg["end_frame"]:
            errors.append(f"{seg['gloss']}: start_frame > end_frame")
    for sign in payload.get("signs", []):
        if sign["type"] == "word" and sign["gloss"] not in VOCAB:
            errors.append(f"{sign['gloss']}: 어휘 100개에 없는 word 글로스")
    page = payload.get("page")
    if page and "region_total" in page and page["region_no"] > page["region_total"]:
        errors.append("page.region_no > page.region_total")
    original_trace_id = payload.get("original_trace_id")
    if original_trace_id is not None and original_trace_id != msg["trace_id"]:
        errors.append("original_trace_id != 봉투 trace_id")
    return errors


INVALID_RUNTIME = sorted((ROOT / "examples" / "invalid-runtime").glob("*.json"))


@pytest.mark.parametrize("path", VALID, ids=lambda p: p.name)
def test_valid_examples_pass_extra_rules(path):
    assert extra_rule_errors(_load(path)) == []


@pytest.mark.parametrize("path", INVALID_RUNTIME, ids=lambda p: p.name)
def test_runtime_invalid_examples_pass_schema_but_fail_extra_rules(path):
    msg = _load(path)
    assert validator_for(topic_of(path)).is_valid(msg), "스키마는 통과해야 한다"
    assert extra_rule_errors(msg), "실행 시 검사에서는 떨어져야 한다"
