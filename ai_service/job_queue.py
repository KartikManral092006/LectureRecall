from dataclasses import dataclass
from typing import Any

import psycopg
from psycopg.types.json import Jsonb

from ai_service.lectures import mark_lecture_failed
from ai_service.settings import PIPELINE_JOB_KINDS

STALE_AFTER_SECONDS = 120
FIRST_RETRY_DELAY_SECONDS = 60
MAX_ERROR_LENGTH = 2000
STALE_JOB_ERROR = "The worker stopped responding while running this job."

CLAIM_NEXT_JOB_SQL = """
UPDATE jobs
   SET status = 'running', attempts = attempts + 1, started_at = now(), updated_at = now()
 WHERE id = (
       SELECT id
         FROM jobs
        WHERE status = 'queued' AND run_after <= now() AND kind = ANY(%s)
        ORDER BY run_after, id
        LIMIT 1
          FOR UPDATE SKIP LOCKED
       )
RETURNING id, kind, lecture_id, attempts, max_attempts, progress
"""

FAIL_EXHAUSTED_STALE_JOBS_SQL = """
UPDATE jobs
   SET status = 'failed', last_error = %s, finished_at = now(), updated_at = now()
 WHERE status = 'running'
   AND updated_at < now() - make_interval(secs => %s)
   AND attempts >= max_attempts
RETURNING id, lecture_id, kind
"""

REQUEUE_STALE_JOBS_SQL = """
UPDATE jobs
   SET status = 'queued', last_error = %s, run_after = now(), updated_at = now()
 WHERE status = 'running'
   AND updated_at < now() - make_interval(secs => %s)
   AND attempts < max_attempts
RETURNING id
"""


HEARTBEAT_MISSED_AFTER_SECONDS = 45

COUNT_JOBS_STILL_TO_DO_SQL = """
SELECT count(*)
  FROM jobs
 WHERE kind = ANY(%s)
   AND (status = 'queued'
        OR (status = 'running' AND updated_at < now() - make_interval(secs => %s)))
"""


class JobNoLongerOwnedError(Exception):
    pass


@dataclass(frozen=True)
class Job:
    id: int
    kind: str
    lecture_id: int
    attempts: int
    max_attempts: int
    progress: dict[str, Any]


@dataclass(frozen=True)
class StaleJobsReleased:
    requeued_job_ids: list[int]
    failed_job_ids: list[int]


def claim_next_job(connection: psycopg.Connection, job_kinds: tuple[str, ...]) -> Job | None:
    row = connection.execute(CLAIM_NEXT_JOB_SQL, [list(job_kinds)]).fetchone()
    if row is None:
        return None
    job_id, kind, lecture_id, attempts, max_attempts, progress = row
    return Job(job_id, kind, lecture_id, attempts, max_attempts, progress)


def count_jobs_still_to_do(connection: psycopg.Connection, job_kinds: tuple[str, ...]) -> int:
    row = connection.execute(
        COUNT_JOBS_STILL_TO_DO_SQL, [list(job_kinds), HEARTBEAT_MISSED_AFTER_SECONDS]
    ).fetchone()
    return row[0]


def release_stale_jobs(
    connection: psycopg.Connection, stale_after_seconds: float = STALE_AFTER_SECONDS
) -> StaleJobsReleased:
    with connection.transaction():
        failed_rows = connection.execute(
            FAIL_EXHAUSTED_STALE_JOBS_SQL, [STALE_JOB_ERROR, stale_after_seconds]
        ).fetchall()
        for _, lecture_id, kind in failed_rows:
            mark_lecture_failed_if_pipeline_job(connection, kind, lecture_id)
        requeued_rows = connection.execute(
            REQUEUE_STALE_JOBS_SQL, [STALE_JOB_ERROR, stale_after_seconds]
        ).fetchall()
    return StaleJobsReleased(
        requeued_job_ids=[row[0] for row in requeued_rows],
        failed_job_ids=[row[0] for row in failed_rows],
    )


def mark_lecture_failed_if_pipeline_job(
    connection: psycopg.Connection, kind: str, lecture_id: int
) -> None:
    if kind in PIPELINE_JOB_KINDS:
        mark_lecture_failed(connection, lecture_id)


def retry_delay_seconds(attempts: int) -> int:
    return FIRST_RETRY_DELAY_SECONDS * 2 ** (attempts - 1)


def shorten_error(error_message: str) -> str:
    return error_message[:MAX_ERROR_LENGTH]


def record_failure(connection: psycopg.Connection, job: Job, error_message: str) -> None:
    if job.attempts >= job.max_attempts:
        with connection.transaction():
            connection.execute(
                """UPDATE jobs
                      SET status = 'failed', last_error = %s, finished_at = now(),
                          updated_at = now()
                    WHERE id = %s AND status = 'running' AND attempts = %s""",
                [shorten_error(error_message), job.id, job.attempts],
            )
            mark_lecture_failed_if_pipeline_job(connection, job.kind, job.lecture_id)
        return
    connection.execute(
        """UPDATE jobs
              SET status = 'queued', last_error = %s,
                  run_after = now() + make_interval(secs => %s), updated_at = now()
            WHERE id = %s AND status = 'running' AND attempts = %s""",
        [shorten_error(error_message), retry_delay_seconds(job.attempts), job.id, job.attempts],
    )


def requeue_after_stop(connection: psycopg.Connection, job: Job) -> None:
    connection.execute(
        """UPDATE jobs
              SET status = 'queued', attempts = attempts - 1, run_after = now(),
                  updated_at = now()
            WHERE id = %s AND status = 'running' AND attempts = %s""",
        [job.id, job.attempts],
    )


def require_owned_update(cursor: psycopg.Cursor, job: Job) -> None:
    if cursor.rowcount == 0:
        raise JobNoLongerOwnedError(
            f"Job {job.id} was released or taken over by another worker; its results are discarded."
        )


def save_job_progress(connection: psycopg.Connection, job: Job, progress: dict[str, Any]) -> None:
    cursor = connection.execute(
        """UPDATE jobs SET progress = %s, updated_at = now()
            WHERE id = %s AND status = 'running' AND attempts = %s""",
        [Jsonb(progress), job.id, job.attempts],
    )
    require_owned_update(cursor, job)


def mark_job_done(connection: psycopg.Connection, job: Job) -> None:
    cursor = connection.execute(
        """UPDATE jobs SET status = 'done', finished_at = now(), updated_at = now()
            WHERE id = %s AND status = 'running' AND attempts = %s""",
        [job.id, job.attempts],
    )
    require_owned_update(cursor, job)


def touch_job(connection: psycopg.Connection, job: Job) -> bool:
    cursor = connection.execute(
        """UPDATE jobs SET updated_at = now()
            WHERE id = %s AND status = 'running' AND attempts = %s""",
        [job.id, job.attempts],
    )
    return cursor.rowcount == 1


def enqueue_job(connection: psycopg.Connection, kind: str, lecture_id: int) -> None:
    connection.execute(
        """INSERT INTO jobs (kind, lecture_id) VALUES (%s, %s)
           ON CONFLICT (lecture_id, kind) WHERE status IN ('queued', 'running') DO NOTHING""",
        [kind, lecture_id],
    )
