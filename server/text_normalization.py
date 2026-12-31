"""Convert a schema-validated input.raw message into text.clean."""

import unicodedata
from copy import deepcopy
from datetime import UTC, datetime
from typing import Any
from uuid import uuid4

STRAIGHT_QUOTES = str.maketrans("“”„‟″‘’‚‛′´`", "\"\"\"\"\"'''''''")


def clean_text(text: str) -> str:
    """Write the same sentence the same way, whichever module it came from.

    Books and lyrics use curly quotes, "…" and joined letters such as "ﬁ", so "don’t"
    and "don't" would otherwise be two different sentences to the LLM and its cache.
    """
    text = unicodedata.normalize("NFKC", text.translate(STRAIGHT_QUOTES))
    visible = (char for char in text if unicodedata.category(char) != "Cf")  # zero-width
    return " ".join("".join(visible).split())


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
        text = clean_text(payload["text"])
        if not any(char.isalnum() for char in text):  # "", "♪", "..."
            raise ValueError("text must contain a letter or a number")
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
