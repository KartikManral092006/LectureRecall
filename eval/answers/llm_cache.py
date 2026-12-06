import argparse
import hashlib
import json
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from ai_service.llm import (
    GroqClient,
    LLMClient,
    LLMResponse,
    LLMUnavailableError,
    chat_request_body,
)

DEFAULT_CACHE_PATH = Path("eval/cache/llm_replies.jsonl")
DEFAULT_MAX_LLM_CALLS = 100
DEFAULT_SECONDS_BETWEEN_CALLS = 20.0
CACHE_RULE = (
    "Every reply is saved in eval/cache/ under a hash of the exact request (model, temperature, "
    "prompts, token limit), and the same request is answered from there, so a stopped run "
    "continues where it stopped and a repeated run gets the same replies."
)


class CacheFileError(Exception):
    pass


@dataclass(frozen=True)
class CallPacing:
    max_calls: int = DEFAULT_MAX_LLM_CALLS
    seconds_between_calls: float = DEFAULT_SECONDS_BETWEEN_CALLS


@dataclass(frozen=True)
class SavedReply:
    response: LLMResponse
    milliseconds: float


def request_key(
    model: str, temperature: float, system_prompt: str, user_prompt: str, max_output_tokens: int
) -> str:
    body = chat_request_body(model, system_prompt, user_prompt, max_output_tokens, temperature)
    text = json.dumps(body, ensure_ascii=False, sort_keys=True)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def saved_reply_from(document: dict[str, object]) -> SavedReply:
    response = LLMResponse(
        text=str(document["text"]),
        input_tokens=int(document["input_tokens"]),
        output_tokens=int(document["output_tokens"]),
        model=str(document["model"]),
    )
    return SavedReply(response, float(document["milliseconds"]))


def read_saved_replies(path: Path) -> dict[str, SavedReply]:
    if not path.exists():
        return {}
    replies: dict[str, SavedReply] = {}
    lines = path.read_text(encoding="utf-8").splitlines()
    for line_number, line in enumerate(lines, start=1):
        if not line.strip():
            continue
        try:
            document = json.loads(line)
            replies[str(document["key"])] = saved_reply_from(document)
        except (json.JSONDecodeError, KeyError, TypeError, ValueError) as error:
            raise CacheFileError(
                f"{path} line {line_number} is not a saved reply ({error}). "
                "Delete that line and run again."
            ) from error
    return replies


def reply_document(key: str, reply: SavedReply) -> dict[str, object]:
    return {
        "key": key,
        "model": reply.response.model,
        "text": reply.response.text,
        "input_tokens": reply.response.input_tokens,
        "output_tokens": reply.response.output_tokens,
        "milliseconds": round(reply.milliseconds, 1),
        "created_at": datetime.now(UTC).isoformat(),
    }


class CachedLLMClient:
    def __init__(
        self,
        provider: LLMClient,
        model: str,
        temperature: float,
        cache_path: Path,
        pacing: CallPacing,
        sleep: Callable[[float], None],
    ) -> None:
        self.provider = provider
        self.model = model
        self.temperature = temperature
        self.cache_path = cache_path
        self.pacing = pacing
        self.sleep = sleep
        self.saved = read_saved_replies(cache_path)
        self.provider_calls = 0
        self.cached_replies = 0
        self.unspent_milliseconds = 0.0
        self.last_error: str | None = None

    def complete(self, system_prompt: str, user_prompt: str, max_output_tokens: int) -> LLMResponse:
        key = request_key(
            self.model, self.temperature, system_prompt, user_prompt, max_output_tokens
        )
        reply = self.saved.get(key)
        if reply is None:
            reply = self.ask_provider(system_prompt, user_prompt, max_output_tokens)
            self.save(key, reply)
        else:
            self.cached_replies += 1
        self.unspent_milliseconds += reply.milliseconds
        return reply.response

    def ask_provider(
        self, system_prompt: str, user_prompt: str, max_output_tokens: int
    ) -> SavedReply:
        if self.provider_calls >= self.pacing.max_calls:
            self.last_error = (
                f"this run's limit of {self.pacing.max_calls} calls to {self.model} is reached "
                "(--max-llm-calls)"
            )
            raise LLMUnavailableError(self.last_error)
        if self.provider_calls > 0:
            self.sleep(self.pacing.seconds_between_calls)
        self.provider_calls += 1
        started = time.perf_counter()
        try:
            response = self.provider.complete(system_prompt, user_prompt, max_output_tokens)
        except LLMUnavailableError as error:
            self.last_error = str(error)
            raise
        return SavedReply(response, 1000 * (time.perf_counter() - started))

    def save(self, key: str, reply: SavedReply) -> None:
        self.saved[key] = reply
        self.cache_path.parent.mkdir(parents=True, exist_ok=True)
        line = json.dumps(reply_document(key, reply), ensure_ascii=False) + "\n"
        with self.cache_path.open("a", encoding="utf-8") as handle:
            handle.write(line)

    def take_milliseconds(self) -> float:
        milliseconds = self.unspent_milliseconds
        self.unspent_milliseconds = 0.0
        return milliseconds


def cached_groq_client(
    api_key: str, model: str, temperature: float, cache_path: Path, pacing: CallPacing
) -> CachedLLMClient:
    provider = GroqClient(api_key=api_key, model=model, temperature=temperature)
    return CachedLLMClient(provider, model, temperature, cache_path, pacing, time.sleep)


def add_pacing_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--max-llm-calls",
        type=int,
        default=DEFAULT_MAX_LLM_CALLS,
        help="most calls to the provider per model in this run; cached replies do not count",
    )
    parser.add_argument(
        "--seconds-between-calls", type=float, default=DEFAULT_SECONDS_BETWEEN_CALLS
    )
    parser.add_argument("--cache", type=Path, default=DEFAULT_CACHE_PATH)


def checked_pacing(options: argparse.Namespace) -> CallPacing:
    if options.max_llm_calls < 1 or options.seconds_between_calls < 0:
        raise ValueError(
            "--max-llm-calls must be at least 1 and --seconds-between-calls at least 0"
        )
    return CallPacing(options.max_llm_calls, options.seconds_between_calls)
