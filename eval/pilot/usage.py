import argparse
import os
import sys
from datetime import UTC, date, datetime, time, timedelta
from pathlib import Path

import psycopg

from ai_service.settings import SettingsError, read_required_setting
from eval.pilot.usage_metrics import AnsweredQuestion, usage_metrics
from eval.pilot.usage_report import ThumbsDownAnswer, UsageReport, UsageRequest, write_usage_report
from eval.records import git_state

DEFAULT_OUTPUT_FOLDER = Path("eval/results/pilot")

QUESTIONS_SQL = """
SELECT answers.id, answers.created_at, answers.status, answers.status_reason,
       answers.latency_ms, answers.cost_usd, answers.cached_from_answer_id IS NOT NULL,
       answers.user_id, answer_feedback.rating
  FROM answers
  LEFT JOIN answer_feedback
    ON answer_feedback.answer_id = answers.id AND answer_feedback.user_id = answers.user_id
 WHERE answers.course_id = %s AND answers.created_at >= %s AND answers.created_at < %s
 ORDER BY answers.id
"""


class UsageReportError(Exception):
    pass


def day_start(day: date) -> datetime:
    return datetime.combine(day, time.min, tzinfo=UTC)


def course_id_for(connection: psycopg.Connection, course_code: str) -> int:
    row = connection.execute("SELECT id FROM courses WHERE code = %s", [course_code]).fetchone()
    if row is None:
        raise UsageReportError(f"No course has the code {course_code}.")
    return row[0]


def load_questions(connection: psycopg.Connection, request: UsageRequest) -> list[AnsweredQuestion]:
    course_id = course_id_for(connection, request.course_code)
    end = day_start(request.last_day + timedelta(days=1))
    rows = connection.execute(
        QUESTIONS_SQL, [course_id, day_start(request.first_day), end]
    ).fetchall()
    return [AnsweredQuestion(*row) for row in rows]


def load_thumbs_down_answers(
    connection: psycopg.Connection, answer_ids: list[int]
) -> list[ThumbsDownAnswer]:
    rows = connection.execute(
        """SELECT id, created_at, status, question, answer_text
             FROM answers WHERE id = ANY(%s) ORDER BY id""",
        [answer_ids],
    ).fetchall()
    return [ThumbsDownAnswer(*row) for row in rows]


def build_report(connection: psycopg.Connection, request: UsageRequest) -> UsageReport:
    questions = load_questions(connection, request)
    thumbs_down_ids = [question.answer_id for question in questions if question.rating == -1]
    return UsageReport(
        request=request,
        created_at=datetime.now(UTC),
        git=git_state(),
        metrics=usage_metrics(questions),
        thumbs_down=load_thumbs_down_answers(connection, thumbs_down_ids),
    )


def day_argument(text: str) -> date:
    try:
        return date.fromisoformat(text)
    except ValueError as error:
        raise argparse.ArgumentTypeError(f"{text} is not a date like 2026-12-01") from error


def parse_arguments(arguments: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="python -m eval.pilot.usage",
        description="Usage of one course during the pilot: questions, answered and refused "
        "shares, thumbs-up rate, latency and cost. Writes eval/results/pilot/<UTC time>/.",
    )
    parser.add_argument("--course", required=True, help="course code, like CS-OS-2026")
    parser.add_argument("--from", dest="first_day", type=day_argument, required=True)
    parser.add_argument("--to", dest="last_day", type=day_argument, required=True)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT_FOLDER)
    options = parser.parse_args(arguments)
    if options.last_day < options.first_day:
        parser.error("--to must be the same day as --from or later")
    return options


def main(arguments: list[str] | None = None) -> int:
    raw_arguments = sys.argv[1:] if arguments is None else arguments
    options = parse_arguments(raw_arguments)
    request = UsageRequest(
        course_code=options.course,
        first_day=options.first_day,
        last_day=options.last_day,
        output_folder=options.output,
        command=" ".join(["python -m eval.pilot.usage", *raw_arguments]),
    )
    try:
        database_url = read_required_setting(os.environ, "DATABASE_URL")
        with psycopg.connect(database_url, autocommit=True) as connection:
            folder = write_usage_report(build_report(connection, request))
    except (SettingsError, UsageReportError) as error:
        print(error, file=sys.stderr)
        return 1
    print(f"wrote {folder}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
