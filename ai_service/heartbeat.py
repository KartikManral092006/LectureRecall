import logging
import threading
from collections.abc import Callable, Iterator
from contextlib import contextmanager

import psycopg

from ai_service.job_queue import Job, touch_job

HEARTBEAT_SECONDS = 20.0

logger = logging.getLogger("ai_service.heartbeat")

TouchJob = Callable[[str, Job], bool]


def touch_with_new_connection(database_url: str, job: Job) -> bool:
    with psycopg.connect(database_url, autocommit=True) as connection:
        return touch_job(connection, job)


def touch_until_stopped(
    database_url: str,
    job: Job,
    stop: threading.Event,
    interval_seconds: float,
    touch: TouchJob = touch_with_new_connection,
) -> None:
    while not stop.wait(interval_seconds):
        try:
            still_running = touch(database_url, job)
        except psycopg.Error:
            logger.exception("heartbeat for job %s could not reach the database", job.id)
            continue
        if not still_running:
            logger.warning(
                "job %s is no longer running as attempt %s, so its heartbeat stops",
                job.id,
                job.attempts,
            )
            return


@contextmanager
def keep_job_alive(
    database_url: str, job: Job, interval_seconds: float = HEARTBEAT_SECONDS
) -> Iterator[None]:
    stop = threading.Event()
    thread = threading.Thread(
        target=touch_until_stopped,
        args=(database_url, job, stop, interval_seconds),
        daemon=True,
    )
    thread.start()
    try:
        yield
    finally:
        stop.set()
        thread.join()
