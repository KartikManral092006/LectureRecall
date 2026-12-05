import threading
import time

from ai_service.worker import run_until_stopped


def test_run_until_stopped_returns_at_once_when_stop_was_already_requested() -> None:
    stop_requested = threading.Event()
    stop_requested.set()

    started_at = time.monotonic()
    run_until_stopped(stop_requested, idle_wait_seconds=10.0)

    assert time.monotonic() - started_at < 1.0


def test_run_until_stopped_returns_soon_after_stop_is_requested() -> None:
    stop_requested = threading.Event()
    threading.Timer(0.05, stop_requested.set).start()

    started_at = time.monotonic()
    run_until_stopped(stop_requested, idle_wait_seconds=10.0)

    assert time.monotonic() - started_at < 1.0
