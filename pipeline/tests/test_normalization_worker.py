import json
from types import SimpleNamespace
from unittest.mock import Mock
from uuid import UUID

import pytest
from kafka.errors import KafkaTimeoutError
from kafka.structs import OffsetAndMetadata, TopicPartition

from pipeline import normalization_worker as worker


@pytest.fixture(scope="module")
def schema():
    return worker.validators(worker.INPUT, worker.OUTPUT, worker.FAILURES, worker.METRICS)


def record_of(value):
    return SimpleNamespace(topic=worker.INPUT, partition=0, offset=0, value=value)


def sent_messages(producer):
    return [(call.args[0], json.loads(call.kwargs["value"])) for call in producer.send.call_args_list]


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

    assert [call[0] for call in io.mock_calls][:3] == [
        "producer.send", "producer.send().get", "consumer.commit",
    ]
    topic, result = sent_messages(io.producer)[0]
    assert topic == worker.OUTPUT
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


def test_success_records_start_and_done_with_the_same_trace_id(schema, subtitle):
    producer = Mock()
    worker.process_record(record_of(json.dumps(subtitle).encode()), Mock(), producer, schema)

    (_, output), *metrics = sent_messages(producer)
    assert [topic for topic, _ in metrics] == [worker.METRICS] * 2
    start, done = (message for _, message in metrics)
    for message in (start, done):
        schema[worker.METRICS].validate(message)
        assert message["trace_id"] == output["trace_id"] == subtitle["trace_id"]
        assert message["payload"]["stage"] == "server"
    assert start["payload"]["event"] == "start"
    assert done["payload"]["event"] == "done"
    assert done["payload"]["duration_ms"] >= 0
    assert start["created_at"] <= done["created_at"]


def test_failure_records_start_and_fail_with_the_dead_letter_trace_id(schema):
    producer = Mock()
    worker.process_record(record_of(b"invalid json"), Mock(), producer, schema)

    (topic, failure), *metrics = sent_messages(producer)
    assert topic == worker.FAILURES
    assert [message["payload"]["event"] for _, message in metrics] == ["start", "fail"]
    for _, message in metrics:
        schema[worker.METRICS].validate(message)
        assert message["trace_id"] == failure["trace_id"]


def test_metrics_failure_does_not_stop_normalization(schema, subtitle, caplog):
    consumer, producer = Mock(), Mock()
    producer.send.side_effect = [Mock(), KafkaTimeoutError("no metadata")]
    worker.process_record(record_of(json.dumps(subtitle).encode()), consumer, producer, schema)

    consumer.commit.assert_called_once()
    assert "Metrics not published" in caplog.text
