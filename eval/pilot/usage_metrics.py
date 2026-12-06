from collections import Counter
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal

ANSWER_STATUSES = ("answered", "not_covered", "search_only")
COST_PER_QUESTION_STEP = Decimal("0.000001")

QUESTION_RULE = "A question is one row in answers: every question asked, including cached answers."
ANSWERED_RULE = (
    "Answered: the LLM wrote a cited answer. Refused: not_covered, the lectures do not cover the "
    "question. Search only: the student saw search results without a generated answer."
)
THUMBS_UP_RULE = "Thumbs-up rate = thumbs up / answers that got a rating."
LATENCY_RULE = "Latency is latency_ms as ai_api measured it: search and the LLM call together."
COST_RULE = "Cost per question = total LLM cost / all questions asked, so free answers count too."
DATE_RULE = "Dates are UTC days; both the first and the last day are included."


@dataclass(frozen=True)
class AnsweredQuestion:
    answer_id: int
    created_at: datetime
    status: str
    status_reason: str | None
    latency_ms: int
    cost_usd: Decimal
    cached: bool
    asked_by: int | None
    rating: int | None


@dataclass(frozen=True)
class UsageMetrics:
    questions: int
    people_asking: int
    status_counts: dict[str, int]
    status_reason_counts: dict[str, int]
    cached_answers: int
    rated_answers: int
    thumbs_up: int
    thumbs_down: int
    mean_latency_ms: float | None
    total_cost_usd: Decimal
    questions_per_day: dict[str, int]


def share(part: int, whole: int) -> float | None:
    return None if whole == 0 else part / whole


def questions_per_day(questions: list[AnsweredQuestion]) -> dict[str, int]:
    days: Counter[date] = Counter(question.created_at.date() for question in questions)
    return {day.isoformat(): days[day] for day in sorted(days)}


def mean_latency(questions: list[AnsweredQuestion]) -> float | None:
    if not questions:
        return None
    return sum(question.latency_ms for question in questions) / len(questions)


def usage_metrics(questions: list[AnsweredQuestion]) -> UsageMetrics:
    statuses = Counter(question.status for question in questions)
    reasons = Counter(question.status_reason for question in questions if question.status_reason)
    ratings = [question.rating for question in questions if question.rating is not None]
    return UsageMetrics(
        questions=len(questions),
        people_asking=len({question.asked_by for question in questions if question.asked_by}),
        status_counts={status: statuses[status] for status in ANSWER_STATUSES},
        status_reason_counts=dict(sorted(reasons.items())),
        cached_answers=sum(1 for question in questions if question.cached),
        rated_answers=len(ratings),
        thumbs_up=ratings.count(1),
        thumbs_down=ratings.count(-1),
        mean_latency_ms=mean_latency(questions),
        total_cost_usd=sum((question.cost_usd for question in questions), Decimal(0)),
        questions_per_day=questions_per_day(questions),
    )


def cost_per_question(metrics: UsageMetrics) -> Decimal | None:
    if metrics.questions == 0:
        return None
    return (metrics.total_cost_usd / metrics.questions).quantize(COST_PER_QUESTION_STEP)


def thumbs_up_rate(metrics: UsageMetrics) -> float | None:
    return share(metrics.thumbs_up, metrics.rated_answers)


def status_share(metrics: UsageMetrics, status: str) -> float | None:
    return share(metrics.status_counts[status], metrics.questions)
