import time
from dataclasses import dataclass
from decimal import Decimal

import psycopg

from ai_service.answer_prompt import ANSWER_SYSTEM_PROMPT, answer_user_prompt, retry_user_prompt
from ai_service.answer_store import (
    AnswerRecord,
    CachedAnswer,
    CacheKey,
    Citation,
    count_recent_llm_calls,
    count_recent_llm_calls_of_user,
    find_cached_answer,
    save_answer,
)
from ai_service.citations import check_citations
from ai_service.keyword_index import course_index_version
from ai_service.llm import LLMClient, LLMResponse, LLMUnavailableError
from ai_service.refusal import best_score, should_refuse
from ai_service.search import ChunkDetails, SearchHit, SearchQuery, SearchTools, search
from ai_service.search_text import plain_text
from ai_service.settings import LLMSettings, QuestionLimits

MAX_LLM_ATTEMPTS = 2
TOKENS_PER_PRICE_UNIT = Decimal(1_000_000)
COST_STEP = Decimal("0.000001")


class UnknownCourseError(Exception):
    pass


@dataclass(frozen=True)
class AnswerConfig:
    search_mode: str = "hybrid_rerank"
    refusal_threshold: float = 0.0
    chunks_in_prompt: int = 6
    results_shown: int = 10
    max_output_tokens: int = 1024


@dataclass(frozen=True)
class AnswerTools:
    search: SearchTools
    llm: LLMClient | None
    llm_settings: LLMSettings | None
    limits: QuestionLimits
    config: AnswerConfig = AnswerConfig()

    @property
    def retrieval_config(self) -> str:
        return f"{self.search.chunk_config.name}/{self.config.search_mode}"


@dataclass(frozen=True)
class AnswerRequest:
    course_id: int
    user_id: int
    question: str


@dataclass(frozen=True)
class LLMAnswer:
    status: str
    status_reason: str | None
    answer_text: str | None
    cited_numbers: tuple[int, ...]
    responses: tuple[LLMResponse, ...]

    @property
    def input_tokens(self) -> int:
        return sum(response.input_tokens for response in self.responses)

    @property
    def output_tokens(self) -> int:
        return sum(response.output_tokens for response in self.responses)


@dataclass(frozen=True)
class AnswerOutcome:
    status: str
    status_reason: str | None
    answer_text: str | None = None
    citations: tuple[Citation, ...] = ()
    llm_model: str | None = None
    input_tokens: int = 0
    output_tokens: int = 0
    cost_usd: Decimal = Decimal(0)
    cached_from_answer_id: int | None = None


@dataclass(frozen=True)
class AnswerResult:
    answer_id: int
    record: AnswerRecord
    citations: tuple[Citation, ...]
    results: tuple[SearchHit, ...]


def token_cost(input_tokens: int, output_tokens: int, settings: LLMSettings) -> Decimal:
    input_cost = Decimal(input_tokens) * settings.input_price_per_million_tokens
    output_cost = Decimal(output_tokens) * settings.output_price_per_million_tokens
    return ((input_cost + output_cost) / TOKENS_PER_PRICE_UNIT).quantize(COST_STEP)


def ask_llm(
    llm: LLMClient, config: AnswerConfig, question: str, chunks: list[ChunkDetails]
) -> LLMAnswer:
    first_prompt = answer_user_prompt(question, chunks)
    prompt = first_prompt
    responses: list[LLMResponse] = []
    for _ in range(MAX_LLM_ATTEMPTS):
        try:
            response = llm.complete(ANSWER_SYSTEM_PROMPT, prompt, config.max_output_tokens)
        except LLMUnavailableError:
            return LLMAnswer("search_only", "llm_unavailable", None, (), tuple(responses))
        responses.append(response)
        check = check_citations(response.text, len(chunks))
        if check.not_covered:
            return LLMAnswer("not_covered", "llm_not_covered", None, (), tuple(responses))
        if check.valid:
            return LLMAnswer(
                "answered", None, check.cleaned_text, check.cited_numbers, tuple(responses)
            )
        prompt = retry_user_prompt(first_prompt, response.text, check, len(chunks))
    return LLMAnswer("search_only", "invalid_citations", None, (), tuple(responses))


def citations_for(
    cited_numbers: tuple[int, ...], chunks: list[ChunkDetails]
) -> tuple[Citation, ...]:
    citations = []
    for number in sorted(cited_numbers):
        chunk = chunks[number - 1]
        citations.append(
            Citation(
                number,
                chunk.chunk_id,
                chunk.lecture_id,
                chunk.lecture_number,
                chunk.lecture_title,
                chunk.start_seconds,
            )
        )
    return tuple(citations)


