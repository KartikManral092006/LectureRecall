import argparse
import os
import platform
import shlex
import subprocess
import sys
import tempfile
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from importlib.metadata import version
from pathlib import Path
from typing import Any

from faster_whisper import WhisperModel
from faster_whisper.utils import download_model

from ai_service.programs import run_program
from ai_service.transcription import (
    extract_audio_arguments,
    load_whisper_model,
    read_glossary_terms,
)
from eval.asr.clips import EvaluationDataError, load_clips
from eval.asr.experiment import ConfigResult, prepare_clip, run_model
from eval.asr.report import RunInfo, write_run

DEFAULT_MODELS = "base,small,large-v3"
DEFAULT_CLIPS_FOLDER = Path("eval/data/asr")
DEFAULT_OUTPUT_FOLDER = Path("eval/results/asr")
DEFAULT_MODEL_FOLDER = Path("models/huggingface/hub")


@dataclass(frozen=True)
class EvaluationTools:
    download_models: Callable[[list[str]], None]
    load_model: Callable[[str], WhisperModel]
    convert_audio: Callable[[Path, Path], None]
    report_progress: Callable[[str], None]


def convert_to_wav(source: Path, destination: Path) -> None:
    run_program(extract_audio_arguments(source, destination))


def git_output(arguments: list[str]) -> str:
    completed = subprocess.run(["git", *arguments], capture_output=True, text=True, check=True)
    return completed.stdout.strip()


def git_state() -> dict[str, Any]:
    try:
        commit = git_output(["rev-parse", "--short", "HEAD"])
        uncommitted_changes = bool(git_output(["status", "--porcelain"]))
    except (OSError, subprocess.CalledProcessError):
        return {"commit": None, "uncommitted_changes": None}
    return {"commit": commit, "uncommitted_changes": uncommitted_changes}


def environment_description() -> dict[str, Any]:
    return {
        "platform": platform.platform(),
        "machine": platform.machine(),
        "processor": platform.processor(),
        "cpu_count": os.cpu_count(),
        "python": platform.python_version(),
        "faster_whisper": version("faster-whisper"),
        "ctranslate2": version("ctranslate2"),
        "jiwer": version("jiwer"),
    }


def parse_arguments(arguments: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="python -m eval.asr.run",
        description="Compare transcription models, each with and without the glossary prompt.",
    )
    parser.add_argument("--glossary", type=Path, required=True, help="data/glossary/<COURSE>.txt")
    parser.add_argument("--clips", type=Path, default=DEFAULT_CLIPS_FOLDER)
    parser.add_argument("--models", default=DEFAULT_MODELS, help="comma-separated model names")
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT_FOLDER)
    parser.add_argument("--model-folder", type=Path, default=DEFAULT_MODEL_FOLDER)
    return parser.parse_args(arguments)


def model_names(models_argument: str) -> list[str]:
    return [name.strip() for name in models_argument.split(",") if name.strip()]


def read_required_glossary(glossary_path: Path) -> list[str]:
    if not glossary_path.is_file():
        raise EvaluationDataError(f"glossary {glossary_path} does not exist")
    terms = read_glossary_terms(glossary_path)
    if not terms:
        raise EvaluationDataError(f"glossary {glossary_path} has no terms")
    return terms


def run_evaluation(options: argparse.Namespace, command: str, tools: EvaluationTools) -> Path:
    created_at = datetime.now(UTC)
    glossary_terms = read_required_glossary(options.glossary)
    clips = load_clips(options.clips)
    names = model_names(options.models)
    tools.download_models(names)
    with tempfile.TemporaryDirectory() as temporary_folder:
        prepared_clips = [
            prepare_clip(clip, Path(temporary_folder) / f"{clip.clip_id}.wav", tools.convert_audio)
            for clip in clips
        ]
        results: list[ConfigResult] = []
        for model_name in names:
            results += run_model(
                model_name, tools.load_model, prepared_clips, glossary_terms, tools.report_progress
            )
    run = RunInfo(
        created_at=created_at,
        command=command,
        git=git_state(),
        environment=environment_description(),
        clips_folder=str(options.clips),
        glossary_path=str(options.glossary),
        glossary_terms=glossary_terms,
        prepared_clips=prepared_clips,
        results=results,
    )
    return write_run(options.output, run)


def print_progress(message: str) -> None:
    print(message, file=sys.stderr, flush=True)


def download_models_into(model_folder: Path, names: list[str]) -> None:
    for name in names:
        print_progress(f"making sure {name} is downloaded into {model_folder}")
        try:
            download_model(name, cache_dir=str(model_folder))
        except (OSError, ValueError) as error:
            raise EvaluationDataError(f"could not download {name}: {error}") from error


def main(arguments: list[str] | None = None) -> int:
    given_arguments = sys.argv[1:] if arguments is None else arguments
    options = parse_arguments(given_arguments)
    command = shlex.join(["python", "-m", "eval.asr.run", *given_arguments])

    def download_models(names: list[str]) -> None:
        download_models_into(options.model_folder, names)

    def load_model(model_name: str) -> WhisperModel:
        print_progress(f"loading {model_name}")
        return load_whisper_model(model_name, download_root=str(options.model_folder))

    tools = EvaluationTools(download_models, load_model, convert_to_wav, print_progress)
    try:
        run_folder = run_evaluation(options, command, tools)
    except EvaluationDataError as error:
        print(f"Cannot run the evaluation: {error}", file=sys.stderr)
        return 1
    print(f"Wrote {run_folder / 'summary.md'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
