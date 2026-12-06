import argparse
import os
import sys
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

import psycopg

from ai_service.chunk_store import INSERT_EMBEDDING_SQL
from ai_service.chunking import DEFAULT_CHUNK_CONFIG, parse_chunk_config
from ai_service.embeddings import (
    EmbeddingModel,
    Vector,
    check_dimensions,
    embed_passages,
    vector_literal,
)
from ai_service.index_lectures import CourseNotFoundError
from ai_service.search_models import load_embedding_model
from ai_service.settings import SettingsError, read_embedding_dimensions, read_required_setting
from ai_service.transcription import never_stop

SAVE_BATCH_SIZE = 64
COURSE_CHUNK_COUNT_SQL = """
SELECT count(chunks.id)
  FROM courses
  LEFT JOIN lectures ON lectures.course_id = courses.id
  LEFT JOIN chunks ON chunks.lecture_id = lectures.id AND chunks.chunk_config = %(chunk_config)s
 WHERE courses.code = %(course_code)s
 GROUP BY courses.id
"""
CHUNKS_MISSING_EMBEDDINGS_SQL = """
SELECT chunks.id, chunks.text
  FROM chunks
  JOIN lectures ON lectures.id = chunks.lecture_id
  JOIN courses ON courses.id = lectures.course_id
 WHERE courses.code = %(course_code)s
   AND chunks.chunk_config = %(chunk_config)s
   AND NOT EXISTS (
       SELECT 1
         FROM chunk_embeddings
        WHERE chunk_embeddings.chunk_id = chunks.id
          AND chunk_embeddings.embedding_model = %(embedding_model)s)
 ORDER BY chunks.id
"""


@dataclass(frozen=True)
class ChunkText:
    chunk_id: int
    text: str


def checked_model_name(model_name: str) -> str:
    name = model_name.strip().rstrip("/")
    if Path(name).is_absolute():
        raise ValueError(
            f"{model_name} is an absolute path. Give the model folder relative to the repository "
            "root, for example models/finetuned/<name>, so the same name works in Docker."
        )
    return name


def course_chunk_count(connection: psycopg.Connection, course_code: str, chunk_config: str) -> int:
    row = connection.execute(
        COURSE_CHUNK_COUNT_SQL, {"course_code": course_code, "chunk_config": chunk_config}
    ).fetchone()
    if row is None:
        raise CourseNotFoundError(f"No course with code {course_code}.")
    return row[0]


def chunks_missing_embeddings(
    connection: psycopg.Connection, course_code: str, chunk_config: str, embedding_model: str
) -> list[ChunkText]:
    rows = connection.execute(
        CHUNKS_MISSING_EMBEDDINGS_SQL,
        {
            "course_code": course_code,
            "chunk_config": chunk_config,
            "embedding_model": embedding_model,
        },
    ).fetchall()
    return [ChunkText(chunk_id, text) for chunk_id, text in rows]


def save_embeddings(
    connection: psycopg.Connection, chunks: list[ChunkText], vectors: list[Vector], model_name: str
) -> None:
    with connection.transaction():
        for chunk, vector in zip(chunks, vectors, strict=True):
            connection.execute(
                INSERT_EMBEDDING_SQL, [chunk.chunk_id, model_name, vector_literal(vector)]
            )


def embed_course_chunks(
    connection: psycopg.Connection,
    course_code: str,
    chunk_config: str,
    model_name: str,
    load_model: Callable[[str], EmbeddingModel],
    report_progress: Callable[[str], None],
) -> int:
    if course_chunk_count(connection, course_code, chunk_config) == 0:
        raise ValueError(
            f"{course_code} has no {chunk_config} chunks. Index the course first: "
            f"python -m ai_service.index_lectures --course {course_code}"
        )
    missing = chunks_missing_embeddings(connection, course_code, chunk_config, model_name)
    if not missing:
        return 0
    model = load_model(model_name)
    for start in range(0, len(missing), SAVE_BATCH_SIZE):
        batch = missing[start : start + SAVE_BATCH_SIZE]
        vectors = embed_passages(model, [chunk.text for chunk in batch], never_stop)
        save_embeddings(connection, batch, vectors, model.name)
        report_progress(f"{start + len(batch)} of {len(missing)} chunks embedded")
    return len(missing)


def print_progress(message: str) -> None:
    print(message, file=sys.stderr, flush=True)


def checked_model_loader(expected_dimensions: int) -> Callable[[str], EmbeddingModel]:
    def load_model(model_name: str) -> EmbeddingModel:
        print_progress(f"loading {model_name}")
        model = load_embedding_model(model_name)
        check_dimensions(model, expected_dimensions)
        return model

    return load_model


def parse_arguments(arguments: list[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="python -m ai_service.embed_chunks",
        description="Embed a course's existing chunks with another embedding model, stored next "
        "to the embeddings of EMBEDDING_MODEL. Chunks, lecture status and the course's index "
        "version do not change. Safe to stop and run again.",
    )
    parser.add_argument("--course", required=True, help="course code, for example CS-OS-2026")
    parser.add_argument("--model", required=True, help="for example models/finetuned/<name>")
    parser.add_argument("--chunk-config", default=DEFAULT_CHUNK_CONFIG.name)
    return parser.parse_args(arguments)


def main(arguments: list[str] | None = None) -> int:
    options = parse_arguments(arguments)
    course_code = options.course.strip().upper()
    try:
        model_name = checked_model_name(options.model)
        chunk_config = parse_chunk_config(options.chunk_config).name
        database_url = read_required_setting(os.environ, "DATABASE_URL")
        dimensions = read_embedding_dimensions(os.environ)
    except (ValueError, SettingsError) as error:
        print(error, file=sys.stderr)
        return 1
    with psycopg.connect(database_url, autocommit=True) as connection:
        try:
            count = embed_course_chunks(
                connection,
                course_code,
                chunk_config,
                model_name,
                checked_model_loader(dimensions),
                print_progress,
            )
        except (CourseNotFoundError, ValueError) as error:
            print(error, file=sys.stderr)
            return 1
    print(f"Embedded {count} {chunk_config} chunks of {course_code} with {model_name}.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
