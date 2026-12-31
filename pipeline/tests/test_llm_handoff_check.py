import json

from llm.vocab.check_vocab import load_vocab
from pipeline.llm_handoff_check import GLOSS, mock_gloss
from pipeline.normalization_worker import SCHEMA_ROOT, validators


def test_mock_gloss_matches_schema_and_keeps_trace_and_timing():
    path = SCHEMA_ROOT / "examples" / "valid" / "text.clean.text.json"
    clean = json.loads(path.read_text(encoding="utf-8"))
    vocab = [row["gloss"] for row in load_vocab()[0]]

    gloss = mock_gloss(clean, vocab)

    validators(GLOSS)[GLOSS].validate(gloss)
    assert gloss["trace_id"] == clean["trace_id"]
    assert gloss["msg_id"] != clean["msg_id"]
    for field in ("start_ms", "end_ms"):
        assert gloss["payload"][field] == clean["payload"][field]
