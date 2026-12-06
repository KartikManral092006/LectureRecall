import argparse
import os
import shlex
import sys
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from ai_service.embeddings import EmbeddingModel
from ai_service.search_models import load_embedding_model
from ai_service.settings import SettingsError, read_embedding_settings
from ai_service.training.generate_questions import (
    CALL_LOG_FILE_NAME,
    DEFAULT_TRAINING_FOLDER,
    GENERATED_FILE_NAME,
)
from ai_service.training.leakage import (
    REMOVAL_RULES,
    REPORTED_THRESHOLDS,
    SIMILAR_EVAL_EMBEDDING,
    EvalQuestion,
    LeakageConfig,
    LeakageResult,
    filter_leakage,
)
from ai_service.training.training_set import (
    SPLIT_RULE,
    TRAINING_COLUMNS,
    TrainingDataError,
    TrainingSplit,
    check_one_chunk_config,
    eval_questions_from,
    pairs_from_records,
    part_document,
    read_call_totals,
    read_generated_records,
    split_by_chunk,
    write_training_file,
)
from eval.records import FOLDER_TIME_FORMAT, file_sha256, git_state, print_progress, write_json
from eval.retrieval.questions import QuestionSet, read_question_set

DEFAULT_QUESTIONS_FOLDER = Path("eval/data/questions")
DEFAULT_VALIDATION_SHARE = 0.1
DEFAULT_SEED = 42
CLOSEST_KEPT_SHOWN = 20
TRAIN_FILE_NAME = "train.jsonl"
VALIDATION_FILE_NAME = "validation.jsonl"
MANIFEST_FILE_NAME = "manifest.json"
LEAKAGE_REPORT_FILE_NAME = "leakage.md"


@dataclass(frozen=True)
class BuildRequest:
    course_code: str
    course_folder: Path
    questions_folder: Path
    leakage: LeakageConfig
    validation_share: float
    seed: int
    command: str


@dataclass(frozen=True)
class BuildResult:
    folder: Path
    questions_read: int
    leakage: LeakageResult
    split: TrainingSplit


def read_eval_question_sets(questions_folder: Path) -> list[QuestionSet]:
    dev, dev_problems = read_question_set(questions_folder / "dev.csv", "dev")
    test, test_problems = read_question_set(questions_folder / "test.csv", "test")
    problems = dev_problems + test_problems
    if problems:
        raise TrainingDataError(
            "The leakage filter needs valid dev and test questions:\n- " + "\n- ".join(problems)
        )
    return [dev, test]


def source_document(
    generated_path: Path, records: list[dict[str, Any]], questions: int
) -> dict[str, Any]:
    totals = read_call_totals(generated_path.parent / CALL_LOG_FILE_NAME)
    return {
        "generated_file": str(generated_path),
        "sha256": file_sha256(generated_path),
        "chunks": len(records),
        "chunks_with_questions": len([record for record in records if record["questions"]]),
        "questions": questions,
        "chunk_configs": sorted({record["chunk_config"] for record in records}),
        "llm_models": sorted({record["llm_model"] for record in records}),
        "prompt_versions": sorted({record["prompt_version"] for record in records}),
        "llm_calls": totals.calls,
        "failed_llm_calls": totals.failed_calls,
        "input_tokens": totals.input_tokens,
        "output_tokens": totals.output_tokens,
        "cost_usd": str(totals.cost_usd),
    }


def leakage_document(
    request: BuildRequest, model: EmbeddingModel, result: LeakageResult
) -> dict[str, Any]:
    above = result.above_thresholds(REPORTED_THRESHOLDS)
    return {
        "embedding_model": model.name,
        "query_prefix": model.query_prefix,
        "similarity_threshold": request.leakage.similarity_threshold,
        "near_duplicate_ratio": request.leakage.near_duplicate_ratio,
        "rules": REMOVAL_RULES,
        "removed": result.removed_by_rule(),
        "removed_total": len(result.removed),
        "kept": len(result.kept),
        "closest_similarity_above": {
            f"{threshold:.2f}": count for threshold, count in above.items()
        },
    }


