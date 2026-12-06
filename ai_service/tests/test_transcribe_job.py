import threading
from pathlib import Path

import psycopg
import pytest

from ai_service.job_queue import claim_next_job
from ai_service.tests.fakes import (
    FakeWhisperModel,
    create_course,
    create_job,
    create_lecture,
    job_row,
    lecture_status,
    make_context,
    queued_job_kinds,
    saved_segments,
    write_silent_wav,
)
from ai_service.transcribe_job import initial_prompt_for, resume_point, run_transcribe
from ai_service.transcription import StopRequestedError

AUDIO_PATH = "courses/CS-OS/lecture-001/audio.wav"
TRANSCRIBE = ("transcribe",)


@pytest.fixture
def lecture_id(connection: psycopg.Connection, tmp_path: Path) -> int:
    write_silent_wav(tmp_path / AUDIO_PATH, 150.0)
    return create_lecture(
        connection, create_course(connection), duration_seconds=150.0, audio_path=AUDIO_PATH
    )


def run_one_transcribe_job(context: object, connection: psycopg.Connection) -> None:
    run_transcribe(context, claim_next_job(connection, TRANSCRIBE))


def test_transcribe_saves_ordered_segments_with_the_model_name(
    connection: psycopg.Connection, tmp_path: Path, lecture_id: int
) -> None:
    job_id = create_job(connection, lecture_id)

    run_one_transcribe_job(make_context(connection, tmp_path), connection)

    segments = saved_segments(connection, lecture_id, "fake-small")
    assert [index for index, *_ in segments] == list(range(len(segments)))
    starts = [start for _, start, _, _ in segments]
    assert starts == sorted(starts)
    assert all(end >= start for _, start, end, _ in segments)
    assert job_row(connection, job_id)["status"] == "done"
    assert lecture_status(connection, lecture_id) == ("transcribed", "fake-small")


def test_transcribe_queues_indexing_when_the_last_window_is_saved(
    connection: psycopg.Connection, tmp_path: Path, lecture_id: int
) -> None:
    create_job(connection, lecture_id)

    run_one_transcribe_job(make_context(connection, tmp_path), connection)

    assert queued_job_kinds(connection, lecture_id) == ["chunk_and_embed"]


def test_transcribe_after_a_stop_continues_without_starting_over_or_duplicating(
    connection: psycopg.Connection, tmp_path: Path, lecture_id: int
) -> None:
    create_job(connection, lecture_id)
    run_one_transcribe_job(make_context(connection, tmp_path), connection)
    uninterrupted = saved_segments(connection, lecture_id, "fake-small")
    connection.execute("TRUNCATE jobs, transcript_segments")
    job_id = create_job(connection, lecture_id)
    stop = threading.Event()
    stopping_model = FakeWhisperModel(stop_event=stop, stop_on_call=3)

    with pytest.raises(StopRequestedError):
        run_one_transcribe_job(
            make_context(connection, tmp_path, stopping_model, stop_event=stop), connection
        )
    connection.execute("UPDATE jobs SET status = 'queued' WHERE id = %s", [job_id])
    progress = job_row(connection, job_id)["progress"]
    saved_before_restart = len(saved_segments(connection, lecture_id, "fake-small"))
    resumed_model = FakeWhisperModel()
    run_one_transcribe_job(make_context(connection, tmp_path, resumed_model), connection)

    resumed = saved_segments(connection, lecture_id, "fake-small")
    assert saved_before_restart == progress["next_segment_index"] > 0
    assert resumed_model.calls[0]["duration"] == 60.0
    assert [(start, end) for _, start, end, _ in resumed] == [
        (start, end) for _, start, end, _ in uninterrupted
    ]
    assert [index for index, *_ in resumed] == list(range(len(resumed)))


def test_transcribe_saves_each_window_with_its_progress(
    connection: psycopg.Connection, tmp_path: Path, lecture_id: int
) -> None:
    job_id = create_job(connection, lecture_id)
    model = FakeWhisperModel(fail_on_call=2)

    with pytest.raises(RuntimeError):
        run_one_transcribe_job(make_context(connection, tmp_path, model), connection)

    progress = job_row(connection, job_id)["progress"]
    segments = saved_segments(connection, lecture_id, "fake-small")
    assert progress["asr_model"] == "fake-small"
    assert progress["next_segment_index"] == len(segments)
    assert progress["next_start_seconds"] == segments[-1][2]


def test_transcribe_from_the_start_replaces_old_segments_of_the_same_model(
    connection: psycopg.Connection, tmp_path: Path, lecture_id: int
) -> None:
    create_job(connection, lecture_id)
    run_one_transcribe_job(make_context(connection, tmp_path), connection)
    first_count = len(saved_segments(connection, lecture_id, "fake-small"))
    create_job(connection, lecture_id)

    run_one_transcribe_job(make_context(connection, tmp_path), connection)

    assert len(saved_segments(connection, lecture_id, "fake-small")) == first_count


def test_transcribe_uses_the_course_glossary_as_the_initial_prompt(
    connection: psycopg.Connection, tmp_path: Path, lecture_id: int
) -> None:
    glossary_folder = tmp_path / "glossary"
    glossary_folder.mkdir()
    (glossary_folder / "CS-OS.txt").write_text("semaphore\nmutex\n", encoding="utf-8")
    create_job(connection, lecture_id)
    model = FakeWhisperModel()

    run_one_transcribe_job(
        make_context(connection, tmp_path, model, glossary_folder=glossary_folder), connection
    )

    assert model.calls[0]["initial_prompt"] == "Glossary: semaphore, mutex."


def test_transcribe_refuses_a_lecture_without_extracted_audio(
    connection: psycopg.Connection, tmp_path: Path
) -> None:
    lecture_without_audio = create_lecture(connection, create_course(connection))
    create_job(connection, lecture_without_audio)

    with pytest.raises(ValueError, match="no extracted audio"):
        run_one_transcribe_job(make_context(connection, tmp_path), connection)


def test_initial_prompt_for_is_none_when_the_course_has_no_glossary(tmp_path: Path) -> None:
    assert initial_prompt_for("CS-OS", FakeWhisperModel(), tmp_path) is None


def test_resume_point_starts_over_when_the_progress_belongs_to_another_model() -> None:
    progress = {"asr_model": "tiny", "next_start_seconds": 570.0, "next_segment_index": 80}

    assert resume_point(progress, "small").start_seconds == 0.0
    assert resume_point(progress, "tiny").next_segment_index == 80
    assert resume_point({}, "small").next_segment_index == 0
