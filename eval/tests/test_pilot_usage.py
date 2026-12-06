import json
from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path

import psycopg
import pytest

from ai_service.tests.fakes import create_course, create_user
from eval.pilot.usage import UsageReportError, build_report, parse_arguments
from eval.pilot.usage_metrics import (
    AnsweredQuestion,
    cost_per_question,
    status_share,
    thumbs_up_rate,
    usage_metrics,
)
from eval.pilot.usage_report import UsageRequest, write_usage_report


def asked(
    answer_id: int,
    status: str = "answered",
    *,
    day: int = 1,
    latency_ms: int = 1000,
    cost: str = "0.0002",
    asked_by: int | None = 1,
    rating: int | None = None,
    reason: str | None = None,
) -> AnsweredQuestion:
    created_at = datetime(2026, 12, day, 10, tzinfo=UTC)
    return AnsweredQuestion(
        answer_id, created_at, status, reason, latency_ms, Decimal(cost), False, asked_by, rating
    )


def test_usage_metrics_count_statuses_people_ratings_latency_and_cost() -> None:
    questions = [
        asked(1, rating=1, asked_by=1),
        asked(2, rating=-1, asked_by=2, day=2, latency_ms=3000),
        asked(3, "not_covered", reason="below_refusal_threshold", cost="0", asked_by=2, day=2),
        asked(4, "search_only", reason="user_daily_limit", cost="0", asked_by=None, day=3),
    ]

    metrics = usage_metrics(questions)

    assert metrics.questions == 4
    assert metrics.people_asking == 2
    assert metrics.status_counts == {"answered": 2, "not_covered": 1, "search_only": 1}
    assert metrics.status_reason_counts == {"below_refusal_threshold": 1, "user_daily_limit": 1}
    assert status_share(metrics, "answered") == 0.5
    assert thumbs_up_rate(metrics) == 0.5
    assert metrics.mean_latency_ms == 1500
    assert cost_per_question(metrics) == Decimal("0.000100")
    assert metrics.questions_per_day == {"2026-12-01": 1, "2026-12-02": 2, "2026-12-03": 1}


def test_usage_metrics_report_no_rates_when_there_are_no_questions() -> None:
    metrics = usage_metrics([])

    assert metrics.questions == 0
    assert status_share(metrics, "answered") is None
    assert thumbs_up_rate(metrics) is None
    assert metrics.mean_latency_ms is None
    assert cost_per_question(metrics) is None


def insert_answer(
    connection: psycopg.Connection,
    course_id: int,
    user_id: int,
    created_at: datetime,
    status: str = "answered",
) -> int:
    answered = status == "answered"
    return connection.execute(
        """INSERT INTO answers (course_id, user_id, question, question_normalized, status,
                                status_reason, answer_text, retrieval_config, latency_ms,
                                cost_usd, index_version, created_at)
           VALUES (%s, %s, 'semaphore kya hai', 'semaphore kya hai', %s, %s, %s,
                   '45s_overlap5s/hybrid_rerank', 1200, %s, 1, %s)
           RETURNING id""",
        [
            course_id,
            user_id,
            status,
            None if answered else "below_refusal_threshold",
            "A semaphore is a counter [1]." if answered else None,
            Decimal("0.0003") if answered else Decimal(0),
            created_at,
        ],
    ).fetchone()[0]


def rate(connection: psycopg.Connection, answer_id: int, user_id: int, rating: int) -> None:
    connection.execute(
        "INSERT INTO answer_feedback (answer_id, user_id, rating) VALUES (%s, %s, %s)",
        [answer_id, user_id, rating],
    )


def request_for(tmp_path: Path, course_code: str = "CS-OS") -> UsageRequest:
    return UsageRequest(course_code, date(2026, 12, 1), date(2026, 12, 7), tmp_path, "test")


def test_usage_report_counts_one_course_inside_the_date_range_without_names_or_emails(
    connection: psycopg.Connection, tmp_path: Path
) -> None:
    course_id = create_course(connection, "CS-OS")
    other_course_id = create_course(connection, "CS-DB")
    student_id = create_user(connection, "student@example.com")
    inside = insert_answer(connection, course_id, student_id, datetime(2026, 12, 7, 23, tzinfo=UTC))
    refused = insert_answer(
        connection, course_id, student_id, datetime(2026, 12, 1, 0, tzinfo=UTC), "not_covered"
    )
    insert_answer(connection, course_id, student_id, datetime(2026, 12, 8, 0, tzinfo=UTC))
    insert_answer(connection, other_course_id, student_id, datetime(2026, 12, 3, tzinfo=UTC))
    rate(connection, inside, student_id, -1)

    folder = write_usage_report(build_report(connection, request_for(tmp_path)))

    results_text = (folder / "results.json").read_text(encoding="utf-8")
    results = json.loads(results_text)
    assert results["metrics"]["questions"] == 2
    assert results["metrics"]["status_counts"]["not_covered"] == 1
    assert results["thumbs_down_answer_ids"] == [inside]
    assert refused not in results["thumbs_down_answer_ids"]
    assert "student@example.com" not in results_text
    assert "user_id" not in results_text
    assert "semaphore kya hai" not in results_text
    assert "semaphore kya hai" in (folder / "traces" / "thumbs-down.md").read_text()
    assert "| questions asked | 2 |" in (folder / "summary.md").read_text()


def test_usage_report_refuses_an_unknown_course(
    connection: psycopg.Connection, tmp_path: Path
) -> None:
    with pytest.raises(UsageReportError, match="No course has the code CS-XX"):
        build_report(connection, request_for(tmp_path, "CS-XX"))


def test_usage_arguments_refuse_a_last_day_before_the_first_day() -> None:
    with pytest.raises(SystemExit):
        parse_arguments(["--course", "CS-OS", "--from", "2026-12-07", "--to", "2026-12-01"])
