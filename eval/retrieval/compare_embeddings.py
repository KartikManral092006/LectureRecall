import argparse
import json
import os
import shlex
import sys
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import psycopg

from ai_service.answers import AnswerConfig
from ai_service.chunking import DEFAULT_CHUNK_CONFIG, ChunkConfig, parse_chunk_config
from ai_service.embed_chunks import checked_model_name, chunks_missing_embeddings
from ai_service.embeddings import EmbeddingModel, check_dimensions
from ai_service.reranking import Reranker
from ai_service.search import SEARCH_MODES
from ai_service.search_models import load_embedding_model, load_reranker
from ai_service.settings import SettingsError
from eval.records import git_state, print_progress
from eval.retrieval.database import CourseLectures
from eval.retrieval.embedding_report import BASE, FINE_TUNED, Comparison, ModelRun, write_comparison
from eval.retrieval.experiment import SearchConfiguration, SearchModels, run_configuration
from eval.retrieval.questions import Question, RetrievalDataError
from eval.retrieval.readiness import readiness_problems
from eval.retrieval.run import (
    EvaluationSettings,
    courses_of,
    environment_description,
    read_evaluation_settings,
)
from eval.retrieval.validate import DEFAULT_QUESTIONS_FOLDER, print_problems, validate_question_sets

DEFAULT_OUTPUT_FOLDER = Path("eval/results/embeddings")
DEFAULT_MODES = ("vector", AnswerConfig().search_mode)
TRAINING_SETTINGS_FILE_NAME = "training_settings.json"


@dataclass(frozen=True)
class ComparisonRequest:
    base_model: str
    fine_tuned_model: str
    chunk_config: ChunkConfig
    modes: list[str]
    questions_folder: Path
    output_folder: Path
    command: str


@dataclass(frozen=True)
class ComparisonTools:
    load_embedding_model: Callable[[str], EmbeddingModel]
    load_reranker: Callable[[], Reranker]
    report_progress: Callable[[str], None]


def fine_tuned_readiness_problems(
    connection: psycopg.Connection,
    courses: list[CourseLectures],
    chunk_config: ChunkConfig,
    model_name: str,
) -> list[str]:
    problems = []
    for course in courses:
        missing = chunks_missing_embeddings(connection, course.code, chunk_config.name, model_name)
        if missing:
            problems.append(
                f"{course.code}: {len(missing)} {chunk_config.name} chunks have no embedding from "
                f"{model_name}. Add them with: python -m ai_service.embed_chunks --course "
                f"{course.code} --model {model_name} --chunk-config {chunk_config.name}"
            )
    return problems


def read_training_settings(model_name: str) -> dict[str, Any] | None:
    path = Path(model_name) / TRAINING_SETTINGS_FILE_NAME
    if not path.is_file():
        return None
    return json.loads(path.read_text(encoding="utf-8"))


def run_model(
    connection: psycopg.Connection,
    role: str,
    model_name: str,
    reranker: Reranker,
    request: ComparisonRequest,
    questions: tuple[Question, ...],
    course_ids: dict[str, int],
    tools: ComparisonTools,
) -> ModelRun:
    models = SearchModels(tools.load_embedding_model(model_name), reranker)
    results = [
        run_configuration(
            connection,
            models,
            SearchConfiguration(request.chunk_config, mode),
            questions,
            course_ids,
            tools.report_progress,
        )
        for mode in request.modes
    ]
    return ModelRun(role, model_name, results)


def compare_embeddings(
    connection: psycopg.Connection, request: ComparisonRequest, tools: ComparisonTools
) -> Path:
    created_at = datetime.now(UTC)
    validated = validate_question_sets(connection, request.questions_folder)
    dev = validated.dev
    courses = courses_of(dev, validated.catalog)
    problems = readiness_problems(
        connection, dev.questions, validated.catalog, [request.chunk_config], request.base_model
    )
    problems += fine_tuned_readiness_problems(
        connection, courses, request.chunk_config, request.fine_tuned_model
    )
    if problems:
        raise RetrievalDataError(problems)
    reranker = tools.load_reranker()
    course_ids = {code: course.course_id for code, course in validated.catalog.items()}
    runs = [
        run_model(connection, role, name, reranker, request, dev.questions, course_ids, tools)
        for role, name in ((BASE, request.base_model), (FINE_TUNED, request.fine_tuned_model))
    ]
    comparison = Comparison(
        created_at=created_at,
        command=request.command,
        git=git_state(),
        environment=environment_description(),
        question_set=dev,
        courses=courses,
        reranker_model=reranker.name,
        base=runs[0],
        fine_tuned=runs[1],
        training=read_training_settings(request.fine_tuned_model),
    )
    return write_comparison(request.output_folder, comparison)


def model_tools(settings: EvaluationSettings) -> ComparisonTools:
    def load_checked_embedding_model(model_name: str) -> EmbeddingModel:
        print_progress(f"loading {model_name}")
        model = load_embedding_model(model_name)
        try:
            check_dimensions(model, settings.embedding.dimensions)
        except ValueError as error:
            raise RetrievalDataError([str(error)]) from error
        return model

    def load_settings_reranker() -> Reranker:
        print_progress(f"loading {settings.reranker_model}")
        return load_reranker(settings.reranker_model)

    return ComparisonTools(load_checked_embedding_model, load_settings_reranker, print_progress)


def parse_modes(modes: str) -> list[str]:
    names = [mode.strip() for mode in modes.split(",") if mode.strip()]
    if not names or any(name not in SEARCH_MODES for name in names):
        raise ValueError(f"--modes must list some of: {', '.join(SEARCH_MODES)}")
    return names


def parse_arguments(arguments: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="python -m eval.retrieval.compare_embeddings",
        description="Compare EMBEDDING_MODEL with a fine-tuned embedding model on the dev "
        "questions, with the same chunks, search modes and reranker.",
    )
    parser.add_argument(
        "--fine-tuned-model", required=True, help="for example models/finetuned/<name>"
    )
    parser.add_argument("--chunk-config", default=DEFAULT_CHUNK_CONFIG.name)
    parser.add_argument("--modes", default=",".join(DEFAULT_MODES), help="comma-separated")
    parser.add_argument("--questions", type=Path, default=DEFAULT_QUESTIONS_FOLDER)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT_FOLDER)
    return parser.parse_args(arguments)


def main(arguments: list[str] | None = None) -> int:
    given_arguments = sys.argv[1:] if arguments is None else arguments
    options = parse_arguments(given_arguments)
    try:
        settings = read_evaluation_settings(os.environ)
        request = ComparisonRequest(
            base_model=settings.embedding.model,
            fine_tuned_model=checked_model_name(options.fine_tuned_model),
            chunk_config=parse_chunk_config(options.chunk_config),
            modes=parse_modes(options.modes),
            questions_folder=options.questions,
            output_folder=options.output,
            command=shlex.join(
                ["python", "-m", "eval.retrieval.compare_embeddings", *given_arguments]
            ),
        )
    except (ValueError, SettingsError) as error:
        print(f"Cannot run the comparison: {error}", file=sys.stderr)
        return 1
    if request.fine_tuned_model == request.base_model:
        print("The fine-tuned model is EMBEDDING_MODEL itself.", file=sys.stderr)
        return 1
    try:
        with psycopg.connect(settings.database_url, autocommit=True) as connection:
            run_folder = compare_embeddings(connection, request, model_tools(settings))
    except RetrievalDataError as error:
        print("Cannot run the comparison.", file=sys.stderr)
        print_problems(error.problems)
        return 1
    print(f"Wrote {run_folder / 'summary.md'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
