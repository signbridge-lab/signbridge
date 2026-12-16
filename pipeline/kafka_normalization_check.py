"""Check Kafka → server normalization → Kafka on a local test broker."""

import argparse
import json
from contextlib import closing
from pathlib import Path
from time import monotonic
from uuid import uuid4

from jsonschema import Draft202012Validator
from kafka import KafkaConsumer, KafkaProducer, TopicPartition
from referencing import Registry, Resource

from server.text_normalization import to_text_clean

SCHEMA_ROOT = Path(__file__).resolve().parents[1] / "shared" / "schemas"
INPUT = "input.raw"
OUTPUT = "text.clean"
TIMEOUT_SECONDS = 15


def validators():
    schema_paths = [
        SCHEMA_ROOT / "envelope.schema.json",
        *(SCHEMA_ROOT / "topics").glob("*.schema.json"),
    ]
    schemas = {path.name: json.loads(path.read_text(encoding="utf-8")) for path in schema_paths}
    registry = Registry().with_resources(
        (schema["$id"], Resource.from_contents(schema)) for schema in schemas.values()
    )
    return {
        topic: Draft202012Validator(
            schemas[f"{topic}.schema.json"],
            registry=registry,
            format_checker=Draft202012Validator.FORMAT_CHECKER,
        )
        for topic in (INPUT, OUTPUT)
    }


def read_record(consumer, topic, key):
    deadline = monotonic() + TIMEOUT_SECONDS
    while monotonic() < deadline:
        for records in consumer.poll(timeout_ms=500).values():
            for record in records:
                if record.topic == topic and record.key == key:
                    return record
    raise TimeoutError(f"No matching record received from {topic}")


def check(bootstrap_server):
    schema = validators()
    message = json.loads(
        (SCHEMA_ROOT / "examples" / "valid" / "input.raw.subtitle.json").read_text(encoding="utf-8")
    )
    message["msg_id"] = str(uuid4())
    message["trace_id"] = str(uuid4())
    message["payload"]["text"] = "  The girl\t had\n a small cat.  "
    expected_text = "The girl had a small cat."
    key = message["trace_id"].encode("utf-8")

    with (
        closing(KafkaConsumer(bootstrap_servers=bootstrap_server, enable_auto_commit=False)) as consumer,
        closing(KafkaProducer(bootstrap_servers=bootstrap_server, acks="all")) as producer,
    ):
        consumer.topics()
        partitions = []
        for topic in (INPUT, OUTPUT):
            topic_partitions = consumer.partitions_for_topic(topic)
            if not topic_partitions:
                raise RuntimeError(f"Missing topic: {topic}. Run local topic initialization first.")
            partitions.extend(TopicPartition(topic, number) for number in sorted(topic_partitions))
        consumer.assign(partitions)
        for partition, offset in consumer.end_offsets(partitions).items():
            consumer.seek(partition, offset)

        producer.send(INPUT, key=key, value=json.dumps(message).encode("utf-8")).get(TIMEOUT_SECONDS)
        raw_record = read_record(consumer, INPUT, key)
        received = json.loads(raw_record.value)
        schema[INPUT].validate(received)

        normalized = to_text_clean(received)
        schema[OUTPUT].validate(normalized)
        producer.send(OUTPUT, key=key, value=json.dumps(normalized).encode("utf-8")).get(TIMEOUT_SECONDS)
        clean_record = read_record(consumer, OUTPUT, key)
        result = json.loads(clean_record.value)
        schema[OUTPUT].validate(result)

    expected_payload = {**message["payload"], "text": expected_text}
    if (
        result != normalized
        or result["trace_id"] != message["trace_id"]
        or result["msg_id"] == message["msg_id"]
        or result["payload"] != expected_payload
    ):
        raise RuntimeError("Unexpected normalized message received")

    print(json.dumps({
        "trace_id": result["trace_id"],
        "input": {"topic": raw_record.topic, "partition": raw_record.partition, "offset": raw_record.offset},
        "output": {"topic": clean_record.topic, "partition": clean_record.partition, "offset": clean_record.offset},
        "text": result["payload"]["text"],
        "timestamps_ms": [result["payload"]["start_ms"], result["payload"]["end_ms"]],
        "result": "pass",
    }, indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bootstrap-server", default="localhost:9092", help="Local Kafka broker")
    check(parser.parse_args().bootstrap_server)
