"""Convert a schema-validated input.raw message into text.clean."""

from copy import deepcopy
from datetime import UTC, datetime
from typing import Any
from uuid import uuid4


def to_text_clean(message: dict[str, Any]) -> dict[str, Any]:
    """Keep the trace and timing while issuing a new server message.

    The caller must validate input.raw against its shared JSON schema first.
    This function checks rules that depend on the normalized text or two fields.
    """
    payload = deepcopy(message["payload"])
    source = message["source"]

    if source in {"audio", "subtitle"}:
        if payload["start_ms"] > payload["end_ms"]:
            raise ValueError("start_ms must not exceed end_ms")
        text = " ".join(payload["text"].split())
        if not text:
            raise ValueError("text must contain non-whitespace characters")
        payload["text"] = text
    elif source != "camera":
        raise ValueError("unsupported input.raw source")

    return {
        "msg_id": str(uuid4()),
        "source": "server",
        "created_at": datetime.now(UTC).isoformat().replace("+00:00", "Z"),
        "trace_id": message["trace_id"],
        "payload": payload,
    }
