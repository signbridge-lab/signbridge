"""check_output() 가 출력 스키마를 어긴 답을 통과시키지 않는지 확인한다 (API 호출 없음)."""

import json
import typing

import pytest

from llm.model_compare.compare import (
    OUTPUT_SCHEMA,
    SENTENCE_TYPES,
    GlossOutput,
    check_output,
)

VOCAB = ["CAT", "SAD", "TODAY"]


def run(data) -> dict:
    return check_output(json.dumps(data), VOCAB)


def test_good_output_passes():
    out = run({
        "signs": [{"gloss": "TODAY", "type": "word"}, {"gloss": "MARY", "type": "fingerspell"}],
        "sentence_type": "statement",
    })
    assert out["schema_ok"] is True
    assert out["gloss"] == "TODAY MARY(fs)"
    assert out["oov"] == ""


@pytest.mark.parametrize(
    "data",
    [
        {"signs": [{"gloss": "CAT"}], "sentence_type": "statement"},  # type 빠짐
        {"signs": [{"gloss": "CAT", "type": "verb"}], "sentence_type": "statement"},  # type 값 오류
        {"signs": [{"gloss": "CAT", "type": None}], "sentence_type": "statement"},
        {"signs": [{"type": "word"}], "sentence_type": "statement"},  # gloss 빠짐
        {"signs": [{"gloss": "cat", "type": "word"}], "sentence_type": "statement"},  # 소문자
        {"signs": [{"gloss": "CAT", "type": "word", "x": 1}], "sentence_type": "statement"},  # 남는 필드
        {"signs": [], "sentence_type": "statement"},  # 빈 목록
        {"signs": [{"gloss": "CAT", "type": "word"}]},  # sentence_type 빠짐
        {"signs": [{"gloss": "CAT", "type": "word"}], "sentence_type": "question"},  # 값 오류
        {"signs": [{"gloss": "CAT", "type": "word"}], "sentence_type": "statement", "extra": 1},
        {"signs": "CAT", "sentence_type": "statement"},  # 목록이 아님
        ["CAT"],  # 객체가 아님
    ],
)
def test_bad_output_fails(data):
    out = run(data)
    assert out["schema_ok"] is False
    assert out["error"]


def test_not_json_fails():
    assert check_output("CAT SAD", VOCAB)["schema_ok"] is False


def test_oov_word_is_reported_but_schema_ok():
    out = run({"signs": [{"gloss": "DOG", "type": "word"}], "sentence_type": "statement"})
    assert out["schema_ok"] is True
    assert out["oov"] == "DOG"


def test_pydantic_model_matches_output_schema():
    """모델에게 보내는 OUTPUT_SCHEMA 와 검사용 pydantic 모델의 허용 값이 같아야 한다."""
    sign_props = OUTPUT_SCHEMA["properties"]["signs"]["items"]["properties"]
    assert sign_props["type"]["enum"] == ["word", "fingerspell"]
    assert OUTPUT_SCHEMA["properties"]["sentence_type"]["enum"] == SENTENCE_TYPES
    allowed = typing.get_args(GlossOutput.model_fields["sentence_type"].annotation)
    assert list(allowed) == SENTENCE_TYPES
