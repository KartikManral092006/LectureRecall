from dataclasses import asdict, dataclass
from decimal import Decimal

import psycopg

LIMIT_WINDOW_HOURS = 24

CACHED_ANSWER_SQL = """
SELECT id, status, status_reason, answer_text, llm_model
  FROM answers
 WHERE course_id = %(course_id)s
   AND question_normalized = %(question_normalized)s
   AND index_version = %(index_version)s
   AND retrieval_config = %(retrieval_config)s
   AND status IN ('answered', 'not_covered')
   AND llm_model IS NOT NULL
   AND cached_from_answer_id IS NULL
 ORDER BY id DESC
 LIMIT 1
"""

CITATIONS_SQL = """
SELECT answer_citations.citation_number, answer_citations.chunk_id, answer_citations.lecture_id,
       lectures.number, lectures.title, answer_citations.start_seconds
  FROM answer_citations
  JOIN lectures ON lectures.id = answer_citations.lecture_id
 WHERE answer_citations.answer_id = %s
 ORDER BY answer_citations.citation_number
"""

ALL_LLM_CALLS_SQL = """
SELECT count(*)
  FROM answers
 WHERE llm_model IS NOT NULL
   AND cached_from_answer_id IS NULL
   AND created_at > now() - make_interval(hours => %s)
"""

USER_LLM_CALLS_SQL = """
SELECT count(*)
  FROM answers
 WHERE llm_model IS NOT NULL
   AND cached_from_answer_id IS NULL
   AND created_at > now() - make_interval(hours => %s)
   AND user_id = %s
"""

INSERT_ANSWER_SQL = """
INSERT INTO answers (course_id, user_id, question, question_normalized, status, status_reason,
                     answer_text, retrieval_config, llm_model, input_tokens, output_tokens,
                     cost_usd, latency_ms, index_version, cached_from_answer_id)
VALUES (%(course_id)s, %(user_id)s, %(question)s, %(question_normalized)s, %(status)s,
        %(status_reason)s, %(answer_text)s, %(retrieval_config)s, %(llm_model)s,
        %(input_tokens)s, %(output_tokens)s, %(cost_usd)s, %(latency_ms)s, %(index_version)s,
        %(cached_from_answer_id)s)
RETURNING id
"""

INSERT_CITATION_SQL = """
INSERT INTO answer_citations (answer_id, citation_number, chunk_id, lecture_id, start_seconds)
VALUES (%s, %s, %s, %s, %s)
"""


@dataclass(frozen=True)
class CacheKey:
    course_id: int
    question_normalized: str
    index_version: int
    retrieval_config: str


@dataclass(frozen=True)
class Citation:
    number: int
    chunk_id: int | None
    lecture_id: int
    lecture_number: int
    lecture_title: str
    start_seconds: float


@dataclass(frozen=True)
class CachedAnswer:
    answer_id: int
    status: str
    status_reason: str | None
    answer_text: str | None
    llm_model: str
    citations: tuple[Citation, ...]


@dataclass(frozen=True)
class AnswerRecord:
    course_id: int
    user_id: int
    question: str
    question_normalized: str
    status: str
    status_reason: str | None
    answer_text: str | None
    retrieval_config: str
    llm_model: str | None
    input_tokens: int
    output_tokens: int
    cost_usd: Decimal
    latency_ms: int
    index_version: int
    cached_from_answer_id: int | None


def load_citations(connection: psycopg.Connection, answer_id: int) -> tuple[Citation, ...]:
    rows = connection.execute(CITATIONS_SQL, [answer_id]).fetchall()
    return tuple(Citation(*row) for row in rows)


def find_cached_answer(connection: psycopg.Connection, key: CacheKey) -> CachedAnswer | None:
    row = connection.execute(CACHED_ANSWER_SQL, asdict(key)).fetchone()
    if row is None:
        return None
    answer_id, status, status_reason, answer_text, llm_model = row
    citations = load_citations(connection, answer_id)
    return CachedAnswer(answer_id, status, status_reason, answer_text, llm_model, citations)


def count_recent_llm_calls(connection: psycopg.Connection) -> int:
    return connection.execute(ALL_LLM_CALLS_SQL, [LIMIT_WINDOW_HOURS]).fetchone()[0]


def count_recent_llm_calls_of_user(connection: psycopg.Connection, user_id: int) -> int:
    return connection.execute(USER_LLM_CALLS_SQL, [LIMIT_WINDOW_HOURS, user_id]).fetchone()[0]


def save_answer(
    connection: psycopg.Connection, record: AnswerRecord, citations: tuple[Citation, ...]
) -> int:
    with connection.transaction():
        answer_id = connection.execute(INSERT_ANSWER_SQL, asdict(record)).fetchone()[0]
        for citation in citations:
            connection.execute(
                INSERT_CITATION_SQL,
                [
                    answer_id,
                    citation.number,
                    citation.chunk_id,
                    citation.lecture_id,
                    citation.start_seconds,
                ],
            )
    return answer_id
