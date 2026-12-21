"""load_sources() 가 출처 표의 clip 열을 그대로 읽는지 확인한다 (API 호출 없음)."""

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
