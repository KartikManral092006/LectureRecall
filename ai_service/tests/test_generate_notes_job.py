import json
import threading
from dataclasses import replace
from pathlib import Path

import psycopg

from ai_service.generate_notes_job import NOTES_CHUNKS_PER_CALL, run_generate_notes
from ai_service.job_queue import Job, claim_next_job
from ai_service.llm import LLMUnavailableError
from ai_service.tests.fakes import (
    FakeEmbedder,
    FakeLLMClient,
    create_course,
    create_job,
    create_lecture,
    job_row,
    lecture_status,
    make_context,
    save_lecture_chunks,
)
from ai_service.worker import run_job

GENERATE_NOTES = ("generate_notes",)


def indexed_lecture(connection: psycopg.Connection, chunk_count: int) -> int:
    lecture_id = create_lecture(connection, create_course(connection), duration_seconds=600.0)
    texts = [f"Topic {index} is explained here." for index in range(chunk_count)]
    save_lecture_chunks(connection, lecture_id, texts, FakeEmbedder())
    connection.execute("UPDATE lectures SET status = 'indexed' WHERE id = %s", [lecture_id])
    return lecture_id


def claim_notes_job(connection: psycopg.Connection, lecture_id: int) -> Job:
    create_job(connection, lecture_id, "generate_notes")
    return claim_next_job(connection, GENERATE_NOTES)


def notes_reply(*points: str, heading: str = "Topics") -> str:
    return json.dumps({"sections": [{"heading": heading, "points": list(points)}]})


def note_rows(connection: psycopg.Connection, lecture_id: int) -> list[tuple[object, ...]]:
    return connection.execute(
        """SELECT position, heading, point, start_seconds, status FROM note_items
            WHERE lecture_id = %s ORDER BY position""",
        [lecture_id],
    ).fetchall()


def test_generate_notes_saves_cited_points_from_every_batch_as_drafts(
    connection: psycopg.Connection, tmp_path: Path
) -> None:
    lecture_id = indexed_lecture(connection, NOTES_CHUNKS_PER_CALL + 2)
    job = claim_notes_job(connection, lecture_id)
    llm = FakeLLMClient(
        [
            notes_reply("Topic 0 is first [1].", "Topic 3 comes later [4][3].", "No citation."),
            notes_reply("Topic 9 ends the lecture [2].", heading="Ending"),
        ]
    )

    run_generate_notes(make_context(connection, tmp_path, llm=llm), job)

    assert note_rows(connection, lecture_id) == [
        (0, "Topics", "Topic 0 is first.", 0.0, "draft"),
        (1, "Topics", "Topic 3 comes later.", 80.0, "draft"),
        (2, "Ending", "Topic 9 ends the lecture.", 360.0, "draft"),
    ]
    assert job_row(connection, job.id)["status"] == "done"
    assert len(llm.prompts) == 2
    assert '<excerpt number="8"' in llm.prompts[0].user_prompt
    assert '<excerpt number="3"' not in llm.prompts[1].user_prompt


def test_generate_notes_replaces_old_drafts_but_keeps_approved_points(
    connection: psycopg.Connection, tmp_path: Path
) -> None:
    lecture_id = indexed_lecture(connection, 2)
    first_job = claim_notes_job(connection, lecture_id)
    first_reply = notes_reply("Topic 0 is first [1].", "Topic 1 is second [2].")
    run_generate_notes(
        make_context(connection, tmp_path, llm=FakeLLMClient([first_reply])), first_job
    )
    connection.execute(
        "UPDATE note_items SET status = 'approved' WHERE lecture_id = %s AND position = 0",
        [lecture_id],
    )

    second_job = claim_notes_job(connection, lecture_id)
    second_reply = notes_reply("Topic 1 again [2].")
    run_generate_notes(
        make_context(connection, tmp_path, llm=FakeLLMClient([second_reply])), second_job
    )

    assert note_rows(connection, lecture_id) == [
        (0, "Topics", "Topic 0 is first.", 0.0, "approved"),
        (1, "Topics", "Topic 1 again.", 40.0, "draft"),
    ]


