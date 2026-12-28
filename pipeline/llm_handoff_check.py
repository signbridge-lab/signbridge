"""Check input.raw → normalization worker → LLM mock → sign.gloss on a local test broker."""

import argparse
import json
from contextlib import closing
from datetime import UTC, datetime
from uuid import uuid4

from kafka import KafkaConsumer, KafkaProducer

from llm.model_compare.compare import check_output, mock_response
from llm.vocab.check_vocab import load_vocab
from pipeline.kafka_normalization_check import (
    TIMEOUT_SECONDS,
    observe_new_records,
    read_record,
)
from pipeline.normalization_worker import INPUT, OUTPUT, SCHEMA_ROOT, validators

GLOSS = "sign.gloss"


def mock_gloss(clean, vocab):
    """text.clean 메시지를 LLM 목업 응답으로 채운 sign.gloss 메시지로 바꾼다."""
    model_output = mock_response(clean["payload"]["text"], vocab)["text"]
    checked = check_output(model_output, vocab)
    if not checked["schema_ok"] or checked["oov"]:
        raise RuntimeError(f"LLM mock output failed validation: {checked}")
    return {
        "msg_id": str(uuid4()),
        "source": "llm",
        "created_at": datetime.now(UTC).isoformat().replace("+00:00", "Z"),
        "trace_id": clean["trace_id"],
        "payload": {
            **json.loads(model_output),
            "start_ms": clean["payload"]["start_ms"],
            "end_ms": clean["payload"]["end_ms"],
        },
    }


def check(bootstrap_server, replay=False):
    schema = validators(INPUT, OUTPUT, GLOSS)
    vocab = [row["gloss"] for row in load_vocab()[0]]
    message = json.loads(
        (SCHEMA_ROOT / "examples" / "valid" / "input.raw.subtitle.json").read_text(encoding="utf-8")
    )
    message.update(msg_id=str(uuid4()), trace_id=str(uuid4()))
    message["payload"]["text"] = "  The cat\t is\n sad.  "
    schema[INPUT].validate(message)
    key = message["trace_id"].encode("utf-8")
    deliveries = []

    with (
        closing(KafkaConsumer(bootstrap_servers=bootstrap_server, enable_auto_commit=False)) as consumer,
        closing(KafkaProducer(bootstrap_servers=bootstrap_server, acks="all")) as producer,
    ):
        observe_new_records(consumer, (OUTPUT, GLOSS))
        for _ in range(2 if replay else 1):
            producer.send(INPUT, key=key, value=json.dumps(message).encode("utf-8")).get(TIMEOUT_SECONDS)
            clean = json.loads(read_record(consumer, OUTPUT, key).value)
            schema[OUTPUT].validate(clean)
            if clean["payload"] != {**message["payload"], "text": "The cat is sad."}:
                raise RuntimeError("Unexpected normalized message received")

            gloss = mock_gloss(clean, vocab)
            producer.send(GLOSS, key=key, value=json.dumps(gloss).encode("utf-8")).get(TIMEOUT_SECONDS)
            delivered = json.loads(read_record(consumer, GLOSS, key).value)
            schema[GLOSS].validate(delivered)
            if delivered != gloss or delivered["trace_id"] != message["trace_id"]:
                raise RuntimeError("Unexpected gloss message received")
            deliveries.append({"text_clean_msg_id": clean["msg_id"], "sign_gloss_msg_id": gloss["msg_id"]})

    print(json.dumps({
        "trace_id": message["trace_id"],
        "input_msg_id": message["msg_id"],
        "gloss": [sign["gloss"] for sign in gloss["payload"]["signs"]],
        "timestamps_ms": [gloss["payload"]["start_ms"], gloss["payload"]["end_ms"]],
        "deliveries": deliveries,
        "result": "pass",
    }, indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bootstrap-server", default="localhost:9092", help="Local Kafka broker")
    parser.add_argument("--replay", action="store_true", help="Send the same input message twice")
    args = parser.parse_args()
    check(args.bootstrap_server, replay=args.replay)
