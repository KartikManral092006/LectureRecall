from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass
from decimal import Decimal

from eval.answers.answer_run import EvaluatedAnswer
from eval.answers.judge import JUDGE_CRITERIA, Judgement, JudgeResult

CORRECT_REFUSAL_RULE = (
    "correct refusal rate: share of not_covered questions answered with 'not covered in these "
    "lectures', refused either by the threshold (no LLM call) or by the LLM replying NOT_COVERED."
)
WRONG_REFUSAL_RULE = "wrong refusal rate: share of answerable questions refused in the same way."
COST_RULE = (
    "average cost per question: the answer LLM's tokens times the prices in .env, over all "
    "questions; a refused question costs 0. The judge's tokens are not included."
)
QUALITY_RULE = (
    "answer quality: share of answered questions the judge scored 1 on a criterion, among the "
    "answers it scored. Unreadable judge replies are counted and left out."
)


@dataclass(frozen=True)
class RefusalRates:
    not_covered_questions: int
    correct_refusals: int
    correct_refusals_by_threshold: int
    answerable_questions: int
    wrong_refusals: int
    wrong_refusals_by_threshold: int

    @property
    def correct_refusal_rate(self) -> float | None:
        return share(self.correct_refusals, self.not_covered_questions)

    @property
    def wrong_refusal_rate(self) -> float | None:
        return share(self.wrong_refusals, self.answerable_questions)


@dataclass(frozen=True)
class QualityRates:
    judged_answers: int
    unreadable_replies: int
    criterion_rates: dict[str, float | None]
    all_criteria_rate: float | None


def share(count: int, total: int) -> float | None:
    return None if total == 0 else count / total


def is_refusal(answer: EvaluatedAnswer) -> bool:
    return answer.outcome.status == "not_covered"


def is_threshold_refusal(answer: EvaluatedAnswer) -> bool:
    return answer.outcome.status_reason == "below_refusal_threshold"


def refusal_rates(answers: Sequence[EvaluatedAnswer]) -> RefusalRates:
    not_covered = [answer for answer in answers if not answer.question.answerable]
    answerable = [answer for answer in answers if answer.question.answerable]
    return RefusalRates(
        not_covered_questions=len(not_covered),
        correct_refusals=sum(1 for answer in not_covered if is_refusal(answer)),
        correct_refusals_by_threshold=sum(
            1 for answer in not_covered if is_threshold_refusal(answer)
        ),
        answerable_questions=len(answerable),
        wrong_refusals=sum(1 for answer in answerable if is_refusal(answer)),
        wrong_refusals_by_threshold=sum(1 for answer in answerable if is_threshold_refusal(answer)),
    )


def status_label(answer: EvaluatedAnswer) -> str:
    reason = answer.outcome.status_reason
    return answer.outcome.status if reason is None else f"{answer.outcome.status} ({reason})"


def status_counts(answers: Sequence[EvaluatedAnswer]) -> dict[str, int]:
    counts = Counter(status_label(answer) for answer in answers)
    return dict(sorted(counts.items()))


def mean_cost_usd(answers: Sequence[EvaluatedAnswer]) -> Decimal | None:
    if not answers:
        return None
    return sum((answer.outcome.cost_usd for answer in answers), Decimal(0)) / len(answers)


def mean_latency_milliseconds(answers: Sequence[EvaluatedAnswer]) -> float | None:
    if not answers:
        return None
    return sum(answer.latency_milliseconds for answer in answers) / len(answers)


def criterion_rate(judgements: Sequence[Judgement], criterion: str) -> float | None:
    passed = sum(judgement.score_of(criterion) for judgement in judgements)
    return share(passed, len(judgements))


def passes_every_criterion(judgement: Judgement) -> bool:
    return all(judgement.score_of(criterion) == 1 for criterion in JUDGE_CRITERIA)


def quality_rates(results: Sequence[JudgeResult]) -> QualityRates:
    judgements = [result.judgement for result in results if result.judgement is not None]
    return QualityRates(
        judged_answers=len(judgements),
        unreadable_replies=len(results) - len(judgements),
        criterion_rates={
            criterion: criterion_rate(judgements, criterion) for criterion in JUDGE_CRITERIA
        },
        all_criteria_rate=share(
            sum(1 for judgement in judgements if passes_every_criterion(judgement)),
            len(judgements),
        ),
    )
