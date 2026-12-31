"""정답 글로스 100문장의 형식과 고르기 기준을 확인한다."""

import csv
import re
from collections import Counter
from pathlib import Path

LLM = Path(__file__).parents[2]


def read(path):
    with path.open(encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


ROWS = read(LLM / "eval" / "gloss_100.csv")
VOCAB = {r["gloss"] for r in read(LLM / "vocab" / "vocab_100.csv")}


def answers(row):
    return [row["gloss"], *(row["accepted"].split(" / ") if row["accepted"] else [])]


def test_100_unique_sentences():
    assert [int(r["id"]) for r in ROWS] == list(range(1, 101))
    assert len({r["sentence"].lower() for r in ROWS}) == 100
    assert Counter(r["split"] for r in ROWS) == {"demo": 27, "unseen": 73}


def test_glosses_are_in_vocab_or_fingerspelled():
    bad = [
        (r["id"], g)
        for r in ROWS
        for answer in answers(r)
        for g in answer.split()
        if g not in VOCAB and not re.fullmatch(r"fs-[A-Z]+", g)
    ]
    assert bad == []


def test_accepted_answers_are_different_from_each_other():
    assert [r["id"] for r in ROWS if len(set(answers(r))) != len(answers(r))] == []


def test_every_sentence_is_80_percent_expressible():
    """이름은 원래 지문자라 세지 않고, 목록에 없는 단어(oov)만 깎는다."""
    low = []
    for r in ROWS:
        glosses = r["gloss"].split()
        oov = {f"fs-{w.strip().upper()}" for w in r["oov"].split(",") if w.strip()}
        if sum(g in oov for g in glosses) > len(glosses) * 0.2:
            low.append(r["id"])
    assert low == []


def test_sentence_type_matches_gloss():
    wh = {"WHAT", "WHERE", "HOW", "WHO", "WHY", "WHEN"}
    for r in ROWS:
        assert r["sentence_type"] in {"statement", "yn_question", "wh_question", "negation"}
        if r["sentence_type"] == "wh_question":
            assert r["gloss"].split()[-1] in wh, r["id"]
        if r["sentence_type"] == "negation":
            assert "NOT" in r["gloss"].split(), r["id"]
