import hashlib
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

from ai_service.answer_prompt import ANSWER_SYSTEM_PROMPT
from ai_service.answer_store import Citation
from ai_service.answers import AnswerConfig
from ai_service.llm import REASONING_EFFORT, TEMPERATURE
from ai_service.refusal import REFUSAL_SCORE_NAMES
from eval.answers.answer_metrics import (
    CORRECT_REFUSAL_RULE,
    COST_RULE,
    QUALITY_RULE,
    WRONG_REFUSAL_RULE,
    RefusalRates,
    mean_cost_usd,
    mean_latency_milliseconds,
    quality_rates,
    refusal_rates,
    status_counts,
)
from eval.answers.answer_run import LATENCY_RULE, EvaluatedAnswer
from eval.answers.judge import JUDGE_CRITERIA, JUDGE_PROMPT_VERSION, JudgeResult
from eval.answers.llm_cache import CACHE_RULE
from eval.retrieval.database import CourseLectures
from eval.retrieval.experiment import QuestionResult
from eval.retrieval.language import LANGUAGES
from eval.retrieval.questions import QuestionSet
from eval.retrieval.report import (
    answerable_results,
    course_document,
    definitions_document,
    hit_document,
    question_data_document,
    results_in_language,
    rounded,
    scores_document,
    scores_of,
)

COST_STEP = Decimal("0.000001")


@dataclass(frozen=True)
class CallCounts:
    provider_calls: int
    cached_replies: int


@dataclass(frozen=True)
class JudgeUse:
    model: str
    validation_folder: Path
    validation_agreement: dict[str, Any]
    accepted_poor_agreement: bool
    results: dict[str, JudgeResult]
    calls: CallCounts


@dataclass(frozen=True)
class AnswerRunInfo:
    created_at: datetime
    command: str
    git: dict[str, Any]
    environment: dict[str, Any]
    question_set: QuestionSet
    courses: list[CourseLectures]
    embedding_model: str
    reranker_model: str
    llm_model: str
    input_price_per_million_tokens: Decimal
    output_price_per_million_tokens: Decimal
    chunk_config: str
    config: AnswerConfig
    answers: tuple[EvaluatedAnswer, ...]
    answer_calls: CallCounts
    judge: JudgeUse | None = None
    repeated_final: bool = False
    notes: tuple[str, ...] = ()

    @property
    def is_final(self) -> bool:
        return self.question_set.name == "test"


