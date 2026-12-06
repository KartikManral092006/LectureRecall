import argparse
import hashlib
import json
import platform
import sys
import tempfile
import time
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path
from typing import Any

import torch
from sentence_transformers import (
    SentenceTransformer,
    SentenceTransformerTrainer,
    SentenceTransformerTrainingArguments,
)
from sentence_transformers.sentence_transformer.losses import MultipleNegativesRankingLoss
from sentence_transformers.sentence_transformer.training_args import BatchSamplers

DEFAULT_BASE_MODEL = "intfloat/multilingual-e5-base"
TRAINING_COLUMNS = ("anchor", "positive")
MODEL_NAME_TAG = "lecturerecall"
FOLDER_TIME_FORMAT = "%Y-%m-%dT%H-%M-%SZ"
SETTINGS_FILE_NAME = "training_settings.json"
MANIFEST_FILE_NAME = "manifest.json"
LOSS_DESCRIPTION = (
    "MultipleNegativesRankingLoss: for each question, its own passage is the positive and every "
    "other passage in the batch is a negative (in-batch negatives); cosine similarity, scale 20."
)
BEST_MODEL_RULE = "The checkpoint with the lowest validation loss, measured after each epoch."


class TrainingDataError(Exception):
    pass


@dataclass(frozen=True)
class TrainingSettings:
    base_model: str = DEFAULT_BASE_MODEL
    epochs: int = 3
    batch_size: int = 32
    learning_rate: float = 2e-5
    warmup_share: float = 0.1
    seed: int = 42


@dataclass(frozen=True)
class TrainingFiles:
    train: Path
    validation: Path
    output_root: Path
    checkpoint_root: Path


@dataclass(frozen=True)
class TrainingRun:
    model: SentenceTransformer
    log_history: list[dict[str, Any]]
    best_checkpoint: str | None
    seconds: float


def has_text(row: dict[str, Any], column: str) -> bool:
    value = row.get(column)
    return isinstance(value, str) and bool(value.strip())


def read_training_pairs(path: Path) -> list[dict[str, str]]:
    pairs = []
    for line_number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        if not line.strip():
            continue
        try:
            row = json.loads(line)
        except json.JSONDecodeError as error:
            raise TrainingDataError(
                f"{path.name} line {line_number} is not JSON: {error}"
            ) from error
        if not isinstance(row, dict) or not all(
            has_text(row, column) for column in TRAINING_COLUMNS
        ):
            raise TrainingDataError(
                f"{path.name} line {line_number} needs text in both anchor and positive"
            )
        pairs.append({column: row[column] for column in TRAINING_COLUMNS})
    if not pairs:
        raise TrainingDataError(f"{path.name} has no pairs")
    return pairs


def read_manifest(train_path: Path) -> dict[str, Any] | None:
    manifest_path = train_path.parent / MANIFEST_FILE_NAME
    if not manifest_path.is_file():
        return None
    return json.loads(manifest_path.read_text(encoding="utf-8"))


def check_base_model(manifest: dict[str, Any] | None, base_model: str) -> None:
    if manifest is not None and manifest.get("base_model") != base_model:
        raise TrainingDataError(
            f"The training set was made for {manifest.get('base_model')} (its text prefixes), but "
            f"the base model is {base_model}. Use --base-model {manifest.get('base_model')}."
        )


def model_folder_name(base_model: str, started_at: datetime) -> str:
    short_name = base_model.rstrip("/").split("/")[-1]
    return f"{short_name}-{MODEL_NAME_TAG}-{started_at.strftime(FOLDER_TIME_FORMAT)}"


def pair_dataset(pairs: list[dict[str, str]]) -> Any:
    from datasets import Dataset

    return Dataset.from_list(pairs)


def training_arguments(
    settings: TrainingSettings, checkpoint_folder: Path, use_fp16: bool
) -> SentenceTransformerTrainingArguments:
    return SentenceTransformerTrainingArguments(
        output_dir=str(checkpoint_folder),
        num_train_epochs=settings.epochs,
        per_device_train_batch_size=settings.batch_size,
        per_device_eval_batch_size=settings.batch_size,
        learning_rate=settings.learning_rate,
        warmup_steps=settings.warmup_share,
        fp16=use_fp16,
        batch_sampler=BatchSamplers.NO_DUPLICATES,
        eval_strategy="epoch",
        save_strategy="epoch",
        save_only_model=True,
        save_total_limit=2,
        load_best_model_at_end=True,
        metric_for_best_model="eval_loss",
        greater_is_better=False,
        logging_steps=10,
        report_to="none",
        seed=settings.seed,
    )


def train_model(
    settings: TrainingSettings,
    train_pairs: list[dict[str, str]],
    validation_pairs: list[dict[str, str]],
    checkpoint_folder: Path,
) -> TrainingRun:
    started = time.perf_counter()
    model = SentenceTransformer(settings.base_model)
    trainer = SentenceTransformerTrainer(
        model=model,
        args=training_arguments(settings, checkpoint_folder, torch.cuda.is_available()),
        train_dataset=pair_dataset(train_pairs),
        eval_dataset=pair_dataset(validation_pairs),
        loss=MultipleNegativesRankingLoss(model),
    )
    trainer.train()
    return TrainingRun(
        model=trainer.model,
        log_history=trainer.state.log_history,
        best_checkpoint=trainer.state.best_model_checkpoint,
        seconds=time.perf_counter() - started,
    )


