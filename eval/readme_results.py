import argparse
import json
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any

from eval.formatting import percent

DEFAULT_RESULTS_ROOT = Path("eval/results")
DEFAULT_README = Path("README.md")
SECTION_START = "<!-- results:start -->"
SECTION_END = "<!-- results:end -->"
K_VALUES = (1, 5, 10)

Document = dict[str, Any]


class ReadmeResultsError(Exception):
    pass


def newest_results(
    area_folder: Path, accept: Callable[[Document], bool]
) -> tuple[Path, Document] | None:
    if not area_folder.is_dir():
        return None
    for run_folder in sorted(area_folder.iterdir(), reverse=True):
        results_path = run_folder / "results.json"
        if results_path.is_file():
            document = json.loads(results_path.read_text(encoding="utf-8"))
            if accept(document):
                return run_folder, document
    return None


def is_final_test_result(document: Document) -> bool:
    return document.get("final_test_result") is True and document.get("question_set") == "test"


def any_run(document: Document) -> bool:
    return True


def source_line(run_folder: Path, document: Document) -> str:
    summary = (run_folder / "summary.md").as_posix()
    return f"From [{summary}]({summary}), run on {document['created_at'][:10]} (UTC)."


def scores_cells(scores: Document) -> str:
    recalls = " | ".join(percent(scores.get(f"recall_at_{k}")) for k in K_VALUES)
    mrr = scores.get("mrr")
    return f"{scores['questions']} | {recalls} | {'n/a' if mrr is None else f'{mrr:.3f}'}"


SCORES_HEADER = "questions | recall@1 | recall@5 | recall@10 | MRR"
SCORES_RULE = "---|---|---|---|---"


def not_run_lines(command: str) -> list[str]:
    return [f"Not run yet. Command: `{command}`"]


def transcription_rows(document: Document) -> list[str]:
    rows = [
        "| model | glossary prompt | WER | WER before script folding | term error rate | "
        "real-time factor |",
        "|---|---|---|---|---|---|",
    ]
    for configuration in document["configurations"]:
        rows.append(
            f"| {configuration['model']} | {'yes' if configuration['glossary_prompt'] else 'no'} "
            f"| {percent(configuration['wer_after_script_normalization']['wer'])} "
            f"| {percent(configuration['wer_before_script_normalization']['wer'])} "
            f"| {percent(configuration['terms']['term_error_rate'])} "
            f"| {configuration['real_time_factor']:.2f} |"
        )
    return rows


def transcription_lines(area_folder: Path) -> list[str]:
    found = newest_results(area_folder, any_run)
    if found is None:
        return not_run_lines("python -m eval.asr.run")
    run_folder, document = found
    data = document["data"]
    return [
        source_line(run_folder, document),
        f"{data['clip_count']} hand-transcribed clips, {data['audio_seconds'] / 60:.1f} minutes "
        "of audio. Lower is better in every column.",
        "",
        *transcription_rows(document),
    ]


def retrieval_rows(document: Document) -> list[str]:
    rows = [f"| chunks | mode | questions in | {SCORES_HEADER} |", f"|---|---|---|{SCORES_RULE}|"]
    for configuration in document["configurations"]:
        rows.append(
            f"| {configuration['chunk_config']} | {configuration['mode']} | all languages "
            f"| {scores_cells(configuration['answerable'])} |"
        )
        for language, scores in configuration["by_language"].items():
            rows.append(f"| | | {language} | {scores_cells(scores)} |")
    return rows


def retrieval_lines(area_folder: Path) -> list[str]:
    found = newest_results(area_folder, is_final_test_result)
    if found is None:
        return not_run_lines("python -m eval.retrieval.final --mode <mode> --chunk-config <name>")
    run_folder, document = found
    return [
        source_line(run_folder, document),
        "Test questions, used once with the configuration chosen on the dev questions.",
        "",
        *retrieval_rows(document),
    ]


def fine_tuning_rows(document: Document) -> list[str]:
    rows = [f"| model | chunks | mode | {SCORES_HEADER} |", f"|---|---|---|{SCORES_RULE}|"]
    for run in document["runs"]:
        for configuration in run["configurations"]:
            rows.append(
                f"| {run['role']}: {run['embedding_model']} | {configuration['chunk_config']} "
                f"| {configuration['mode']} | {scores_cells(configuration['answerable'])} |"
            )
    return rows