def sha256_of(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def money(value: Decimal | None) -> str | None:
    return None if value is None else str(value.quantize(COST_STEP))


def rounded_milliseconds(value: float | None) -> float | None:
    return None if value is None else round(value, 1)


def llm_answers(answers: Sequence[EvaluatedAnswer]) -> list[EvaluatedAnswer]:
    return [answer for answer in answers if answer.called_llm]


def retrieval_result(answer: EvaluatedAnswer) -> QuestionResult:
    return QuestionResult(
        answer.question,
        answer.language,
        answer.retrieved,
        answer.first_correct_rank,
        answer.search_milliseconds / 1000,
    )


def retrieval_results(run: AnswerRunInfo) -> tuple[QuestionResult, ...]:
    return tuple(retrieval_result(answer) for answer in run.answers)


def retrieval_document(run: AnswerRunInfo) -> dict[str, Any]:
    results = retrieval_results(run)
    return {
        "answerable": scores_document(scores_of(answerable_results(results))),
        "by_language": {
            language: scores_document(scores_of(results_in_language(results, language)))
            for language in LANGUAGES
        },
    }


def configuration_document(run: AnswerRunInfo) -> dict[str, Any]:
    return {
        "chunk_config": run.chunk_config,
        "search_mode": run.config.search_mode,
        "refusal_threshold": run.config.refusal_threshold,
        "refusal_score": REFUSAL_SCORE_NAMES[run.config.search_mode],
        "results_shown": run.config.results_shown,
        "chunks_in_prompt": run.config.chunks_in_prompt,
        "max_output_tokens": run.config.max_output_tokens,
        "llm_temperature": TEMPERATURE,
        "llm_reasoning_effort": REASONING_EFFORT,
        "answer_system_prompt_sha256": sha256_of(ANSWER_SYSTEM_PROMPT),
        "input_price_per_million_tokens": str(run.input_price_per_million_tokens),
        "output_price_per_million_tokens": str(run.output_price_per_million_tokens),
    }


def refusal_document(rates: RefusalRates) -> dict[str, Any]:
    return {
        "not_covered_questions": rates.not_covered_questions,
        "correct_refusals": rates.correct_refusals,
        "correct_refusals_by_threshold": rates.correct_refusals_by_threshold,
        "correct_refusal_rate": rounded(rates.correct_refusal_rate),
        "answerable_questions": rates.answerable_questions,
        "wrong_refusals": rates.wrong_refusals,
        "wrong_refusals_by_threshold": rates.wrong_refusals_by_threshold,
        "wrong_refusal_rate": rounded(rates.wrong_refusal_rate),
    }


def cost_document(answers: Sequence[EvaluatedAnswer]) -> dict[str, Any]:
    total = sum((answer.outcome.cost_usd for answer in answers), Decimal(0))
    return {
        "mean_cost_usd_per_question": money(mean_cost_usd(answers)),
        "mean_cost_usd_per_question_calling_llm": money(mean_cost_usd(llm_answers(answers))),
        "total_cost_usd": money(total),
        "questions_calling_llm": len(llm_answers(answers)),
        "input_tokens": sum(answer.outcome.input_tokens for answer in answers),
        "output_tokens": sum(answer.outcome.output_tokens for answer in answers),
    }


def latency_document(answers: Sequence[EvaluatedAnswer]) -> dict[str, Any]:
    search_total = sum(answer.search_milliseconds for answer in answers)
    return {
        "mean_latency_milliseconds": rounded_milliseconds(mean_latency_milliseconds(answers)),
        "mean_latency_milliseconds_calling_llm": rounded_milliseconds(
            mean_latency_milliseconds(llm_answers(answers))
        ),
        "mean_search_milliseconds": round(search_total / len(answers), 1) if answers else None,
    }


def calls_document(calls: CallCounts) -> dict[str, int]:
    return {"provider_calls": calls.provider_calls, "cached_replies": calls.cached_replies}


def quality_document(judge: JudgeUse) -> dict[str, Any]:
    results = list(judge.results.values())
    rates = quality_rates(results)
    return {
        "judge_model": judge.model,
        "judge_prompt_version": JUDGE_PROMPT_VERSION,
        "judge_validation": str(judge.validation_folder),
        "validation_agreement": judge.validation_agreement,
        "accepted_poor_agreement": judge.accepted_poor_agreement,
        "answers_judged": rates.judged_answers,
        "unreadable_judge_replies": rates.unreadable_replies,
        "share_scored_1": {
            criterion: rounded(rate) for criterion, rate in rates.criterion_rates.items()
        },
        "share_scored_1_on_every_criterion": rounded(rates.all_criteria_rate),
        "judge_input_tokens": sum(result.input_tokens for result in results),
        "judge_output_tokens": sum(result.output_tokens for result in results),
    }


def citation_document(citation: Citation) -> dict[str, Any]:
    return {
        "number": citation.number,
        "chunk_id": citation.chunk_id,
        "lecture_number": citation.lecture_number,
        "start_seconds": round(citation.start_seconds, 3),
    }


def judge_document(result: JudgeResult | None) -> dict[str, Any] | None:
    if result is None:
        return None
    if result.judgement is None:
        return {"unreadable": list(result.problems)}
    return {
        criterion: {"score": score.score, "reason": score.reason}
        for criterion, score in result.judgement.scores.items()
    }


def question_document(answer: EvaluatedAnswer, judged: JudgeResult | None) -> dict[str, Any]:
    outcome = answer.outcome
    return {
        "id": answer.question.question_id,
        "language": answer.language,
        "answerable": answer.question.answerable,
        "first_correct_rank": answer.first_correct_rank,
        "status": outcome.status,
        "status_reason": outcome.status_reason,
        "answer_text": outcome.answer_text,
        "citations": [citation_document(citation) for citation in outcome.citations],
        "llm_model": outcome.llm_model,
        "input_tokens": outcome.input_tokens,
        "output_tokens": outcome.output_tokens,
        "cost_usd": money(outcome.cost_usd),
        "search_milliseconds": round(answer.search_milliseconds, 1),
        "llm_milliseconds": round(answer.llm_milliseconds, 1),
        "hits": [hit_document(chunk) for chunk in answer.retrieved],
        "judge": judge_document(judged),
    }


def judge_result_of(run: AnswerRunInfo, answer: EvaluatedAnswer) -> JudgeResult | None:
    if run.judge is None:
        return None
    return run.judge.results.get(answer.question.question_id)


def answer_definitions() -> dict[str, Any]:
    return {
        **definitions_document(),
        "correct_refusal_rate": CORRECT_REFUSAL_RULE,
        "wrong_refusal_rate": WRONG_REFUSAL_RULE,
        "cost": COST_RULE,
        "latency": LATENCY_RULE,
        "answer_quality": QUALITY_RULE,
        "judge_criteria": JUDGE_CRITERIA,
        "llm_cache": CACHE_RULE,
    }


def results_document(run: AnswerRunInfo) -> dict[str, Any]:
    judge = run.judge
    return {
        "area": "final" if run.is_final else "answers",
        "question_set": run.question_set.name,
        "final_test_result": run.is_final,
        "repeated_final": run.repeated_final,
        "created_at": run.created_at.isoformat(),
        "command": run.command,
        "git": run.git,
        "environment": run.environment,
        "data": question_data_document(run.question_set, retrieval_results(run)),
        "courses": [course_document(course) for course in run.courses],
        "models": {
            "embedding": run.embedding_model,
            "reranker": run.reranker_model,
            "llm": run.llm_model,
            "judge": None if judge is None else judge.model,
        },
        "configuration": configuration_document(run),
        "retrieval": retrieval_document(run),
        "refusals": refusal_document(refusal_rates(run.answers)),
        "outcomes": status_counts(run.answers),
        "cost": cost_document(run.answers),
        "latency": latency_document(run.answers),
        "llm_calls": {
            "answers": calls_document(run.answer_calls),
            "judge": None if judge is None else calls_document(judge.calls),
        },
        "answer_quality": None if judge is None else quality_document(judge),
        "definitions": answer_definitions(),
        "questions": [
            question_document(answer, judge_result_of(run, answer)) for answer in run.answers
        ],
    }
