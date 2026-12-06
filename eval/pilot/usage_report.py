from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
from typing import Any

from eval.formatting import code_version_line, percent
from eval.pilot.usage_metrics import (
    ANSWERED_RULE,
    COST_RULE,
    DATE_RULE,
    LATENCY_RULE,
    QUESTION_RULE,
    THUMBS_UP_RULE,
    UsageMetrics,
    cost_per_question,
    status_share,
    thumbs_up_rate,
)
from eval.records import FOLDER_TIME_FORMAT, write_json

DEFINITIONS = [QUESTION_RULE, ANSWERED_RULE, THUMBS_UP_RULE, LATENCY_RULE, COST_RULE, DATE_RULE]


@dataclass(frozen=True)
class UsageRequest:
    course_code: str
    first_day: date
    last_day: date
    output_folder: Path
    command: str


@dataclass(frozen=True)
class ThumbsDownAnswer:
    answer_id: int
    created_at: datetime
    status: str
    question: str
    answer_text: str | None


@dataclass(frozen=True)
class UsageReport:
    request: UsageRequest
    created_at: datetime
    git: dict[str, Any]
    metrics: UsageMetrics
    thumbs_down: list[ThumbsDownAnswer]


def optional_round(value: float | None, digits: int) -> float | None:
    return None if value is None else round(value, digits)


def optional_text(value: object | None) -> str | None:
    return None if value is None else str(value)


def metrics_document(metrics: UsageMetrics) -> dict[str, Any]:
    return {
        "questions": metrics.questions,
        "people_asking": metrics.people_asking,
        "status_counts": metrics.status_counts,
        "shares": {
            "answered": optional_round(status_share(metrics, "answered"), 4),
            "refused": optional_round(status_share(metrics, "not_covered"), 4),
            "search_only": optional_round(status_share(metrics, "search_only"), 4),
        },
        "status_reason_counts": metrics.status_reason_counts,
        "cached_answers": metrics.cached_answers,
        "rated_answers": metrics.rated_answers,
        "thumbs_up": metrics.thumbs_up,
        "thumbs_down": metrics.thumbs_down,
        "thumbs_up_rate": optional_round(thumbs_up_rate(metrics), 4),
        "mean_latency_ms": optional_round(metrics.mean_latency_ms, 1),
        "total_cost_usd": str(metrics.total_cost_usd),
        "cost_per_question_usd": optional_text(cost_per_question(metrics)),
        "questions_per_day": metrics.questions_per_day,
    }


def results_document(report: UsageReport) -> dict[str, Any]:
    request = report.request
    return {
        "kind": "pilot_usage",
        "created_at": report.created_at.isoformat(),
        "command": request.command,
        "git": report.git,
        "course": request.course_code,
        "first_day": request.first_day.isoformat(),
        "last_day": request.last_day.isoformat(),
        "metrics": metrics_document(report.metrics),
        "thumbs_down_answer_ids": [answer.answer_id for answer in report.thumbs_down],
        "definitions": DEFINITIONS,
        "privacy": "No names, emails or user ids. Question and answer text is only in traces/.",
    }


def count_and_share(count: int, share: float | None) -> str:
    return f"{count} ({percent(share)})"


def metric_rows(metrics: UsageMetrics) -> list[str]:
    latency = metrics.mean_latency_ms
    cost = cost_per_question(metrics)
    counts = metrics.status_counts
    return [
        "| measure | value |",
        "|---|---|",
        f"| questions asked | {metrics.questions} |",
        f"| people who asked at least one question | {metrics.people_asking} |",
        f"| answered | {count_and_share(counts['answered'], status_share(metrics, 'answered'))} |",
        f"| refused (not covered) | "
        f"{count_and_share(counts['not_covered'], status_share(metrics, 'not_covered'))} |",
        f"| search results only | "
        f"{count_and_share(counts['search_only'], status_share(metrics, 'search_only'))} |",
        f"| answers from the cache | {metrics.cached_answers} |",
        f"| thumbs-up rate | {percent(thumbs_up_rate(metrics))} "
        f"({metrics.thumbs_up} up, {metrics.thumbs_down} down, {metrics.rated_answers} rated) |",
        f"| average latency | {'n/a' if latency is None else f'{latency:.0f} ms'} |",
        f"| average cost per question | {'n/a' if cost is None else f'${cost}'} |",
        f"| total LLM cost | ${metrics.total_cost_usd} |",
    ]


def reason_lines(metrics: UsageMetrics) -> list[str]:
    if not metrics.status_reason_counts:
        return ["- none"]
    return [f"- {reason}: {count}" for reason, count in metrics.status_reason_counts.items()]


def day_lines(metrics: UsageMetrics) -> list[str]:
    if not metrics.questions_per_day:
        return ["No questions in this range."]
    rows = [f"| {day} | {count} |" for day, count in metrics.questions_per_day.items()]
    return ["| day (UTC) | questions |", "|---|---|", *rows]


def thumbs_down_line(report: UsageReport) -> str:
    ids = [str(answer.answer_id) for answer in report.thumbs_down]
    if not ids:
        return "Thumbs-down answers: none."
    return (
        f"Thumbs-down answer ids: {', '.join(ids)}. Their questions and answers are in "
        "`traces/thumbs-down.md`, which is not committed."
    )


def summary_markdown(report: UsageReport) -> str:
    request = report.request
    created = report.created_at.strftime("%Y-%m-%d %H:%M")
    lines = [
        f"# Pilot usage, {request.course_code}, {request.first_day} to {request.last_day}",
        "",
        f"- Written {created} UTC by `{request.command}`",
        code_version_line(report.git),
        "- Real pilot usage, not an evaluation set. No names, emails or user ids.",
        "",
        *metric_rows(report.metrics),
        "",
        "## Why answers were refused or shown as search results",
        "",
        *reason_lines(report.metrics),
        "",
        "## Questions per day",
        "",
        *day_lines(report.metrics),
        "",
        "## Thumbs down",
        "",
        thumbs_down_line(report),
        "",
        "## Definitions",
        "",
        *[f"- {rule}" for rule in DEFINITIONS],
        "",
    ]
    return "\n".join(lines)


def thumbs_down_trace(answer: ThumbsDownAnswer) -> list[str]:
    return [
        f"## Answer {answer.answer_id} ({answer.status}, {answer.created_at:%Y-%m-%d %H:%M} UTC)",
        "",
        f"Question: {answer.question}",
        "",
        f"Answer: {answer.answer_text or '(no generated answer)'}",
        "",
    ]


def write_usage_report(report: UsageReport) -> Path:
    run_folder = report.request.output_folder / report.created_at.strftime(FOLDER_TIME_FORMAT)
    run_folder.mkdir(parents=True)
    write_json(run_folder / "results.json", results_document(report))
    (run_folder / "summary.md").write_text(summary_markdown(report), encoding="utf-8")
    traces_folder = run_folder / "traces"
    traces_folder.mkdir()
    lines = ["# Thumbs-down answers", ""]
    for answer in report.thumbs_down:
        lines += thumbs_down_trace(answer)
    (traces_folder / "thumbs-down.md").write_text("\n".join(lines), encoding="utf-8")
    return run_folder