def fine_tuning_lines(area_folder: Path) -> list[str]:
    found = newest_results(area_folder, any_run)
    if found is None:
        return not_run_lines(
            "python -m eval.retrieval.compare_embeddings --fine-tuned-model <path>"
        )
    run_folder, document = found
    return [
        source_line(run_folder, document),
        "Dev questions only: the fine-tuned model has not been measured on the test questions.",
        "",
        *fine_tuning_rows(document),
    ]


def count_rate(rate: float | None, count: int, total: int) -> str:
    return f"{percent(rate)} ({count} of {total})"


def judge_rows(quality: Document | None) -> list[str]:
    if quality is None:
        return ["| answer quality | not judged |"]
    rows = [
        f"| judge scored 1 for {criterion} | {percent(rate)} |"
        for criterion, rate in quality["share_scored_1"].items()
    ]
    every = quality["share_scored_1_on_every_criterion"]
    return [*rows, f"| judge scored 1 on every criterion | {percent(every)} |"]


def answer_rows(document: Document) -> list[str]:
    refusals = document["refusals"]
    cost = document["cost"]["mean_cost_usd_per_question"]
    latency = document["latency"]["mean_latency_milliseconds"]
    return [
        "| measure | value |",
        "|---|---|",
        f"| answerable questions with a correct chunk in the top 5 "
        f"| {percent(document['retrieval']['answerable'].get('recall_at_5'))} |",
        "| not-covered questions refused | "
        + count_rate(
            refusals["correct_refusal_rate"],
            refusals["correct_refusals"],
            refusals["not_covered_questions"],
        )
        + " |",
        "| answerable questions refused | "
        + count_rate(
            refusals["wrong_refusal_rate"],
            refusals["wrong_refusals"],
            refusals["answerable_questions"],
        )
        + " |",
        *judge_rows(document["answer_quality"]),
        f"| average cost per question | {'n/a' if cost is None else f'${cost}'} |",
        f"| average latency | {'n/a' if latency is None else f'{latency:.0f} ms'} |",
    ]


def answer_lines(area_folder: Path) -> list[str]:
    found = newest_results(area_folder, is_final_test_result)
    if found is None:
        return not_run_lines(
            "python -m eval.final --judge-validation eval/results/judge/<UTC time>"
        )
    run_folder, document = found
    models = document["models"]
    return [
        source_line(run_folder, document),
        f"Test questions, used once. LLM `{models['llm']}`, judge `{models['judge']}`, checked "
        "against the owner's own labels before this run.",
        "",
        *answer_rows(document),
    ]


def results_section(results_root: Path) -> str:
    lines = [
        SECTION_START,
        "## Results",
        "",
        "Generated by `python -m eval.readme_results` from the files in `eval/results/`; no "
        "number here is typed by hand.",
        "",
        "### Transcription",
        "",
        *transcription_lines(results_root / "asr"),
        "",
        "### Retrieval (final test result)",
        "",
        *retrieval_lines(results_root / "retrieval"),
        "",
        "### Embedding fine-tuning",
        "",
        *fine_tuning_lines(results_root / "embeddings"),
        "",
        "### Answers (final test result)",
        "",
        *answer_lines(results_root / "final"),
        SECTION_END,
    ]
    return "\n".join(lines)


def replace_section(readme_text: str, section: str) -> str:
    start = readme_text.find(SECTION_START)
    end = readme_text.find(SECTION_END)
    if start == -1 or end == -1 or end < start:
        raise ReadmeResultsError(f"README.md needs {SECTION_START} and {SECTION_END} lines.")
    return readme_text[:start] + section + readme_text[end + len(SECTION_END) :]


def parse_arguments(arguments: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="python -m eval.readme_results",
        description="Copy the newest results from eval/results/ into the README results tables.",
    )
    parser.add_argument("--results", type=Path, default=DEFAULT_RESULTS_ROOT)
    parser.add_argument("--readme", type=Path, default=DEFAULT_README)
    parser.add_argument(
        "--check", action="store_true", help="only check that README.md is up to date"
    )
    return parser.parse_args(arguments)


def main(arguments: list[str] | None = None) -> int:
    options = parse_arguments(sys.argv[1:] if arguments is None else arguments)
    readme_text = options.readme.read_text(encoding="utf-8")
    try:
        updated = replace_section(readme_text, results_section(options.results))
    except ReadmeResultsError as error:
        print(error, file=sys.stderr)
        return 1
    if options.check:
        if updated != readme_text:
            print("README.md results are out of date: run python -m eval.readme_results")
            return 1
        print("README.md results match eval/results/.")
        return 0
    options.readme.write_text(updated, encoding="utf-8")
    print(f"updated {options.readme}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