def outcome_from_generation(
    generation: LLMAnswer, chunks: list[ChunkDetails], settings: LLMSettings
) -> AnswerOutcome:
    return AnswerOutcome(
        status=generation.status,
        status_reason=generation.status_reason,
        answer_text=generation.answer_text,
        citations=citations_for(generation.cited_numbers, chunks),
        llm_model=settings.model,
        input_tokens=generation.input_tokens,
        output_tokens=generation.output_tokens,
        cost_usd=token_cost(generation.input_tokens, generation.output_tokens, settings),
    )


def outcome_from_cache(cached: CachedAnswer) -> AnswerOutcome:
    return AnswerOutcome(
        status=cached.status,
        status_reason=cached.status_reason,
        answer_text=cached.answer_text,
        citations=cached.citations,
        llm_model=cached.llm_model,
        cached_from_answer_id=cached.answer_id,
    )


def limit_reason(
    connection: psycopg.Connection, limits: QuestionLimits, user_id: int
) -> str | None:
    if count_recent_llm_calls_of_user(connection, user_id) >= limits.per_user_per_day:
        return "user_daily_limit"
    if count_recent_llm_calls(connection) >= limits.global_per_day:
        return "global_daily_limit"
    return None


def is_refused(hits: list[SearchHit], config: AnswerConfig) -> bool:
    score = best_score([hit.scores for hit in hits], config.search_mode)
    return should_refuse(score, config.refusal_threshold)


def prompt_chunks(hits: list[SearchHit], config: AnswerConfig) -> list[ChunkDetails]:
    return [hit.chunk for hit in hits[: config.chunks_in_prompt]]


def generate_outcome(
    llm: LLMClient,
    llm_settings: LLMSettings,
    config: AnswerConfig,
    question: str,
    hits: list[SearchHit],
) -> AnswerOutcome:
    chunks = prompt_chunks(hits, config)
    generation = ask_llm(llm, config, question, chunks)
    return outcome_from_generation(generation, chunks, llm_settings)


def decide_outcome(
    connection: psycopg.Connection,
    tools: AnswerTools,
    request: AnswerRequest,
    cache_key: CacheKey,
    hits: list[SearchHit],
) -> AnswerOutcome:
    if is_refused(hits, tools.config):
        return AnswerOutcome("not_covered", "below_refusal_threshold")
    cached = find_cached_answer(connection, cache_key)
    if cached is not None:
        return outcome_from_cache(cached)
    if tools.llm is None or tools.llm_settings is None:
        return AnswerOutcome("search_only", "llm_not_configured")
    reason = limit_reason(connection, tools.limits, request.user_id)
    if reason is not None:
        return AnswerOutcome("search_only", reason)
    return generate_outcome(tools.llm, tools.llm_settings, tools.config, request.question, hits)


def elapsed_milliseconds(started: float) -> int:
    return round((time.perf_counter() - started) * 1000)


def answer_question(
    connection: psycopg.Connection, tools: AnswerTools, request: AnswerRequest
) -> AnswerResult:
    started = time.perf_counter()
    index_version = course_index_version(connection, request.course_id)
    if index_version is None:
        raise UnknownCourseError(f"No course with id {request.course_id}.")
    query = SearchQuery(
        request.course_id, request.question, tools.config.search_mode, tools.config.results_shown
    )
    hits = search(connection, tools.search, query)
    cache_key = CacheKey(
        request.course_id, plain_text(request.question), index_version, tools.retrieval_config
    )
    outcome = decide_outcome(connection, tools, request, cache_key, hits)
    record = AnswerRecord(
        course_id=request.course_id,
        user_id=request.user_id,
        question=request.question,
        question_normalized=cache_key.question_normalized,
        status=outcome.status,
        status_reason=outcome.status_reason,
        answer_text=outcome.answer_text,
        retrieval_config=cache_key.retrieval_config,
        llm_model=outcome.llm_model,
        input_tokens=outcome.input_tokens,
        output_tokens=outcome.output_tokens,
        cost_usd=outcome.cost_usd,
        latency_ms=elapsed_milliseconds(started),
        index_version=index_version,
        cached_from_answer_id=outcome.cached_from_answer_id,
    )
    answer_id = save_answer(connection, record, outcome.citations)
    return AnswerResult(answer_id, record, outcome.citations, tuple(hits))
