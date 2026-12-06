from collections.abc import Sequence
from dataclasses import dataclass
from itertools import pairwise

from ai_service.refusal import should_refuse

SUGGESTION_RULE = (
    "the threshold with the largest correct-refusal rate minus wrongly-refused rate (Youden's J); "
    "on a tie, the lowest such threshold, which refuses fewer answerable questions"
)


@dataclass(frozen=True)
class ScoredQuestion:
    question_id: str
    answerable: bool
    score: float | None
    first_correct_rank: int | None


@dataclass(frozen=True)
class ThresholdRow:
    threshold: float
    correct_refusals: int
    not_covered_count: int
    wrong_refusals: int
    answerable_count: int

    @property
    def correct_refusal_rate(self) -> float:
        return self.correct_refusals / self.not_covered_count

    @property
    def wrong_refusal_rate(self) -> float:
        return self.wrong_refusals / self.answerable_count

    @property
    def youden_j(self) -> float:
        return self.correct_refusal_rate - self.wrong_refusal_rate


def candidate_thresholds(questions: Sequence[ScoredQuestion]) -> list[float]:
    scores = sorted({question.score for question in questions if question.score is not None})
    if not scores:
        return [0.0]
    midpoints = [(lower + upper) / 2 for lower, upper in pairwise(scores)]
    return [scores[0], *midpoints]


def threshold_row(questions: Sequence[ScoredQuestion], threshold: float) -> ThresholdRow:
    answerable = [question for question in questions if question.answerable]
    not_covered = [question for question in questions if not question.answerable]
    return ThresholdRow(
        threshold=threshold,
        correct_refusals=sum(should_refuse(question.score, threshold) for question in not_covered),
        not_covered_count=len(not_covered),
        wrong_refusals=sum(should_refuse(question.score, threshold) for question in answerable),
        answerable_count=len(answerable),
    )


def threshold_rows(questions: Sequence[ScoredQuestion]) -> list[ThresholdRow]:
    return [threshold_row(questions, threshold) for threshold in candidate_thresholds(questions)]


def suggested_row(rows: Sequence[ThresholdRow]) -> ThresholdRow:
    best = rows[0]
    for row in rows[1:]:
        if row.youden_j > best.youden_j:
            best = row
    return best
