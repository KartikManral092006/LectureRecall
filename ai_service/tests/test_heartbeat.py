import threading

import psycopg

from ai_service.heartbeat import touch_until_stopped
from ai_service.job_queue import Job

JOB = Job(id=7, kind="transcribe", lecture_id=3, attempts=1, max_attempts=3, progress={})


class ScriptedTouch:
    def __init__(self, outcomes: list[bool | Exception]) -> None:
        self.outcomes = outcomes
        self.calls = 0

    def __call__(self, database_url: str, job: Job) -> bool:
        outcome = self.outcomes[self.calls]
        self.calls += 1
        if isinstance(outcome, Exception):
            raise outcome
        return outcome


def test_heartbeat_keeps_touching_when_the_database_fails_once() -> None:
    touch = ScriptedTouch([psycopg.OperationalError("connection lost"), True, False])

    touch_until_stopped("postgresql://unused", JOB, threading.Event(), 0.0, touch)

    assert touch.calls == 3


def test_heartbeat_stops_when_the_job_is_no_longer_running(caplog) -> None:
    touch = ScriptedTouch([True, False, True])

    touch_until_stopped("postgresql://unused", JOB, threading.Event(), 0.0, touch)

    assert touch.calls == 2
    assert "job 7 is no longer running as attempt 1" in caplog.text


def test_heartbeat_does_not_touch_when_stopped_before_the_first_interval() -> None:
    touch = ScriptedTouch([True])
    stop = threading.Event()
    stop.set()

    touch_until_stopped("postgresql://unused", JOB, stop, 0.0, touch)

    assert touch.calls == 0
