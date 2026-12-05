import logging
import threading
from collections.abc import Iterator
from contextlib import contextmanager

import psycopg

from ai_service.job_queue import Job, touch_job

HEARTBEAT_SECONDS = 20.0

logger = logging.getLogger("ai_service.heartbeat")


def touch_until_stopped(
    database_url: str, job: Job, stop: threading.Event, interval_seconds: float
) -> None:
    try:
        with psycopg.connect(database_url, autocommit=True) as connection:
            while not stop.wait(interval_seconds):
                touch_job(connection, job)
    except psycopg.Error:
        logger.exception("heartbeat for job %s stopped", job.id)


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