def file_sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def validation_losses(log_history: list[dict[str, Any]]) -> list[dict[str, float]]:
    return [
        {"epoch": entry["epoch"], "validation_loss": entry["eval_loss"]}
        for entry in log_history
        if "eval_loss" in entry
    ]


def final_training_loss(log_history: list[dict[str, Any]]) -> float | None:
    summaries = [entry["train_loss"] for entry in log_history if "train_loss" in entry]
    return summaries[-1] if summaries else None


def installed_version(package: str) -> str | None:
    try:
        return version(package)
    except PackageNotFoundError:
        return None


def environment_document() -> dict[str, Any]:
    return {
        "platform": platform.platform(),
        "python": platform.python_version(),
        "torch": installed_version("torch"),
        "transformers": installed_version("transformers"),
        "sentence_transformers": installed_version("sentence-transformers"),
        "datasets": installed_version("datasets"),
        "gpu": torch.cuda.get_device_name(0) if torch.cuda.is_available() else None,
    }


def data_document(
    files: TrainingFiles,
    train_pairs: list[dict[str, str]],
    validation_pairs: list[dict[str, str]],
    manifest: dict[str, Any] | None,
) -> dict[str, Any]:
    return {
        "train_file": files.train.name,
        "train_sha256": file_sha256(files.train),
        "train_pairs": len(train_pairs),
        "validation_file": files.validation.name,
        "validation_sha256": file_sha256(files.validation),
        "validation_pairs": len(validation_pairs),
        "training_set_manifest": manifest,
    }


def settings_document(
    model_name: str,
    settings: TrainingSettings,
    data: dict[str, Any],
    run: TrainingRun,
    started_at: datetime,
) -> dict[str, Any]:
    return {
        "model_name": model_name,
        "base_model": settings.base_model,
        "settings": asdict(settings),
        "loss": LOSS_DESCRIPTION,
        "batch_sampler": "no duplicates: no text appears twice in a batch",
        "best_model": BEST_MODEL_RULE,
        "best_checkpoint": None if run.best_checkpoint is None else Path(run.best_checkpoint).name,
        "validation_loss_by_epoch": validation_losses(run.log_history),
        "final_training_loss": final_training_loss(run.log_history),
        "started_at": started_at.isoformat(),
        "training_seconds": round(run.seconds, 1),
        "data": data,
        "environment": environment_document(),
    }


def train_and_save(settings: TrainingSettings, files: TrainingFiles) -> Path:
    started_at = datetime.now(UTC)
    train_pairs = read_training_pairs(files.train)
    validation_pairs = read_training_pairs(files.validation)
    manifest = read_manifest(files.train)
    check_base_model(manifest, settings.base_model)
    model_name = model_folder_name(settings.base_model, started_at)
    run = train_model(settings, train_pairs, validation_pairs, files.checkpoint_root / model_name)
    output_folder = files.output_root / model_name
    run.model.save(str(output_folder))
    data = data_document(files, train_pairs, validation_pairs, manifest)
    document = settings_document(model_name, settings, data, run, started_at)
    settings_text = json.dumps(document, ensure_ascii=False, indent=2) + "\n"
    (output_folder / SETTINGS_FILE_NAME).write_text(settings_text, encoding="utf-8")
    return output_folder


def warmup_share(text: str) -> float:
    value = float(text)
    if not 0 <= value < 1:
        raise argparse.ArgumentTypeError(f"{text} is not a share of at least 0 and below 1")
    return value


def parse_arguments(arguments: list[str] | None) -> argparse.Namespace:
    defaults = TrainingSettings()
    parser = argparse.ArgumentParser(
        prog="python train_embeddings.py",
        description="Fine-tune the embedding model on synthetic (question, passage) pairs with "
        "in-batch negatives. Needs a GPU and sentence-transformers[train].",
    )
    parser.add_argument("--train", type=Path, required=True, help="train.jsonl")
    parser.add_argument("--validation", type=Path, required=True, help="validation.jsonl")
    parser.add_argument("--output", type=Path, required=True, help="folder for the trained model")
    parser.add_argument(
        "--checkpoints",
        type=Path,
        default=Path(tempfile.gettempdir()) / "lecturerecall-checkpoints",
        help="folder for checkpoints during training (about 1 GB each, two are kept)",
    )
    parser.add_argument("--base-model", default=defaults.base_model)
    parser.add_argument("--epochs", type=int, default=defaults.epochs)
    parser.add_argument("--batch-size", type=int, default=defaults.batch_size)
    parser.add_argument("--learning-rate", type=float, default=defaults.learning_rate)
    parser.add_argument("--warmup-share", type=warmup_share, default=defaults.warmup_share)
    parser.add_argument("--seed", type=int, default=defaults.seed)
    return parser.parse_args(arguments)


def main(arguments: list[str] | None = None) -> int:
    options = parse_arguments(arguments)
    settings = TrainingSettings(
        base_model=options.base_model,
        epochs=options.epochs,
        batch_size=options.batch_size,
        learning_rate=options.learning_rate,
        warmup_share=options.warmup_share,
        seed=options.seed,
    )
    files = TrainingFiles(options.train, options.validation, options.output, options.checkpoints)
    if not torch.cuda.is_available():
        print("No GPU found: training will be very slow.", file=sys.stderr)
    try:
        output_folder = train_and_save(settings, files)
    except TrainingDataError as error:
        print(error, file=sys.stderr)
        return 1
    print(f"Saved the fine-tuned model to {output_folder}")
    print(f"Copy that folder to models/finetuned/{output_folder.name} in the repository.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
