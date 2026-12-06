import argparse
import os
import sys
from collections.abc import Callable, Sequence

import psycopg

from ai_service.chunk_store import bump_course_index_version, load_segments, replace_chunks
from ai_service.chunking import ChunkConfig, chunk_segments, parse_chunk_configs
from ai_service.embeddings import EmbeddingModel, check_dimensions, embed_passages
from ai_service.index_lectures import CourseNotFoundError, transcribed_lecture_ids
from ai_service.lectures import load_lecture
from ai_service.search_models import load_embedding_model
from ai_service.settings import (
    EmbeddingSettings,
    SettingsError,
    read_embedding_settings,
    read_required_setting,
)
from ai_service.transcription import TranscriptSegment, never_stop
from eval.records import print_progress


def save_config_chunks(
    connection: psycopg.Connection,
    lecture_id: int,
    segments: list[TranscriptSegment],
    config: ChunkConfig,
    model: EmbeddingModel,
) -> int:
    chunks = chunk_segments(segments, config)
    vectors = embed_passages(model, [chunk.text for chunk in chunks], never_stop)
    with connection.transaction():
        replace_chunks(connection, lecture_id, config.name, chunks, vectors, model.name)
        bump_course_index_version(connection, lecture_id)
    return len(chunks)


def build_course_chunks(
    connection: psycopg.Connection,
    course_code: str,
    chunk_configs: Sequence[ChunkConfig],
    load_model: Callable[[], EmbeddingModel],
    report_progress: Callable[[str], None],
) -> int:
    lecture_ids = transcribed_lecture_ids(connection, course_code)
    if not lecture_ids:
        return 0
    model = load_model()
    for lecture_id in lecture_ids:
        lecture = load_lecture(connection, lecture_id)
        segments = load_segments(connection, lecture.id, lecture.asr_model)
        for config in chunk_configs:
            count = save_config_chunks(connection, lecture.id, segments, config, model)
            report_progress(
                f"{course_code} lecture {lecture.number}: {count} chunks ({config.name})"
            )
    return len(lecture_ids)


def checked_model_loader(embedding: EmbeddingSettings) -> Callable[[], EmbeddingModel]:
    def load_model() -> EmbeddingModel:
        print_progress(f"loading {embedding.model}")
        model = load_embedding_model(embedding.model)
        check_dimensions(model, embedding.dimensions)
        return model

    return load_model


def parse_arguments(arguments: list[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="python -m eval.retrieval.build_chunks",
        description="Chunk and embed every transcribed lecture of a course with other chunk "
        "configurations, for the retrieval evaluation. Lecture status does not change.",
    )
    parser.add_argument("--course", required=True, help="course code, for example CS-OS-2026")
    parser.add_argument(
        "--chunk-configs", required=True, help="comma-separated, for example 30s_overlap5s"
    )
    return parser.parse_args(arguments)


def main(arguments: list[str] | None = None) -> int:
    options = parse_arguments(arguments)
    course_code = options.course.strip().upper()
    try:
        chunk_configs = parse_chunk_configs(options.chunk_configs)
        database_url = read_required_setting(os.environ, "DATABASE_URL")
        embedding = read_embedding_settings(os.environ)
    except (ValueError, SettingsError) as error:
        print(error, file=sys.stderr)
        return 1
    with psycopg.connect(database_url, autocommit=True) as connection:
        try:
            count = build_course_chunks(
                connection,
                course_code,
                chunk_configs,
                checked_model_loader(embedding),
                print_progress,
            )
        except (CourseNotFoundError, ValueError) as error:
            print(error, file=sys.stderr)
            return 1
    names = ", ".join(config.name for config in chunk_configs)
    print(f"Built {names} chunks for {count} transcribed lectures of {course_code}.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
