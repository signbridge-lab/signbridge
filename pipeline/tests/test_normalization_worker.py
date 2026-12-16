import json
from types import SimpleNamespace
from unittest.mock import Mock
from uuid import UUID

import pytest
from kafka.structs import OffsetAndMetadata, TopicPartition

from pipeline import normalization_worker as worker


@pytest.fixture(scope="module")
def schema():
    return worker.validators()


@pytest.fixture
def subtitle():
    path = worker.SCHEMA_ROOT / "examples" / "valid" / "input.raw.subtitle.json"
    return json.loads(path.read_text(encoding="utf-8"))


def test_waits_for_publish_confirmation_then_commits_exact_offset(schema, subtitle):
    io = Mock()
    record = SimpleNamespace(
        topic=worker.INPUT, partition=2, offset=10, value=json.dumps(subtitle).encode(),
    )
    worker.process_record(record, io.consumer, io.producer, schema)

    assert [call[0] for call in io.mock_calls] == [
        "producer.send", "producer.send().get", "consumer.commit",
    ]
    assert io.producer.send.call_args.args == (worker.OUTPUT,)
    result = json.loads(io.producer.send.call_args.kwargs["value"])
    assert result["trace_id"] == subtitle["trace_id"]
    assert result["msg_id"] != subtitle["msg_id"]
    io.consumer.commit.assert_called_once_with({
        TopicPartition(worker.INPUT, 2): OffsetAndMetadata(11, "", -1),
    })


@pytest.mark.parametrize("bad_input", [False, True])
def test_does_not_commit_when_result_or_dead_letter_cannot_be_published(schema, subtitle, bad_input):
    consumer = Mock()
    producer = Mock()
    producer.send.return_value.get.side_effect = TimeoutError("ack timed out")
    record = SimpleNamespace(
        topic=worker.INPUT,
        partition=0,
        offset=0,
        value=b"invalid json" if bad_input else json.dumps(subtitle).encode(),
    )

    with pytest.raises(TimeoutError):
        worker.process_record(record, consumer, producer, schema)

    assert producer.send.call_args.args == ((worker.FAILURES if bad_input else worker.OUTPUT),)
    consumer.commit.assert_not_called()


def test_invalid_camera_schema_uses_dead_letter_without_retaining_image(schema, monkeypatch):
    normalizer = Mock()
    monkeypatch.setattr(worker, "to_text_clean", normalizer)
    topic, error = worker.normalize(b'{"source":"camera","payload":{"image_b64":"SENSITIVE"}}', schema)

    assert topic == worker.FAILURES
    schema[topic].validate(error)
    UUID(error["trace_id"])
    assert error["payload"]["original_trace_id"] is None
    assert error["payload"]["retry_count"] == 0
    assert json.loads(error["payload"]["original_message"])["payload"]["image_b64"] == "<removed>"
    normalizer.assert_not_called()


def test_processing_retries_three_times_before_dead_letter(schema, subtitle, monkeypatch):
    normalizer = Mock(side_effect=ValueError("normalization error"))
    monkeypatch.setattr(worker, "to_text_clean", normalizer)
    topic, error = worker.normalize(json.dumps(subtitle).encode(), schema)

    assert normalizer.call_count == 4
    assert topic == worker.FAILURES
    schema[topic].validate(error)
    assert error["trace_id"] == error["payload"]["original_trace_id"] == subtitle["trace_id"]
    assert error["payload"]["retry_count"] == 3
    assert error["payload"]["error_type"] == "processing"
