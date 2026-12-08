import psycopg
import pytest

from ai_service.job_queue import (
    STALE_JOB_ERROR,
    JobNoLongerOwnedError,
    claim_next_job,
    count_jobs_still_to_do,
    enqueue_job,
    mark_job_done,
    record_failure,
    release_stale_jobs,
    requeue_after_stop,
    retry_delay_seconds,
    save_job_progress,
    touch_job,
)
from ai_service.tests.fakes import create_course, create_job, create_lecture, job_row

ALL_KINDS = ("extract_audio", "transcribe")


@pytest.fixture
def lecture_id(connection: psycopg.Connection) -> int:
    return create_lecture(connection, create_course(connection))


def make_stale(connection: psycopg.Connection, job_id: int) -> None:
    connection.execute(
        "UPDATE jobs SET updated_at = now() - interval '10 minutes' WHERE id = %s", [job_id]
    )


def test_claim_next_job_marks_the_oldest_due_job_running(
    connection: psycopg.Connection, lecture_id: int
) -> None:
    first_job_id = create_job(connection, lecture_id, "extract_audio")
    create_job(connection, create_lecture(connection, 1, number=2), "extract_audio")

    job = claim_next_job(connection, ALL_KINDS)

    assert job is not None
    assert job.id == first_job_id
    assert job.attempts == 1
    assert job_row(connection, first_job_id)["status"] == "running"


def test_claim_next_job_skips_jobs_that_are_not_due_yet(
    connection: psycopg.Connection, lecture_id: int
) -> None:
    create_job(connection, lecture_id, run_after_seconds_from_now=300)

    assert claim_next_job(connection, ALL_KINDS) is None


def test_claim_next_job_skips_kinds_the_worker_does_not_run(
    connection: psycopg.Connection, lecture_id: int
) -> None:
    create_job(connection, lecture_id, "transcribe")

    assert claim_next_job(connection, ("extract_audio",)) is None


def test_claim_next_job_skips_a_job_locked_by_another_worker_without_waiting(
    connection: psycopg.Connection, database_url: str, lecture_id: int
) -> None:
    first_job_id = create_job(connection, lecture_id, "extract_audio")
    second_job_id = create_job(connection, create_lecture(connection, 1, number=2), "transcribe")

    with psycopg.connect(database_url) as other_worker:
        locked_job = claim_next_job(other_worker, ALL_KINDS)
        connection.execute("SET lock_timeout = '1s'")
        claimed_job = claim_next_job(connection, ALL_KINDS)
        other_worker.rollback()

    assert locked_job.id == first_job_id
    assert claimed_job.id == second_job_id


def test_claim_next_job_never_gives_the_same_job_to_two_workers(
    connection: psycopg.Connection, database_url: str, lecture_id: int
) -> None:
    create_job(connection, lecture_id)

    with psycopg.connect(database_url, autocommit=True) as other_worker:
        first_claim = claim_next_job(other_worker, ALL_KINDS)
        second_claim = claim_next_job(connection, ALL_KINDS)

    assert first_claim is not None
    assert second_claim is None


def test_retry_delay_seconds_doubles_after_each_attempt() -> None:
    assert [retry_delay_seconds(attempts) for attempts in (1, 2, 3)] == [60, 120, 240]


def test_record_failure_requeues_with_a_longer_delay_after_each_attempt(
    connection: psycopg.Connection, lecture_id: int
) -> None:
    job_id = create_job(connection, lecture_id)
    first_attempt = claim_next_job(connection, ALL_KINDS)

    record_failure(connection, first_attempt, "RuntimeError: ffmpeg crashed")
    after_first = job_row(connection, job_id)
    connection.execute("UPDATE jobs SET run_after = now() WHERE id = %s", [job_id])
    record_failure(connection, claim_next_job(connection, ALL_KINDS), "RuntimeError: again")
    after_second = job_row(connection, job_id)

    assert after_first["status"] == "queued"
    assert after_first["last_error"] == "RuntimeError: ffmpeg crashed"
    assert 55 < after_first["seconds_until_run"] <= 60
    assert after_second["attempts"] == 2
    assert 115 < after_second["seconds_until_run"] <= 120


def test_record_failure_fails_the_job_and_the_lecture_after_the_last_attempt(
    connection: psycopg.Connection, lecture_id: int
) -> None:
    job_id = create_job(connection, lecture_id)
    connection.execute("UPDATE jobs SET attempts = 2 WHERE id = %s", [job_id])
    last_attempt = claim_next_job(connection, ALL_KINDS)

    record_failure(connection, last_attempt, "RuntimeError: still broken")

    assert job_row(connection, job_id)["status"] == "failed"
    lecture_status = connection.execute(
        "SELECT status FROM lectures WHERE id = %s", [lecture_id]
    ).fetchone()[0]
    assert lecture_status == "failed"


def test_record_failure_leaves_the_lecture_alone_when_a_generation_job_fails_for_good(
    connection: psycopg.Connection, lecture_id: int
) -> None:
    connection.execute("UPDATE lectures SET status = 'indexed' WHERE id = %s", [lecture_id])
    job_id = create_job(connection, lecture_id, "generate_quiz")
    connection.execute("UPDATE jobs SET attempts = 2 WHERE id = %s", [job_id])
    last_attempt = claim_next_job(connection, ("generate_quiz",))

    record_failure(connection, last_attempt, "QuizGenerationError: too few questions")

    assert job_row(connection, job_id)["status"] == "failed"
    lecture_status = connection.execute(
        "SELECT status FROM lectures WHERE id = %s", [lecture_id]
    ).fetchone()[0]
    assert lecture_status == "indexed"


