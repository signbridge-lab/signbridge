"""공통 임베딩 함수를 가짜 모델로 확인한다 (모델을 내려받지 않음)."""

import pytest

from llm.rag import embedding


class FakeVectors(list):
    def tolist(self):
        return list(self)


class FakeModel:
    def __init__(self, dimensions=embedding.DIMENSIONS):
        self.dimensions = dimensions
        self.seen = []
        self.options = {}

    def encode(self, texts, **options):
        self.seen += texts
        self.options = options
        return FakeVectors([float(i)] * self.dimensions for i, _ in enumerate(texts))


@pytest.fixture
def model(monkeypatch):
    fake = FakeModel()
    monkeypatch.setattr(embedding, "_load_model", lambda: fake)
    return fake


def test_passages_get_prefix_and_keep_order(model):
    vectors = embedding.embed_passages(["고양이", "여우"])
    assert model.seen == ["passage: 고양이", "passage: 여우"]
    assert [v[0] for v in vectors] == [0.0, 1.0]
    assert model.options["normalize_embeddings"] is True


def test_query_gets_its_own_prefix_and_returns_one_vector(model):
    vector = embedding.embed_query("고양이가 뭐야?")
    assert model.seen == ["query: 고양이가 뭐야?"]
    assert len(vector) == embedding.DIMENSIONS


def test_empty_list_does_not_load_model(monkeypatch):
    monkeypatch.setattr(embedding, "_load_model", lambda: pytest.fail("모델을 불러옴"))
    assert embedding.embed_passages([]) == []


@pytest.mark.parametrize("text", ["", "  \n"])
def test_blank_text_is_rejected(model, text):
    with pytest.raises(ValueError, match="빈 글"):
        embedding.embed_passages(["고양이", text])
    with pytest.raises(ValueError, match="빈 글"):
        embedding.embed_query(text)


def test_single_string_is_rejected(model):
    with pytest.raises(TypeError, match="목록"):
        embedding.embed_passages("고양이")


def test_wrong_vector_length_is_rejected(monkeypatch):
    monkeypatch.setattr(embedding, "_load_model", lambda: FakeModel(dimensions=3))
    with pytest.raises(ValueError, match="384"):
        embedding.embed_query("고양이")
