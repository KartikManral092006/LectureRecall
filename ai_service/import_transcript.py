import argparse
import json
import os
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import psycopg

from ai_service.job_queue import enqueue_job
from ai_service.lectures import LectureNotFoundError, mark_lecture_transcribed
from ai_service.settings import read_required_setting
from ai_service.transcript_store import delete_segments, insert_segments
from ai_service.transcription import TRANSCRIPT_FORMAT_VERSION, TranscriptSegment

DURATION_TOLERANCE_SECONDS = 5.0
DURATION_TOLERANCE_FRACTION = 0.01
SEGMENT_END_TOLERANCE_SECONDS = 1.0


class TranscriptFileError(ValueError):
    pass


JOBS_THAT_USE_SEGMENTS = ("transcribe", "chunk_and_embed")


@dataclass(frozen=True)
class TranscriptFile:
    course_code: str
    lecture_number: int
    asr_model: str
    audio_duration_seconds: float
    segments: tuple[TranscriptSegment, ...]


@dataclass(frozen=True)
class ImportResult:
    lecture_id: int
    segment_count: int
    removed_queued_jobs: int


def require_field(data: dict[str, Any], name: str, expected_types: type | tuple[type, ...]) -> Any:
    if name not in data:
        raise TranscriptFileError(f'missing field "{name}"')
    value = data[name]
    if isinstance(value, bool) or not isinstance(value, expected_types):
        raise TranscriptFileError(f'field "{name}" has the wrong type')
    return value


def require_text(data: dict[str, Any], name: str) -> str:
    text = require_field(data, name, str).strip()
    if not text:
        raise TranscriptFileError(f'field "{name}" must not be empty')
    return text


def parse_segment(raw_segment: object, position: int) -> TranscriptSegment:
    if not isinstance(raw_segment, dict):
        raise TranscriptFileError(f"segment {position} must be an object")
    try:
        start = float(require_field(raw_segment, "start_seconds", (int, float)))
        end = float(require_field(raw_segment, "end_seconds", (int, float)))
        text = require_text(raw_segment, "text")
    except TranscriptFileError as error:
        raise TranscriptFileError(f"segment {position}: {error}") from error
    if start < 0:
        raise TranscriptFileError(f"segment {position}: start_seconds must not be negative")
    if end < start:
        raise TranscriptFileError(f"segment {position}: end_seconds is before start_seconds")
    return TranscriptSegment(start, end, text)


def check_segments(segments: tuple[TranscriptSegment, ...], audio_duration: float) -> None:
    if not segments:
        raise TranscriptFileError("the file has no segments")
    for position in range(1, len(segments)):
        if segments[position].start_seconds < segments[position - 1].start_seconds:
            raise TranscriptFileError(f"segment {position} starts before segment {position - 1}")
    last_end = max(segment.end_seconds for segment in segments)
    if last_end > audio_duration + SEGMENT_END_TOLERANCE_SECONDS:
        raise TranscriptFileError(
            f"a segment ends at {last_end:.1f} s, after the audio ends at {audio_duration:.1f} s"
        )


def parse_transcript_file(data: object) -> TranscriptFile:
    if not isinstance(data, dict):
        raise TranscriptFileError("the file must contain a JSON object")
    if require_field(data, "format_version", int) != TRANSCRIPT_FORMAT_VERSION:
        raise TranscriptFileError(f"format_version must be {TRANSCRIPT_FORMAT_VERSION}")
    lecture_number = require_field(data, "lecture_number", int)
    if lecture_number < 1:
        raise TranscriptFileError("lecture_number must be 1 or more")
    audio_duration = float(require_field(data, "audio_duration_seconds", (int, float)))
    if audio_duration <= 0:
        raise TranscriptFileError("audio_duration_seconds must be more than 0")
    raw_segments = require_field(data, "segments", list)
    segments = tuple(parse_segment(raw, position) for position, raw in enumerate(raw_segments))
    check_segments(segments, audio_duration)
    return TranscriptFile(
        course_code=require_text(data, "course_code").upper(),
        lecture_number=lecture_number,
        asr_model=require_text(data, "asr_model"),
        audio_duration_seconds=audio_duration,
        segments=segments,
    )


