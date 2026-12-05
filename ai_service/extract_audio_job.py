import logging
from pathlib import PurePosixPath

from ai_service.job_context import JobContext
from ai_service.job_queue import Job, enqueue_job, mark_job_done
from ai_service.lectures import load_lecture, mark_lecture_audio_extracted, save_audio_path
from ai_service.storage import partial_path_for, resolve_storage_path
from ai_service.transcription import extract_audio_arguments

AUDIO_FILE_NAME = "audio.wav"

logger = logging.getLogger("ai_service.extract_audio")


def audio_path_for(video_path: str) -> str:
    return str(PurePosixPath(video_path).with_name(AUDIO_FILE_NAME))


def run_extract_audio(context: JobContext, job: Job) -> None:
    lecture = load_lecture(context.connection, job.lecture_id)
    relative_audio_path = audio_path_for(lecture.video_path)
    storage_root = context.settings.storage_root
    video_path = resolve_storage_path(storage_root, lecture.video_path)
    audio_path = resolve_storage_path(storage_root, relative_audio_path)
    partial_audio_path = partial_path_for(audio_path)
    context.run_program(extract_audio_arguments(video_path, partial_audio_path))
    partial_audio_path.replace(audio_path)
    with context.connection.transaction():
        save_audio_path(context.connection, lecture.id, relative_audio_path)
        if lecture.asr_model is None:
            mark_lecture_audio_extracted(context.connection, lecture.id)
            enqueue_job(context.connection, "transcribe", lecture.id)
        mark_job_done(context.connection, job)
    logger.info("extracted audio of %s lecture %s", lecture.course_code, lecture.number)
