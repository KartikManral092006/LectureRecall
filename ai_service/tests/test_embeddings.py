import pytest

from ai_service.embeddings import (
    EmbeddingModel,
    check_dimensions,
    embed_passages,
    embed_query,
    text_prefixes,
    vector_literal,
)
from ai_service.tests.fakes import FakeEmbedder
from ai_service.transcription import StopRequestedError


def test_text_prefixes_are_the_e5_prefixes_for_e5_models_only() -> None:
    assert text_prefixes("intfloat/multilingual-e5-base") == ("query: ", "passage: ")
    assert text_prefixes("models/finetuned/lecturerecall-e5/") == ("query: ", "passage: ")
    assert text_prefixes("BAAI/bge-m3") == ("", "")


def test_embed_query_adds_the_query_prefix() -> None:
    embedder = FakeEmbedder()

    embed_query(embedder.model(), "what is a semaphore")

    assert embedder.encoded_texts == ["query: what is a semaphore"]


def test_embed_passages_adds_the_passage_prefix_and_encodes_in_batches() -> None:
    batch_sizes: list[int] = []

    def encode(texts: list[str]) -> list[list[float]]:
        batch_sizes.append(len(texts))
        assert all(text.startswith("passage: ") for text in texts)
        return [[1.0, 0.0] for _ in texts]

    model = EmbeddingModel("fake", 2, encode, "query: ", "passage: ")

    vectors = embed_passages(
        model, [f"chunk {number}" for number in range(5)], lambda: False, batch_size=2
    )

    assert batch_sizes == [2, 2, 1]
    assert len(vectors) == 5


def test_embed_passages_stops_between_batches_when_the_worker_is_stopping() -> None:
    embedder = FakeEmbedder()
    checks = iter([False, True])

    with pytest.raises(StopRequestedError):
        embed_passages(embedder.model(), ["a", "b", "c"], lambda: next(checks), batch_size=2)

    assert embedder.encoded_texts == ["passage: a", "passage: b"]


def test_check_dimensions_names_the_setting_when_the_sizes_differ() -> None:
    model = FakeEmbedder(dimensions=384).model("small-model")

    with pytest.raises(ValueError, match="small-model makes vectors of 384.*EMBEDDING_DIMENSIONS"):
        check_dimensions(model, 768)


def test_vector_literal_writes_the_text_form_pgvector_reads() -> None:
    assert vector_literal([0.5, -1, 2.25]) == "[0.5,-1.0,2.25]"
