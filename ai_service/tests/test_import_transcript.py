import copy
import json
from pathlib import Path

import psycopg
import pytest

from ai_service.import_transcript import (
    TranscriptFileError,
    check_duration_matches,
    import_files,
    import_transcript,
    parse_transcript_file,
)
from ai_service.lectures import LectureNotFoundError
from ai_service.tests.fakes import (
    create_course,
    create_job,
    create_lecture,
    lecture_status,
    queued_job_kinds,
    saved_segments,
)
from ai_service.transcription import TranscriptSegment, transcript_file_contents

VALID_FILE = {
    "format_version": 1,
    "course_code": "cs-os",
    "lecture_number": 1,
    "asr_model": "large-v3",
    "audio_duration_seconds": 150.0,
    "segments": [
        {"start_seconds": 0.0, "end_seconds": 4.5, "text": " Today we study semaphores. "},
        {"start_seconds": 5.0, "end_seconds": 9.0, "text": "Ek semaphore ek counter hai."},
    ],
}


def changed_file(**changes: object) -> dict[str, object]:
    data = copy.deepcopy(VALID_FILE)
    data.update(changes)
    return data


def with_segment(position: int, **changes: object) -> dict[str, object]:
    data = copy.deepcopy(VALID_FILE)
    data["segments"][position].update(changes)
    return data


@pytest.fixture
def lecture_id(connection: psycopg.Connection) -> int:
    return create_lecture(connection, create_course(connection), duration_seconds=151.2)


def test_parse_transcript_file_accepts_a_valid_file_and_trims_text() -> None:
    transcript = parse_transcript_file(copy.deepcopy(VALID_FILE))

    assert transcript.course_code == "CS-OS"
    assert transcript.asr_model == "large-v3"
    assert transcript.segments[0] == TranscriptSegment(0.0, 4.5, "Today we study semaphores.")


def test_parse_transcript_file_accepts_what_the_notebook_writes() -> None:
    contents = transcript_file_contents(
        course_code="CS-OS",
        lecture_number=2,
        asr_model="small",
        audio_duration=60.0,
        segments=[TranscriptSegment(1.0, 2.5, "hello")],
    )

    assert parse_transcript_file(json.loads(json.dumps(contents))).lecture_number == 2


@pytest.mark.parametrize(
    ("data", "message"),
    [
        (["not", "an", "object"], "JSON object"),
        (changed_file(format_version=2), "format_version must be 1"),
        (
            {name: value for name, value in VALID_FILE.items() if name != "asr_model"},
            'missing field "asr_model"',
        ),
        (changed_file(lecture_number="1"), '"lecture_number" has the wrong type'),
        (changed_file(lecture_number=True), '"lecture_number" has the wrong type'),
        (changed_file(lecture_number=0), "lecture_number must be 1 or more"),
        (changed_file(course_code="  "), '"course_code" must not be empty'),
        (changed_file(audio_duration_seconds=0), "must be more than 0"),
        (changed_file(segments=[]), "no segments"),
        (changed_file(segments=["text"]), "segment 0 must be an object"),
        (with_segment(1, start_seconds=-1.0), "segment 1: start_seconds must not be negative"),
        (with_segment(0, end_seconds=-0.5), "segment 0: end_seconds is before start_seconds"),
        (with_segment(1, text=" "), 'segment 1: field "text" must not be empty'),
        (with_segment(1, start_seconds=None), 'segment 1: field "start_seconds" has the wrong'),
        (with_segment(0, start_seconds=6.0, end_seconds=7.0), "segment 1 starts before segment 0"),
        (with_segment(1, end_seconds=160.0), "after the audio ends"),
    ],
)
def test_parse_transcript_file_refuses_files_with_problems(data: object, message: str) -> None:
    with pytest.raises(TranscriptFileError, match=message):
        parse_transcript_file(data)


def test_import_transcript_saves_segments_and_marks_the_lecture_transcribed(
    connection: psycopg.Connection, lecture_id: int
) -> None:
    result = import_transcript(connection, parse_transcript_file(copy.deepcopy(VALID_FILE)))

    assert result.segment_count == 2
    assert saved_segments(connection, lecture_id, "large-v3") == [
        (0, 0.0, 4.5, "Today we study semaphores."),
        (1, 5.0, 9.0, "Ek semaphore ek counter hai."),
    ]
    assert lecture_status(connection, lecture_id) == ("transcribed", "large-v3")


