import hmac
from dataclasses import asdict
from typing import Annotated, Any, Literal

import psycopg
from fastapi import Depends, FastAPI, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from ai_service.answers import (
    AnswerRequest,
    AnswerResult,
    AnswerTools,
    UnknownCourseError,
    answer_question,
)
from ai_service.llm import GroqClient, LLMClient
from ai_service.search import SearchHit, SearchQuery, SearchTools, search
from ai_service.search_models import load_search_tools
from ai_service.settings import ApiSettings, load_api_settings

LARGEST_DATABASE_ID = 2_147_483_647
MAX_QUESTION_LENGTH = 500
MAX_RESULTS = 30
DEFAULT_RESULTS = 10

bearer_scheme = HTTPBearer(auto_error=False)

Question = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=MAX_QUESTION_LENGTH)
]


class SearchRequestBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    course_id: int = Field(
        gt=0,
        le=LARGEST_DATABASE_ID,
        description="Course to search. The web app has already checked that the user is a member.",
    )
    question: Question = Field(description="The student's question or search words, any script.")
    mode: Literal["keyword", "vector", "hybrid", "hybrid_rerank"] = Field(
        description="keyword: BM25 on romanized text. vector: embeddings. hybrid: both fused "
        "with reciprocal rank fusion. hybrid_rerank: the top hybrid results reranked."
    )
    k: int = Field(default=DEFAULT_RESULTS, ge=1, le=MAX_RESULTS, description="Results to return.")


class AnswerRequestBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    course_id: int = Field(
        gt=0,
        le=LARGEST_DATABASE_ID,
        description="Course to answer from. The web app has already checked that the user is a "
        "member.",
    )
    user_id: int = Field(
        gt=0,
        le=LARGEST_DATABASE_ID,
        description="The signed-in user who asked, for the daily limits and feedback.",
    )
    question: Question = Field(description="The student's question, any script.")


def tokens_match(given_token: str, expected_token: str) -> bool:
    return hmac.compare_digest(given_token.encode(), expected_token.encode())


def require_internal_token(
    request: Request,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer_scheme)],
) -> None:
    expected_token = request.app.state.settings.internal_api_token
    if credentials is None or not tokens_match(credentials.credentials, expected_token):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing or invalid internal API token.",
            headers={"WWW-Authenticate": "Bearer"},
        )


def hit_document(hit: SearchHit) -> dict[str, Any]:
    return {**asdict(hit.chunk), "scores": asdict(hit.scores)}


def search_response(
    query: SearchQuery, tools: SearchTools, hits: list[SearchHit]
) -> dict[str, Any]:
    return {
        "mode": query.mode,
        "chunk_config": tools.chunk_config.name,
        "embedding_model": tools.embedding_model.name,
        "reranker_model": tools.reranker.name,
        "results": [hit_document(hit) for hit in hits],
    }


def answer_response(result: AnswerResult) -> dict[str, Any]:
    record = result.record
    return {
        "answer_id": result.answer_id,
        "status": record.status,
        "reason": record.status_reason,
        "answer_text": record.answer_text,
        "citations": [asdict(citation) for citation in result.citations],
        "results": [hit_document(hit) for hit in result.results],
        "cached": record.cached_from_answer_id is not None,
        "retrieval_config": record.retrieval_config,
        "llm_model": record.llm_model,
        "input_tokens": record.input_tokens,
        "output_tokens": record.output_tokens,
        "cost_usd": str(record.cost_usd),
        "latency_ms": record.latency_ms,
    }


def create_app(
    settings: ApiSettings, search_tools: SearchTools, llm_client: LLMClient | None = None
) -> FastAPI:
    app = FastAPI(
        title="LectureRecall internal AI API",
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
        dependencies=[Depends(require_internal_token)],
    )
    app.state.settings = settings
    answer_tools = AnswerTools(
        search=search_tools,
        llm=llm_client,
        llm_settings=settings.llm,
        limits=settings.question_limits,
    )

    @app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.post("/search")
    def search_course(body: SearchRequestBody) -> dict[str, Any]:
        query = SearchQuery(body.course_id, body.question, body.mode, body.k)
        with psycopg.connect(settings.database_url, autocommit=True) as connection:
            hits = search(connection, search_tools, query)
        return search_response(query, search_tools, hits)

    @app.post("/answer")
    def answer_course_question(body: AnswerRequestBody) -> dict[str, Any]:
        request = AnswerRequest(body.course_id, body.user_id, body.question)
        try:
            with psycopg.connect(settings.database_url, autocommit=True) as connection:
                result = answer_question(connection, answer_tools, request)
        except UnknownCourseError as error:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(error)) from error
        return answer_response(result)

    return app


def llm_client_for(settings: ApiSettings) -> LLMClient | None:
    if settings.llm is None:
        return None
    return GroqClient(api_key=settings.llm.api_key, model=settings.llm.model)


def create_app_from_environment() -> FastAPI:
    settings = load_api_settings()
    return create_app(settings, load_search_tools(settings), llm_client_for(settings))
