"""프롬프트에 값을 채우는 규칙을 확인한다."""

from datetime import UTC, datetime

import pytest

from docqa.chunking import Chunk
from docqa.members import UNKNOWN, Member, find_member
from docqa.prompt import build_messages, format_date, load_prompt

KYEONGHO = Member("신경호", "백엔드·통합")


def test_values_are_filled_and_rules_are_separate_from_data():
    chunks = [Chunk("docs/GUIDE.md", 1, "Kafka 토픽", "6개"), Chunk("docs/a.md", 2, "일정", "1/22")]
    now = datetime(2026, 12, 30, 3, tzinfo=UTC)
    system, user = build_messages("몇 개야?", chunks, KYEONGHO, now=now)
    assert (system["role"], user["role"]) == ("system", "user")
    assert "묻는 사람: 신경호 (백엔드·통합)\n오늘 날짜: 2026-12-30 수요일" in system["content"]
    assert user["content"] == (
        "[지난 대화]\n없음\n\n"
        "[문서]\ndocs/GUIDE.md · Kafka 토픽\n6개\n\n---\n\ndocs/a.md · 일정\n1/22\n\n"
        "[질문]\n몇 개야?"
    )


def test_field_names_inside_documents_and_questions_are_left_alone():
    chunks = [Chunk("docs/a.md", 1, "예시", "{질문} {이름}")]
    user = build_messages("{문서 조각}이 뭐야?", chunks)[1]["content"]
    assert "예시\n{질문} {이름}" in user
    assert user.endswith("[질문]\n{문서 조각}이 뭐야?")


def test_date_follows_seoul_not_utc():
    assert format_date(datetime(2026, 12, 31, 15, tzinfo=UTC)) == "2027-01-01 금요일"


@pytest.mark.parametrize("version", ["v999", "../v1", ""])
def test_unknown_version_is_rejected(version):
    with pytest.raises(ValueError):
        load_prompt(version)


def test_member_is_found_by_telegram_id(monkeypatch):
    monkeypatch.setenv("TELEGRAM_MEMBERS", "111=신경호, 222=김형준,")
    assert find_member(111) == KYEONGHO
    assert find_member("222").name == "김형준"
    assert find_member(333) == find_member(None) == UNKNOWN
    monkeypatch.delenv("TELEGRAM_MEMBERS")
    assert find_member(111) == UNKNOWN


def test_wrong_member_table_is_reported_without_the_id():
    with pytest.raises(ValueError) as error:
        find_member(1, "98765=없는사람")
    assert "98765" not in str(error.value)
