from decimal import Decimal

import pytest

from ai_service.answers import AnswerOutcome
from eval.answers.answer_metrics import (
    mean_cost_usd,
    mean_latency_milliseconds,
    quality_rates,
    refusal_rates,
    status_counts,
)
from eval.answers.answer_run import EvaluatedAnswer
from eval.answers.judge import CriterionScore, Judgement, JudgeResult
from eval.retrieval.questions import AnswerRange, Question


def evaluated(
    question_id: str,
    answerable: bool,
    status: str,
    reason: str | None = None,
    cost: str = "0",
    llm_milliseconds: float = 0.0,
) -> EvaluatedAnswer:
    ranges = (AnswerRange(1, 0.0, 20.0),) if answerable else ()
    question = Question(question_id, "a question", "CS-OS", ranges, 2)
    called_llm = reason != "below_refusal_threshold"
    outcome = AnswerOutcome(
        status,
        reason,
        cost_usd=Decimal(cost),
        llm_model="fake-llm" if called_llm else None,
    )
    return EvaluatedAnswer(question, "english", (), None, (), outcome, 40.0, llm_milliseconds)


def judged(faithful: int, citations_correct: int, answers_question: int) -> JudgeResult:
    scores = {
        "faithful": CriterionScore(faithful, "r"),
        "citations_correct": CriterionScore(citations_correct, "r"),
        "answers_question": CriterionScore(answers_question, "r"),
    }
    return JudgeResult(Judgement(scores), (), ())


ANSWERS = [
    evaluated("a1", True, "answered", cost="0.002", llm_milliseconds=960.0),
    evaluated("a2", True, "not_covered", "below_refusal_threshold"),
    evaluated("a3", True, "not_covered", "llm_not_covered", cost="0.001", llm_milliseconds=460.0),
    evaluated("a4", True, "search_only", "invalid_citations", cost="0.003", llm_milliseconds=0.0),
    evaluated("n1", False, "not_covered", "below_refusal_threshold"),
    evaluated("n2", False, "answered", cost="0.002", llm_milliseconds=560.0),
]


def test_refusal_rates_count_threshold_and_llm_refusals_for_both_question_kinds() -> None:
    rates = refusal_rates(ANSWERS)

    assert (rates.correct_refusals, rates.not_covered_questions) == (1, 2)
    assert rates.correct_refusals_by_threshold == 1
    assert rates.correct_refusal_rate == pytest.approx(0.5)
    assert (rates.wrong_refusals, rates.answerable_questions) == (2, 4)
    assert rates.wrong_refusals_by_threshold == 1
    assert rates.wrong_refusal_rate == pytest.approx(0.5)


def test_refusal_rates_are_unknown_without_questions_of_that_kind() -> None:
    rates = refusal_rates([evaluated("a1", True, "answered")])

    assert rates.correct_refusal_rate is None
    assert rates.wrong_refusal_rate == 0.0


def test_status_counts_name_each_outcome_with_its_reason() -> None:
    assert status_counts(ANSWERS) == {
        "answered": 2,
        "not_covered (below_refusal_threshold)": 2,
        "not_covered (llm_not_covered)": 1,
        "search_only (invalid_citations)": 1,
    }


def test_mean_cost_divides_by_every_question_including_refused_ones() -> None:
    assert mean_cost_usd(ANSWERS) == Decimal("0.008") / 6


def test_mean_latency_adds_search_and_llm_time() -> None:
    assert mean_latency_milliseconds(ANSWERS) == pytest.approx(40.0 + 1980.0 / 6)
    assert mean_latency_milliseconds([]) is None


def test_quality_rates_leave_out_unreadable_replies() -> None:
    results = [judged(1, 1, 1), judged(1, 0, 1), judged(0, 0, 1), JudgeResult(None, ("x",), ())]

    rates = quality_rates(results)

    assert (rates.judged_answers, rates.unreadable_replies) == (3, 1)
    assert rates.criterion_rates["faithful"] == pytest.approx(2 / 3)
    assert rates.criterion_rates["citations_correct"] == pytest.approx(1 / 3)
    assert rates.criterion_rates["answers_question"] == pytest.approx(1.0)
    assert rates.all_criteria_rate == pytest.approx(1 / 3)
