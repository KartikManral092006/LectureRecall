from decimal import Decimal

import psycopg
import pytest
from fastapi.testclient import TestClient

from ai_service.api import create_app, llm_client_for, tokens_match
from ai_service.chunk_store import bump_course_index_version, replace_chunks
from ai_service.chunking import DEFAULT_CHUNK_CONFIG, Chunk
from ai_service.keyword_index import KeywordIndexCache
from ai_service.llm import GroqClient
from ai_service.search import SearchTools
from ai_service.settings import ApiSettings, EmbeddingSettings, LLMSettings, QuestionLimits
from ai_service.tests.fakes import (
    FakeEmbedder,
    FakeLLMClient,
    FakeReranker,
    create_course,
    create_lecture,
    create_user,
)

INTERNAL_TOKEN = "a" * 64
AUTHORIZED = {"Authorization": f"Bearer {INTERNAL_TOKEN}"}
LLM_SETTINGS = LLMSettings(
    api_key="gsk_unused",
    model="openai/gpt-oss-120b",
    input_price_per_million_tokens=Decimal("0.33"),
    output_price_per_million_tokens=Decimal("0.71"),
)
SEMAPHORE_TEXTS = [
    "A semaphore is a counter.",
    "Paging splits memory into pages.",
    "Deadlock needs circular wait.",
]


def api_settings(database_url: str, llm: LLMSettings | None = None) -> ApiSettings:
    return ApiSettings(
        database_url=database_url,
        storage_root="/tmp/unused",
        internal_api_token=INTERNAL_TOKEN,
        embedding=EmbeddingSettings(model="fake-embedder", dimensions=768),
        reranker_model="fake-reranker",
        llm=llm,
        question_limits=QuestionLimits(per_user_per_day=20, global_per_day=300),
    )


def make_client(
    database_url: str = "postgresql://unused", llm_client: FakeLLMClient | None = None
) -> TestClient:
    llm = LLM_SETTINGS if llm_client is not None else None
    tools = SearchTools(
        embedding_model=FakeEmbedder().model(),
        reranker=FakeReranker().reranker(),
        keyword_indexes=KeywordIndexCache(),
    )
    return TestClient(create_app(api_settings(database_url, llm), tools, llm_client))


def index_course(connection: psycopg.Connection) -> tuple[int, int]:
    course_id = create_course(connection)
    lecture_id = create_lecture(connection, course_id, number=4)
    chunks = [
        Chunk(index, index * 40.0, index * 40.0 + 45.0, text, text)
        for index, text in enumerate(SEMAPHORE_TEXTS)
    ]
    vectors = FakeEmbedder().encode(["passage: " + text for text in SEMAPHORE_TEXTS])
    replace_chunks(
        connection, lecture_id, DEFAULT_CHUNK_CONFIG.name, chunks, vectors, "fake-embedder"
    )
    bump_course_index_version(connection, lecture_id)
    return course_id, lecture_id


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
    course_id, lecture_id = index_course(connection)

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


def test_answer_is_refused_without_token(client: TestClient) -> None:
    response = client.post("/answer", json={"course_id": 1, "user_id": 1, "question": "x"})

    assert response.status_code == 401


@pytest.mark.parametrize(
    "body",
    [
        {"course_id": 1, "question": "semaphore"},
        {"course_id": 1, "user_id": 0, "question": "semaphore"},
        {"course_id": 1, "user_id": 1, "question": "  "},
        {"course_id": 1, "user_id": 1, "question": "x" * 501},
        {"course_id": 1, "user_id": 1, "question": "semaphore", "mode": "keyword"},
    ],
)
def test_answer_rejects_a_request_that_breaks_the_contract(
    client: TestClient, body: dict[str, object]
) -> None:
    response = client.post("/answer", json=body, headers=AUTHORIZED)

    assert response.status_code == 422


def test_answer_returns_a_cited_answer_with_lecture_times_and_the_search_results(
    connection: psycopg.Connection, database_url: str
) -> None:
    course_id, lecture_id = index_course(connection)
    user_id = create_user(connection)
    llm = FakeLLMClient(["A semaphore is a counter [1]."], input_tokens=1000, output_tokens=100)

    response = make_client(database_url, llm).post(
        "/answer",
        json={"course_id": course_id, "user_id": user_id, "question": " semaphore counter "},
        headers=AUTHORIZED,
    )

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "answered"
    assert body["reason"] is None
    assert body["answer_text"] == "A semaphore is a counter [1]."
    assert body["citations"] == [
        {
            "number": 1,
            "chunk_id": body["results"][0]["chunk_id"],
            "lecture_id": lecture_id,
            "lecture_number": 4,
            "lecture_title": "Lecture 4",
            "start_seconds": 0.0,
        }
    ]
    assert body["results"][0]["text"] == "A semaphore is a counter."
    assert body["cached"] is False
    assert body["llm_model"] == "openai/gpt-oss-120b"
    assert (body["input_tokens"], body["output_tokens"]) == (1000, 100)
    assert body["cost_usd"] == "0.000401"
    assert body["latency_ms"] >= 0
    assert "<question>\nsemaphore counter\n</question>" in llm.prompts[0].user_prompt


def test_answer_without_a_configured_llm_returns_search_results(
    connection: psycopg.Connection, database_url: str
) -> None:
    course_id, _ = index_course(connection)
    user_id = create_user(connection)

    response = make_client(database_url).post(
        "/answer",
        json={"course_id": course_id, "user_id": user_id, "question": "semaphore counter"},
        headers=AUTHORIZED,
    )

    body = response.json()
    assert (body["status"], body["reason"]) == ("search_only", "llm_not_configured")
    assert body["answer_text"] is None
    assert body["results"][0]["text"] == "A semaphore is a counter."


def test_answer_for_a_course_that_does_not_exist_returns_404(
    connection: psycopg.Connection, database_url: str
) -> None:
    user_id = create_user(connection)

    response = make_client(database_url).post(
        "/answer",
        json={"course_id": 999_999, "user_id": user_id, "question": "semaphore"},
        headers=AUTHORIZED,
    )

    assert response.status_code == 404


def test_the_llm_client_is_groq_with_the_configured_model_only_when_a_key_is_set() -> None:
    assert llm_client_for(api_settings("postgresql://unused")) is None
    client = llm_client_for(api_settings("postgresql://unused", LLM_SETTINGS))
    assert isinstance(client, GroqClient)
    assert client.model == "openai/gpt-oss-120b"
