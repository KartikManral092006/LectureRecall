import argparse
import os
import sys

import psycopg

from ai_service.job_queue import enqueue_job
from ai_service.settings import read_required_setting


class CourseNotFoundError(LookupError):
    pass


def transcribed_lecture_ids(connection: psycopg.Connection, course_code: str) -> list[int]:
    course = connection.execute("SELECT id FROM courses WHERE code = %s", [course_code]).fetchone()
    if course is None:
        raise CourseNotFoundError(f"No course with code {course_code}.")
    rows = connection.execute(
        """SELECT id FROM lectures
            WHERE course_id = %s AND asr_model IS NOT NULL
            ORDER BY number""",
        [course[0]],
    ).fetchall()
    return [row[0] for row in rows]


def queue_indexing(connection: psycopg.Connection, course_code: str) -> int:
    lecture_ids = transcribed_lecture_ids(connection, course_code)
    with connection.transaction():
        for lecture_id in lecture_ids:
            enqueue_job(connection, "chunk_and_embed", lecture_id)
    return len(lecture_ids)


def main(arguments: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m ai_service.index_lectures",
        description="Queue chunk_and_embed jobs for every transcribed lecture of a course.",
    )
    parser.add_argument("--course", required=True, help="course code, for example CS-OS-2026")
    options = parser.parse_args(arguments)
    course_code = options.course.strip().upper()
    database_url = read_required_setting(os.environ, "DATABASE_URL")
    with psycopg.connect(database_url, autocommit=True) as connection:
        try:
            count = queue_indexing(connection, course_code)
        except CourseNotFoundError as error:
            print(error, file=sys.stderr)
            return 1
    print(f"Queued indexing for {count} transcribed lectures of {course_code}.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
