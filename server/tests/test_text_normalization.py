import json
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator
from referencing import Registry, Resource

from server.text_normalization import to_text_clean

SCHEMA_DIR = Path(__file__).resolve().parents[2] / "shared" / "schemas"


def read_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def load_input(source: str) -> dict:
    return read_json(SCHEMA_DIR / "examples" / "valid" / f"input.raw.{source}.json")


@pytest.fixture(scope="module")
def text_clean_validator():
    schema_files = [
        SCHEMA_DIR / "envelope.schema.json",
        *sorted((SCHEMA_DIR / "topics").glob("*.schema.json")),
    ]
    resources = [Resource.from_contents(read_json(path)) for path in schema_files]
    registry = Registry().with_resources(
        (resource.id(), resource) for resource in resources
    )
    return Draft202012Validator(
        read_json(SCHEMA_DIR / "topics" / "text.clean.schema.json"),
        registry=registry,
        format_checker=Draft202012Validator.FORMAT_CHECKER,
    )


@pytest.mark.parametrize("source", ["audio", "subtitle"])
def test_normalizes_whitespace_and_preserves_timing(source):
    message = load_input(source)
    original_text = "  I\t am\n happy!  "
    message["payload"]["text"] = original_text

    result = to_text_clean(message)

    assert result["payload"]["text"] == "I am happy!"
    assert result["payload"]["start_ms"] == message["payload"]["start_ms"]
    assert result["payload"]["end_ms"] == message["payload"]["end_ms"]
    assert message["payload"]["text"] == original_text


@pytest.mark.parametrize(
    ("written", "cleaned"),
    [
        ("“Where’s your money?”", '"Where\'s your money?"'),
        ("I don´t know…", "I don't know..."),
        ("The ﬁsh\u00a0swims", "The fish swims"),
        ("\ufeffTwin\u00adkle, twin\u200bkle", "Twinkle, twinkle"),
        ("Café — it's 5 o'clock", "Café — it's 5 o'clock"),
        ("♪ How I wonder ♪", "♪ How I wonder ♪"),
    ],
)
def test_same_sentence_is_written_the_same_way(written, cleaned):
    message = load_input("audio")
    message["payload"]["text"] = written
    assert to_text_clean(message)["payload"]["text"] == cleaned


@pytest.mark.parametrize("text", [" \t\n ", "♪♪", "...", "\u200b"])
def test_rejects_text_without_letters_or_numbers(text):
    message = load_input("audio")
    message["payload"]["text"] = text

    with pytest.raises(ValueError, match="letter or a number"):
        to_text_clean(message)


def test_rejects_start_after_end():
    message = load_input("subtitle")
    message["payload"].update(start_ms=5, end_ms=4)

    with pytest.raises(ValueError, match="start_ms must not exceed end_ms"):
        to_text_clean(message)


def test_preserves_camera_payload():
    message = load_input("camera")

    result = to_text_clean(message)

    assert result["payload"] == message["payload"]


def test_preserves_trace_id_and_creates_new_message_id():
    message = load_input("audio")

    result = to_text_clean(message)

    assert result["trace_id"] == message["trace_id"]
    assert result["msg_id"] != message["msg_id"]
    assert result["source"] == "server"


@pytest.mark.parametrize("source", ["audio", "subtitle", "camera"])
def test_output_matches_text_clean_schema(source, text_clean_validator):
    result = to_text_clean(load_input(source))

    text_clean_validator.validate(result)
