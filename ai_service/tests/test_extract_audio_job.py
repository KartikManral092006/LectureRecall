from pathlib import Path

import psycopg
import pytest

from ai_service.extract_audio_job import audio_path_for, run_extract_audio
from ai_service.job_queue import claim_next_job
from ai_service.tests.fakes import (
    create_course,
    create_job,
    create_lecture,
    job_row,
    lecture_status,
    make_context,
)

EXTRACT = ("extract_audio",)


class FakeFfmpeg:
    def __init__(self) -> None:
        self.calls: list[list[str]] = []

    def __call__(self, arguments: list[str]) -> None:
        self.calls.append(arguments)
        Path(arguments[-1]).write_bytes(b"pretend wav")


def jobs_for(connection: psycopg.Connection, lecture_id: int) -> list[tuple[str, str]]:
    return connection.execute(
        "SELECT kind, status FROM jobs WHERE lecture_id = %s ORDER BY id", [lecture_id]
    ).fetchall()


@pytest.fixture
def lecture_id(connection: psycopg.Connection, tmp_path: Path) -> int:
    video_path = tmp_path / "courses/CS-OS/lecture-001/video.mp4"
    video_path.parent.mkdir(parents=True)
    video_path.write_bytes(b"pretend video")
    return create_lecture(connection, create_course(connection))


def test_audio_path_for_puts_the_audio_next_to_the_video() -> None:
    assert audio_path_for("courses/CS-OS/lecture-001/video.mp4") == (
        "courses/CS-OS/lecture-001/audio.wav"
    )


def test_extract_audio_writes_the_audio_and_queues_transcription(
    connection: psycopg.Connection, tmp_path: Path, lecture_id: int
) -> None:
    job_id = create_job(connection, lecture_id, "extract_audio")
    ffmpeg = FakeFfmpeg()

    run_extract_audio(
        make_context(connection, tmp_path, run_program=ffmpeg), claim_next_job(connection, EXTRACT)
    )

    lecture_folder = tmp_path / "courses/CS-OS/lecture-001"
    assert ffmpeg.calls[0][ffmpeg.calls[0].index("-i") + 1] == str(lecture_folder / "video.mp4")
    assert sorted(path.name for path in lecture_folder.iterdir()) == ["audio.wav", "video.mp4"]
    assert job_row(connection, job_id)["status"] == "done"
    assert jobs_for(connection, lecture_id) == [("extract_audio", "done"), ("transcribe", "queued")]
    audio_path = connection.execute(
        "SELECT audio_path FROM lectures WHERE id = %s", [lecture_id]
    ).fetchone()[0]
    assert audio_path == "courses/CS-OS/lecture-001/audio.wav"
    assert lecture_status(connection, lecture_id) == ("audio_extracted", None)


def test_extract_audio_does_not_queue_transcription_for_a_transcribed_lecture(
    connection: psycopg.Connection, tmp_path: Path, lecture_id: int
) -> None:
    connection.execute(
        "UPDATE lectures SET status = 'transcribed', asr_model = 'small' WHERE id = %s",
        [lecture_id],
    )
    create_job(connection, lecture_id, "extract_audio")

    run_extract_audio(
        make_context(connection, tmp_path, run_program=FakeFfmpeg()),
        claim_next_job(connection, EXTRACT),
    )

    assert jobs_for(connection, lecture_id) == [("extract_audio", "done")]
    assert lecture_status(connection, lecture_id) == ("transcribed", "small")


def test_extract_audio_saves_nothing_when_ffmpeg_fails(
    connection: psycopg.Connection, tmp_path: Path, lecture_id: int
) -> None:
    create_job(connection, lecture_id, "extract_audio")

    def failing_ffmpeg(arguments: list[str]) -> None:
        raise RuntimeError("ffmpeg failed with exit code 1")

    with pytest.raises(RuntimeError):
        run_extract_audio(
            make_context(connection, tmp_path, run_program=failing_ffmpeg),
            claim_next_job(connection, EXTRACT),
        )

    assert jobs_for(connection, lecture_id) == [("extract_audio", "running")]
    assert lecture_status(connection, lecture_id) == ("imported", None)
