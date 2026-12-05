import logging
import signal
import threading

import psycopg

from ai_service.settings import load_worker_settings

IDLE_WAIT_SECONDS = 5.0
LOG_FORMAT = "%(asctime)s %(levelname)s %(name)s %(message)s"

logger = logging.getLogger("ai_service.worker")


def stop_on_termination_signals(stop_requested: threading.Event) -> None:
    def request_stop(signal_number: int, frame: object) -> None:
        logger.info("received %s, stopping", signal.Signals(signal_number).name)
        stop_requested.set()

    signal.signal(signal.SIGTERM, request_stop)
    signal.signal(signal.SIGINT, request_stop)


def run_until_stopped(stop_requested: threading.Event, idle_wait_seconds: float) -> None:
    while not stop_requested.is_set():
        stop_requested.wait(idle_wait_seconds)


def main() -> None:
    logging.basicConfig(level=logging.INFO, format=LOG_FORMAT)
    settings = load_worker_settings()
    stop_requested = threading.Event()
    stop_on_termination_signals(stop_requested)
    with psycopg.connect(settings.database_url, autocommit=True) as connection:
        server_version = connection.execute("SHOW server_version").fetchone()[0]
        logger.info("connected to postgres %s", server_version)
        logger.info("worker started")
        run_until_stopped(stop_requested, IDLE_WAIT_SECONDS)
    logger.info("worker stopped")


if __name__ == "__main__":
    main()
