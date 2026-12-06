import argparse
import os
import shlex
import sys
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from importlib.metadata import version
from pathlib import Path
from typing import Any

import psycopg

from ai_service.chunking import ChunkConfig, parse_chunk_configs
from ai_service.search import SEARCH_MODES
from ai_service.search_models import (
    load_checked_embedding_model,
    load_reranker,
)
from ai_service.settings import (
    EmbeddingSettings,
    SettingsError,
    read_embedding_settings,
    read_required_setting,
)
from eval.records import git_state, machine_description, print_progress
from eval.retrieval.database import CourseLectures
from eval.retrieval.experiment import SearchConfiguration, SearchModels, run_configuration
from eval.retrieval.questions import QuestionSet, RetrievalDataError
from eval.retrieval.readiness import readiness_problems
from eval.retrieval.report import RunInfo, write_run
from eval.retrieval.validate import (
    DEFAULT_QUESTIONS_FOLDER,
    print_problems,
    validate_question_sets,
)

DEFAULT_OUTPUT_FOLDER = Path("eval/results/retrieval")
DEFAULT_CHUNK_CONFIGS = "30s_overlap5s,45s_overlap5s,60s_overlap5s"


@dataclass(frozen=True)
class EvaluationSettings:
    database_url: str
    embedding: EmbeddingSettings
    reranker_model: str


@dataclass(frozen=True)
class EvaluationRequest:
    question_set_name: str
    configurations: list[SearchConfiguration]
    questions_folder: Path
    output_folder: Path
    command: str
    repeated_final: bool = False


@dataclass(frozen=True)
class EvaluationTools:
    embedding_model_name: str
    load_models: Callable[[], SearchModels]
    report_progress: Callable[[str], None]


def read_evaluation_settings(environment: Mapping[str, str]) -> EvaluationSettings:
    return EvaluationSettings(
        database_url=read_required_setting(environment, "DATABASE_URL"),
        embedding=read_embedding_settings(environment),
        reranker_model=read_required_setting(environment, "RERANKER_MODEL"),
    )


def parse_modes(modes: str) -> list[str]:
    names = [mode.strip() for mode in modes.split(",") if mode.strip()]
    if not names or any(name not in SEARCH_MODES for name in names):
        raise ValueError(f"--modes must list some of: {', '.join(SEARCH_MODES)}")
    return names


def search_configurations(chunk_configs: str, modes: str) -> list[SearchConfiguration]:
    mode_names = parse_modes(modes)
    return [
        SearchConfiguration(chunk_config, mode)
        for chunk_config in parse_chunk_configs(chunk_configs)
        for mode in mode_names
    ]


def environment_description() -> dict[str, Any]:
    return {
        **machine_description(),
        "torch": version("torch"),
        "sentence_transformers": version("sentence-transformers"),
        "transformers": version("transformers"),
        "rank_bm25": version("rank-bm25"),
    }


def distinct_chunk_configs(configurations: Sequence[SearchConfiguration]) -> list[ChunkConfig]:
    chunk_configs: list[ChunkConfig] = []
    for configuration in configurations:
        if configuration.chunk_config not in chunk_configs:
            chunk_configs.append(configuration.chunk_config)
    return chunk_configs


def courses_of(
    question_set: QuestionSet, catalog: dict[str, CourseLectures]
) -> list[CourseLectures]:
    codes = sorted({question.course_code for question in question_set.questions})
    return [catalog[code] for code in codes]


def run_evaluation(
    connection: psycopg.Connection, request: EvaluationRequest, tools: EvaluationTools
) -> Path:
    created_at = datetime.now(UTC)
    validated = validate_question_sets(connection, request.questions_folder)
    question_set = validated.question_set_named(request.question_set_name)
    questions = question_set.questions
    problems = readiness_problems(
        connection,
        questions,
        validated.catalog,
        distinct_chunk_configs(request.configurations),
        tools.embedding_model_name,
    )
    if problems:
        raise RetrievalDataError(problems)
    models = tools.load_models()
    course_ids = {code: course.course_id for code, course in validated.catalog.items()}
    results = [
        run_configuration(
            connection, models, configuration, questions, course_ids, tools.report_progress
        )
        for configuration in request.configurations
    ]
    run = RunInfo(
        created_at=created_at,
        command=request.command,
        git=git_state(),
        environment=environment_description(),
        question_set=question_set,
        courses=courses_of(question_set, validated.catalog),
        embedding_model=models.embedding_model.name,
        reranker_model=models.reranker.name,
        results=results,
        repeated_final=request.repeated_final,
    )
    return write_run(request.output_folder, run)


def model_loader(settings: EvaluationSettings) -> Callable[[], SearchModels]:
    def load_models() -> SearchModels:
        print_progress(f"loading {settings.embedding.model} and {settings.reranker_model}")
        try:
            embedding_model = load_checked_embedding_model(
                settings.embedding.model, settings.embedding.dimensions
            )
        except ValueError as error:
            raise RetrievalDataError([str(error)]) from error
        return SearchModels(embedding_model, load_reranker(settings.reranker_model))

    return load_models


def run_from_command(request: EvaluationRequest, settings: EvaluationSettings) -> int:
    tools = EvaluationTools(settings.embedding.model, model_loader(settings), print_progress)
    try:
        with psycopg.connect(settings.database_url, autocommit=True) as connection:
            run_folder = run_evaluation(connection, request, tools)
    except RetrievalDataError as error:
        print("Cannot run the evaluation.", file=sys.stderr)
        print_problems(error.problems)
        return 1
    print(f"Wrote {run_folder / 'summary.md'}")
    return 0


def parse_arguments(arguments: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="python -m eval.retrieval.run",
        description="Compare search modes and chunk configurations on the dev questions.",
    )
    parser.add_argument(
        "--questions",
        type=Path,
        default=DEFAULT_QUESTIONS_FOLDER,
        help="folder with dev.csv and test.csv",
    )
    parser.add_argument("--chunk-configs", default=DEFAULT_CHUNK_CONFIGS, help="comma-separated")
    parser.add_argument("--modes", default=",".join(SEARCH_MODES), help="comma-separated")
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT_FOLDER)
    return parser.parse_args(arguments)


def main(arguments: list[str] | None = None) -> int:
    given_arguments = sys.argv[1:] if arguments is None else arguments
    options = parse_arguments(given_arguments)
    try:
        configurations = search_configurations(options.chunk_configs, options.modes)
        settings = read_evaluation_settings(os.environ)
    except (ValueError, SettingsError) as error:
        print(f"Cannot run the evaluation: {error}", file=sys.stderr)
        return 1
    request = EvaluationRequest(
        question_set_name="dev",
        configurations=configurations,
        questions_folder=options.questions,
        output_folder=options.output,
        command=shlex.join(["python", "-m", "eval.retrieval.run", *given_arguments]),
    )
    return run_from_command(request, settings)


if __name__ == "__main__":
    sys.exit(main())
