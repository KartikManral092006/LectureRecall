import argparse
import os
import shlex
import sys
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

import psycopg

from ai_service.answers import AnswerConfig
from ai_service.chunking import DEFAULT_CHUNK_CONFIG
from ai_service.refusal import best_score
from ai_service.settings import SettingsError
from eval.answers.refusal_report import RefusalRun, write_refusal_run
from eval.answers.thresholds import ScoredQuestion, suggested_row, threshold_row, threshold_rows
from eval.records import git_state, print_progress
from eval.retrieval.experiment import QuestionResult, SearchConfiguration, run_configuration
from eval.retrieval.questions import QuestionSet, RetrievalDataError
from eval.retrieval.readiness import readiness_problems
from eval.retrieval.run import (
    EvaluationSettings,
    EvaluationTools,
    courses_of,
    environment_description,
    model_loader,
    read_evaluation_settings,
)
from eval.retrieval.validate import DEFAULT_QUESTIONS_FOLDER, print_problems, validate_question_sets

DEFAULT_OUTPUT_FOLDER = Path("eval/results/refusal")


@dataclass(frozen=True)
class TuningRequest:
    questions_folder: Path
    output_folder: Path
    command: str
    config: AnswerConfig = AnswerConfig()


def both_kinds_problems(question_set: QuestionSet) -> list[str]:
    answerable = [question for question in question_set.questions if question.answerable]
    problems = []
    if not answerable:
        problems.append(f"{question_set.path.name} has no answerable questions to tune on.")
    if len(answerable) == len(question_set.questions):
        problems.append(
            f"{question_set.path.name} has no not_covered questions. The threshold balances "
            "refusing those against refusing answerable ones, so add some."
        )
    return problems


def scored_question(result: QuestionResult, mode: str) -> ScoredQuestion:
    score = best_score([chunk.scores for chunk in result.retrieved], mode)
    return ScoredQuestion(
        result.question.question_id, result.question.answerable, score, result.first_correct_rank
    )


def tune_refusal(
    connection: psycopg.Connection, request: TuningRequest, tools: EvaluationTools
) -> Path:
    created_at = datetime.now(UTC)
    validated = validate_question_sets(connection, request.questions_folder)
    dev = validated.dev
    readiness = readiness_problems(
        connection,
        dev.questions,
        validated.catalog,
        [DEFAULT_CHUNK_CONFIG],
        tools.embedding_model_name,
    )
    problems = both_kinds_problems(dev) + readiness
    if problems:
        raise RetrievalDataError(problems)
    models = tools.load_models()
    configuration = SearchConfiguration(DEFAULT_CHUNK_CONFIG, request.config.search_mode)
    course_ids = {code: course.course_id for code, course in validated.catalog.items()}
    result = run_configuration(
        connection, models, configuration, dev.questions, course_ids, tools.report_progress
    )
    scored = [scored_question(question, configuration.mode) for question in result.questions]
    rows = threshold_rows(scored)
    run = RefusalRun(
        created_at=created_at,
        command=request.command,
        git=git_state(),
        environment=environment_description(),
        question_set=dev,
        courses=courses_of(dev, validated.catalog),
        embedding_model=models.embedding_model.name,
        reranker_model=models.reranker.name,
        configuration=configuration,
        current_threshold=request.config.refusal_threshold,
        results=result.questions,
        scored=scored,
        rows=rows,
        suggestion=suggested_row(rows),
        current=threshold_row(scored, request.config.refusal_threshold),
    )
    return write_refusal_run(request.output_folder, run)


def tune_from_command(request: TuningRequest, settings: EvaluationSettings) -> int:
    tools = EvaluationTools(settings.embedding.model, model_loader(settings), print_progress)
    try:
        with psycopg.connect(settings.database_url, autocommit=True) as connection:
            run_folder = tune_refusal(connection, request, tools)
    except RetrievalDataError as error:
        print("Cannot tune the refusal threshold.", file=sys.stderr)
        print_problems(error.problems)
        return 1
    print(f"Wrote {run_folder / 'summary.md'}")
    return 0


def parse_arguments(arguments: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="python -m eval.answers.tune_refusal",
        description="Suggest the refusal threshold for answers from the dev questions only.",
    )
    parser.add_argument(
        "--questions",
        type=Path,
        default=DEFAULT_QUESTIONS_FOLDER,
        help="folder with dev.csv and test.csv (test.csv is only checked, never searched)",
    )
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT_FOLDER)
    return parser.parse_args(arguments)


def main(arguments: list[str] | None = None) -> int:
    given_arguments = sys.argv[1:] if arguments is None else arguments
    options = parse_arguments(given_arguments)
    try:
        settings = read_evaluation_settings(os.environ)
    except SettingsError as error:
        print(f"Cannot tune the refusal threshold: {error}", file=sys.stderr)
        return 1
    request = TuningRequest(
        questions_folder=options.questions,
        output_folder=options.output,
        command=shlex.join(["python", "-m", "eval.answers.tune_refusal", *given_arguments]),
    )
    return tune_from_command(request, settings)


if __name__ == "__main__":
    sys.exit(main())