def test_generate_notes_resumes_at_the_batch_that_failed(
    connection: psycopg.Connection, database_url: str, tmp_path: Path
) -> None:
    lecture_id = indexed_lecture(connection, NOTES_CHUNKS_PER_CALL + 1)
    job = claim_notes_job(connection, lecture_id)
    failing_llm = FakeLLMClient(
        [notes_reply("Topic 0 is first [1]."), LLMUnavailableError("429 Too Many Requests")]
    )

    run_job(make_context(connection, tmp_path, llm=failing_llm, database_url=database_url), job)

    row = job_row(connection, job.id)
    assert row["status"] == "queued"
    assert row["progress"]["next_batch"] == 1
    connection.execute("UPDATE jobs SET run_after = now() WHERE id = %s", [job.id])
    retry = claim_next_job(connection, GENERATE_NOTES)
    resumed_llm = FakeLLMClient([notes_reply("Topic 8 is last [1].")])

    run_job(make_context(connection, tmp_path, llm=resumed_llm, database_url=database_url), retry)

    assert len(resumed_llm.prompts) == 1
    assert [row[2] for row in note_rows(connection, lecture_id)] == [
        "Topic 0 is first.",
        "Topic 8 is last.",
    ]
    assert job_row(connection, job.id)["status"] == "done"


def test_generate_notes_starts_again_when_the_chunks_changed_since_the_saved_progress(
    connection: psycopg.Connection, tmp_path: Path
) -> None:
    lecture_id = indexed_lecture(connection, 2)
    job = claim_notes_job(connection, lecture_id)
    stale_progress = replace(job, progress={"chunk_ids_sha256": "old", "next_batch": 5})
    llm = FakeLLMClient([notes_reply("Topic 0 is first [1].")])

    run_generate_notes(make_context(connection, tmp_path, llm=llm), stale_progress)

    assert len(llm.prompts) == 1
    assert len(note_rows(connection, lecture_id)) == 1


def test_a_failed_notes_job_never_marks_the_lecture_failed(
    connection: psycopg.Connection, database_url: str, tmp_path: Path
) -> None:
    lecture_id = indexed_lecture(connection, 2)
    job_id = create_job(connection, lecture_id, "generate_notes")
    connection.execute("UPDATE jobs SET attempts = 2 WHERE id = %s", [job_id])
    last_attempt = claim_next_job(connection, GENERATE_NOTES)

    llm = FakeLLMClient(["not json"])

    run_job(make_context(connection, tmp_path, llm=llm, database_url=database_url), last_attempt)

    row = job_row(connection, job_id)
    assert row["status"] == "failed"
    assert "NotesFormatError" in row["last_error"]
    assert lecture_status(connection, lecture_id)[0] == "indexed"


def test_generate_notes_fails_without_an_llm_and_without_chunks(
    connection: psycopg.Connection, database_url: str, tmp_path: Path
) -> None:
    lecture_id = indexed_lecture(connection, 2)
    no_llm_job = claim_notes_job(connection, lecture_id)
    run_job(make_context(connection, tmp_path, database_url=database_url), no_llm_job)
    empty_lecture_id = create_lecture(connection, create_course(connection, "CS-DB"))
    no_chunks_job = claim_notes_job(connection, empty_lecture_id)
    llm = FakeLLMClient([])
    run_job(make_context(connection, tmp_path, llm=llm, database_url=database_url), no_chunks_job)

    assert "without LLM_API_KEY" in job_row(connection, no_llm_job.id)["last_error"]
    assert "has no 45s_overlap5s chunks" in job_row(connection, no_chunks_job.id)["last_error"]


def test_generate_notes_goes_back_to_the_queue_when_the_worker_stops_between_calls(
    connection: psycopg.Connection, database_url: str, tmp_path: Path
) -> None:
    lecture_id = indexed_lecture(connection, NOTES_CHUNKS_PER_CALL + 1)
    job = claim_notes_job(connection, lecture_id)
    stop_event = threading.Event()
    stop_event.set()
    llm = FakeLLMClient([notes_reply("Topic 0 is first [1].")])

    context = make_context(
        connection, tmp_path, stop_event=stop_event, llm=llm, database_url=database_url
    )

    run_job(context, job)

    row = job_row(connection, job.id)
    assert row["status"] == "queued"
    assert row["attempts"] == 0
    assert row["progress"]["next_batch"] == 1
    assert len(llm.prompts) == 1
