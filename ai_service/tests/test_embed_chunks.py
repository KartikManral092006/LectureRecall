import psycopg
import pytest

from ai_service.chunking import DEFAULT_CHUNK_CONFIG
from ai_service.embed_chunks import checked_model_name, embed_course_chunks
from ai_service.embeddings import EmbeddingModel
from ai_service.index_lectures import CourseNotFoundError
from ai_service.tests.fakes import FakeEmbedder, create_course, create_lecture, save_lecture_chunks

FINE_TUNED = "models/finetuned/multilingual-e5-base-lecturerecall-test"
CHUNK_TEXTS = ["A semaphore is a counter.", "A mutex allows one process.", "Paging uses frames."]


def embedding_counts(connection: psycopg.Connection) -> dict[str, int]:
    rows = connection.execute(
        "SELECT embedding_model, count(*) FROM chunk_embeddings GROUP BY embedding_model"
    ).fetchall()
    return dict(rows)


def index_version(connection: psycopg.Connection) -> int:
    row = connection.execute("SELECT index_version FROM courses WHERE code = %s", ["CS-OS"])
    return row.fetchone()[0]


@pytest.fixture
def chunked_lecture(connection: psycopg.Connection) -> int:
    course_id = create_course(connection, "CS-OS")
    lecture_id = create_lecture(connection, course_id)
    save_lecture_chunks(connection, lecture_id, CHUNK_TEXTS, FakeEmbedder(), "fake")
    return lecture_id


def embed(connection: psycopg.Connection, embedder: FakeEmbedder, loads: list[str]) -> int:
    def load_model(model_name: str) -> EmbeddingModel:
        loads.append(model_name)
        return embedder.model(model_name)

    return embed_course_chunks(
        connection, "CS-OS", DEFAULT_CHUNK_CONFIG.name, FINE_TUNED, load_model, lambda text: None
    )


def test_embedding_adds_a_second_model_next_to_the_first_without_changing_the_index(
    connection: psycopg.Connection, chunked_lecture: int
) -> None:
    version_before = index_version(connection)
    embedder = FakeEmbedder()

    count = embed(connection, embedder, [])

    assert count == 3
    assert embedding_counts(connection) == {"fake": 3, FINE_TUNED: 3}
    assert embedder.encoded_texts == ["passage: " + text for text in CHUNK_TEXTS]
    assert index_version(connection) == version_before


def test_embedding_again_finds_nothing_left_and_does_not_load_the_model(
    connection: psycopg.Connection, chunked_lecture: int
) -> None:
    embed(connection, FakeEmbedder(), [])
    loads: list[str] = []

    count = embed(connection, FakeEmbedder(), loads)

    assert count == 0
    assert loads == []


def test_embedding_refuses_an_unknown_course_and_a_course_without_chunks(
    connection: psycopg.Connection,
) -> None:
    with pytest.raises(CourseNotFoundError):
        embed(connection, FakeEmbedder(), [])
    create_course(connection, "CS-OS")
    with pytest.raises(ValueError, match="has no 45s_overlap5s chunks"):
        embed(connection, FakeEmbedder(), [])


def test_model_name_must_be_relative_so_it_works_in_docker() -> None:
    assert checked_model_name(" models/finetuned/model-a/ ") == "models/finetuned/model-a"
    assert checked_model_name("intfloat/multilingual-e5-base") == "intfloat/multilingual-e5-base"
    with pytest.raises(ValueError, match="absolute path"):
        checked_model_name("/Users/someone/models/finetuned/model-a")
