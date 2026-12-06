import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass

import psycopg

from ai_service.answers import (
    AnswerConfig,
    AnswerOutcome,
    generate_outcome,
    is_refused,
    prompt_chunks,
)
from ai_service.llm import LLMClient, LLMUnavailableError
from ai_service.search import ChunkDetails, SearchHit, SearchQuery, SearchTools, search
from ai_service.settings import LLMSettings
from eval.answers.judge import CitedExcerpt, JudgeCase, JudgeResult, judge_answer
from eval.answers.llm_cache import CachedLLMClient
from eval.retrieval.experiment import RetrievedChunk, retrieved_chunk, warm_up
from eval.retrieval.language import detect_language
from eval.retrieval.metrics import RESULTS_PER_QUESTION, first_correct_rank
from eval.retrieval.questions import Question

LATENCY_RULE = (
    "latency: search time on this machine plus the time the LLM took to reply (both attempts "
    "when the citations needed a retry), without the pause between calls. For a reply taken "
    "from eval/cache/, the time measured when it was first received."
)

STOPPED_MESSAGE = (
    "Every reply received so far is saved in eval/cache/. Run the same command again (for "
    "example after the daily limit resets) to continue; nothing was written to eval/results/."
)


class EvaluationStoppedError(Exception):
    pass


@dataclass(frozen=True)
class AnsweringTools:
    search: SearchTools
    llm: CachedLLMClient
    llm_settings: LLMSettings
    config: AnswerConfig
    report_progress: Callable[[str], None]


@dataclass(frozen=True)
class EvaluatedAnswer:
    question: Question
    language: str
    retrieved: tuple[RetrievedChunk, ...]
    first_correct_rank: int | None
    prompt_chunks: tuple[ChunkDetails, ...]
    outcome: AnswerOutcome
    search_milliseconds: float
    llm_milliseconds: float

    @property
    def latency_milliseconds(self) -> float:
        return self.search_milliseconds + self.llm_milliseconds

    @property
    def called_llm(self) -> bool:
        return self.outcome.llm_model is not None


def search_for_answer(
    connection: psycopg.Connection, tools: AnsweringTools, course_id: int, question: Question
) -> tuple[list[SearchHit], float]:
    limit = max(RESULTS_PER_QUESTION, tools.config.results_shown)
    query = SearchQuery(course_id, question.text, tools.config.search_mode, limit)
    started = time.perf_counter()
    hits = search(connection, tools.search, query)
    return hits, 1000 * (time.perf_counter() - started)


def evaluated_outcome(
    tools: AnsweringTools, question: str, shown: list[SearchHit]
) -> AnswerOutcome:
    if is_refused(shown, tools.config):
        return AnswerOutcome("not_covered", "below_refusal_threshold")
    outcome = generate_outcome(tools.llm, tools.llm_settings, tools.config, question, shown)
    if outcome.status_reason == "llm_unavailable":
        raise LLMUnavailableError(tools.llm.last_error or "the LLM was unavailable")
    return outcome


def answer_question(
    connection: psycopg.Connection, tools: AnsweringTools, course_id: int, question: Question
) -> EvaluatedAnswer:
    hits, search_milliseconds = search_for_answer(connection, tools, course_id, question)
    shown = hits[: tools.config.results_shown]
    outcome = evaluated_outcome(tools, question.text, shown)
    retrieved = tuple(retrieved_chunk(hit, question) for hit in hits[:RESULTS_PER_QUESTION])
    sent_chunks = prompt_chunks(shown, tools.config) if outcome.llm_model else []
    return EvaluatedAnswer(
        question=question,
        language=detect_language(question.text),
        retrieved=retrieved,
        first_correct_rank=first_correct_rank([chunk.correct for chunk in retrieved]),
        prompt_chunks=tuple(sent_chunks),
        outcome=outcome,
        search_milliseconds=search_milliseconds,
        llm_milliseconds=tools.llm.take_milliseconds(),
    )


def answer_questions(
    connection: psycopg.Connection,
    tools: AnsweringTools,
    questions: Sequence[Question],
    course_ids: dict[str, int],
) -> tuple[EvaluatedAnswer, ...]:
    warm_up(connection, tools.search, tools.config.search_mode, questions, course_ids)
    answers: list[EvaluatedAnswer] = []
    for question in questions:
        course_id = course_ids[question.course_code]
        try:
            answer = answer_question(connection, tools, course_id, question)
        except LLMUnavailableError as error:
            raise EvaluationStoppedError(
                f"stopped after answering {len(answers)} of {len(questions)} questions: {error}"
            ) from error
        answers.append(answer)
        tools.report_progress(
            f"answered {len(answers)}/{len(questions)} {question.question_id}: "
            f"{answer.outcome.status} {answer.outcome.status_reason or ''}".rstrip()
        )
    return tuple(answers)


def judge_case(answer: EvaluatedAnswer) -> JudgeCase:
    excerpts = tuple(
        CitedExcerpt(citation.number, answer.prompt_chunks[citation.number - 1])
        for citation in answer.outcome.citations
    )
    return JudgeCase(answer.question.text, answer.outcome.answer_text or "", excerpts)


def judge_cases(
    judge_llm: LLMClient,
    cases: dict[str, JudgeCase],
    report_progress: Callable[[str], None],
) -> dict[str, JudgeResult]:
    results: dict[str, JudgeResult] = {}
    for question_id, case in cases.items():
        try:
            results[question_id] = judge_answer(judge_llm, case)
        except LLMUnavailableError as error:
            raise EvaluationStoppedError(
                f"stopped after judging {len(results)} of {len(cases)} answers: {error}"
            ) from error
        verdict = "unreadable" if results[question_id].judgement is None else "judged"
        report_progress(f"judged {len(results)}/{len(cases)} {question_id}: {verdict}")
    return results