def manifest_document(
    request: BuildRequest,
    created_at: datetime,
    source: dict[str, Any],
    question_sets: list[QuestionSet],
    model: EmbeddingModel,
    build: BuildResult,
) -> dict[str, Any]:
    return {
        "created_at": created_at.isoformat(),
        "command": request.command,
        "git": git_state(),
        "course": request.course_code,
        "base_model": model.name,
        "source": source,
        "eval_questions": {
            question_set.name: {
                "file": str(question_set.path),
                "sha256": file_sha256(question_set.path),
                "questions": len(question_set.questions),
            }
            for question_set in question_sets
        },
        "leakage_filter": leakage_document(request, model, build.leakage),
        "split": {
            "validation_share": request.validation_share,
            "seed": request.seed,
            "rule": SPLIT_RULE,
            "train": part_document(build.split.train),
            "validation": part_document(build.split.validation),
        },
        "format": {
            "training_columns": list(TRAINING_COLUMNS),
            "query_prefix": model.query_prefix,
            "passage_prefix": model.passage_prefix,
            "other_columns": ["chunk_id", "lecture_number", "chunk_index", "language"],
        },
    }


def removed_lines(result: LeakageResult, eval_text_by_id: dict[str, str]) -> list[str]:
    lines = []
    for removal in result.removed:
        score = "" if removal.score is None else f" {removal.score:.4f}"
        matched = ""
        if removal.matched_question_id is not None:
            matched_text = eval_text_by_id[removal.matched_question_id]
            matched = f" ~ {removal.matched_question_id}: {matched_text}"
        lines.append(f"- {removal.rule}{score}: {removal.pair.question}{matched}")
    return lines or ["None."]


def closest_kept_lines(result: LeakageResult, eval_text_by_id: dict[str, str]) -> list[str]:
    candidates = sorted(
        zip(result.kept_closest, result.kept, strict=True),
        key=lambda candidate: candidate[0].similarity,
        reverse=True,
    )
    lines = [
        f"- {closest.similarity:.4f}: {pair.question} ~ {closest.question_id}: "
        f"{eval_text_by_id[closest.question_id]}"
        for closest, pair in candidates[:CLOSEST_KEPT_SHOWN]
    ]
    return lines or ["None."]


def leakage_markdown(
    created_at: datetime, result: LeakageResult, eval_questions: list[EvalQuestion]
) -> str:
    eval_text_by_id = {question.question_id: question.text for question in eval_questions}
    return "\n".join(
        [
            f"# Leakage filter, {created_at.strftime('%Y-%m-%d %H:%M')} UTC",
            "",
            "This file holds synthetic questions and dev and test question text. It is not "
            "committed.",
            "",
            "## Removed questions",
            "",
            *removed_lines(result, eval_text_by_id),
            "",
            f"## The {CLOSEST_KEPT_SHOWN} kept questions closest to a dev or test question",
            "",
            "Check by eye whether any of these should have been removed; if so, lower "
            "--similarity-threshold and build again.",
            "",
            *closest_kept_lines(result, eval_text_by_id),
            "",
        ]
    )


def build_training_set(request: BuildRequest, model: EmbeddingModel) -> BuildResult:
    created_at = datetime.now(UTC)
    generated_path = request.course_folder / GENERATED_FILE_NAME
    records = read_generated_records(generated_path)
    check_one_chunk_config(records)
    pairs = pairs_from_records(records)
    if not pairs:
        raise TrainingDataError(f"{generated_path} has no questions yet.")
    question_sets = read_eval_question_sets(request.questions_folder)
    eval_questions = eval_questions_from(question_sets)
    leakage = filter_leakage(pairs, eval_questions, model, request.leakage)
    split = split_by_chunk(leakage.kept, request.validation_share, request.seed)
    folder = request.course_folder / created_at.strftime(FOLDER_TIME_FORMAT)
    folder.mkdir(parents=True)
    write_training_file(
        folder / TRAIN_FILE_NAME, split.train, model.query_prefix, model.passage_prefix
    )
    write_training_file(
        folder / VALIDATION_FILE_NAME, split.validation, model.query_prefix, model.passage_prefix
    )
    build = BuildResult(folder, len(pairs), leakage, split)
    source = source_document(generated_path, records, len(pairs))
    manifest = manifest_document(request, created_at, source, question_sets, model, build)
    write_json(folder / MANIFEST_FILE_NAME, manifest)
    report = leakage_markdown(created_at, leakage, eval_questions)
    (folder / LEAKAGE_REPORT_FILE_NAME).write_text(report, encoding="utf-8")
    return build


