from pathlib import Path

import psycopg
import pytest

from ai_service.tests.fakes import create_course, create_lecture
from eval.retrieval.database import CatalogLecture, CourseLectures
from eval.retrieval.questions import (
    AnswerRange,
    RetrievalDataError,
    parse_seconds,
    read_question_set,
)
from eval.retrieval.validate import (
    ValidatedQuestions,
    catalog_problems,
    shared_question_problems,
    validate_question_sets,
)

HEADER = "question_id,question,course,lecture,start_seconds,end_seconds"
CATALOG = {
    "CS-OS": CourseLectures(
        course_id=1,
        code="CS-OS",
        index_version=0,
        lectures={
            1: CatalogLecture(1, 600.0, "small"),
            2: CatalogLecture(2, 300.0, None),
        },
    )
}


def write_csv(path: Path, lines: list[str]) -> Path:
    path.write_text("\n".join([HEADER, *lines]) + "\n", encoding="utf-8")
    return path


def problems_of(path: Path) -> list[str]:
    return read_question_set(path, "dev")[1]


@pytest.mark.parametrize(
    ("text", "seconds"),
    [("872", 872.0), ("872.5", 872.5), ("14:32", 872.0), ("1:02:03", 3723.0), (" 0 ", 0.0)],
)
def test_parse_seconds_reads_seconds_or_clock_times(text: str, seconds: float) -> None:
    assert parse_seconds(text) == seconds


@pytest.mark.parametrize("text", ["", "abc", "-5", "1.5:30", "1:2:3:4", "14:", "14:32 s"])
def test_parse_seconds_refuses_text_that_is_not_a_time(text: str) -> None:
    with pytest.raises(ValueError, match="is not a time"):
        parse_seconds(text)


@pytest.mark.parametrize("text", ["14:75", "1:75:00"])
def test_parse_seconds_refuses_sixty_or_more_after_a_colon(text: str) -> None:
    with pytest.raises(ValueError, match="60 or more"):
        parse_seconds(text)


def test_read_question_set_joins_the_rows_of_a_question_with_several_correct_ranges(
    tmp_path: Path,
) -> None:
    path = write_csv(
        tmp_path / "dev.csv",
        [
            "q1,semaphore kya hai,cs-os,1,14:32,15:10",
            "q1,semaphore kya hai,cs-os,2,40,95.5",
            "q2,What is a quantum computer?,CS-OS,not_covered,,",
        ],
    )

    question_set, problems = read_question_set(path, "dev")

    assert problems == []
    first, second = question_set.questions
    assert (first.question_id, first.course_code, first.line_number) == ("q1", "CS-OS", 2)
    assert first.ranges == (AnswerRange(1, 872.0, 910.0), AnswerRange(2, 40.0, 95.5))
    assert first.answerable
    assert second.ranges == ()
    assert not second.answerable


def test_read_question_set_accepts_a_byte_order_mark_and_blank_lines(tmp_path: Path) -> None:
    path = tmp_path / "dev.csv"
    path.write_text("﻿" + HEADER + "\n\nq1,semaphore,CS-OS,1,0,30\n,,,,,\n", encoding="utf-8")

    question_set, problems = read_question_set(path, "dev")

    assert problems == []
    assert len(question_set.questions) == 1


def test_read_question_set_refuses_a_file_with_other_columns(tmp_path: Path) -> None:
    path = tmp_path / "dev.csv"
    path.write_text("id,question,lecture\nq1,semaphore,1\n", encoding="utf-8")

    assert problems_of(path) == [f"dev.csv: the first line must be {HEADER}"]


def test_read_question_set_reports_every_problem_with_its_line(tmp_path: Path) -> None:
    path = write_csv(
        tmp_path / "dev.csv",
        [
            "q1,semaphore,CS-OS,1,1:00,0:30",
            "q2,mutex,CS-OS,0,10,20",
            "q3,paging,CS-OS,1,ten,20",
            "q4,,CS-OS,1,10,20",
            "q5,deadlock,CS-OS,not_covered,10,20",
            "q6,thrashing,CS-OS,1,10",
            ",TLB,CS-OS,1,10,20",
            "q8,?!,CS-OS,1,10,20",
            "q9,fork,,1,10,20",
        ],
    )

    problems = problems_of(path)

    assert problems == [
        "dev.csv line 7: expected 6 columns, found 5",
        "dev.csv line 8: question_id is empty",
        "dev.csv line 2: start_seconds must be before end_seconds",
        "dev.csv line 3: lecture must be a lecture number or not_covered",
        "dev.csv line 4: 'ten' is not a time: write seconds (872 or 872.5), minutes:seconds "
        "(14:32) or hours:minutes:seconds (1:02:03)",
        "dev.csv line 5: the question is empty",
        "dev.csv line 6: not_covered has no times",
        "dev.csv line 9: the question has no Latin or Devanagari letters",
        "dev.csv line 10: course is empty",
    ]


def test_read_question_set_refuses_one_id_with_two_different_questions(tmp_path: Path) -> None:
    path = write_csv(
        tmp_path / "dev.csv",
        ["q1,semaphore kya hai,CS-OS,1,0,30", "q1,mutex kya hai,CS-OS,1,40,60"],
    )

    assert problems_of(path) == [
        "dev.csv line 3: q1 has a different question or course than on line 2"
    ]


