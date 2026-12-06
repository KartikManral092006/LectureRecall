import hashlib
import logging
from typing import Any

import psycopg

from ai_service.job_context import JobContext, pause_between_llm_calls, require_llm
from ai_service.job_queue import Job, mark_job_done, save_job_progress
from ai_service.notes_prompt import (
    NOTES_PROMPT_VERSION,
    NOTES_SYSTEM_PROMPT,
    ParsedNotes,
    notes_user_prompt,
    parse_notes,
)
from ai_service.search import ChunkDetails
from ai_service.study_store import (
    delete_note_drafts,
    insert_note_drafts,
    load_chunks_for_generation,
)

NOTES_CHUNKS_PER_CALL = 8
NOTES_MAX_OUTPUT_TOKENS = 1500

logger = logging.getLogger("ai_service.generate_notes")


def chunk_ids_sha256(chunks: list[ChunkDetails]) -> str:
    joined = ",".join(str(chunk.chunk_id) for chunk in chunks)
    return hashlib.sha256(joined.encode("utf-8")).hexdigest()


def note_batches(chunks: list[ChunkDetails]) -> list[list[ChunkDetails]]:
    return [
        chunks[start : start + NOTES_CHUNKS_PER_CALL]
        for start in range(0, len(chunks), NOTES_CHUNKS_PER_CALL)
    ]


def first_batch_to_run(progress: dict[str, Any], chunks_sha256: str) -> int:
    if progress.get("chunk_ids_sha256") != chunks_sha256:
        return 0
    return int(progress["next_batch"])


def save_batch(
    connection: psycopg.Connection,
    job: Job,
    parsed: ParsedNotes,
    batch_number: int,
    batch_count: int,
    chunks_sha256: str,
) -> None:
    with connection.transaction():
        if batch_number == 0:
            delete_note_drafts(connection, job.lecture_id)
        insert_note_drafts(connection, job.lecture_id, parsed.drafts)
        if batch_number == batch_count - 1:
            mark_job_done(connection, job)
        else:
            progress = {"chunk_ids_sha256": chunks_sha256, "next_batch": batch_number + 1}
            save_job_progress(connection, job, progress)


def run_generate_notes(context: JobContext, job: Job) -> None:
    llm = require_llm(context)
    chunks = load_chunks_for_generation(
        context.connection, job.lecture_id, context.chunk_config.name
    )
    chunks_sha256 = chunk_ids_sha256(chunks)
    batches = note_batches(chunks)
    first_batch = first_batch_to_run(job.progress, chunks_sha256)
    for batch_number in range(first_batch, len(batches)):
        if batch_number > first_batch:
            pause_between_llm_calls(context)
        batch = batches[batch_number]
        response = llm.complete(
            NOTES_SYSTEM_PROMPT, notes_user_prompt(batch), NOTES_MAX_OUTPUT_TOKENS
        )
        parsed = parse_notes(response.text, batch)
        save_batch(context.connection, job, parsed, batch_number, len(batches), chunks_sha256)
        logger.info(
            "lecture %s notes batch %d of %d (%s, prompt version %s): %d points kept, "
            "%d without valid citations dropped",
            job.lecture_id,
            batch_number + 1,
            len(batches),
            response.model,
            NOTES_PROMPT_VERSION,
            len(parsed.drafts),
            parsed.dropped_points,
        )
