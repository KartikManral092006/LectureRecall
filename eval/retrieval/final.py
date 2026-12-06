import argparse
import json
import os
import shlex
import sys
from pathlib import Path

from ai_service.chunking import parse_chunk_config
from ai_service.search import SEARCH_MODES
from ai_service.settings import SettingsError
from eval.retrieval.experiment import SearchConfiguration
from eval.retrieval.run import (
    DEFAULT_OUTPUT_FOLDER,
    EvaluationRequest,
    read_evaluation_settings,
    run_from_command,
)
from eval.retrieval.validate import DEFAULT_QUESTIONS_FOLDER

REPEAT_REFUSED_MESSAGE = (
    "A final test result already exists: {folder}. The test set is used once: running it "
    "again after looking at its result turns it into a second dev set. If you must run it "
    "again, add --allow-repeat; the summary will say it was repeated."
)


def earlier_final_runs(output_folder: Path) -> list[Path]:
    runs = []
    for results_path in sorted(output_folder.glob("*/results.json")):
        document = json.loads(results_path.read_text(encoding="utf-8"))
        if document.get("question_set") == "test":
            runs.append(results_path.parent)
    return runs


def parse_arguments(arguments: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="python -m eval.retrieval.final",
        description="The final test result: run the one configuration chosen on the dev set "
        "on the test questions.",
    )
    parser.add_argument("--mode", required=True, choices=SEARCH_MODES)
    parser.add_argument("--chunk-config", required=True, help="for example 45s_overlap5s")
    parser.add_argument("--questions", type=Path, default=DEFAULT_QUESTIONS_FOLDER)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT_FOLDER)
    parser.add_argument(
        "--allow-repeat",
        action="store_true",
        help="run although a final test result already exists; the summary says so",
    )
    return parser.parse_args(arguments)


def main(arguments: list[str] | None = None) -> int:
    given_arguments = sys.argv[1:] if arguments is None else arguments
    options = parse_arguments(given_arguments)
    try:
        configuration = SearchConfiguration(parse_chunk_config(options.chunk_config), options.mode)
    except ValueError as error:
        print(f"Cannot run the evaluation: {error}", file=sys.stderr)
        return 1
    earlier_runs = earlier_final_runs(options.output)
    if earlier_runs and not options.allow_repeat:
        print(REPEAT_REFUSED_MESSAGE.format(folder=earlier_runs[-1]), file=sys.stderr)
        return 1
    try:
        settings = read_evaluation_settings(os.environ)
    except SettingsError as error:
        print(f"Cannot run the evaluation: {error}", file=sys.stderr)
        return 1
    request = EvaluationRequest(
        question_set_name="test",
        configurations=[configuration],
        questions_folder=options.questions,
        output_folder=options.output,
        command=shlex.join(["python", "-m", "eval.retrieval.final", *given_arguments]),
        repeated_final=bool(earlier_runs),
    )
    return run_from_command(request, settings)


if __name__ == "__main__":
    sys.exit(main())
