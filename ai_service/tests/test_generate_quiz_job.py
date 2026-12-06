import json
from pathlib import Path

import psycopg
import pytest

from ai_service.generate_quiz_job import (
    MAX_QUIZ_CALLS,
    QUIZ_EXCERPTS_PER_CALL,
    QuizGenerationError,
    excerpts_for_call,
    run_generate_quiz,
)
from ai_service.job_queue import Job, claim_next_job
from ai_service.search import ChunkDetails
from ai_service.tests.fakes import (
    FakeEmbedder,
    FakeLLMClient,
    create_course,
    create_job,
    create_lecture,
    job_row,
    lecture_status,
    make_context,
    save_lecture_chunks,
)
from ai_service.worker import run_job

GENERATE_QUIZ = ("generate_quiz",)


def indexed_lecture(connection: psycopg.Connection, chunk_count: int = 4) -> int:
    lecture_id = create_lecture(connection, create_course(connection), duration_seconds=900.0)
    texts = [f"Topic {index} is explained here." for index in range(chunk_count)]
    save_lecture_chunks(connection, lecture_id, texts, FakeEmbedder())
    connection.execute("UPDATE lectures SET status = 'indexed' WHERE id = %s", [lecture_id])
    return lecture_id


def claim_quiz_job(connection: psycopg.Connection, lecture_id: int) -> Job:
    create_job(connection, lecture_id, "generate_quiz")
    return claim_next_job(connection, GENERATE_QUIZ)


def quiz_question(number: int, excerpt: int = 1, correct_count: int = 1) -> dict[str, object]:
    return {
        "excerpt": excerpt,
        "question": f"Question {number} about the topic?",
        "options": [
            {"text": f"Option {index}", "correct": index < correct_count} for index in range(4)
        ],
        "explanation": f"Excerpt {excerpt} says so.",
    }


def quiz_reply(*questions: dict[str, object]) -> str:
    return json.dumps({"questions": list(questions)})


def quiz_rows(connection: psycopg.Connection, lecture_id: int) -> list[tuple[object, ...]]:
    return connection.execute(
        """SELECT position, question, options, correct_option, start_seconds, status
             FROM quiz_questions WHERE lecture_id = %s ORDER BY position""",
        [lecture_id],
    ).fetchall()


def test_generate_quiz_saves_valid_questions_as_drafts_in_lecture_order(
    connection: psycopg.Connection, tmp_path: Path
) -> None:
    lecture_id = indexed_lecture(connection)
    job = claim_quiz_job(connection, lecture_id)
    reply = quiz_reply(
        quiz_question(1, excerpt=3),
        quiz_question(2, excerpt=1),
        quiz_question(3, excerpt=2, correct_count=2),
        quiz_question(4, excerpt=4),
        quiz_question(5, excerpt=2),
        quiz_question(6, excerpt=1),
    )
    llm = FakeLLMClient([reply])

    run_generate_quiz(make_context(connection, tmp_path, llm=llm), job)

    rows = quiz_rows(connection, lecture_id)
    assert [row[1] for row in rows] == [
        "Question 2 about the topic?",
        "Question 6 about the topic?",
        "Question 5 about the topic?",
        "Question 1 about the topic?",
        "Question 4 about the topic?",
    ]
    assert [row[0] for row in rows] == [0, 1, 2, 3, 4]
    assert [row[4] for row in rows] == [0.0, 0.0, 40.0, 80.0, 120.0]
    assert rows[0][2] == ["Option 0", "Option 1", "Option 2", "Option 3"]
    assert {row[3] for row in rows} == {0}
    assert {row[5] for row in rows} == {"draft"}
    assert job_row(connection, job.id)["status"] == "done"
    assert len(llm.prompts) == 1


def test_generate_quiz_asks_again_until_it_has_enough_valid_questions(
    connection: psycopg.Connection, tmp_path: Path
) -> None:
    lecture_id = indexed_lecture(connection)
    job = claim_quiz_job(connection, lecture_id)
    llm = FakeLLMClient(
        [
            quiz_reply(quiz_question(1), quiz_question(2, correct_count=0)),
            "not json at all",
            quiz_reply(*[quiz_question(number) for number in range(2, 6)]),
        ]
    )

    run_generate_quiz(make_context(connection, tmp_path, llm=llm), job)

    assert len(llm.prompts) == MAX_QUIZ_CALLS
    assert len(quiz_rows(connection, lecture_id)) == 5


