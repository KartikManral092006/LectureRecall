from dataclasses import dataclass

import psycopg


class LectureNotFoundError(LookupError):
    pass


@dataclass(frozen=True)
class LectureForJob:
    id: int
    course_code: str
    number: int
    video_path: str
    audio_path: str | None
    duration_seconds: float
    asr_model: str | None


def load_lecture(connection: psycopg.Connection, lecture_id: int) -> LectureForJob:
    row = connection.execute(
        """SELECT lectures.id, courses.code, lectures.number, lectures.video_path,
                  lectures.audio_path, lectures.duration_seconds, lectures.asr_model
             FROM lectures
             JOIN courses ON courses.id = lectures.course_id
            WHERE lectures.id = %s""",
        [lecture_id],
    ).fetchone()
    if row is None:
        raise LectureNotFoundError(f"Lecture {lecture_id} does not exist.")
    return LectureForJob(*row)


def save_audio_path(connection: psycopg.Connection, lecture_id: int, audio_path: str) -> None:
    connection.execute(
        "UPDATE lectures SET audio_path = %s WHERE id = %s", [audio_path, lecture_id]
    )


def mark_lecture_audio_extracted(connection: psycopg.Connection, lecture_id: int) -> None:
    connection.execute("UPDATE lectures SET status = 'audio_extracted' WHERE id = %s", [lecture_id])


def mark_lecture_transcribed(
    connection: psycopg.Connection, lecture_id: int, asr_model: str
) -> None:
    connection.execute(
        "UPDATE lectures SET status = 'transcribed', asr_model = %s WHERE id = %s",
        [asr_model, lecture_id],
    )


def mark_lecture_indexed(connection: psycopg.Connection, lecture_id: int) -> None:
    connection.execute("UPDATE lectures SET status = 'indexed' WHERE id = %s", [lecture_id])


def mark_lecture_failed(connection: psycopg.Connection, lecture_id: int) -> None:
    connection.execute("UPDATE lectures SET status = 'failed' WHERE id = %s", [lecture_id])
