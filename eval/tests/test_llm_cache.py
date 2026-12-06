from pathlib import Path

import pytest

from ai_service.llm import LLMUnavailableError
from ai_service.tests.fakes import FakeLLMClient
from eval.answers.llm_cache import CachedLLMClient, CacheFileError, CallPacing, request_key


def cached_client(
    provider: FakeLLMClient,
    cache_path: Path,
    sleeps: list[float],
    max_calls: int = 10,
    temperature: float = 0.6,
) -> CachedLLMClient:
    return CachedLLMClient(
        provider, "fake-llm", temperature, cache_path, CallPacing(max_calls, 5.0), sleeps.append
    )


def test_the_same_request_is_answered_from_the_cache_even_in_a_new_run(tmp_path: Path) -> None:
    cache_path = tmp_path / "cache.jsonl"
    first_provider = FakeLLMClient(["A semaphore is a counter [1]."])
    first = cached_client(first_provider, cache_path, [])
    first.complete("system", "user", 100)

    second_provider = FakeLLMClient([])
    second = cached_client(second_provider, cache_path, [])
    response = second.complete("system", "user", 100)

    assert response.text == "A semaphore is a counter [1]."
    assert response.input_tokens == 1000
    assert (second.provider_calls, second.cached_replies) == (0, 1)
    assert second_provider.prompts == []


def test_a_different_temperature_or_prompt_is_a_different_request() -> None:
    base = request_key("fake-llm", 0.6, "system", "user", 100)

    assert request_key("fake-llm", 0.0, "system", "user", 100) != base
    assert request_key("fake-llm", 0.6, "system", "other user", 100) != base
    assert request_key("other-llm", 0.6, "system", "user", 100) != base
    assert request_key("fake-llm", 0.6, "system", "user", 100) == base


def test_calls_to_the_provider_are_paced_but_cached_replies_are_not(tmp_path: Path) -> None:
    sleeps: list[float] = []
    client = cached_client(FakeLLMClient(["one", "two"]), tmp_path / "cache.jsonl", sleeps)

    client.complete("system", "first", 100)
    client.complete("system", "first", 100)
    client.complete("system", "second", 100)

    assert sleeps == [5.0]
    assert (client.provider_calls, client.cached_replies) == (2, 1)


def test_the_call_limit_stops_the_run_as_an_unavailable_llm(tmp_path: Path) -> None:
    client = cached_client(FakeLLMClient(["one"]), tmp_path / "cache.jsonl", [], max_calls=1)
    client.complete("system", "first", 100)

    with pytest.raises(LLMUnavailableError, match="limit of 1 calls to fake-llm"):
        client.complete("system", "second", 100)

    assert client.last_error is not None
    assert "--max-llm-calls" in client.last_error


def test_a_provider_failure_is_remembered_and_not_saved(tmp_path: Path) -> None:
    cache_path = tmp_path / "cache.jsonl"
    provider = FakeLLMClient([LLMUnavailableError("status 429: rate limit"), "later"])
    client = cached_client(provider, cache_path, [])

    with pytest.raises(LLMUnavailableError):
        client.complete("system", "user", 100)

    assert client.last_error == "status 429: rate limit"
    assert not cache_path.exists()
    assert client.complete("system", "user", 100).text == "later"


def test_take_milliseconds_returns_the_llm_time_since_the_last_take(tmp_path: Path) -> None:
    cache_path = tmp_path / "cache.jsonl"
    cached_client(FakeLLMClient(["one"]), cache_path, []).complete("system", "user", 100)
    client = cached_client(FakeLLMClient([]), cache_path, [])
    saved_milliseconds = client.saved[request_key("fake-llm", 0.6, "system", "user", 100)]

    client.complete("system", "user", 100)

    assert client.take_milliseconds() == saved_milliseconds.milliseconds
    assert client.take_milliseconds() == 0.0


def test_a_damaged_cache_line_names_the_line_to_delete(tmp_path: Path) -> None:
    cache_path = tmp_path / "cache.jsonl"
    cache_path.write_text('{"key": "abc"}\n', encoding="utf-8")

    with pytest.raises(CacheFileError, match="line 1"):
        cached_client(FakeLLMClient([]), cache_path, [])
