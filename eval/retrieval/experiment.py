import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass

import psycopg

from ai_service.chunking import ChunkConfig
from ai_service.embeddings import EmbeddingModel
from ai_service.keyword_index import KeywordIndexCache
from ai_service.reranking import Reranker
from ai_service.search import ChunkScores, SearchHit, SearchQuery, SearchTools, search
from eval.retrieval.database import ChunkStatistics, chunk_statistics
from eval.retrieval.language import detect_language
from eval.retrieval.metrics import RESULTS_PER_QUESTION, first_correct_rank, is_correct_chunk
from eval.retrieval.questions import Question


@dataclass(frozen=True)
class SearchConfiguration:
    chunk_config: ChunkConfig
    mode: str

    @property
    def label(self) -> str:
        return f"{self.chunk_config.name}, {self.mode}"

    @property
    def slug(self) -> str:
        return f"{self.chunk_config.name}-{self.mode}"


@dataclass(frozen=True)
class SearchModels:
    embedding_model: EmbeddingModel
    reranker: Reranker


@dataclass(frozen=True)
class RetrievedChunk:
    chunk_id: int
    lecture_number: int
    start_seconds: float
    end_seconds: float
    correct: bool
    scores: ChunkScores
    text: str


@dataclass(frozen=True)
class QuestionResult:
    question: Question
    language: str
    retrieved: tuple[RetrievedChunk, ...]
    first_correct_rank: int | None
    search_seconds: float


@dataclass(frozen=True)
class ConfigurationResult:
    configuration: SearchConfiguration
    chunks: ChunkStatistics
    questions: tuple[QuestionResult, ...]

    @property
    def mean_search_milliseconds(self) -> float:
        total_seconds = sum(result.search_seconds for result in self.questions)
        return 1000 * total_seconds / len(self.questions)


def retrieved_chunk(hit: SearchHit, question: Question) -> RetrievedChunk:
    chunk = hit.chunk
    correct = is_correct_chunk(
        chunk.lecture_number, chunk.start_seconds, chunk.end_seconds, question.ranges
    )
    return RetrievedChunk(
        chunk.chunk_id,
        chunk.lecture_number,
        chunk.start_seconds,
        chunk.end_seconds,
        correct,
        hit.scores,
        chunk.text,
    )


def search_question(
    connection: psycopg.Connection,
    tools: SearchTools,
    mode: str,
    course_id: int,
    question: Question,
) -> QuestionResult:
    query = SearchQuery(course_id, question.text, mode, RESULTS_PER_QUESTION)
    started = time.perf_counter()
    hits = search(connection, tools, query)
    search_seconds = time.perf_counter() - started
    retrieved = tuple(retrieved_chunk(hit, question) for hit in hits)
    rank = first_correct_rank([chunk.correct for chunk in retrieved])
    return QuestionResult(question, detect_language(question.text), retrieved, rank, search_seconds)


def warm_up(
    connection: psycopg.Connection,
    tools: SearchTools,
    mode: str,
    questions: Sequence[Question],
    course_ids: dict[str, int],
) -> None:
    first_question_by_course: dict[str, Question] = {}
    for question in questions:
        first_question_by_course.setdefault(question.course_code, question)
    for course_code, question in first_question_by_course.items():
        query = SearchQuery(course_ids[course_code], question.text, mode, RESULTS_PER_QUESTION)
        search(connection, tools, query)


def run_configuration(
    connection: psycopg.Connection,
    models: SearchModels,
    configuration: SearchConfiguration,
    questions: Sequence[Question],
    course_ids: dict[str, int],
    report_progress: Callable[[str], None],
) -> ConfigurationResult:
    report_progress(f"{configuration.label}: {len(questions)} questions")
    tools = SearchTools(
        embedding_model=models.embedding_model,
        reranker=models.reranker,
        keyword_indexes=KeywordIndexCache(),
        chunk_config=configuration.chunk_config,
    )
    warm_up(connection, tools, configuration.mode, questions, course_ids)
    results = tuple(
        search_question(
            connection, tools, configuration.mode, course_ids[question.course_code], question
        )
        for question in questions
    )
    statistics = chunk_statistics(
        connection, sorted(set(course_ids.values())), configuration.chunk_config.name
    )
    return ConfigurationResult(configuration, statistics, results)
