import logging

from ai_service.chunk_store import bump_course_index_version, load_segments, replace_chunks
from ai_service.chunking import chunk_segments
from ai_service.embeddings import check_dimensions, embed_passages
from ai_service.job_context import JobContext
from ai_service.job_queue import Job, mark_job_done
from ai_service.lectures import load_lecture, mark_lecture_indexed
from ai_service.settings import EmbeddingSettings

logger = logging.getLogger("ai_service.chunk_and_embed")


def require_embedding_settings(context: JobContext) -> EmbeddingSettings:
    if context.settings.embedding is None:
        raise ValueError("This worker was started without EMBEDDING_MODEL.")
    return context.settings.embedding


def run_chunk_and_embed(context: JobContext, job: Job) -> None:
    lecture = load_lecture(context.connection, job.lecture_id)
    if lecture.asr_model is None:
        raise ValueError(f"Lecture {lecture.id} has no transcript yet.")
    embedding_settings = require_embedding_settings(context)
    segments = load_segments(context.connection, lecture.id, lecture.asr_model)
    chunks = chunk_segments(segments, context.chunk_config)
    model = context.load_embedding_model(embedding_settings.model)
    check_dimensions(model, embedding_settings.dimensions)
    texts = [chunk.text for chunk in chunks]
    vectors = embed_passages(model, texts, context.stop_requested.is_set)
    with context.connection.transaction():
        replace_chunks(
            context.connection, lecture.id, context.chunk_config.name, chunks, vectors, model.name
        )
        mark_lecture_indexed(context.connection, lecture.id)
        bump_course_index_version(context.connection, lecture.id)
        mark_job_done(context.connection, job)
    logger.info(
        "%s lecture %s: %d chunks (%s) embedded with %s",
        lecture.course_code,
        lecture.number,
        len(chunks),
        context.chunk_config.name,
        model.name,
    )