def find_lecture(connection: psycopg.Connection, transcript: TranscriptFile) -> tuple[int, float]:
    row = connection.execute(
        """SELECT lectures.id, lectures.duration_seconds
             FROM lectures
             JOIN courses ON courses.id = lectures.course_id
            WHERE courses.code = %s AND lectures.number = %s""",
        [transcript.course_code, transcript.lecture_number],
    ).fetchone()
    if row is None:
        raise LectureNotFoundError(
            f"No lecture {transcript.lecture_number} in course {transcript.course_code}. "
            "Import the video first with npm run import-lecture."
        )
    return row[0], row[1]


def check_duration_matches(transcript: TranscriptFile, lecture_duration: float) -> None:
    difference = abs(transcript.audio_duration_seconds - lecture_duration)
    allowed_difference = max(
        DURATION_TOLERANCE_SECONDS, DURATION_TOLERANCE_FRACTION * lecture_duration
    )
    if difference > allowed_difference:
        raise TranscriptFileError(
            f"the transcript is for {transcript.audio_duration_seconds:.1f} s of audio but "
            f"lecture {transcript.lecture_number} lasts {lecture_duration:.1f} s; "
            "is it the right lecture?"
        )


def refuse_while_segment_jobs_run(connection: psycopg.Connection, lecture_id: int) -> None:
    waiting_jobs = connection.execute(
        """SELECT kind, status FROM jobs
            WHERE lecture_id = %s AND kind = ANY(%s) AND status IN ('queued', 'running')
              FOR UPDATE""",
        [lecture_id, list(JOBS_THAT_USE_SEGMENTS)],
    ).fetchall()
    for kind, status in waiting_jobs:
        if status == "running":
            raise TranscriptFileError(
                f"a {kind} job is running for this lecture; wait for it or stop the worker first"
            )


def remove_queued_transcribe_jobs(connection: psycopg.Connection, lecture_id: int) -> int:
    cursor = connection.execute(
        "DELETE FROM jobs WHERE lecture_id = %s AND kind = 'transcribe' AND status = 'queued'",
        [lecture_id],
    )
    return cursor.rowcount


def import_transcript(connection: psycopg.Connection, transcript: TranscriptFile) -> ImportResult:
    lecture_id, lecture_duration = find_lecture(connection, transcript)
    check_duration_matches(transcript, lecture_duration)
    with connection.transaction():
        refuse_while_segment_jobs_run(connection, lecture_id)
        removed_jobs = remove_queued_transcribe_jobs(connection, lecture_id)
        delete_segments(connection, lecture_id, transcript.asr_model)
        insert_segments(connection, lecture_id, transcript.asr_model, transcript.segments, 0)
        mark_lecture_transcribed(connection, lecture_id, transcript.asr_model)
        enqueue_job(connection, "chunk_and_embed", lecture_id)
    return ImportResult(lecture_id, len(transcript.segments), removed_jobs)


def import_file(connection: psycopg.Connection, path: Path) -> str:
    transcript = parse_transcript_file(json.loads(path.read_text(encoding="utf-8")))
    result = import_transcript(connection, transcript)
    return (
        f"{path}: imported {result.segment_count} segments for {transcript.course_code} "
        f"lecture {transcript.lecture_number} ({transcript.asr_model}); indexing is queued."
    )


def import_files(connection: psycopg.Connection, paths: list[Path]) -> int:
    failures = 0
    for path in paths:
        try:
            print(import_file(connection, path))
        except (OSError, json.JSONDecodeError, TranscriptFileError, LectureNotFoundError) as error:
            failures += 1
            print(f"{path}: not imported: {error}", file=sys.stderr)
    return failures


def main(arguments: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m ai_service.import_transcript",
        description="Load transcript JSON files written by notebooks/transcribe_batch.ipynb.",
    )
    parser.add_argument("files", nargs="+", type=Path)
    options = parser.parse_args(arguments)
    database_url = read_required_setting(os.environ, "DATABASE_URL")
    with psycopg.connect(database_url, autocommit=True) as connection:
        failures = import_files(connection, options.files)
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
