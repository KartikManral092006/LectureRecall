import pytest
from fastapi.testclient import TestClient

from ai_service.api import create_app, tokens_match
from ai_service.settings import ApiSettings

INTERNAL_TOKEN = "a" * 64


@pytest.fixture
def client() -> TestClient:
    settings = ApiSettings(
        database_url="postgresql://unused",
        storage_root="/tmp/unused",
        internal_api_token=INTERNAL_TOKEN,
    )
    return TestClient(create_app(settings))


def test_health_returns_ok_with_correct_token(client: TestClient) -> None:
    response = client.get("/health", headers={"Authorization": f"Bearer {INTERNAL_TOKEN}"})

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
    headers = {"Authorization": f"Bearer {INTERNAL_TOKEN}"}

    for path in ["/docs", "/redoc", "/openapi.json"]:
        assert client.get(path, headers=headers).status_code == 404


def test_tokens_match_only_identical_tokens() -> None:
    assert tokens_match("same-token", "same-token")
    assert not tokens_match("same-token", "other-token")
    assert not tokens_match("", "same-token")
