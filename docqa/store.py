"""문서 조각을 Chroma에 저장하고, 질문에 맞는 조각을 찾는다. 규칙은 server/README.md에 있다."""

from __future__ import annotations

import os
import re
import time
from collections import defaultdict
from collections.abc import Callable, Sequence
from urllib.parse import urlsplit

import chromadb
import numpy as np
from chromadb.api import ClientAPI
from chromadb.api.models.Collection import Collection
from chromadb.errors import NotFoundError
from rank_bm25 import BM25Okapi

from docqa.chunking import Chunk

COLLECTION = "doc_chunks"  # 봇이 읽는 색인
NEXT = f"{COLLECTION}_next"  # 만드는 중인 새 색인
PREVIOUS = f"{COLLECTION}_prev"  # 되돌릴 때 쓰는 바로 전 색인
MODEL = "intfloat/multilingual-e5-small"
DEFAULT_URL = "http://127.0.0.1:8003"
TOP_K = 5
CANDIDATES = 50  # 검색 방법마다 순위를 합칠 조각 수
RRF_K = 60  # 순위를 합칠 때 쓰는 상수. 처음 제안한 논문과 같은 값

EmbedPassages = Callable[[list[str]], list[list[float]]]
EmbedQuery = Callable[[str], list[float]]


def connect() -> ClientAPI:
    url = urlsplit(os.getenv("CHROMA_URL") or DEFAULT_URL)
    try:
        return chromadb.HttpClient(url.hostname, url.port or 8000, ssl=url.scheme == "https")
    except ValueError as error:
        raise RuntimeError(
            "Chroma에 연결할 수 없음. docker compose up -d --wait chroma로 켠 뒤 다시 실행해야 함"
        ) from error


def build(client: ClientAPI, chunks: Sequence[Chunk], embed: EmbedPassages) -> int:
    """새 색인을 따로 만들고 조각 수를 돌려준다. swap을 부르기 전에는 봇이 읽는 색인이 그대로다."""
    vectors = embed([chunk.text for chunk in chunks])
    _delete(client, NEXT)  # 만들다 멈춘 색인
    collection = client.create_collection(
        NEXT,
        # Chroma 기본 모델도 384차원이라 잘못 써도 오류가 나지 않는다. 벡터는 항상 직접 넣는다.
        embedding_function=None,
        configuration={"hnsw": {"space": "cosine"}},
        metadata={"embedding_model": MODEL},
    )
    collection.add(
        ids=[f"{chunk.source_path}#{chunk.chunk_no}" for chunk in chunks],
        embeddings=vectors,
        documents=[chunk.text for chunk in chunks],
        metadatas=[
            {
                "source_path": chunk.source_path,
                "chunk_no": chunk.chunk_no,
                "section_title": chunk.section_title,
            }
            for chunk in chunks
        ],
    )
    return collection.count()


def swap(client: ClientAPI) -> None:
    """새 색인을 봇이 읽는 이름으로 바꾸고, 쓰던 색인은 되돌리기용으로 하나만 남긴다."""
    if COLLECTION in _names(client):
        _delete(client, PREVIOUS)
        _rename(client, COLLECTION, PREVIOUS)
    _rename(client, NEXT, COLLECTION)


def rollback(client: ClientAPI) -> None:
    """바로 전 색인으로 되돌린다. 한 번 더 부르면 다시 새 색인이 된다."""
    names = _names(client)
    if PREVIOUS not in names:
        raise RuntimeError("되돌릴 이전 색인이 없음")
    if COLLECTION not in names:  # 이름을 바꾸다 멈춰 봇이 읽을 색인이 없는 상태
        _rename(client, PREVIOUS, COLLECTION)
        return
    _delete(client, NEXT)
    _rename(client, COLLECTION, NEXT)
    _rename(client, PREVIOUS, COLLECTION)
    _rename(client, NEXT, PREVIOUS)


def search(
    client: ClientAPI, question: str, embed: EmbedQuery, top_k: int = TOP_K
) -> list[Chunk]:
    """벡터 검색과 단어 검색의 순위를 합쳐 상위 조각을 돌려준다.

    벡터 검색은 다른 말로 바꿔 쓴 질문에, 단어 검색은 "SR-01-05" 같은 번호나 명령어에 강하다.
    """
    collection = _open(client)
    saved = collection.get(include=["documents", "metadatas"])
    chunks = {
        id_: Chunk(meta["source_path"], meta["chunk_no"], meta["section_title"], text)
        for id_, text, meta in zip(
            saved["ids"], saved["documents"], saved["metadatas"], strict=True
        )
    }
    by_vector = collection.query(
        query_embeddings=[embed(question)], n_results=min(CANDIDATES, len(chunks)), include=[]
    )["ids"][0]
    scores = defaultdict(float)
    for ranking in (by_vector, _by_words(chunks, question)):
        for rank, id_ in enumerate(ranking, start=1):
            scores[id_] += 1 / (RRF_K + rank)
    best = sorted(scores, key=scores.__getitem__, reverse=True)[:top_k]
    return [chunks[id_] for id_ in best]


def _open(client: ClientAPI) -> Collection:
    """질문마다 이름으로 다시 연다. 열어 둔 컬렉션은 이름을 바꾼 뒤에도 옛 색인을 읽는다."""
    try:
        collection = client.get_collection(COLLECTION, embedding_function=None)
    except NotFoundError:
        time.sleep(0.2)  # 교체하는 몇 밀리초 동안은 이 이름이 없다
        try:
            collection = client.get_collection(COLLECTION, embedding_function=None)
        except NotFoundError as error:
            raise RuntimeError("색인이 없음. 먼저 python -m docqa index를 실행해야 함") from error
    saved = (collection.metadata or {}).get("embedding_model")
    if saved != MODEL:
        raise RuntimeError(
            f"다른 모델({saved})로 만든 색인임. python -m docqa index로 다시 만들어야 함"
        )
    return collection


def _names(client: ClientAPI) -> set[str]:
    return {collection.name for collection in client.list_collections()}


def _rename(client: ClientAPI, old: str, new: str) -> None:
    client.get_collection(old, embedding_function=None).modify(name=new)


def _delete(client: ClientAPI, name: str) -> None:
    if name in _names(client):
        client.delete_collection(name)


def _by_words(chunks: dict[str, Chunk], question: str) -> list[str]:
    ids = list(chunks)
    index = BM25Okapi([_words(f"{c.section_title} {c.text}") for c in chunks.values()])
    scores = index.get_scores(_words(question))
    best = np.argsort(-scores, kind="stable")[:CANDIDATES]
    return [ids[i] for i in best if scores[i] > 0]


def _words(text: str) -> list[str]:
    """영문·숫자는 낱말로, 한글은 두 글자씩 나눈다. 조사가 붙어도("서버는") 같은 말을 찾는다."""
    words = []
    for word in re.findall(r"[a-z0-9](?:[a-z0-9_./-]*[a-z0-9])?|[가-힣]+", text.lower()):
        if "가" <= word[0] <= "힣" and len(word) > 2:
            words += [word[i : i + 2] for i in range(len(word) - 1)]
        else:
            words.append(word)
    return words
