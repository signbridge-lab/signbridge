import csv
import re

from llm.prompt_poc.compare_prompts import PROMPTS, REPO, word_after_not


def plain(text):
    return re.sub(r"[^a-z ]", "", text.lower()).strip()


def test_word_after_not_finds_next_gloss():
    assert word_after_not("BOY NOT WANT EAT BREAD(fs)") == "WANT"


def test_word_after_not_strips_fingerspell_mark():
    assert word_after_not("BOY NOT OPEN(fs) DOOR(fs)") == "OPEN"


def test_word_after_not_none_when_last_or_missing():
    assert word_after_not("BOY BREAD EAT WANT NOT") is None
    assert word_after_not("CAT HAPPY") is None


def test_negation_prompt_extends_lyrics_prompt():
    assert PROMPTS["C_neg"].startswith(PROMPTS["C_lyrics"])
    assert "immediately before the word it negates" in PROMPTS["C_neg"]


def test_negation_prompt_splits_no_and_not():
    assert "Use NO only for" in PROMPTS["C_neg"]
    assert "WOMAN NOT HAVE BOOK" in PROMPTS["C_neg"]


def test_order_prompt_extends_negation_prompt():
    assert PROMPTS["C_order"].startswith(PROMPTS["C_neg"])
    assert "Put the speaker and SAY before the quoted words" in PROMPTS["C_order"]


def test_prompt_examples_are_not_in_the_100_answers():
    with (REPO / "llm/eval/gloss_100.csv").open(encoding="utf-8-sig", newline="") as f:
        answers = {plain(r["sentence"]) for r in csv.DictReader(f)}
    examples = {plain(x) for p in PROMPTS.values() for x in re.findall(r"^English: (.+)$", p, re.MULTILINE)}
    assert examples and not examples & answers
