import psycopg
import pytest

from ai_service.index_lectures import CourseNotFoundError, queue_indexing
from ai_service.lectures import mark_lecture_transcribed
from ai_service.tests.fakes import create_course, create_lecture, queued_job_kinds


def test_queue_indexing_queues_a_job_for_each_transcribed_lecture_only(
    connection: psycopg.Connection,
) -> None:
    course_id = create_course(connection)
    transcribed = create_lecture(connection, course_id, number=1)
    mark_lecture_transcribed(connection, transcribed, "small")
    not_transcribed = create_lecture(connection, course_id, number=2)

    count = queue_indexing(connection, "CS-OS")

    assert count == 1
    assert queued_job_kinds(connection, transcribed) == ["chunk_and_embed"]
    assert queued_job_kinds(connection, not_transcribed) == []


def test_queue_indexing_does_not_queue_a_second_job_for_the_same_lecture(
    connection: psycopg.Connection,
) -> None:
    lecture_id = create_lecture(connection, create_course(connection))
    mark_lecture_transcribed(connection, lecture_id, "small")

    queue_indexing(connection, "CS-OS")
    queue_indexing(connection, "CS-OS")

    assert queued_job_kinds(connection, lecture_id) == ["chunk_and_embed"]


def test_queue_indexing_refuses_an_unknown_course(connection: psycopg.Connection) -> None:
    with pytest.raises(CourseNotFoundError, match="CS-NONE"):
        queue_indexing(connection, "CS-NONE")
