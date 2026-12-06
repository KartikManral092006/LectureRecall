from dataclasses import dataclass

import psycopg
from rank_bm25 import BM25Okapi

from ai_service.search_text import keyword_tokens


@dataclass(frozen=True)
class RankedChunk:
    chunk_id: int
    score: float


class KeywordIndex:
    def __init__(self, chunk_ids: list[int], romanized_texts: list[str]) -> None:
        self.chunk_ids = chunk_ids
        tokenized_chunks = [keyword_tokens(text) for text in romanized_texts]
        has_words = any(tokenized_chunks)
        self.bm25 = BM25Okapi(tokenized_chunks) if has_words else None

    def rank(self, question: str, limit: int) -> list[RankedChunk]:
        question_tokens = keyword_tokens(question)
        if self.bm25 is None or not question_tokens:
            return []
        scores = self.bm25.get_scores(question_tokens)
        positions = sorted(
            range(len(self.chunk_ids)),
            key=lambda position: (-scores[position], self.chunk_ids[position]),
        )
        return [
            RankedChunk(self.chunk_ids[position], float(scores[position]))
            for position in positions[:limit]
            if scores[position] > 0
        ]


def course_index_version(connection: psycopg.Connection, course_id: int) -> int | None:
    row = connection.execute(
        "SELECT index_version FROM courses WHERE id = %s", [course_id]
    ).fetchone()
    return None if row is None else row[0]


def build_keyword_index(
    connection: psycopg.Connection, course_id: int, chunk_config: str
) -> KeywordIndex:
    rows = connection.execute(
        """SELECT chunks.id, coalesce(chunks.romanized_text, chunks.text)
             FROM chunks
             JOIN lectures ON lectures.id = chunks.lecture_id
            WHERE lectures.course_id = %s AND chunks.chunk_config = %s
            ORDER BY chunks.id""",
        [course_id, chunk_config],
    ).fetchall()
    return KeywordIndex([row[0] for row in rows], [row[1] for row in rows])


@dataclass(frozen=True)
class CachedKeywordIndex:
    index_version: int | None
    index: KeywordIndex


class KeywordIndexCache:
    def __init__(self) -> None:
        self.entries: dict[tuple[int, str], CachedKeywordIndex] = {}

    def index_for(
        self, connection: psycopg.Connection, course_id: int, chunk_config: str
    ) -> KeywordIndex:
        current_version = course_index_version(connection, course_id)
        key = (course_id, chunk_config)
        cached = self.entries.get(key)
        if cached is not None and cached.index_version == current_version:
            return cached.index
        index = build_keyword_index(connection, course_id, chunk_config)
        self.entries[key] = CachedKeywordIndex(current_version, index)
        return index
