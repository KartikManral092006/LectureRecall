import http.client
import json
import urllib.error
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any, Protocol

from ai_service.settings import LLMSettings

GROQ_CHAT_COMPLETIONS_URL = "https://api.groq.com/openai/v1/chat/completions"
REQUEST_TIMEOUT_SECONDS = 30.0
REASONING_EFFORT = "low"
TEMPERATURE = 0.6
USER_AGENT = "LectureRecall/0.1"
ERROR_BODY_PREVIEW_LENGTH = 300
UNREADABLE_ERROR_BODY = "the error details could not be read"

PostJson = Callable[[str, dict[str, str], dict[str, Any], float], dict[str, Any]]


@dataclass(frozen=True)
class LLMResponse:
    text: str
    input_tokens: int
    output_tokens: int
    model: str


class LLMClient(Protocol):
    def complete(
        self, system_prompt: str, user_prompt: str, max_output_tokens: int
    ) -> LLMResponse: ...


class LLMUnavailableError(Exception):
    pass


def provider_error_message(error: urllib.error.HTTPError) -> str:
    try:
        body = error.read().decode("utf-8", errors="replace")
    except (OSError, http.client.HTTPException):
        return UNREADABLE_ERROR_BODY
    try:
        return str(json.loads(body)["error"]["message"])
    except (ValueError, KeyError, TypeError):
        return body[:ERROR_BODY_PREVIEW_LENGTH]


def post_json(
    url: str, headers: dict[str, str], body: dict[str, Any], timeout_seconds: float
) -> dict[str, Any]:
    request = urllib.request.Request(
        url, data=json.dumps(body).encode("utf-8"), headers=headers, method="POST"
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout_seconds) as response:
            return json.loads(response.read())
    except urllib.error.HTTPError as error:
        raise LLMUnavailableError(
            f"The LLM provider answered with status {error.code}: {provider_error_message(error)}"
        ) from error
    except (OSError, ValueError, http.client.HTTPException) as error:
        raise LLMUnavailableError(
            f"Could not get an answer from the LLM provider: {error}"
        ) from error


def chat_request_body(
    model: str,
    system_prompt: str,
    user_prompt: str,
    max_output_tokens: int,
    temperature: float = TEMPERATURE,
) -> dict[str, Any]:
    return {
        "model": model,
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
        "max_completion_tokens": max_output_tokens,
        "temperature": temperature,
        "reasoning_effort": REASONING_EFFORT,
        "include_reasoning": False,
    }


def response_from_document(document: dict[str, Any], requested_model: str) -> LLMResponse:
    try:
        message = document["choices"][0]["message"]
        usage = document["usage"]
        return LLMResponse(
            text=(message.get("content") or "").strip(),
            input_tokens=int(usage["prompt_tokens"]),
            output_tokens=int(usage["completion_tokens"]),
            model=str(document.get("model") or requested_model),
        )
    except (KeyError, IndexError, TypeError, ValueError, AttributeError) as error:
        raise LLMUnavailableError(
            f"The LLM provider's reply did not have the expected fields: {error!r}"
        ) from error


@dataclass(frozen=True)
class GroqClient:
    api_key: str = field(repr=False)
    model: str
    post: PostJson = post_json
    temperature: float = TEMPERATURE

    def complete(self, system_prompt: str, user_prompt: str, max_output_tokens: int) -> LLMResponse:
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
            "User-Agent": USER_AGENT,
        }
        body = chat_request_body(
            self.model, system_prompt, user_prompt, max_output_tokens, self.temperature
        )
        document = self.post(GROQ_CHAT_COMPLETIONS_URL, headers, body, REQUEST_TIMEOUT_SECONDS)
        return response_from_document(document, self.model)


def llm_client_for(llm_settings: LLMSettings | None) -> LLMClient | None:
    if llm_settings is None:
        return None
    return GroqClient(api_key=llm_settings.api_key, model=llm_settings.model)