def test_import_transcript_queues_indexing_of_the_lecture(
    connection: psycopg.Connection, lecture_id: int
) -> None:
    import_transcript(connection, parse_transcript_file(copy.deepcopy(VALID_FILE)))

    assert queued_job_kinds(connection, lecture_id) == ["chunk_and_embed"]


def test_import_transcript_replaces_an_earlier_import_of_the_same_model(
    connection: psycopg.Connection, lecture_id: int
) -> None:
    import_transcript(connection, parse_transcript_file(copy.deepcopy(VALID_FILE)))
    shorter = changed_file(segments=VALID_FILE["segments"][:1])

    import_transcript(connection, parse_transcript_file(shorter))

    assert len(saved_segments(connection, lecture_id, "large-v3")) == 1


def test_import_transcript_removes_a_queued_transcribe_job(
    connection: psycopg.Connection, lecture_id: int
) -> None:
    create_job(connection, lecture_id, "transcribe")

    result = import_transcript(connection, parse_transcript_file(copy.deepcopy(VALID_FILE)))

    assert result.removed_queued_jobs == 1
    assert queued_job_kinds(connection, lecture_id) == ["chunk_and_embed"]


def test_import_transcript_refuses_while_the_lecture_is_being_transcribed(
    connection: psycopg.Connection, lecture_id: int
) -> None:
    job_id = create_job(connection, lecture_id, "transcribe")
    connection.execute("UPDATE jobs SET status = 'running', attempts = 1 WHERE id = %s", [job_id])

    with pytest.raises(TranscriptFileError, match="transcribe job is running"):
        import_transcript(connection, parse_transcript_file(copy.deepcopy(VALID_FILE)))

    assert saved_segments(connection, lecture_id, "large-v3") == []


def test_import_transcript_refuses_while_a_chunk_and_embed_job_is_running(
    connection: psycopg.Connection, lecture_id: int
) -> None:
    job_id = create_job(connection, lecture_id, "chunk_and_embed")
    connection.execute("UPDATE jobs SET status = 'running', attempts = 1 WHERE id = %s", [job_id])

    with pytest.raises(TranscriptFileError, match="chunk_and_embed job is running"):
        import_transcript(connection, parse_transcript_file(copy.deepcopy(VALID_FILE)))

    assert saved_segments(connection, lecture_id, "large-v3") == []


def test_import_transcript_refuses_a_transcript_whose_length_does_not_match(
    connection: psycopg.Connection, lecture_id: int
) -> None:
    other_length = changed_file(audio_duration_seconds=3600.0)

    with pytest.raises(TranscriptFileError, match="is it the right lecture"):
        import_transcript(connection, parse_transcript_file(other_length))


def test_import_transcript_refuses_a_lecture_that_was_not_imported(
    connection: psycopg.Connection, lecture_id: int
) -> None:
    with pytest.raises(LectureNotFoundError, match="No lecture 9 in course CS-OS"):
        import_transcript(connection, parse_transcript_file(changed_file(lecture_number=9)))


def test_import_files_reports_each_file_and_counts_failures(
    connection: psycopg.Connection,
    lecture_id: int,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    good_file = tmp_path / "good.json"
    good_file.write_text(json.dumps(VALID_FILE), encoding="utf-8")
    broken_file = tmp_path / "broken.json"
    broken_file.write_text("{not json", encoding="utf-8")

    failures = import_files(connection, [good_file, broken_file, tmp_path / "missing.json"])

    output = capsys.readouterr()
    assert failures == 2
    assert "good.json: imported 2 segments for CS-OS lecture 1 (large-v3); indexing" in output.out
    assert "broken.json: not imported" in output.err
    assert "missing.json: not imported" in output.err


def test_check_duration_matches_allows_one_percent_on_a_long_lecture() -> None:
    long_lecture = parse_transcript_file(
        changed_file(
            audio_duration_seconds=3570.0,
            segments=[{"start_seconds": 0.0, "end_seconds": 1.0, "text": "hello"}],
        )
    )

    check_duration_matches(long_lecture, 3600.0)
    with pytest.raises(TranscriptFileError, match="is it the right lecture"):
        check_duration_matches(long_lecture, 3700.0)
