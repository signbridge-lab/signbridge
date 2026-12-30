"""Consume input.raw and publish server-normalized events from a separate worker."""

import argparse
import json
import logging
from contextlib import closing
from datetime import UTC, datetime
from os import getenv
from pathlib import Path
from signal import SIGINT, SIGTERM, signal
from threading import Event
from time import monotonic
from uuid import uuid4

from jsonschema import Draft202012Validator, ValidationError
from kafka import KafkaConsumer, KafkaProducer
from kafka.errors import KafkaError
from kafka.structs import OffsetAndMetadata, TopicPartition
from referencing import Registry, Resource

from server.text_normalization import to_text_clean

SCHEMA_ROOT = Path(__file__).resolve().parents[1] / "shared" / "schemas"
INPUT = "input.raw"
OUTPUT = "text.clean"
FAILURES = "dead.letter"
METRICS = "metrics"
STAGE = "server"
RETRIES = 3
PUBLISH_TIMEOUT_SECONDS = 15
logger = logging.getLogger(__name__)


def validators(*topics):
    paths = [SCHEMA_ROOT / "envelope.schema.json", *(SCHEMA_ROOT / "topics").glob("*.schema.json")]
    schemas = {path.name: json.loads(path.read_text(encoding="utf-8")) for path in paths}
    registry = Registry().with_resources(
        (schema["$id"], Resource.from_contents(schema)) for schema in schemas.values()
    )
    return {
        topic: Draft202012Validator(
            schemas[f"{topic}.schema.json"],
            registry=registry,
            format_checker=Draft202012Validator.FORMAT_CHECKER,
        )
        for topic in topics or (INPUT, OUTPUT, FAILURES)
    }


def envelope(trace_id, payload, created_at=None):
    created_at = created_at or datetime.now(UTC)
    return {
        "msg_id": str(uuid4()),
        "source": STAGE,
        "created_at": created_at.isoformat().replace("+00:00", "Z"),
        "trace_id": trace_id,
        "payload": payload,
    }


def redact_images(value):
    if isinstance(value, dict):
        return {
            name: "<removed>" if name == "image_b64" else redact_images(item)
            for name, item in value.items()
        }
    if isinstance(value, list):
        return [redact_images(item) for item in value]
    return value


def dead_letter(message, error_type, reason, retry_count):
    original_msg_id = message.get("msg_id") if isinstance(message, dict) else None
    original_trace_id = message.get("trace_id") if isinstance(message, dict) else None
    if not isinstance(original_msg_id, str):
        original_msg_id = None
    if not isinstance(original_trace_id, str) or not original_trace_id:
        original_trace_id = None
    try:
        original = (
            json.dumps(redact_images(message), ensure_ascii=True)
            if isinstance(message, dict)
            else "<omitted: input is not a JSON object>"
        )
    except RecursionError:
        original = "<omitted: input is too deeply nested to redact>"
    return envelope(original_trace_id or str(uuid4()), {
        "reason": reason,
        "error_type": error_type,
        "original_topic": INPUT,
        "original_message": original,
        "original_msg_id": original_msg_id,
        "original_trace_id": original_trace_id,
        "retry_count": retry_count,
        "failed_stage": STAGE,
    })


def reject_non_json_number(value):
    raise ValueError(f"Invalid JSON number: {value}")


def normalize(value, schema):
    try:
        message = json.loads(value.decode("utf-8"), parse_constant=reject_non_json_number) if value else None
    except (ValueError, RecursionError):
        return FAILURES, dead_letter(None, "schema_validation", "Invalid UTF-8 or JSON", 0)

    try:
        schema[INPUT].validate(message)
    except ValidationError as error:
        reason = f"Input schema check failed: {error.validator} at {error.json_path}"
        return FAILURES, dead_letter(message, "schema_validation", reason, 0)

    # Normalization is deterministic today, so a retry gives the same result.
    # Retries matter once this step calls something external.
    for attempt in range(RETRIES + 1):
        try:
            output = to_text_clean(message)
            schema[OUTPUT].validate(output)
        except (ValidationError, ValueError) as error:
            if attempt == RETRIES:
                reason = (
                    f"Output schema check failed: {error.validator} at {error.json_path}"
                    if isinstance(error, ValidationError)
                    else str(error) or "Normalization failed"
                )
                return FAILURES, dead_letter(message, "processing", reason, RETRIES)
        else:
            return OUTPUT, output


def publish_metrics(producer, key, messages):
    """Metrics are for measurement only, so a failure here never stops normalization."""
    try:
        for message in messages:
            future = producer.send(METRICS, key=key, value=json.dumps(message).encode("utf-8"))
            future.add_errback(lambda error: logger.warning("Metrics not published: %r", error))
    except KafkaError as error:
        logger.warning("Metrics not published: %r", error)


def process_record(record, consumer, producer, schema):
    received_at, started = datetime.now(UTC), monotonic()
    topic, output = normalize(record.value, schema)
    schema[topic].validate(output)
    # JSON permits escaped lone surrogates. Escaping keeps failure reports serializable.
    key = output["trace_id"].encode("utf-8", errors="backslashreplace")
    producer.send(topic, key=key, value=json.dumps(output).encode("utf-8")).get(PUBLISH_TIMEOUT_SECONDS)
    duration_ms = round((monotonic() - started) * 1000)
    partition = TopicPartition(record.topic, record.partition)
    consumer.commit({partition: OffsetAndMetadata(record.offset + 1, "", -1)})
    logger.info("Committed %s partition=%d offset=%d after publishing to %s",
                record.topic, record.partition, record.offset, topic)
    # Sent after the commit, so an input that is read again is not counted twice.
    finished = {"event": "fail"} if topic == FAILURES else {"event": "done", "duration_ms": duration_ms}
    publish_metrics(producer, key, [
        envelope(output["trace_id"], {"stage": STAGE, "event": "start"}, received_at),
        envelope(output["trace_id"], {"stage": STAGE, **finished}),
    ])


def run(bootstrap_server, group_id, stopping):
    schema = validators()
    with (
        closing(KafkaConsumer(
            INPUT,
            bootstrap_servers=bootstrap_server,
            group_id=group_id,
            enable_auto_commit=False,
            auto_offset_reset="earliest",
        )) as consumer,
        closing(KafkaProducer(bootstrap_servers=bootstrap_server, acks="all")) as producer,
    ):
        while not stopping.is_set():
            for records in consumer.poll(timeout_ms=1000, max_records=1).values():
                for record in records:
                    process_record(record, consumer, producer, schema)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bootstrap-server", default=getenv("KAFKA_BOOTSTRAP_SERVERS", "localhost:9092"))
    parser.add_argument("--group-id", default="signbridge-normalization")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s %(message)s")
    stopping = Event()
    signal(SIGINT, lambda *_: stopping.set())
    signal(SIGTERM, lambda *_: stopping.set())
    run(args.bootstrap_server, args.group_id, stopping)
