"""출처 표 읽기와 NO/NOT 나누기를 확인한다 (API 호출 없음)."""

import pytest

from llm.vocab import check_vocab


def test_load_sources_reads_clip_column(tmp_path, monkeypatch):
    table = tmp_path / "vocab_sources.csv"
    table.write_text(
        "category,gloss,clip,motion_db,total,change\n"
        "대명사,I,ME,P52,33,ASL Citizen ME(같은 손짓) 사용\n"
        "감정,HAPPY,,P52,38,\n",
        encoding="utf-8-sig",
    )
    monkeypatch.setattr(check_vocab, "SOURCES", table)

    sources = check_vocab.load_sources()

    assert sources["I"]["clip"] == "ME"
    assert sources["HAPPY"]["clip"] == ""
    assert sources["I"]["total"] == "33"


def to_gloss(sentence):
    rows, forms = check_vocab.load_vocab()
    forms = {**forms, "runs": "RUN"}
    verbs = {r["gloss"] for r in rows if r["category"] == "행동"}
    glosses, _ = check_vocab.analyze(sentence, forms, verbs)
    return " ".join(glosses)


@pytest.mark.parametrize(
    ("sentence", "expected"),
    [
        ("Geppetto has no money.", "fs-GEPPETTO NOT HAVE MONEY"),  # 앞의 동사 앞
        ("No friend comes.", "FRIEND NOT COME"),  # 뒤의 동사 앞
        ("No school!", "NOT SCHOOL"),  # 동사 없음: 명사 앞
        ("He runs, but no school.", "HE RUN BUT NOT SCHOOL"),  # 다른 절의 동사는 보지 않음
        ("No.", "NO"),  # 대답
        ("No, he has no money.", "NO HE NOT HAVE MONEY"),  # 대답 + 부정
        ("He does not lie.", "HE NOT LIE"),
        ("The cat can not jump.", "CAT CAN NOT JUMP"),
    ],
)
def test_no_and_not_are_split(sentence, expected):
    assert to_gloss(sentence) == expected


@pytest.mark.parametrize(
    ("sentence", "expected"),
    [
        ("Where is your money?", "YOUR MONEY WHERE"),
        ('"Where is your money?" says the fairy.', "YOUR MONEY WHERE SAY WOMAN"),
        ("How I wonder what you are!", "I WONDER YOU WHAT"),  # 감탄의 How는 뺀다
        ("Pinocchio tells a lie.", "fs-PINOCCHIO LIE"),  # tells a lie가 손짓 하나
        ("He lies again.", "HE LIE AGAIN"),
    ],
)
def test_question_word_goes_last_and_tells_a_lie_is_one_sign(sentence, expected):
    assert to_gloss(sentence) == expected
