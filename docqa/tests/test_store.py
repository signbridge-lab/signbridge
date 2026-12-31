"""Chroma 저장과 검색을 확인한다. 서버와 임베딩 모델 없이 메모리 안의 Chroma와 가짜 벡터를 쓴다."""

import chromadb
import pytest

from docqa.chunking import Chunk
from docqa.store import (
    COLLECTION,
    MODEL,
    PREVIOUS,
    build,
    connect,
    rollback,
    search,
    swap,
)

TOPICS = ("예산", "동화", "포트")


def embed(text):
    """주제 낱말이 있는 자리만 1인 벡터"""
    return [float(topic in text) for topic in TOPICS] + [0.1]


def embed_all(texts):
    return [embed(text) for text in texts]


@pytest.fixture
def client():
    client = chromadb.EphemeralClient()
    for collection in client.list_collections():
        client.delete_collection(collection.name)
    return client


def index(client, chunks):
    build(client, chunks, embed_all)
    swap(client)


def current(client):
    return client.get_collection(COLLECTION, embedding_function=None)


def chunk(path, no, text, title="제목"):
    return Chunk(path, no, title, text)


def test_new_index_is_not_used_until_swap(client):
    index(client, [chunk("a.md", 1, "예산 1"), chunk("a.md", 2, "예산 2"), chunk("b.md", 1, "동화")])
    assert build(client, [chunk("a.md", 1, "포트")], embed_all) == 1
    assert current(client).count() == 3
    swap(client)
    saved = current(client).get()
    assert saved["ids"] == ["a.md#1"]
    assert saved["documents"] == ["포트"]
    assert saved["metadatas"] == [{"source_path": "a.md", "chunk_no": 1, "section_title": "제목"}]


def test_failed_embedding_keeps_old_index(client):
    index(client, [chunk("a.md", 1, "예산")])

    def broken(texts):
        raise RuntimeError("모델을 불러오지 못함")

    with pytest.raises(RuntimeError):
        build(client, [chunk("a.md", 1, "동화")], broken)
    assert current(client).get()["documents"] == ["예산"]


def test_rollback_restores_previous_index_only_one_step(client):
    for text in ("예산 1", "예산 2", "예산 3"):
        index(client, [chunk("a.md", 1, text)])
    assert {c.name for c in client.list_collections()} == {COLLECTION, PREVIOUS}
    rollback(client)
    assert current(client).get()["documents"] == ["예산 2"]
    rollback(client)
    assert current(client).get()["documents"] == ["예산 3"]


def test_rollback_without_previous_index_changes_nothing(client):
    index(client, [chunk("a.md", 1, "예산")])
    with pytest.raises(RuntimeError, match="이전 색인"):
        rollback(client)
    assert current(client).count() == 1


def test_rollback_recovers_when_swap_stopped_halfway(client):
    index(client, [chunk("a.md", 1, "예산 1")])
    build(client, [chunk("a.md", 1, "예산 2")], embed_all)
    current(client).modify(name=PREVIOUS)  # 새 색인의 이름을 바꾸기 전에 멈춘 상태
    rollback(client)
    assert current(client).get()["documents"] == ["예산 1"]
    swap(client)  # 만들어 둔 새 색인은 그대로 남아 있다
    assert current(client).get()["documents"] == ["예산 2"]


def test_search_reads_the_new_index_right_after_swap(client):
    index(client, [chunk("a.md", 1, "예산 옛 내용")])
    search(client, "예산", embed)
    index(client, [chunk("a.md", 1, "예산 새 내용")])
    assert search(client, "예산", embed)[0].text == "예산 새 내용"


def test_search_finds_by_meaning_and_by_exact_number(client):
    chunks = [chunk(f"{i}.md", 1, f"다른 이야기 {i}") for i in range(10)]
    chunks += [chunk("money.md", 1, "예산은 $20"), chunk("sr.md", 1, "SR-01-05 | 책 읽기 화면")]
    index(client, chunks)
    assert search(client, "예산 얼마?", embed)[0] == chunks[-2]
    assert chunks[-1] in search(client, "SR-01-05는 뭐야?", embed)
    assert len(search(client, "예산 얼마?", embed)) == 5


def test_search_without_index_tells_what_to_do(client):
    with pytest.raises(RuntimeError, match="docqa index"):
        search(client, "예산", embed)


def test_index_uses_cosine_and_search_rejects_another_model(client):
    index(client, [chunk("a.md", 1, "예산")])
    assert current(client).configuration["hnsw"]["space"] == "cosine"
    assert current(client).metadata["embedding_model"] == MODEL
    current(client).modify(metadata={"embedding_model": "other"})
    with pytest.raises(RuntimeError, match="other"):
        search(client, "예산", embed)


def test_missing_server_tells_how_to_start_it(monkeypatch):
    monkeypatch.setenv("CHROMA_URL", "http://127.0.0.1:1")
    with pytest.raises(RuntimeError, match="docker compose up"):
        connect()
