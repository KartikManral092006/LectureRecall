import argparse
import os
import shlex
import sys
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

import psycopg

from ai_service.answers import AnswerConfig
from ai_service.chunking import DEFAULT_CHUNK_CONFIG
from ai_service.keyword_index import KeywordIndexCache
from ai_service.llm import TEMPERATURE
from ai_service.search import SearchTools
from ai_service.settings import LLMSettings, SettingsError
from eval.answers.answer_report import AnswerRunInfo, CallCounts, JudgeUse
from eval.answers.answer_run import (
    STOPPED_MESSAGE,
    AnsweringTools,
    EvaluatedAnswer,
    EvaluationStoppedError,
    answer_questions,
)
from eval.answers.answer_summary import write_answer_run
from eval.answers.labels import (
    DEFAULT_LABELS_PATH,
    SAMPLE_RULE,
    excerpts_path_for,
    labeling_sample,
    write_excerpts,
    write_labeling_sheet,
)
from eval.answers.llm_cache import (
    CachedLLMClient,
    CacheFileError,
    CallPacing,
    add_pacing_arguments,
    cached_groq_client,
    checked_pacing,
)
from eval.answers.settings import AnswerEvaluationSettings, read_answer_evaluation_settings
from eval.records import git_state, print_progress
from eval.retrieval.experiment import SearchModels
from eval.retrieval.questions import QuestionSet, RetrievalDataError
from eval.retrieval.readiness import readiness_problems
from eval.retrieval.run import courses_of, environment_description, model_loader
from eval.retrieval.validate import (
    DEFAULT_QUESTIONS_FOLDER,
    ValidatedQuestions,
    print_problems,
    validate_question_sets,
)

DEFAULT_OUTPUT_FOLDER = Path("eval/results/answers")


@dataclass(frozen=True)
class AnswerEvaluationRequest:
    question_set_name: str
    questions_folder: Path
    output_folder: Path
    command: str
    config: AnswerConfig = AnswerConfig()


@dataclass(frozen=True)
class AnswerEvaluationTools:
    embedding_model_name: str
    load_models: Callable[[], SearchModels]
    answer_llm: CachedLLMClient
    llm_settings: LLMSettings
    report_progress: Callable[[str], None]


@dataclass(frozen=True)
class AnsweredSet:
    validated: ValidatedQuestions
    question_set: QuestionSet
    models: SearchModels
    answers: tuple[EvaluatedAnswer, ...]


def checked_question_set(
    connection: psycopg.Connection,
    request: AnswerEvaluationRequest,
    tools: AnswerEvaluationTools,
) -> tuple[ValidatedQuestions, QuestionSet]:
    validated = validate_question_sets(connection, request.questions_folder)
    question_set = validated.dev if request.question_set_name == "dev" else validated.test
    problems = readiness_problems(
        connection,
        question_set.questions,
        validated.catalog,
        [DEFAULT_CHUNK_CONFIG],
        tools.embedding_model_name,
    )
    if problems:
        raise RetrievalDataError(problems)
    return validated, question_set


def answer_question_set(
    connection: psycopg.Connection,
    request: AnswerEvaluationRequest,
    tools: AnswerEvaluationTools,
) -> AnsweredSet:
    validated, question_set = checked_question_set(connection, request, tools)
    models = tools.load_models()
    search_tools = SearchTools(
        models.embedding_model, models.reranker, KeywordIndexCache(), DEFAULT_CHUNK_CONFIG
    )
    answering = AnsweringTools(
        search_tools, tools.answer_llm, tools.llm_settings, request.config, tools.report_progress
    )
    course_ids = {code: course.course_id for code, course in validated.catalog.items()}
    answers = answer_questions(connection, answering, question_set.questions, course_ids)
    return AnsweredSet(validated, question_set, models, answers)


def run_info(
    created_at: datetime,
    request: AnswerEvaluationRequest,
    tools: AnswerEvaluationTools,
    answered: AnsweredSet,
    judge: JudgeUse | None = None,
    repeated_final: bool = False,
    notes: tuple[str, ...] = (),
) -> AnswerRunInfo:
    llm_settings = tools.llm_settings
    return AnswerRunInfo(
        created_at=created_at,
        command=request.command,
        git=git_state(),
        environment=environment_description(),
        question_set=answered.question_set,
        courses=courses_of(answered.question_set, answered.validated.catalog),
        embedding_model=answered.models.embedding_model.name,
        reranker_model=answered.models.reranker.name,
        llm_model=llm_settings.model,
        input_price_per_million_tokens=llm_settings.input_price_per_million_tokens,
        output_price_per_million_tokens=llm_settings.output_price_per_million_tokens,
        chunk_config=DEFAULT_CHUNK_CONFIG.name,
        config=request.config,
        answers=answered.answers,
        answer_calls=CallCounts(tools.answer_llm.provider_calls, tools.answer_llm.cached_replies),
        judge=judge,
        repeated_final=repeated_final,
        notes=notes,
    )


