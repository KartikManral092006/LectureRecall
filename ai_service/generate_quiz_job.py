import logging

from ai_service.job_context import JobContext, pause_between_llm_calls, require_llm
from ai_service.job_queue import Job, mark_job_done
from ai_service.llm import LLMClient
from ai_service.quiz_prompt import (
    QUIZ_PROMPT_VERSION,
    QUIZ_SYSTEM_PROMPT,
    QuizCheck,
    QuizDraft,
    QuizFormatError,
    add_checked_questions,
    quiz_user_prompt,
)
from ai_service.search import ChunkDetails
from ai_service.study_store import (
    delete_quiz_drafts,
    insert_quiz_drafts,
    load_chunks_for_generation,
)

QUIZ_EXCERPTS_PER_CALL = 10
QUESTIONS_ASKED_PER_CALL = 8
MAX_QUIZ_CALLS = 3
MIN_QUIZ_QUESTIONS = 5
MAX_QUIZ_QUESTIONS = 10
QUIZ_MAX_OUTPUT_TOKENS = 2500

logger = logging.getLogger("ai_service.generate_quiz")


class QuizGenerationError(Exception):
    pass


def excerpts_for_call(chunks: list[ChunkDetails], call_number: int) -> list[ChunkDetails]:
    if len(chunks) <= QUIZ_EXCERPTS_PER_CALL:
        return chunks
    step = len(chunks) / QUIZ_EXCERPTS_PER_CALL
    shift = step * call_number / MAX_QUIZ_CALLS
    return [chunks[int(shift + index * step)] for index in range(QUIZ_EXCERPTS_PER_CALL)]


def collect_questions(context: JobContext, llm: LLMClient, chunks: list[ChunkDetails]) -> QuizCheck:
    check = QuizCheck()
    for call_number in range(MAX_QUIZ_CALLS):
        if len(check.drafts) >= MIN_QUIZ_QUESTIONS:
            break
        if call_number > 0:
            pause_between_llm_calls(context)
        excerpts = excerpts_for_call(chunks, call_number)
        prompt = quiz_user_prompt(excerpts, QUESTIONS_ASKED_PER_CALL)
        response = llm.complete(QUIZ_SYSTEM_PROMPT, prompt, QUIZ_MAX_OUTPUT_TOKENS)
        try:
            add_checked_questions(check, response.text, excerpts)
        except QuizFormatError:
            check.dropped["unreadable reply"] += 1
    return check


def chosen_questions(check: QuizCheck) -> list[QuizDraft]:
    first_questions = check.drafts[:MAX_QUIZ_QUESTIONS]
    return sorted(first_questions, key=lambda draft: draft.chunk.start_seconds)


def dropped_summary(check: QuizCheck) -> str:
    if not check.dropped:
        return "none"
    return ", ".join(f"{reason}: {count}" for reason, count in sorted(check.dropped.items()))


def run_generate_quiz(context: JobContext, job: Job) -> None:
    llm = require_llm(context)
    chunks = load_chunks_for_generation(
        context.connection, job.lecture_id, context.chunk_config.name
    )
    check = collect_questions(context, llm, chunks)
    if len(check.drafts) < MIN_QUIZ_QUESTIONS:
        raise QuizGenerationError(
            f"Only {len(check.drafts)} valid quiz questions, at least {MIN_QUIZ_QUESTIONS} are "
            f"needed. Dropped: {dropped_summary(check)}."
        )
    drafts = chosen_questions(check)
    with context.connection.transaction():
        delete_quiz_drafts(context.connection, job.lecture_id)
        insert_quiz_drafts(context.connection, job.lecture_id, drafts)
        mark_job_done(context.connection, job)
    logger.info(
        "lecture %s quiz (prompt version %s): %d questions saved as drafts; dropped: %s",
        job.lecture_id,
        QUIZ_PROMPT_VERSION,
        len(drafts),
        dropped_summary(check),
    )