def report_lines(build: BuildResult, config: LeakageConfig) -> list[str]:
    removed = build.leakage.removed_by_rule()
    above = build.leakage.above_thresholds(REPORTED_THRESHOLDS)
    lines = [
        f"Read {build.questions_read} synthetic questions.",
        f"Removed {len(build.leakage.removed)}:",
    ]
    for rule, count in removed.items():
        detail = (
            f" (similarity above {config.similarity_threshold})"
            if rule == SIMILAR_EVAL_EMBEDDING
            else ""
        )
        lines.append(f"  {rule}{detail}: {count}")
    lines.append(
        "Questions whose closest dev or test question is above each similarity, before any rule: "
        + ", ".join(f"{threshold:.2f}: {count}" for threshold, count in above.items())
    )
    train = build.split.train
    validation = build.split.validation
    lines += [
        f"Kept {len(build.leakage.kept)}: {len(train)} for training "
        f"({len({pair.chunk_id for pair in train})} chunks), {len(validation)} for validation "
        f"({len({pair.chunk_id for pair in validation})} chunks).",
        f"Wrote {build.folder}/ ({TRAIN_FILE_NAME}, {VALIDATION_FILE_NAME}, {MANIFEST_FILE_NAME}, "
        f"{LEAKAGE_REPORT_FILE_NAME}).",
    ]
    return lines


def share_above_zero_up_to_one(text: str) -> float:
    value = float(text)
    if not 0 < value <= 1:
        raise argparse.ArgumentTypeError(f"{text} is not a number above 0 and at most 1")
    return value


def share_below_half(text: str) -> float:
    value = float(text)
    if not 0 < value < 0.5:
        raise argparse.ArgumentTypeError(f"{text} is not a share above 0 and below 0.5")
    return value


def parse_arguments(arguments: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="python -m ai_service.training.build_training_set",
        description="Remove synthetic questions that are close to dev or test questions, split "
        "the rest into training and validation pairs, and record how it was done.",
    )
    parser.add_argument("--course", required=True, help="course code, for example CS-OS-2026")
    parser.add_argument("--questions", type=Path, default=DEFAULT_QUESTIONS_FOLDER)
    parser.add_argument(
        "--similarity-threshold",
        type=share_above_zero_up_to_one,
        default=LeakageConfig.similarity_threshold,
    )
    parser.add_argument(
        "--near-duplicate-ratio",
        type=share_above_zero_up_to_one,
        default=LeakageConfig.near_duplicate_ratio,
    )
    parser.add_argument(
        "--validation-share", type=share_below_half, default=DEFAULT_VALIDATION_SHARE
    )
    parser.add_argument("--seed", type=int, default=DEFAULT_SEED)
    parser.add_argument("--training-folder", type=Path, default=DEFAULT_TRAINING_FOLDER)
    return parser.parse_args(arguments)


def request_from_options(options: argparse.Namespace, command: str) -> BuildRequest:
    course_code = options.course.strip().upper()
    return BuildRequest(
        course_code=course_code,
        course_folder=options.training_folder / course_code,
        questions_folder=options.questions,
        leakage=LeakageConfig(options.similarity_threshold, options.near_duplicate_ratio),
        validation_share=options.validation_share,
        seed=options.seed,
        command=command,
    )


def main(arguments: list[str] | None = None) -> int:
    given_arguments = sys.argv[1:] if arguments is None else arguments
    options = parse_arguments(given_arguments)
    command = shlex.join(
        ["python", "-m", "ai_service.training.build_training_set", *given_arguments]
    )
    request = request_from_options(options, command)
    try:
        embedding = read_embedding_settings(os.environ)
    except SettingsError as error:
        print(error, file=sys.stderr)
        return 1
    try:
        print_progress(f"loading {embedding.model}")
        build = build_training_set(request, load_embedding_model(embedding.model))
    except TrainingDataError as error:
        print(error, file=sys.stderr)
        return 1
    print("\n".join(report_lines(build, request.leakage)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