def labeling_sheet_note(labels_path: Path, answers: tuple[EvaluatedAnswer, ...]) -> str:
    if labels_path.exists():
        return f"Labeling sheet: kept the existing `{labels_path}` (delete it to write a new one)."
    sample = labeling_sample(answers)
    if not sample:
        return "Labeling sheet: not written, because no dev question was answered."
    write_labeling_sheet(labels_path, sample)
    excerpts_path = excerpts_path_for(labels_path)
    write_excerpts(excerpts_path, sample)
    return (
        f"Labeling sheet: wrote `{labels_path}` (answered dev questions in it: {len(sample)}), "
        f"with the cited excerpts in `{excerpts_path}` (not committed). {SAMPLE_RULE}"
    )


def evaluate_dev_answers(
    connection: psycopg.Connection,
    request: AnswerEvaluationRequest,
    tools: AnswerEvaluationTools,
    labels_path: Path,
) -> Path:
    created_at = datetime.now(UTC)
    answered = answer_question_set(connection, request, tools)
    note = labeling_sheet_note(labels_path, answered.answers)
    run = run_info(created_at, request, tools, answered, notes=(note,))
    return write_answer_run(request.output_folder, run)


def run_and_report(work: Callable[[psycopg.Connection], Path], database_url: str) -> int:
    try:
        with psycopg.connect(database_url, autocommit=True) as connection:
            run_folder = work(connection)
    except RetrievalDataError as error:
        print("Cannot run the answer evaluation.", file=sys.stderr)
        print_problems(error.problems)
        return 1
    except EvaluationStoppedError as error:
        print(f"Stopped: {error}. {STOPPED_MESSAGE}", file=sys.stderr)
        return 1
    print(f"Wrote {run_folder / 'summary.md'}")
    return 0


def answer_evaluation_tools(
    settings: AnswerEvaluationSettings, pacing: CallPacing, cache_path: Path
) -> AnswerEvaluationTools:
    answer_llm = cached_groq_client(
        settings.llm.api_key, settings.llm.model, TEMPERATURE, cache_path, pacing
    )
    return AnswerEvaluationTools(
        embedding_model_name=settings.retrieval.embedding.model,
        load_models=model_loader(settings.retrieval),
        answer_llm=answer_llm,
        llm_settings=settings.llm,
        report_progress=print_progress,
    )


def parse_arguments(arguments: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="python -m eval.answers.run",
        description="Answer the dev questions with the answer flow, report refusals, cost and "
        "latency, and write the labeling sheet if it does not exist yet. Sends lecture excerpts "
        "to the LLM provider.",
    )
    parser.add_argument("--questions", type=Path, default=DEFAULT_QUESTIONS_FOLDER)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT_FOLDER)
    parser.add_argument("--labels", type=Path, default=DEFAULT_LABELS_PATH)
    add_pacing_arguments(parser)
    return parser.parse_args(arguments)


def main(arguments: list[str] | None = None) -> int:
    given_arguments = sys.argv[1:] if arguments is None else arguments
    options = parse_arguments(given_arguments)
    try:
        pacing = checked_pacing(options)
        settings = read_answer_evaluation_settings(os.environ)
        tools = answer_evaluation_tools(settings, pacing, options.cache)
    except (ValueError, SettingsError, CacheFileError) as error:
        print(f"Cannot run the answer evaluation: {error}", file=sys.stderr)
        return 1
    request = AnswerEvaluationRequest(
        question_set_name="dev",
        questions_folder=options.questions,
        output_folder=options.output,
        command=shlex.join(["python", "-m", "eval.answers.run", *given_arguments]),
    )
    return run_and_report(
        lambda connection: evaluate_dev_answers(connection, request, tools, options.labels),
        settings.retrieval.database_url,
    )


if __name__ == "__main__":
    sys.exit(main())
