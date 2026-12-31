"""번역 RAG와 팀 문서 QA 봇이 함께 쓰는 임베딩 함수.

글을 숫자 384개로 바꾼다. 뜻이 비슷한 글은 숫자도 비슷해서 검색에 쓴다.
e5 모델은 저장할 글과 질문 앞에 서로 다른 말을 붙여야 하는데, 이 파일이 대신 붙인다.

    from llm.rag.embedding import embed_passages, embed_query

    vectors = embed_passages(["저장할 글 1", "저장할 글 2"])
    vector = embed_query("검색할 질문")

모델은 내 컴퓨터에서 돌아간다 (API 비용 0). 처음 쓸 때 약 471MB를 내려받는다.
"""

from __future__ import annotations

from collections.abc import Sequence
from functools import lru_cache

# 저장소의 embedding_model 칸에 이 이름을 적는다
MODEL_NAME = "intfloat/multilingual-e5-small"
# 모델 파일이 바뀌면 이미 저장한 벡터와 비교할 수 없어서 버전을 고정한다
MODEL_REVISION = "614241f622f53c4eeff9890bdc4f31cfecc418b3"
DIMENSIONS = 384
PASSAGE_PREFIX = "passage: "
QUERY_PREFIX = "query: "


@lru_cache(maxsize=1)
def _load_model():
    """모델을 처음 쓸 때 한 번만 불러온다."""
    from sentence_transformers import SentenceTransformer

    return SentenceTransformer(MODEL_NAME, revision=MODEL_REVISION, device="cpu")


def embed_passages(texts: Sequence[str]) -> list[list[float]]:
    """저장할 글들을 벡터로 바꾼다. 글의 순서와 벡터의 순서가 같다.

    한 글은 512토큰까지만 읽고 뒤는 잘린다. 긴 글은 미리 나눠서 넣는다.
    """
    if isinstance(texts, str):
        raise TypeError("글 하나도 목록으로 넣어야 합니다: embed_passages([글])")
    return _embed(PASSAGE_PREFIX, texts)


def embed_query(text: str) -> list[float]:
    """검색할 질문 하나를 벡터로 바꾼다."""
    return _embed(QUERY_PREFIX, [text])[0]


def _embed(prefix: str, texts: Sequence[str]) -> list[list[float]]:
    if any(not text.strip() for text in texts):
        raise ValueError("빈 글은 임베딩할 수 없습니다")
    if not texts:
        return []
    vectors = _load_model().encode(
        [prefix + text for text in texts],
        normalize_embeddings=True,  # 길이를 1로 맞춰 코사인 거리로 비교한다
        show_progress_bar=False,
    ).tolist()
    if len(vectors[0]) != DIMENSIONS:
        raise ValueError(f"벡터 길이가 {DIMENSIONS}이 아닙니다: {len(vectors[0])}")
    return vectors
