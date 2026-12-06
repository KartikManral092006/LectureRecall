import argparse
import os
import shlex
import sys
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

import psycopg

from ai_service.search import ChunkDetails, load_chunk_details
from ai_service.settings import SettingsError, read_required_setting
from eval.answers.agreement import DEFAULT_MINIMUM_KAPPA
from eval.answers.answer_report import CallCounts
from eval.answers.answer_run import STOPPED_MESSAGE, EvaluationStoppedError, judge_cases
from eval.answers.judge import JUDGE_TEMPERATURE, JudgeCase
from eval.answers.judge_report import ValidationRun, write_validation
from eval.answers.labels import (
    DEFAULT_LABELS_PATH,
    LabeledAnswer,
    LabelingError,
    labeled_judge_case,
    read_labels,
)
from eval.answers.llm_cache import (
    CachedLLMClient,
    CacheFileError,
    add_pacing_arguments,
    cached_groq_client,
    checked_pacing,
)
from eval.answers.settings import read_judge_model, read_required_llm_settings
from eval.records import git_state, print_progress
from eval.retrieval.validate import print_problems

DEFAULT_OUTPUT_FOLDER = Path("eval/results/judge")


@dataclass(frozen=True)
class ValidationRequest:
    labels_path: Path
    output_folder: Path
    command: str
    minimum_kappa: float = DEFAULT_MINIMUM_KAPPA


@dataclass(frozen=True)
class ValidationTools:
    judge_llm: CachedLLMClient
    judge_model: str
    report_progress: Callable[[str], None]


def course_id_by_code(connection: psycopg.Connection, course_code: str) -> int | None:
    row = connection.execute("SELECT id FROM courses WHERE code = %s", [course_code]).fetchone()
    return None if row is None else row[0]


def cited_chunks(connection: psycopg.Connection, labeled: LabeledAnswer) -> dict[int, ChunkDetails]:
    course_id = course_id_by_code(connection, labeled.course_code)
    if course_id is None:
        return {}
    chunk_ids = [chunk_id for _, chunk_id in labeled.citations]
    return load_chunk_details(connection, course_id, chunk_ids)


def missing_chunk_problem(labeled: LabeledAnswer, chunks: dict[int, ChunkDetails]) -> str | None:
    missing = [str(chunk_id) for _, chunk_id in labeled.citations if chunk_id not in chunks]
    if not missing:
        return None
    return (
        f"{labeled.question_id}: cited chunks {', '.join(missing)} of {labeled.course_code} were "
        "not found. Chunks are replaced when a lecture is indexed again; write a new sheet and "
        "label it."
    )


def cases_from_labels(
    connection: psycopg.Connection, labeled_answers: list[LabeledAnswer]
) -> dict[str, JudgeCase]:
    chunks_by_question = {
        labeled.question_id: cited_chunks(connection, labeled) for labeled in labeled_answers
    }
    problems = []
    for labeled in labeled_answers:
        problem = missing_chunk_problem(labeled, chunks_by_question[labeled.question_id])
        if problem is not None:
            problems.append(problem)
    if problems:
        raise LabelingError(problems)
    return {
        labeled.question_id: labeled_judge_case(labeled, chunks_by_question[labeled.question_id])
        for labeled in labeled_answers
    }


def validate_judge(
    connection: psycopg.Connection, request: ValidationRequest, tools: ValidationTools
) -> Path:
    created_at = datetime.now(UTC)
    labeled_answers = read_labels(request.labels_path)
    cases = cases_from_labels(connection, labeled_answers)
    results = judge_cases(tools.judge_llm, cases, tools.report_progress)
    run = ValidationRun(
        created_at=created_at,
        command=request.command,
        git=git_state(),
        labels_path=request.labels_path,
        judge_model=tools.judge_model,
        minimum_kappa=request.minimum_kappa,
        labeled=labeled_answers,
        cases=cases,
        results=results,
        calls=CallCounts(tools.judge_llm.provider_calls, tools.judge_llm.cached_replies),
    )
    return write_validation(request.output_folder, run)


def validate_from_command(
    request: ValidationRequest, database_url: str, tools: ValidationTools
) -> int:
    try:
        with psycopg.connect(database_url, autocommit=True) as connection:
            run_folder = validate_judge(connection, request, tools)
    except LabelingError as error:
        print("Cannot validate the judge.", file=sys.stderr)
        print_problems(error.problems)
        return 1
    except EvaluationStoppedError as error:
        print(f"Stopped: {error}. {STOPPED_MESSAGE}", file=sys.stderr)
        return 1
    print(f"Wrote {run_folder / 'summary.md'}")
    return 0


def parse_arguments(arguments: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="python -m eval.answers.validate_judge",
        description="Score the labeled dev answers with the LLM judge and compare its scores "
        "with the owner's labels. Sends the answers and their cited excerpts to the LLM provider.",
    )
    parser.add_argument("--labels", type=Path, default=DEFAULT_LABELS_PATH)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT_FOLDER)
    parser.add_argument("--minimum-kappa", type=float, default=DEFAULT_MINIMUM_KAPPA)
    add_pacing_arguments(parser)
    return parser.parse_args(arguments)


def main(arguments: list[str] | None = None) -> int:
    given_arguments = sys.argv[1:] if arguments is None else arguments
    options = parse_arguments(given_arguments)
    try:
        pacing = checked_pacing(options)
        database_url = read_required_setting(os.environ, "DATABASE_URL")
        llm_settings = read_required_llm_settings(os.environ)
        judge_model = read_judge_model(os.environ)
        judge_llm = cached_groq_client(
            llm_settings.api_key, judge_model, JUDGE_TEMPERATURE, options.cache, pacing
        )
    except (ValueError, SettingsError, CacheFileError) as error:
        print(f"Cannot validate the judge: {error}", file=sys.stderr)
        return 1
    request = ValidationRequest(
        labels_path=options.labels,
        output_folder=options.output,
        command=shlex.join(["python", "-m", "eval.answers.validate_judge", *given_arguments]),
        minimum_kappa=options.minimum_kappa,
    )
    tools = ValidationTools(judge_llm, judge_model, print_progress)
    return validate_from_command(request, database_url, tools)


if __name__ == "__main__":
    sys.exit(main())
