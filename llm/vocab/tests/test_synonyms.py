"""유의어 목록을 확인한다 (API 호출 없음)."""

import pytest

from llm.vocab.check_vocab import load_vocab
from llm.vocab.synonyms import find_problems, load_synonyms, replacements

VOCAB = {"BIG", "CAT", "ANGRY"}
FORMS = {"kitty": "CAT"}


def row(word="large", gloss="BIG", rule="replace", note="이유"):
    return {"word": word, "gloss": gloss, "rule": rule, "note": note}


def test_synonym_file_has_no_problems():
    vocab_rows, form_to_gloss = load_vocab()
    assert find_problems(load_synonyms(), {r["gloss"] for r in vocab_rows}, form_to_gloss) == []


def test_replacements_only_include_words_safe_without_context():
    table = replacements(load_synonyms())
    assert table["LARGE"] == "BIG"
    assert table["REALLY"] == "REAL"
    assert not {"MAD", "HER", "IT", "LION", "HOUSE"} & table.keys()


@pytest.mark.parametrize(
    ("bad", "message"),
    [
        (row(gloss="HUGE"), "어휘에 없는 글로스"),
        (row(word="Large"), "소문자"),
        (row(word="cat", gloss="CAT"), "이미 있음"),
        (row(word="kitty", gloss="CAT"), "이미 있음"),
        (row(gloss="BIG;CAT"), "하나여야"),
        (row(rule="maybe"), "모르는 rule"),
        (row(word="lion", gloss="CAT", rule="keep"), "비워야"),
        (row(word="mad", gloss="", rule="context"), "있어야"),
        (row(word="mad", gloss="ANGRY", rule="context", note=""), "이유나 조건"),
    ],
)
def test_find_problems_reports_bad_rows(bad, message):
    problems = find_problems([bad], VOCAB, FORMS)
    assert len(problems) == 1 and message in problems[0]


def test_find_problems_reports_duplicate_word():
    assert find_problems([row(), row()], VOCAB, FORMS) == ["large: 두 번 이상 나옴"]
