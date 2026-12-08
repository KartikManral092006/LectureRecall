import logging
import signal
import threading
from dataclasses import replace
from functools import lru_cache

import psycopg
from faster_whisper import WhisperModel

from ai_service.chunk_and_embed_job import run_chunk_and_embed
from ai_service.database_address import pin_database_address
from ai_service.embeddings import EmbeddingModel
from ai_service.extract_audio_job import run_extract_audio
from ai_service.generate_notes_job import run_generate_notes
from ai_service.generate_quiz_job import run_generate_quiz
from ai_service.heartbeat import keep_job_alive
from ai_service.job_context import JobContext
from ai_service.job_queue import (
    Job,
    claim_next_job,
    count_jobs_still_to_do,
    record_failure,
    release_stale_jobs,
    requeue_after_stop,
)
from ai_service.llm import llm_client_for
from ai_service.processing_queue import processing_queue_clearer
from ai_service.programs import run_program
from ai_service.search_models import load_embedding_model
from ai_service.settings import WorkerSettings, load_worker_settings
from ai_service.transcribe_job import run_transcribe
from ai_service.transcription import StopRequestedError, load_whisper_model

IDLE_WAIT_SECONDS = 5.0
LOG_FORMAT = "%(asctime)s %(levelname)s %(name)s %(message)s"
JOB_HANDLERS = {
    "extract_audio": run_extract_audio,
    "transcribe": run_transcribe,
    "chunk_and_embed": run_chunk_and_embed,
    "generate_notes": run_generate_notes,
    "generate_quiz": run_generate_quiz,
}

logger = logging.getLogger("ai_service.worker")


def stop_on_termination_signals(stop_requested: threading.Event) -> None:
    def request_stop(signal_number: int, frame: object) -> None:
        logger.info("received %s, stopping", signal.Signals(signal_number).name)
        stop_requested.set()

    signal.signal(signal.SIGTERM, request_stop)
    signal.signal(signal.SIGINT, request_stop)


@lru_cache(maxsize=1)
def load_cached_speech_model(model_name: str) -> WhisperModel:
    logger.info("loading speech model %s", model_name)
    return load_whisper_model(model_name)


@lru_cache(maxsize=1)
def load_cached_embedding_model(model_name: str) -> EmbeddingModel:
    logger.info("loading embedding model %s", model_name)
    return load_embedding_model(model_name)


def describe_error(error: Exception) -> str:
    return f"{type(error).__name__}: {error}"


def run_job(context: JobContext, job: Job) -> None:
    logger.info(
        "job %s: %s for lecture %s, attempt %s of %s",
        job.id,
        job.kind,
        job.lecture_id,
        job.attempts,
        job.max_attempts,
    )
    handler = JOB_HANDLERS[job.kind]
    try:
        with keep_job_alive(context.settings.database_url, job):
            handler(context, job)
    except StopRequestedError:
        requeue_after_stop(context.connection, job)
        logger.info("job %s put back in the queue because the worker is stopping", job.id)
    except Exception as error:
        logger.exception("job %s failed", job.id)
        record_failure(context.connection, job, describe_error(error))
    else:
        logger.info("job %s done", job.id)


def take_next_job(connection: psycopg.Connection, job_kinds: tuple[str, ...]) -> Job | None:
    released = release_stale_jobs(connection)
    if released.requeued_job_ids or released.failed_job_ids:
        logger.warning(
            "released stale jobs: requeued %s, failed %s",
            released.requeued_job_ids,
            released.failed_job_ids,
        )
    return claim_next_job(connection, job_kinds)


def has_nothing_left_to_do(context: JobContext) -> bool:
    if not context.settings.exit_when_idle:
        return False
    context.clear_processing_queue()
    return count_jobs_still_to_do(context.connection, context.settings.job_kinds) == 0


def run_until_stopped(context: JobContext, idle_wait_seconds: float = IDLE_WAIT_SECONDS) -> None:
    while not context.stop_requested.is_set():
        job = take_next_job(context.connection, context.settings.job_kinds)
        if job is not None:
            run_job(context, job)
        elif has_nothing_left_to_do(context):
            logger.info("no jobs left to do, exiting")
            return
        else:
            context.stop_requested.wait(idle_wait_seconds)


def with_pinned_database_address(settings: WorkerSettings) -> WorkerSettings:
    if settings.database_dns_server is None:
        return settings
    database_url = pin_database_address(settings.database_url, settings.database_dns_server)
    logger.info("looked up the database host with DNS server %s", settings.database_dns_server)
    return replace(settings, database_url=database_url)


def main() -> None:
    logging.basicConfig(level=logging.INFO, format=LOG_FORMAT)
    settings = with_pinned_database_address(load_worker_settings())
    stop_requested = threading.Event()
    stop_on_termination_signals(stop_requested)
    with psycopg.connect(settings.database_url, autocommit=True) as connection:
        server_version = connection.execute("SHOW server_version").fetchone()[0]
        logger.info("connected to postgres %s", server_version)
        logger.info(
            "worker started: job kinds %s, speech model %s, embedding model %s, LLM %s",
            ", ".join(settings.job_kinds),
            settings.asr_model or "not needed",
            settings.embedding.model if settings.embedding else "not needed",
            settings.llm.model if settings.llm else "not needed",
        )
        context = JobContext(
            connection=connection,
            settings=settings,
            stop_requested=stop_requested,
            load_speech_model=load_cached_speech_model,
            load_embedding_model=load_cached_embedding_model,
            run_program=run_program,
            llm=llm_client_for(settings.llm),
            clear_processing_queue=processing_queue_clearer(settings.processing_queue_url),
        )
        run_until_stopped(context)
    logger.info("worker stopped")


if __name__ == "__main__":
    main()