def test_generate_quiz_keeps_at_most_ten_questions(
    connection: psycopg.Connection, tmp_path: Path
) -> None:
    lecture_id = indexed_lecture(connection)
    job = claim_quiz_job(connection, lecture_id)
    reply = quiz_reply(*[quiz_question(number) for number in range(12)])

    run_generate_quiz(make_context(connection, tmp_path, llm=FakeLLMClient([reply])), job)

    questions = [row[1] for row in quiz_rows(connection, lecture_id)]
    assert len(questions) == 10
    assert "Question 10 about the topic?" not in questions


def test_generate_quiz_fails_and_saves_nothing_with_fewer_than_five_valid_questions(
    connection: psycopg.Connection, tmp_path: Path
) -> None:
    lecture_id = indexed_lecture(connection)
    job = claim_quiz_job(connection, lecture_id)
    llm = FakeLLMClient(
        [
            quiz_reply(quiz_question(1), quiz_question(2, excerpt=9)),
            quiz_reply(quiz_question(1)),
            "{}",
        ]
    )

    with pytest.raises(QuizGenerationError, match="Only 1 valid quiz questions") as error:
        run_generate_quiz(make_context(connection, tmp_path, llm=llm), job)

    assert "cited excerpt does not exist: 1" in str(error.value)
    assert "same question as an earlier one: 1" in str(error.value)
    assert "unreadable reply: 1" in str(error.value)
    assert quiz_rows(connection, lecture_id) == []


def test_a_failed_quiz_job_never_marks_the_lecture_failed(
    connection: psycopg.Connection, database_url: str, tmp_path: Path
) -> None:
    lecture_id = indexed_lecture(connection)
    job_id = create_job(connection, lecture_id, "generate_quiz")
    connection.execute("UPDATE jobs SET attempts = 2 WHERE id = %s", [job_id])
    last_attempt = claim_next_job(connection, GENERATE_QUIZ)
    llm = FakeLLMClient(["{}", "{}", "{}"])

    run_job(make_context(connection, tmp_path, llm=llm, database_url=database_url), last_attempt)

    row = job_row(connection, job_id)
    assert row["status"] == "failed"
    assert "QuizGenerationError" in row["last_error"]
    assert lecture_status(connection, lecture_id)[0] == "indexed"


def test_generate_quiz_replaces_old_drafts_but_keeps_approved_questions(
    connection: psycopg.Connection, tmp_path: Path
) -> None:
    lecture_id = indexed_lecture(connection)
    first_reply = quiz_reply(*[quiz_question(number) for number in range(5)])
    first_job = claim_quiz_job(connection, lecture_id)
    run_generate_quiz(
        make_context(connection, tmp_path, llm=FakeLLMClient([first_reply])), first_job
    )
    connection.execute(
        "UPDATE quiz_questions SET status = 'approved' WHERE lecture_id = %s AND position = 0",
        [lecture_id],
    )

    second_reply = quiz_reply(*[quiz_question(number) for number in range(10, 15)])
    second_job = claim_quiz_job(connection, lecture_id)
    run_generate_quiz(
        make_context(connection, tmp_path, llm=FakeLLMClient([second_reply])), second_job
    )

    rows = quiz_rows(connection, lecture_id)
    assert [(row[1], row[5]) for row in rows[:2]] == [
        ("Question 0 about the topic?", "approved"),
        ("Question 10 about the topic?", "draft"),
    ]
    assert len(rows) == 6


def lecture_chunk(index: int) -> ChunkDetails:
    return ChunkDetails(index, 1, 1, "Lecture", index * 40.0, index * 40.0 + 45.0, "text")


def test_excerpts_for_call_spreads_across_the_lecture_and_shifts_on_each_call() -> None:
    chunks = [lecture_chunk(index) for index in range(30)]

    calls = [excerpts_for_call(chunks, call_number) for call_number in range(MAX_QUIZ_CALLS)]

    assert [[chunk.chunk_id for chunk in call] for call in calls] == [
        list(range(0, 30, 3)),
        list(range(1, 30, 3)),
        list(range(2, 30, 3)),
    ]
    assert all(len(call) == QUIZ_EXCERPTS_PER_CALL for call in calls)


def test_excerpts_for_call_gives_every_chunk_of_a_short_lecture() -> None:
    chunks = [lecture_chunk(index) for index in range(4)]

    assert excerpts_for_call(chunks, 2) == chunks
