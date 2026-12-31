"""출처 표 읽기와 NO/NOT 나누기, 의문사 위치를 확인한다 (API 호출 없음)."""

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
    rows, forms = check_vocab.load_vocab()
    forms = {**forms, "runs": "RUN"}
    verbs = {r["gloss"] for r in rows if r["category"] == "행동"}
    glosses, _ = check_vocab.analyze(sentence, forms, verbs)
    assert " ".join(glosses) == expected


@pytest.mark.parametrize(
    ("sentence", "expected"),
    [
        ("Where is your money?", "YOUR MONEY WHERE"),  # 의문사는 끝
        ('"Where is your money?" says the fairy.', "WOMAN SAY YOUR MONEY WHERE"),  # 말하는 사람 먼저
        ("How I wonder what you are!", "I WONDER YOU WHAT"),  # 느낌의 how는 빼고 의문사는 끝
        ("Pinocchio tells a lie.", "fs-PINOCCHIO LIE"),  # LIE 하나
        ("The man tells his son.", "MAN HIS SON"),  # tells만으로는 LIE가 아니다
        ("He lies again.", "HE LIE AGAIN"),
        ("They play and play.", "THEY PLAY PLAY"),  # 일부러 반복한 말은 그대로
    ],
)
def test_wh_word_goes_last_and_tell_a_lie_is_one_sign(sentence, expected):
    rows, forms = check_vocab.load_vocab()
    verbs = {r["gloss"] for r in rows if r["category"] == "행동"}
    glosses, _ = check_vocab.analyze(sentence, forms, verbs)
    assert " ".join(glosses) == expected


@pytest.mark.parametrize(
    ("sentence", "expected"),
    [
        ('"You are my son," he says.', "HE SAY YOU MY SON"),
        ('"I love you, my son," says Geppetto.', "fs-GEPPETTO SAY MY SON I LOVE YOU"),  # 부르는 말도 앞
        ('"No school," he says.', "HE SAY NOT SCHOOL"),  # NOT이 SAY 앞으로 가지 않음
        ("“I am sorry,” he says.", "HE SAY I SORRY"),  # 둥근 따옴표
        ('"Run home, my small boy," he says.', "HE SAY MY SMALL BOY RUN HOME"),  # 꾸미는 말이 있어도 앞
        ('"I run, my son sleeps," he says.', "HE SAY I RUN MY SON SLEEP"),  # 부르는 말이 아닌 문장
        ("He is my son.", "HE MY SON"),  # 대화가 아니면 그대로
    ],
)
def test_speaker_and_called_person_go_first(sentence, expected):
    rows, forms = check_vocab.load_vocab()
    verbs = {r["gloss"] for r in rows if r["category"] == "행동"}
    glosses, _ = check_vocab.analyze(sentence, forms, verbs)
    assert " ".join(glosses) == expected
