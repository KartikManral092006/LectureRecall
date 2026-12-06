from collections import Counter
from collections.abc import Collection
from dataclasses import dataclass

import psycopg

LECTURES_MISSING_CHUNKS_SQL = """
SELECT lectures.number
  FROM lectures
 WHERE lectures.course_id = %(course_id)s
   AND lectures.asr_model IS NOT NULL
   AND NOT EXISTS (
       SELECT 1
         FROM chunks
         JOIN chunk_embeddings ON chunk_embeddings.chunk_id = chunks.id
        WHERE chunks.lecture_id = lectures.id
          AND chunks.chunk_config = %(chunk_config)s
          AND chunk_embeddings.embedding_model = %(embedding_model)s)
 ORDER BY lectures.number
"""

CHUNK_STATISTICS_SQL = """
SELECT count(*), avg(chunks.end_seconds - chunks.start_seconds)
  FROM chunks
  JOIN lectures ON lectures.id = chunks.lecture_id
 WHERE lectures.course_id = ANY(%(course_ids)s)
   AND chunks.chunk_config = %(chunk_config)s
"""


@dataclass(frozen=True)
class CatalogLecture:
    number: int
    duration_seconds: float
    asr_model: str | None


@dataclass(frozen=True)
class CourseLectures:
    course_id: int
    code: str
    index_version: int
    lectures: dict[int, CatalogLecture]

    @property
    def transcribed_numbers(self) -> list[int]:
        return sorted(number for number, lecture in self.lectures.items() if lecture.asr_model)

    @property
    def transcript_models(self) -> dict[str, int]:
        models = Counter(
            lecture.asr_model for lecture in self.lectures.values() if lecture.asr_model
        )
        return dict(sorted(models.items()))


@dataclass(frozen=True)
class ChunkStatistics:
    count: int
    mean_seconds: float | None


def load_course_lectures(
    connection: psycopg.Connection, course_id: int, code: str, index_version: int
) -> CourseLectures:
    rows = connection.execute(
        "SELECT number, duration_seconds, asr_model FROM lectures WHERE course_id = %s",
        [course_id],
    ).fetchall()
    lectures = {number: CatalogLecture(number, duration, model) for number, duration, model in rows}
    return CourseLectures(course_id, code, index_version, lectures)


def load_lecture_catalog(
    connection: psycopg.Connection, course_codes: Collection[str]
) -> dict[str, CourseLectures]:
    courses = connection.execute(
        "SELECT id, code, index_version FROM courses WHERE code = ANY(%s) ORDER BY code",
        [list(course_codes)],
    ).fetchall()
    return {
        code: load_course_lectures(connection, course_id, code, index_version)
        for course_id, code, index_version in courses
    }


def lectures_missing_chunks(
    connection: psycopg.Connection, course_id: int, chunk_config: str, embedding_model: str
) -> list[int]:
    rows = connection.execute(
        LECTURES_MISSING_CHUNKS_SQL,
        {"course_id": course_id, "chunk_config": chunk_config, "embedding_model": embedding_model},
    ).fetchall()
    return [row[0] for row in rows]


def chunk_statistics(
    connection: psycopg.Connection, course_ids: list[int], chunk_config: str
) -> ChunkStatistics:
    count, mean_seconds = connection.execute(
        CHUNK_STATISTICS_SQL, {"course_ids": course_ids, "chunk_config": chunk_config}
    ).fetchone()
    return ChunkStatistics(count, None if mean_seconds is None else float(mean_seconds))
