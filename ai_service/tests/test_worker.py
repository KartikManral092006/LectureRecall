import threading
import time
from dataclasses import replace
from pathlib import Path

import psycopg
import pytest

from ai_service.job_queue import claim_next_job
from ai_service.tests.fakes import (
    FakeWhisperModel,
    create_course,
    create_job,
    create_lecture,
    job_row,
    make_context,
    write_silent_wav,
)
from ai_service.worker import run_job, run_until_stopped

AUDIO_PATH = "courses/CS-OS/lecture-001/audio.wav"


@pytest.fixture
def lecture_id(connection: psycopg.Connection, tmp_path: Path) -> int:
    write_silent_wav(tmp_path / AUDIO_PATH, 150.0)
    return create_lecture(connection, create_course(connection), audio_path=AUDIO_PATH)


def test_run_job_records_the_error_and_schedules_a_retry_when_the_job_fails(
    connection: psycopg.Connection, database_url: str, tmp_path: Path, lecture_id: int
) -> None:
    job_id = create_job(connection, lecture_id)
    context = make_context(
        connection, tmp_path, FakeWhisperModel(fail_on_call=1), database_url=database_url
    )

    run_job(context, claim_next_job(connection, ("transcribe",)))

    row = job_row(connection, job_id)
    assert row["status"] == "queued"
    assert row["last_error"] == "RuntimeError: the speech model crashed"
    assert row["seconds_until_run"] > 55


def test_run_job_puts_the_job_back_without_counting_the_attempt_when_stopping(
    connection: psycopg.Connection, database_url: str, tmp_path: Path, lecture_id: int
) -> None:
    job_id = create_job(connection, lecture_id)
    stop = threading.Event()
    model = FakeWhisperModel(stop_event=stop, stop_on_call=2)
    context = make_context(connection, tmp_path, model, stop_event=stop, database_url=database_url)

    run_job(context, claim_next_job(connection, ("transcribe",)))

    row = job_row(connection, job_id)
    assert row["status"] == "queued"
    assert row["attempts"] == 0
    assert row["progress"]["next_segment_index"] > 0


def test_run_until_stopped_runs_queued_jobs_until_asked_to_stop(
    connection: psycopg.Connection, database_url: str, tmp_path: Path, lecture_id: int
) -> None:
    job_id = create_job(connection, lecture_id)
    context = make_context(connection, tmp_path, database_url=database_url)
    threading.Timer(1.0, context.stop_requested.set).start()

    run_until_stopped(context, idle_wait_seconds=0.1)

    assert job_row(connection, job_id)["status"] == "done"


def test_run_until_stopped_returns_at_once_when_stop_was_already_requested(
    connection: psycopg.Connection, tmp_path: Path
) -> None:
    context = make_context(connection, tmp_path)
    context.stop_requested.set()

    started_at = time.monotonic()
    run_until_stopped(context, idle_wait_seconds=10.0)

    assert time.monotonic() - started_at < 1.0


def test_run_until_stopped_returns_soon_after_stop_is_requested_while_idle(
    connection: psycopg.Connection, tmp_path: Path
) -> None:
    context = make_context(connection, tmp_path)
    threading.Timer(0.05, context.stop_requested.set).start()

    started_at = time.monotonic()
    run_until_stopped(context, idle_wait_seconds=10.0)

    assert time.monotonic() - started_at < 1.0


def exiting_context(connection: psycopg.Connection, tmp_path: Path, database_url: str):
    context = make_context(connection, tmp_path, database_url=database_url)
    return replace(context, settings=replace(context.settings, exit_when_idle=True))


def test_run_until_stopped_exits_after_the_last_job_when_exit_when_idle_is_set(
    connection: psycopg.Connection, database_url: str, tmp_path: Path, lecture_id: int
) -> None:
    job_id = create_job(connection, lecture_id)
    context = exiting_context(connection, tmp_path, database_url)
    safety_stop = threading.Timer(10.0, context.stop_requested.set)
    safety_stop.start()

    run_until_stopped(context, idle_wait_seconds=0.1)

    safety_stop.cancel()
    assert not context.stop_requested.is_set()
    assert job_row(connection, job_id)["status"] == "done"


def test_run_until_stopped_waits_for_a_retry_when_exit_when_idle_is_set(
    connection: psycopg.Connection, database_url: str, tmp_path: Path, lecture_id: int
) -> None:
    job_id = create_job(connection, lecture_id, run_after_seconds_from_now=0.5)
    context = exiting_context(connection, tmp_path, database_url)
    safety_stop = threading.Timer(10.0, context.stop_requested.set)
    safety_stop.start()

    run_until_stopped(context, idle_wait_seconds=0.1)

    safety_stop.cancel()
    assert job_row(connection, job_id)["status"] == "done"
