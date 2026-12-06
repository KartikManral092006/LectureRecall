import argparse
import os
import sys
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path

import psycopg

from ai_service.search_text import comparable_text
from ai_service.settings import SettingsError, read_required_setting
from eval.retrieval.database import CourseLectures, load_lecture_catalog
from eval.retrieval.language import LANGUAGES, detect_language
from eval.retrieval.questions import (
    AnswerRange,
    Question,
    QuestionSet,
    RetrievalDataError,
    read_question_set,
)

DEFAULT_QUESTIONS_FOLDER = Path("eval/data/questions")


@dataclass(frozen=True)
class ValidatedQuestions:
    dev: QuestionSet
    test: QuestionSet
    catalog: dict[str, CourseLectures]

    def question_set_named(self, name: str) -> QuestionSet:
        if name == "dev":
            return self.dev
        if name == "test":
            return self.test
        raise ValueError(f"Unknown question set {name!r}: use 'dev' or 'test'.")


def question_place(question_set: QuestionSet, question: Question) -> str:
    return f"{question_set.path.name} line {question.line_number} ({question.question_id})"


def range_problem(place: str, answer_range: AnswerRange, course: CourseLectures) -> str | None:
    lecture = course.lectures.get(answer_range.lecture_number)
    if lecture is None:
        return f"{place}: course {course.code} has no lecture {answer_range.lecture_number}"
    if answer_range.end_seconds > lecture.duration_seconds:
        return (
            f"{place}: lecture {lecture.number} is {lecture.duration_seconds:g} s long, but the "
            f"range ends at {answer_range.end_seconds:g} s"
        )
    return None


def catalog_problems(question_set: QuestionSet, catalog: dict[str, CourseLectures]) -> list[str]:
    problems: list[str] = []
    for question in question_set.questions:
        place = question_place(question_set, question)
        course = catalog.get(question.course_code)
        if course is None:
            problems.append(f"{place}: no course with code {question.course_code}")
            continue
        for answer_range in question.ranges:
            problem = range_problem(place, answer_range, course)
            if problem is not None:
                problems.append(problem)
    return problems


def shared_question_problems(dev: QuestionSet, test: QuestionSet) -> list[str]:
    test_ids = {question.question_id for question in test.questions}
    test_by_text = {comparable_text(question.text): question for question in test.questions}
    problems: list[str] = []
    for question in dev.questions:
        if question.question_id in test_ids:
            problems.append(
                f"{question.question_id} is in both {dev.path.name} and {test.path.name}"
            )
        same_question = test_by_text.get(comparable_text(question.text))
        if same_question is not None:
            problems.append(
                f"{dev.path.name} {question.question_id} and {test.path.name} "
                f"{same_question.question_id} are the same question"
            )
    return problems


def course_codes(question_sets: Iterable[QuestionSet]) -> set[str]:
    return {
        question.course_code
        for question_set in question_sets
        for question in question_set.questions
    }


def validate_question_sets(connection: psycopg.Connection, folder: Path) -> ValidatedQuestions:
    dev, dev_problems = read_question_set(folder / "dev.csv", "dev")
    test, test_problems = read_question_set(folder / "test.csv", "test")
    catalog = load_lecture_catalog(connection, course_codes([dev, test]))
    problems = [
        *dev_problems,
        *test_problems,
        *catalog_problems(dev, catalog),
        *catalog_problems(test, catalog),
        *shared_question_problems(dev, test),
    ]
    if problems:
        raise RetrievalDataError(problems)
    return ValidatedQuestions(dev, test, catalog)


def language_counts(questions: Iterable[Question]) -> dict[str, int]:
    languages = [detect_language(question.text) for question in questions]
    return {language: languages.count(language) for language in LANGUAGES}


def describe_question_set(question_set: QuestionSet) -> str:
    answerable = [question for question in question_set.questions if question.answerable]
    counts = language_counts(answerable)
    languages = ", ".join(f"{language} {count}" for language, count in counts.items())
    not_covered = len(question_set.questions) - len(answerable)
    return (
        f"{question_set.path.name}: {len(question_set.questions)} questions, "
        f"{len(answerable)} answerable ({languages}), {not_covered} not covered"
    )


def question_languages(question_set: QuestionSet) -> list[str]:
    return [
        f"{question_set.name} {question.question_id} {detect_language(question.text)}: "
        f"{question.text}"
        for question in question_set.questions
    ]


def print_problems(problems: list[str]) -> None:
    print(f"{len(problems)} problems:", file=sys.stderr)
    for problem in problems:
        print(f"- {problem}", file=sys.stderr)


def parse_arguments(arguments: list[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="python -m eval.retrieval.validate",
        description="Check dev.csv and test.csv: format, lectures, time ranges, and that no "
        "question is in both.",
    )
    parser.add_argument("--questions", type=Path, default=DEFAULT_QUESTIONS_FOLDER)
    parser.add_argument(
        "--languages", action="store_true", help="also list the detected language of every question"
    )
    return parser.parse_args(arguments)


def main(arguments: list[str] | None = None) -> int:
    options = parse_arguments(arguments)
    try:
        database_url = read_required_setting(os.environ, "DATABASE_URL")
    except SettingsError as error:
        print(error, file=sys.stderr)
        return 1
    with psycopg.connect(database_url, autocommit=True) as connection:
        try:
            validated = validate_question_sets(connection, options.questions)
        except RetrievalDataError as error:
            print_problems(error.problems)
            return 1
    for question_set in (validated.dev, validated.test):
        print(describe_question_set(question_set))
        if options.languages:
            print("\n".join(question_languages(question_set)))
    print("No problems found.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