def test_record_failure_keeps_long_error_messages_short(
    connection: psycopg.Connection, lecture_id: int
) -> None:
    job_id = create_job(connection, lecture_id)

    record_failure(connection, claim_next_job(connection, ALL_KINDS), "x" * 5000)

    assert len(job_row(connection, job_id)["last_error"]) == 2000


def test_release_stale_jobs_requeues_a_job_whose_worker_stopped_responding(
    connection: psycopg.Connection, lecture_id: int
) -> None:
    stale_job_id = create_job(connection, lecture_id)
    claim_next_job(connection, ALL_KINDS)
    make_stale(connection, stale_job_id)

    released = release_stale_jobs(connection)

    assert released.requeued_job_ids == [stale_job_id]
    row = job_row(connection, stale_job_id)
    assert row["status"] == "queued"
    assert row["last_error"] == STALE_JOB_ERROR


def test_release_stale_jobs_leaves_a_job_with_a_recent_heartbeat_alone(
    connection: psycopg.Connection, lecture_id: int
) -> None:
    job_id = create_job(connection, lecture_id)
    claim_next_job(connection, ALL_KINDS)

    released = release_stale_jobs(connection)

    assert released.requeued_job_ids == []
    assert job_row(connection, job_id)["status"] == "running"


def test_release_stale_jobs_fails_a_stale_job_that_used_every_attempt(
    connection: psycopg.Connection, lecture_id: int
) -> None:
    job_id = create_job(connection, lecture_id)
    connection.execute("UPDATE jobs SET attempts = 2 WHERE id = %s", [job_id])
    claim_next_job(connection, ALL_KINDS)
    make_stale(connection, job_id)

    released = release_stale_jobs(connection)

    assert released.failed_job_ids == [job_id]
    assert job_row(connection, job_id)["status"] == "failed"


def test_requeue_after_stop_does_not_count_the_interrupted_attempt(
    connection: psycopg.Connection, lecture_id: int
) -> None:
    job_id = create_job(connection, lecture_id)
    job = claim_next_job(connection, ALL_KINDS)

    requeue_after_stop(connection, job)

    row = job_row(connection, job_id)
    assert row["status"] == "queued"
    assert row["attempts"] == 0


def test_saving_progress_fails_once_the_job_was_released_and_claimed_again(
    connection: psycopg.Connection, lecture_id: int
) -> None:
    job_id = create_job(connection, lecture_id)
    first_claim = claim_next_job(connection, ALL_KINDS)
    make_stale(connection, job_id)
    release_stale_jobs(connection)
    second_claim = claim_next_job(connection, ALL_KINDS)

    with pytest.raises(JobNoLongerOwnedError):
        save_job_progress(connection, first_claim, {"next_start_seconds": 10})
    with pytest.raises(JobNoLongerOwnedError):
        mark_job_done(connection, first_claim)
    assert touch_job(connection, first_claim) is False
    assert touch_job(connection, second_claim) is True


def test_mark_job_done_finishes_the_job(connection: psycopg.Connection, lecture_id: int) -> None:
    job_id = create_job(connection, lecture_id)

    mark_job_done(connection, claim_next_job(connection, ALL_KINDS))

    assert job_row(connection, job_id)["status"] == "done"


def test_enqueue_job_adds_nothing_when_the_same_job_is_already_waiting(
    connection: psycopg.Connection, lecture_id: int
) -> None:
    enqueue_job(connection, "transcribe", lecture_id)
    enqueue_job(connection, "transcribe", lecture_id)

    count = connection.execute(
        "SELECT count(*) FROM jobs WHERE lecture_id = %s", [lecture_id]
    ).fetchone()[0]
    assert count == 1


def test_count_jobs_still_to_do_counts_queued_jobs_when_they_wait_for_a_retry(
    connection: psycopg.Connection, lecture_id: int
) -> None:
    create_job(connection, lecture_id, run_after_seconds_from_now=60.0)

    assert count_jobs_still_to_do(connection, ALL_KINDS) == 1


def test_count_jobs_still_to_do_ignores_jobs_when_another_worker_is_running_them(
    connection: psycopg.Connection, lecture_id: int
) -> None:
    create_job(connection, lecture_id)
    claim_next_job(connection, ALL_KINDS)

    assert count_jobs_still_to_do(connection, ALL_KINDS) == 0


def test_count_jobs_still_to_do_counts_a_running_job_when_its_heartbeat_stopped(
    connection: psycopg.Connection, lecture_id: int
) -> None:
    job_id = create_job(connection, lecture_id)
    claim_next_job(connection, ALL_KINDS)
    make_stale(connection, job_id)

    assert count_jobs_still_to_do(connection, ALL_KINDS) == 1


def test_count_jobs_still_to_do_ignores_jobs_when_their_kind_is_not_listed(
    connection: psycopg.Connection, lecture_id: int
) -> None:
    create_job(connection, lecture_id, kind="generate_notes")

    assert count_jobs_still_to_do(connection, ALL_KINDS) == 0
