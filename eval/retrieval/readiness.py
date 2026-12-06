from collections.abc import Sequence

import psycopg

from ai_service.chunking import ChunkConfig
from eval.retrieval.database import CourseLectures, lectures_missing_chunks
from eval.retrieval.questions import Question


def joined_numbers(numbers: Sequence[int]) -> str:
    return ", ".join(str(number) for number in numbers)


def missing_chunk_problems(
    connection: psycopg.Connection,
    course: CourseLectures,
    chunk_configs: Sequence[ChunkConfig],
    embedding_model: str,
) -> list[str]:
    problems: list[str] = []
    for config in chunk_configs:
        missing = lectures_missing_chunks(
            connection, course.course_id, config.name, embedding_model
        )
        if missing:
            problems.append(
                f"{course.code} lectures {joined_numbers(missing)} have no {config.name} chunks "
                f"embedded with {embedding_model}. Build them with: python -m "
                f"eval.retrieval.build_chunks --course {course.code} --chunk-configs {config.name}"
            )
    return problems


def untranscribed_answer_problems(
    questions: Sequence[Question], catalog: dict[str, CourseLectures]
) -> list[str]:
    problems: list[str] = []
    for question in questions:
        course = catalog[question.course_code]
        for answer_range in question.ranges:
            if course.lectures[answer_range.lecture_number].asr_model is None:
                problems.append(
                    f"{question.question_id}: lecture {answer_range.lecture_number} of "
                    f"{course.code} has no transcript, so search cannot find this answer"
                )
    return problems


def readiness_problems(
    connection: psycopg.Connection,
    questions: Sequence[Question],
    catalog: dict[str, CourseLectures],
    chunk_configs: Sequence[ChunkConfig],
    embedding_model: str,
) -> list[str]:
    course_codes = sorted({question.course_code for question in questions})
    problems: list[str] = []
    for code in course_codes:
        course = catalog[code]
        if not course.transcribed_numbers:
            problems.append(f"{code} has no transcribed lectures")
            continue
        problems += missing_chunk_problems(connection, course, chunk_configs, embedding_model)
    return problems + untranscribed_answer_problems(questions, catalog)
