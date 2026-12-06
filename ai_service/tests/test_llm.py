import http.client
import io
import json
import urllib.error
import urllib.request
from decimal import Decimal
from email.message import Message
from typing import Any

import pytest

from ai_service.llm import (
    GROQ_CHAT_COMPLETIONS_URL,
    GroqClient,
    LLMResponse,
    LLMUnavailableError,
    llm_client_for,
    post_json,
)
from ai_service.settings import LLMSettings

GROQ_REPLY = {
    "model": "openai/gpt-oss-120b",
    "choices": [
        {
            "index": 0,
            "message": {"role": "assistant", "content": " A semaphore is a counter [1]. "},
            "finish_reason": "stop",
        }
    ],
    "usage": {"prompt_tokens": 812, "completion_tokens": 64, "total_tokens": 876},
}


class RecordingPost:
    def __init__(self, reply: dict[str, Any]) -> None:
        self.reply = reply
        self.calls: list[dict[str, Any]] = []

    def __call__(
        self, url: str, headers: dict[str, str], body: dict[str, Any], timeout_seconds: float
    ) -> dict[str, Any]:
        self.calls.append({"url": url, "headers": headers, "body": body})
        return self.reply


def test_groq_client_sends_both_prompts_and_the_answer_settings() -> None:
    post = RecordingPost(GROQ_REPLY)
    client = GroqClient(api_key="gsk_test", model="openai/gpt-oss-120b", post=post)

    client.complete("system rules", "question and chunks", max_output_tokens=1024)

    call = post.calls[0]
    assert call["url"] == GROQ_CHAT_COMPLETIONS_URL
    assert call["headers"]["Authorization"] == "Bearer gsk_test"
    assert call["body"] == {
        "model": "openai/gpt-oss-120b",
        "messages": [
            {"role": "system", "content": "system rules"},
            {"role": "user", "content": "question and chunks"},
        ],
        "max_completion_tokens": 1024,
        "temperature": 0.6,
        "reasoning_effort": "low",
        "include_reasoning": False,
    }


def test_groq_client_sends_the_temperature_it_was_given() -> None:
    post = RecordingPost(GROQ_REPLY)
    client = GroqClient(api_key="gsk_test", model="openai/gpt-oss-20b", post=post, temperature=0.0)

    client.complete("system", "user", max_output_tokens=512)

    assert post.calls[0]["body"]["temperature"] == 0.0


def test_groq_client_returns_the_text_and_token_counts() -> None:
    client = GroqClient(
        api_key="gsk_test", model="openai/gpt-oss-120b", post=RecordingPost(GROQ_REPLY)
    )

    response = client.complete("system", "user", max_output_tokens=1024)

    assert response == LLMResponse(
        text="A semaphore is a counter [1].",
        input_tokens=812,
        output_tokens=64,
        model="openai/gpt-oss-120b",
    )


def test_groq_client_raises_unavailable_when_the_reply_has_no_choices() -> None:
    client = GroqClient(api_key="gsk_test", model="m", post=RecordingPost({"choices": []}))

    with pytest.raises(LLMUnavailableError, match="expected fields"):
        client.complete("system", "user", max_output_tokens=1024)


def test_groq_client_does_not_show_the_api_key_in_its_repr() -> None:
    client = GroqClient(api_key="gsk_secret_value", model="openai/gpt-oss-120b")

    assert "gsk_secret_value" not in repr(client)


def test_post_json_raises_unavailable_with_the_provider_message_on_an_error_status(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    error_body = json.dumps({"error": {"message": "Rate limit reached", "type": "tokens"}})

    def answer_too_many_requests(request: urllib.request.Request, timeout: float) -> None:
        raise urllib.error.HTTPError(
            request.full_url, 429, "Too Many Requests", Message(), io.BytesIO(error_body.encode())
        )

    monkeypatch.setattr(urllib.request, "urlopen", answer_too_many_requests)

    with pytest.raises(LLMUnavailableError, match="status 429: Rate limit reached"):
        post_json(GROQ_CHAT_COMPLETIONS_URL, {}, {}, 5.0)


def test_post_json_raises_unavailable_when_nothing_listens() -> None:
    with pytest.raises(LLMUnavailableError, match="Could not get an answer"):
        post_json("http://127.0.0.1:9/chat", {}, {}, 2.0)


class UnreadableBody(io.BytesIO):
    def read(self, size: int | None = -1) -> bytes:
        raise http.client.IncompleteRead(b"")


def test_post_json_raises_unavailable_when_the_error_body_cannot_be_read(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def answer_with_broken_body(request: urllib.request.Request, timeout: float) -> None:
        raise urllib.error.HTTPError(
            request.full_url, 503, "Service Unavailable", Message(), UnreadableBody()
        )

    monkeypatch.setattr(urllib.request, "urlopen", answer_with_broken_body)

    with pytest.raises(
        LLMUnavailableError, match="status 503: the error details could not be read"
    ):
        post_json(GROQ_CHAT_COMPLETIONS_URL, {}, {}, 5.0)


def test_post_json_raises_unavailable_when_the_connection_breaks_mid_reply(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def answer_with_bad_status_line(request: urllib.request.Request, timeout: float) -> None:
        raise http.client.BadStatusLine("garbage")

    monkeypatch.setattr(urllib.request, "urlopen", answer_with_bad_status_line)

    with pytest.raises(LLMUnavailableError, match="Could not get an answer"):
        post_json(GROQ_CHAT_COMPLETIONS_URL, {}, {}, 5.0)


def test_llm_client_for_returns_groq_with_the_model_only_when_a_key_is_set() -> None:
    settings = LLMSettings(
        api_key="test-key-not-real",
        model="openai/gpt-oss-120b",
        input_price_per_million_tokens=Decimal("0.15"),
        output_price_per_million_tokens=Decimal("0.60"),
    )

    client = llm_client_for(settings)

    assert llm_client_for(None) is None
    assert isinstance(client, GroqClient)
    assert client.model == "openai/gpt-oss-120b"
