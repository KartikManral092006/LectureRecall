import logging
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import psycopg
from faster_whisper import WhisperModel

from ai_service.job_context import JobContext
from ai_service.job_queue import Job, enqueue_job, mark_job_done, save_job_progress
from ai_service.lectures import LectureForJob, load_lecture, mark_lecture_transcribed
from ai_service.storage import resolve_storage_path
from ai_service.transcript_store import delete_segments, insert_segments
from ai_service.transcription import (
    TranscribedWindow,
    choose_prompt_terms,
    glossary_prompt,
    iter_transcribed_windows,
    read_glossary_terms,
    whisper_token_counter,
)

logger = logging.getLogger("ai_service.transcribe")


@dataclass(frozen=True)
class ResumePoint:
    start_seconds: float
    next_segment_index: int


def resume_point(progress: dict[str, Any], asr_model: str) -> ResumePoint:
    if progress.get("asr_model") != asr_model:
        return ResumePoint(start_seconds=0.0, next_segment_index=0)
    return ResumePoint(
        start_seconds=float(progress["next_start_seconds"]),
        next_segment_index=int(progress["next_segment_index"]),
    )


def initial_prompt_for(course_code: str, model: WhisperModel, glossary_folder: Path) -> str | None:
    terms = read_glossary_terms(glossary_folder / f"{course_code}.txt")
    chosen_terms = choose_prompt_terms(terms, whisper_token_counter(model))
    if len(chosen_terms) < len(terms):
        logger.warning(
            "glossary for %s: only the first %d of %d terms fit in the prompt",
            course_code,
            len(chosen_terms),
            len(terms),
        )
    if not chosen_terms:
        return None
    return glossary_prompt(chosen_terms)


def save_window(
    connection: psycopg.Connection,
    job: Job,
    lecture_id: int,
    asr_model: str,
    window: TranscribedWindow,
    first_index: int,
) -> int:
    with connection.transaction():
        if first_index == 0:
            delete_segments(connection, lecture_id, asr_model)
        next_index = insert_segments(
            connection, lecture_id, asr_model, window.segments, first_index
        )
        if window.is_last:
            mark_lecture_transcribed(connection, lecture_id, asr_model)
            enqueue_job(connection, "chunk_and_embed", lecture_id)
            mark_job_done(connection, job)
        else:
            progress = {
                "asr_model": asr_model,
                "next_start_seconds": window.next_start_seconds,
                "next_segment_index": next_index,
            }
            save_job_progress(connection, job, progress)
    return next_index


def log_window(lecture: LectureForJob, window: TranscribedWindow, segment_count: int) -> None:
    if window.is_last:
        logger.info(
            "%s lecture %s: transcription finished, %d segments, language %s",
            lecture.course_code,
            lecture.number,
            segment_count,
            window.language,
        )
        return
    done_seconds = window.next_start_seconds
    logger.info(
        "%s lecture %s: %.0f of %.0f seconds transcribed (%d%%), %d segments, language %s",
        lecture.course_code,
        lecture.number,
        done_seconds,
        lecture.duration_seconds,
        min(100, round(100 * done_seconds / lecture.duration_seconds)),
        segment_count,
        window.language,
    )


def run_transcribe(context: JobContext, job: Job) -> None:
    lecture = load_lecture(context.connection, job.lecture_id)
    if lecture.audio_path is None:
        raise ValueError(f"Lecture {lecture.id} has no extracted audio yet.")
    audio_path = resolve_storage_path(context.settings.storage_root, lecture.audio_path)
    asr_model = context.settings.asr_model
    model = context.load_speech_model(asr_model)
    initial_prompt = initial_prompt_for(lecture.course_code, model, context.glossary_folder)
    resume = resume_point(job.progress, asr_model)
    if resume.start_seconds > 0:
        logger.info("resuming lecture %s at %.1f seconds", lecture.id, resume.start_seconds)
    windows = iter_transcribed_windows(
        model,
        audio_path,
        initial_prompt,
        start_seconds=resume.start_seconds,
        should_stop=context.stop_requested.is_set,
        window_seconds=context.transcription_window_seconds,
    )
    next_index = resume.next_segment_index
    for window in windows:
        next_index = save_window(context.connection, job, lecture.id, asr_model, window, next_index)
        log_window(lecture, window, next_index)
