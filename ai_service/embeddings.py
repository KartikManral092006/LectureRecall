from collections.abc import Callable, Sequence
from dataclasses import dataclass

from ai_service.transcription import StopRequestedError

EMBEDDING_BATCH_SIZE = 16
E5_QUERY_PREFIX = "query: "
E5_PASSAGE_PREFIX = "passage: "

Vector = list[float]


@dataclass(frozen=True)
class EmbeddingModel:
    name: str
    dimensions: int
    encode: Callable[[list[str]], list[Vector]]
    query_prefix: str
    passage_prefix: str


def text_prefixes(model_name: str) -> tuple[str, str]:
    short_name = model_name.lower().rstrip("/").split("/")[-1]
    if "e5" in short_name.split("-"):
        return E5_QUERY_PREFIX, E5_PASSAGE_PREFIX
    return "", ""


def check_dimensions(model: EmbeddingModel, expected_dimensions: int) -> None:
    if model.dimensions != expected_dimensions:
        raise ValueError(
            f"{model.name} makes vectors of {model.dimensions} numbers but EMBEDDING_DIMENSIONS "
            f"is {expected_dimensions}. Change EMBEDDING_DIMENSIONS and add a migration that "
            "resizes chunk_embeddings.embedding (DECISIONS 012)."
        )


def embed_query(model: EmbeddingModel, question: str) -> Vector:
    return model.encode([model.query_prefix + question])[0]


def embed_passages(
    model: EmbeddingModel,
    texts: list[str],
    should_stop: Callable[[], bool],
    batch_size: int = EMBEDDING_BATCH_SIZE,
) -> list[Vector]:
    vectors: list[Vector] = []
    for start in range(0, len(texts), batch_size):
        if should_stop():
            raise StopRequestedError()
        batch = [model.passage_prefix + text for text in texts[start : start + batch_size]]
        vectors.extend(model.encode(batch))
    return vectors


def vector_literal(vector: Sequence[float]) -> str:
    return "[" + ",".join(repr(float(value)) for value in vector) + "]"
