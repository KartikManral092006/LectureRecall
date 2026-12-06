import psycopg
import pytest
from fastapi.testclient import TestClient

from ai_service.api import create_app, tokens_match
from ai_service.chunk_store import bump_course_index_version, replace_chunks
from ai_service.chunking import DEFAULT_CHUNK_CONFIG, Chunk
from ai_service.keyword_index import KeywordIndexCache
from ai_service.search import SearchTools
from ai_service.settings import ApiSettings, EmbeddingSettings
from ai_service.tests.fakes import FakeEmbedder, FakeReranker, create_course, create_lecture

INTERNAL_TOKEN = "a" * 64
AUTHORIZED = {"Authorization": f"Bearer {INTERNAL_TOKEN}"}


def make_client(database_url: str = "postgresql://unused") -> TestClient:
    settings = ApiSettings(
        database_url=database_url,
        storage_root="/tmp/unused",
        internal_api_token=INTERNAL_TOKEN,
        embedding=EmbeddingSettings(model="fake-embedder", dimensions=768),
        reranker_model="fake-reranker",
    )
    tools = SearchTools(
        embedding_model=FakeEmbedder().model(),
        reranker=FakeReranker().reranker(),
        keyword_indexes=KeywordIndexCache(),
    )
    return TestClient(create_app(settings, tools))


@pytest.fixture
def client() -> TestClient:
    return make_client()


def test_health_returns_ok_with_correct_token(client: TestClient) -> None:
    response = client.get("/health", headers=AUTHORIZED)

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_health_is_refused_without_token(client: TestClient) -> None:
    response = client.get("/health")

    assert response.status_code == 401


def test_health_is_refused_with_wrong_token(client: TestClient) -> None:
    response = client.get("/health", headers={"Authorization": f"Bearer {'b' * 64}"})

    assert response.status_code == 401


def test_health_is_refused_with_non_bearer_scheme(client: TestClient) -> None:
    response = client.get("/health", headers={"Authorization": f"Basic {INTERNAL_TOKEN}"})

    assert response.status_code == 401


def test_api_documentation_routes_are_not_served(client: TestClient) -> None:
    for path in ["/docs", "/redoc", "/openapi.json"]:
        assert client.get(path, headers=AUTHORIZED).status_code == 404


def test_tokens_match_only_identical_tokens() -> None:
    assert tokens_match("same-token", "same-token")
    assert not tokens_match("same-token", "other-token")
    assert not tokens_match("", "same-token")


def test_search_is_refused_without_token(client: TestClient) -> None:
    response = client.post("/search", json={"course_id": 1, "question": "x", "mode": "keyword"})

    assert response.status_code == 401


@pytest.mark.parametrize(
    "body",
    [
        {"course_id": 1, "question": "   ", "mode": "keyword"},
        {"course_id": 1, "question": "x" * 501, "mode": "keyword"},
        {"course_id": 1, "question": "semaphore", "mode": "semantic"},
        {"course_id": 0, "question": "semaphore", "mode": "keyword"},
        {"course_id": 1, "question": "semaphore", "mode": "keyword", "k": 31},
        {"course_id": 1, "question": "semaphore", "mode": "keyword", "user_id": 5},
    ],
)
def test_search_rejects_a_request_that_breaks_the_contract(
    client: TestClient, body: dict[str, object]
) -> None:
    response = client.post("/search", json=body, headers=AUTHORIZED)

    assert response.status_code == 422


def test_search_returns_hits_with_lecture_times_and_scores(
    connection: psycopg.Connection, database_url: str
) -> None:
    course_id = create_course(connection)
    lecture_id = create_lecture(connection, course_id, number=4)
    texts = [
        "A semaphore is a counter.",
        "Paging splits memory into pages.",
        "Deadlock needs circular wait.",
    ]
    chunks = [
        Chunk(index, index * 40.0, index * 40.0 + 45.0, text, text)
        for index, text in enumerate(texts)
    ]
    vectors = FakeEmbedder().encode(["passage: " + text for text in texts])
    replace_chunks(
        connection, lecture_id, DEFAULT_CHUNK_CONFIG.name, chunks, vectors, "fake-embedder"
    )
    bump_course_index_version(connection, lecture_id)

    response = make_client(database_url).post(
        "/search",
        json={"course_id": course_id, "question": "  semaphore counter ", "mode": "hybrid_rerank"},
        headers=AUTHORIZED,
    )

    assert response.status_code == 200
    body = response.json()
    assert body["mode"] == "hybrid_rerank"
    assert body["chunk_config"] == "45s_overlap5s"
    assert body["embedding_model"] == "fake-embedder"
    first = body["results"][0]
    assert first["text"] == "A semaphore is a counter."
    assert first["lecture_id"] == lecture_id
    assert first["lecture_number"] == 4
    assert (first["start_seconds"], first["end_seconds"]) == (0.0, 45.0)
    assert set(first["scores"]) == {"keyword", "vector", "fused", "rerank"}
    assert first["scores"]["rerank"] == 2.0