def test_read_question_set_refuses_a_not_covered_question_with_correct_ranges(
    tmp_path: Path,
) -> None:
    path = write_csv(
        tmp_path / "dev.csv",
        ["q1,semaphore kya hai,CS-OS,not_covered,,", "q1,semaphore kya hai,CS-OS,1,0,30"],
    )

    assert problems_of(path) == ["dev.csv line 2: a not_covered question has one row"]


def test_read_question_set_refuses_the_same_question_under_two_ids(tmp_path: Path) -> None:
    path = write_csv(
        tmp_path / "dev.csv",
        ["q1,Semaphore kya hai?,CS-OS,1,0,30", "q2,semaphore  KYA hai,CS-OS,1,0,30"],
    )

    assert problems_of(path) == ["dev.csv line 3: q2 is the same question as q1 (line 2)"]


def test_read_question_set_refuses_a_question_longer_than_the_search_box_allows(
    tmp_path: Path,
) -> None:
    path = write_csv(tmp_path / "dev.csv", [f"q1,{'semaphore ' * 60},CS-OS,1,0,30"])

    assert problems_of(path) == ["dev.csv line 2: the question is longer than 500 characters"]


def test_read_question_set_reports_a_missing_or_empty_file(tmp_path: Path) -> None:
    empty = write_csv(tmp_path / "dev.csv", [])

    assert problems_of(tmp_path / "missing.csv") == [f"{tmp_path / 'missing.csv'} does not exist"]
    assert problems_of(empty) == ["dev.csv has no questions"]


def test_catalog_problems_reports_unknown_courses_and_lectures_and_ranges_past_the_end(
    tmp_path: Path,
) -> None:
    path = write_csv(
        tmp_path / "dev.csv",
        [
            "q1,semaphore,CS-DB,1,0,30",
            "q2,mutex,CS-OS,3,0,30",
            "q3,paging,CS-OS,2,250,301",
            "q4,TLB,CS-OS,1,0,600",
            "q5,quantum,CS-OS,not_covered,,",
        ],
    )
    question_set, _ = read_question_set(path, "dev")

    assert catalog_problems(question_set, CATALOG) == [
        "dev.csv line 2 (q1): no course with code CS-DB",
        "dev.csv line 3 (q2): course CS-OS has no lecture 3",
        "dev.csv line 4 (q3): lecture 2 is 300 s long, but the range ends at 301 s",
    ]


def test_shared_question_problems_finds_a_question_id_or_text_in_both_sets(
    tmp_path: Path,
) -> None:
    dev_path = write_csv(
        tmp_path / "dev.csv",
        ["q1,semaphore kya hai,CS-OS,1,0,30", "q2,What is paging?,CS-OS,1,0,30"],
    )
    test_path = write_csv(
        tmp_path / "test.csv",
        ["q1,mutex kya hai,CS-OS,1,0,30", "t7,what is PAGING,CS-OS,1,40,60"],
    )
    dev, _ = read_question_set(dev_path, "dev")
    test, _ = read_question_set(test_path, "test")

    assert shared_question_problems(dev, test) == [
        "q1 is in both dev.csv and test.csv",
        "dev.csv q2 and test.csv t7 are the same question",
    ]


def test_validate_question_sets_checks_both_files_against_the_database(
    connection: psycopg.Connection, tmp_path: Path
) -> None:
    course_id = create_course(connection, "CS-OS")
    create_lecture(connection, course_id, number=1, duration_seconds=600.0)
    write_csv(tmp_path / "dev.csv", ["q1,semaphore kya hai,CS-OS,1,0,30"])
    write_csv(tmp_path / "test.csv", ["t1,mutex kya hai,CS-OS,1,40,60"])

    validated = validate_question_sets(connection, tmp_path)

    assert [question.question_id for question in validated.dev.questions] == ["q1"]
    assert [question.question_id for question in validated.test.questions] == ["t1"]
    assert validated.catalog["CS-OS"].course_id == course_id


def test_validate_question_sets_reports_the_problems_of_both_files_together(
    connection: psycopg.Connection, tmp_path: Path
) -> None:
    create_lecture(connection, create_course(connection, "CS-OS"), number=1)
    write_csv(tmp_path / "dev.csv", ["q1,semaphore kya hai,CS-OS,2,0,30"])
    write_csv(tmp_path / "test.csv", ["q1,mutex kya hai,CS-OS,1,0,30"])

    with pytest.raises(RetrievalDataError) as raised:
        validate_question_sets(connection, tmp_path)

    assert raised.value.problems == [
        "dev.csv line 2 (q1): course CS-OS has no lecture 2",
        "q1 is in both dev.csv and test.csv",
    ]


def test_transcript_models_counts_models_and_skips_lectures_without_a_transcript() -> None:
    assert CATALOG["CS-OS"].transcript_models == {"small": 1}


def test_question_set_named_returns_dev_or_test_and_refuses_any_other_name(tmp_path: Path) -> None:
    dev = read_question_set(write_csv(tmp_path / "dev.csv", ["q1,a,CS-OS,1,0,30"]), "dev")[0]
    test = read_question_set(write_csv(tmp_path / "test.csv", ["t1,b,CS-OS,1,0,30"]), "test")[0]
    validated = ValidatedQuestions(dev=dev, test=test, catalog=CATALOG)

    assert validated.question_set_named("dev") is dev
    assert validated.question_set_named("test") is test
    with pytest.raises(ValueError, match="Unknown question set 'Dev'"):
        validated.question_set_named("Dev")
