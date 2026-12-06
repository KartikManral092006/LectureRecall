import threading
from pathlib import Path

import psycopg
import pytest

from ai_service.chunk_and_embed_job import run_chunk_and_embed
from ai_service.job_queue import Job, claim_next_job
from ai_service.lectures import mark_lecture_transcribed
from ai_service.tests.fakes import (
    FakeEmbedder,
    create_course,
    create_job,
    create_lecture,
    job_row,
    lecture_status,
    make_context,
)
from ai_service.transcript_store import insert_segments
from ai_service.transcription import TranscriptSegment
from ai_service.worker import run_job

ASR_MODEL = "fake-small"
CHUNK_AND_EMBED = ("chunk_and_embed",)


def transcribed_lecture(connection: psycopg.Connection, seconds: int = 150) -> int:
    lecture_id = create_lecture(connection, create_course(connection), duration_seconds=seconds)
    segments = [
        TranscriptSegment(float(start), float(start + 9), f"Segment about topic {start}.")
        for start in range(0, seconds, 10)
    ]
    insert_segments(connection, lecture_id, ASR_MODEL, segments, 0)
    mark_lecture_transcribed(connection, lecture_id, ASR_MODEL)
    return lecture_id


def claim_job(connection: psycopg.Connection, lecture_id: int) -> Job:
    create_job(connection, lecture_id, "chunk_and_embed")
    return claim_next_job(connection, CHUNK_AND_EMBED)


def chunk_rows(connection: psycopg.Connection, lecture_id: int) -> list[tuple[object, ...]]:
    return connection.execute(
        """SELECT chunks.chunk_config, chunks.chunk_index, chunk_embeddings.embedding_model,
                  vector_dims(chunk_embeddings.embedding)
             FROM chunks
             JOIN chunk_embeddings ON chunk_embeddings.chunk_id = chunks.id
            WHERE chunks.lecture_id = %s
            ORDER BY chunks.chunk_index""",
        [lecture_id],
    ).fetchall()


def course_index_version(connection: psycopg.Connection, lecture_id: int) -> int:
    return connection.execute(
        """SELECT courses.index_version FROM courses
             JOIN lectures ON lectures.course_id = courses.id
            WHERE lectures.id = %s""",
        [lecture_id],
    ).fetchone()[0]


def test_chunk_and_embed_saves_chunks_with_embeddings_and_marks_the_lecture_indexed(
    connection: psycopg.Connection, tmp_path: Path
) -> None:
    lecture_id = transcribed_lecture(connection)
    job = claim_job(connection, lecture_id)

    run_chunk_and_embed(make_context(connection, tmp_path), job)

    rows = chunk_rows(connection, lecture_id)
    assert len(rows) == 4
    assert {(config, model, dimensions) for config, _, model, dimensions in rows} == {
        ("45s_overlap5s", "fake-embedder", 768)
    }
    assert lecture_status(connection, lecture_id) == ("indexed", ASR_MODEL)
    assert course_index_version(connection, lecture_id) == 1
    assert job_row(connection, job.id)["status"] == "done"


def test_chunk_and_embed_embeds_each_chunk_with_the_passage_prefix(
    connection: psycopg.Connection, tmp_path: Path
) -> None:
    lecture_id = transcribed_lecture(connection, seconds=30)
    embedder = FakeEmbedder()

    run_chunk_and_embed(
        make_context(connection, tmp_path, embedder=embedder), claim_job(connection, lecture_id)
    )

    assert embedder.encoded_texts == [
        "passage: Segment about topic 0. Segment about topic 10. Segment about topic 20."
    ]


def test_chunk_and_embed_replaces_the_lecture_chunks_when_it_runs_again(
    connection: psycopg.Connection, tmp_path: Path
) -> None:
    lecture_id = transcribed_lecture(connection)
    context = make_context(connection, tmp_path)
    run_chunk_and_embed(context, claim_job(connection, lecture_id))

    run_chunk_and_embed(context, claim_job(connection, lecture_id))

    assert len(chunk_rows(connection, lecture_id)) == 4
    assert course_index_version(connection, lecture_id) == 2


def test_chunk_and_embed_refuses_a_lecture_without_a_transcript(
    connection: psycopg.Connection, tmp_path: Path
) -> None:
    lecture_id = create_lecture(connection, create_course(connection))

    with pytest.raises(ValueError, match="no transcript"):
        run_chunk_and_embed(make_context(connection, tmp_path), claim_job(connection, lecture_id))


def test_chunk_and_embed_refuses_a_model_whose_vectors_do_not_fit_the_column(
    connection: psycopg.Connection, tmp_path: Path
) -> None:
    lecture_id = transcribed_lecture(connection)
    context = make_context(connection, tmp_path, embedder=FakeEmbedder(dimensions=384))

    with pytest.raises(ValueError, match="EMBEDDING_DIMENSIONS"):
        run_chunk_and_embed(context, claim_job(connection, lecture_id))

    assert chunk_rows(connection, lecture_id) == []


def test_chunk_and_embed_saves_nothing_and_requeues_when_the_worker_stops(
    connection: psycopg.Connection, database_url: str, tmp_path: Path
) -> None:
    lecture_id = transcribed_lecture(connection)
    stop = threading.Event()
    stop.set()
    context = make_context(connection, tmp_path, stop_event=stop, database_url=database_url)
    job = claim_job(connection, lecture_id)

    run_job(context, job)

    assert chunk_rows(connection, lecture_id) == []
    assert job_row(connection, job.id)["status"] == "queued"
    assert job_row(connection, job.id)["attempts"] == 0
