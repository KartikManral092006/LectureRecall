from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

from eval.formatting import code_version_line
from eval.records import FOLDER_TIME_FORMAT, write_json
from eval.retrieval.database import CourseLectures
from eval.retrieval.experiment import ConfigurationResult
from eval.retrieval.language import LANGUAGE_RULE, LANGUAGES
from eval.retrieval.metrics import (
    CORRECT_CHUNK_RULE,
    K_VALUES,
    MRR_RULE,
    RECALL_RULE,
    RESULTS_PER_QUESTION,
    RetrievalScores,
    reciprocal_rank,
)
from eval.retrieval.questions import QuestionSet
from eval.retrieval.report import (
    answerable_results,
    configuration_document,
    course_document,
    definitions_document,
    question_data_document,
    results_in_language,
    rounded,
    score_cells,
    scores_of,
    search_document,
    trace_markdown,
)

BASE = "base"
FINE_TUNED = "fine-tuned"
RANK_CHANGE_RULE = (
    "A question is better with the fine-tuned model when its first correct chunk is ranked "
    f"higher (any rank in the top {RESULTS_PER_QUESTION} beats none), worse when lower, and the "
    "same otherwise. Only answerable questions count."
)


@dataclass(frozen=True)
class ModelRun:
    role: str
    model_name: str
    results: list[ConfigurationResult]


@dataclass(frozen=True)
class Comparison:
    created_at: datetime
    command: str
    git: dict[str, Any]
    environment: dict[str, Any]
    question_set: QuestionSet
    courses: list[CourseLectures]
    reranker_model: str
    base: ModelRun
    fine_tuned: ModelRun
    training: dict[str, Any] | None


@dataclass(frozen=True)
class RankChange:
    question_id: str
    language: str
    base_rank: int | None
    fine_tuned_rank: int | None

    @property
    def kind(self) -> str:
        base_value = reciprocal_rank(self.base_rank)
        fine_tuned_value = reciprocal_rank(self.fine_tuned_rank)
        if fine_tuned_value > base_value:
            return "better"
        if fine_tuned_value < base_value:
            return "worse"
        return "same"


def mode_pairs(comparison: Comparison) -> list[tuple[ConfigurationResult, ConfigurationResult]]:
    return list(zip(comparison.base.results, comparison.fine_tuned.results, strict=True))


def rank_changes(base: ConfigurationResult, fine_tuned: ConfigurationResult) -> list[RankChange]:
    changes = []
    pairs = zip(
        answerable_results(base.questions), answerable_results(fine_tuned.questions), strict=True
    )
    for base_result, fine_tuned_result in pairs:
        if base_result.question.question_id != fine_tuned_result.question.question_id:
            raise ValueError("Both models must be scored on the same questions in the same order.")
        changes.append(
            RankChange(
                base_result.question.question_id,
                base_result.language,
                base_result.first_correct_rank,
                fine_tuned_result.first_correct_rank,
            )
        )
    return changes


def kind_counts(changes: list[RankChange]) -> dict[str, int]:
    kinds = [change.kind for change in changes]
    return {kind: kinds.count(kind) for kind in ("better", "worse", "same")}


def score_difference(fine_tuned: float | None, base: float | None) -> float | None:
    if fine_tuned is None or base is None:
        return None
    return fine_tuned - base


def scores_difference_document(
    base: RetrievalScores, fine_tuned: RetrievalScores
) -> dict[str, float | None]:
    document = {
        f"recall_at_{k}": rounded(score_difference(fine_tuned.recall[k], base.recall[k]))
        for k in K_VALUES
    }
    document["mrr"] = rounded(
        score_difference(fine_tuned.mean_reciprocal_rank, base.mean_reciprocal_rank)
    )
    return document


def difference_document(
    base: ConfigurationResult, fine_tuned: ConfigurationResult
) -> dict[str, Any]:
    changes = rank_changes(base, fine_tuned)
    return {
        "chunk_config": base.configuration.chunk_config.name,
        "mode": base.configuration.mode,
        "fine_tuned_minus_base": scores_difference_document(
            scores_of(answerable_results(base.questions)),
            scores_of(answerable_results(fine_tuned.questions)),
        ),
        "questions": kind_counts(changes),
        "changed_questions": [
            {
                "id": change.question_id,
                "language": change.language,
                "base_rank": change.base_rank,
                "fine_tuned_rank": change.fine_tuned_rank,
                "change": change.kind,
            }
            for change in changes
            if change.kind != "same"
        ],
    }


def run_document(run: ModelRun) -> dict[str, Any]:
    return {
        "role": run.role,
        "embedding_model": run.model_name,
        "configurations": [configuration_document(result) for result in run.results],
    }


def results_document(comparison: Comparison) -> dict[str, Any]:
    return {
        "area": "embeddings",
        "question_set": comparison.question_set.name,
        "final_test_result": False,
        "created_at": comparison.created_at.isoformat(),
        "command": comparison.command,
        "git": comparison.git,
        "environment": comparison.environment,
        "data": question_data_document(
            comparison.question_set, comparison.base.results[0].questions
        ),
        "courses": [course_document(course) for course in comparison.courses],
        "models": {
            "base": comparison.base.model_name,
            "fine_tuned": comparison.fine_tuned.model_name,
            "reranker": comparison.reranker_model,
        },
        "fine_tuned_training": comparison.training,
        "search": search_document(),
        "definitions": {**definitions_document(), "rank_change": RANK_CHANGE_RULE},
        "runs": [run_document(comparison.base), run_document(comparison.fine_tuned)],
        "differences": [
            difference_document(base, fine_tuned) for base, fine_tuned in mode_pairs(comparison)
        ],
    }


def points(difference: float | None) -> str:
    return "n/a" if difference is None else f"{difference * 100:+.1f} points"


def mrr_difference(difference: float | None) -> str:
    return "n/a" if difference is None else f"{difference:+.3f}"


def table_header(columns: list[str]) -> list[str]:
    return ["| " + " | ".join(columns) + " |", "|" + "---|" * len(columns)]


def score_columns() -> list[str]:
    return [*(f"recall@{k}" for k in K_VALUES), "MRR"]


def results_table(comparison: Comparison) -> list[str]:
    lines = table_header(["mode", "model", *score_columns(), "mean search time"])
    for base, fine_tuned in mode_pairs(comparison):
        for role, result in ((BASE, base), (FINE_TUNED, fine_tuned)):
            scores = scores_of(answerable_results(result.questions))
            lines.append(
                f"| {result.configuration.mode} | {role} | {score_cells(scores)} "
                f"| {result.mean_search_milliseconds:.0f} ms |"
            )
    return lines


def difference_table(comparison: Comparison) -> list[str]:
    lines = table_header(["mode", *score_columns(), "better", "same", "worse"])
    for base, fine_tuned in mode_pairs(comparison):
        document = difference_document(base, fine_tuned)
        difference = document["fine_tuned_minus_base"]
        counts = document["questions"]
        recalls = " | ".join(points(difference[f"recall_at_{k}"]) for k in K_VALUES)
        lines.append(
            f"| {document['mode']} | {recalls} | {mrr_difference(difference['mrr'])} "
            f"| {counts['better']} | {counts['same']} | {counts['worse']} |"
        )
    return lines


def language_section(comparison: Comparison, language: str) -> list[str]:
    first_results = comparison.base.results[0].questions
    count = len(results_in_language(first_results, language))
    heading = f"### {language.capitalize()} (answerable questions: {count})"
    if count == 0:
        return [heading, "", "No answerable questions in this language.", ""]
    lines = [heading, "", *table_header(["mode", "model", *score_columns()])]
    for base, fine_tuned in mode_pairs(comparison):
        for role, result in ((BASE, base), (FINE_TUNED, fine_tuned)):
            scores = scores_of(results_in_language(result.questions, language))
            lines.append(f"| {result.configuration.mode} | {role} | {score_cells(scores)} |")
    return [*lines, ""]


def rank_text(rank: int | None) -> str:
    return "none" if rank is None else str(rank)


def changed_question_lines(comparison: Comparison) -> list[str]:
    lines = []
    for base, fine_tuned in mode_pairs(comparison):
        changed = [change for change in rank_changes(base, fine_tuned) if change.kind != "same"]
        lines += [f"### {base.configuration.mode}", ""]
        lines += [
            f"- {change.question_id} ({change.language}): rank {rank_text(change.base_rank)} with "
            f"base, {rank_text(change.fine_tuned_rank)} fine-tuned, {change.kind}"
            for change in changed
        ] or ["None."]
        lines.append("")
    return lines


def removal_text(leakage: dict[str, Any]) -> str:
    removed = leakage["removed"]
    return (
        f"the leakage filter removed {leakage['removed_total']} (exact match with a dev or test "
        f"question {removed['exact_eval_match']}, near-duplicate text "
        f"{removed['near_eval_match']}, embedding similarity above "
        f"{leakage['similarity_threshold']} {removed['similar_eval_embedding']}, duplicate "
        f"synthetic question {removed['synthetic_duplicate']})"
    )


def training_lines(training: dict[str, Any] | None) -> list[str]:
    if training is None:
        return ["- Fine-tuning record: no training_settings.json in the fine-tuned model folder."]
    settings = training["settings"]
    data = training["data"]
    lines = [
        f"- Fine-tuned from `{training['base_model']}`: {settings['epochs']} epochs, batch size "
        f"{settings['batch_size']}, learning rate {settings['learning_rate']}, warmup share "
        f"{settings['warmup_share']}, seed {settings['seed']}; {data['train_pairs']} training "
        f"pairs, {data['validation_pairs']} validation pairs; kept checkpoint "
        f"{training['best_checkpoint']} (lowest validation loss); "
        f"{training['environment']['gpu'] or 'no GPU'}, {training['training_seconds']} s.",
    ]
    manifest = data["training_set_manifest"]
    if manifest is not None:
        source = manifest["source"]
        lines.append(
            f"- Training set: {source['questions']} synthetic questions for "
            f"{source['chunks_with_questions']} chunks from {', '.join(source['llm_models'])}; "
            f"{removal_text(manifest['leakage_filter'])}."
        )
    return lines


def data_lines(comparison: Comparison) -> list[str]:
    data = question_data_document(comparison.question_set, comparison.base.results[0].questions)
    languages = ", ".join(
        f"{language} {count}" for language, count in data["answerable_by_language"].items()
    )
    courses = "; ".join(
        f"{course.code} ({len(course.transcribed_numbers)} transcribed lectures, index version "
        f"{course.index_version})"
        for course in comparison.courses
    )
    chunk_config = comparison.base.results[0].configuration.chunk_config.name
    return [
        f"- Questions: `{data['questions_file']}` (sha256 {data['sha256'][:12]}), "
        f"{data['questions']} questions: {data['answerable']} answerable ({languages}), "
        f"{data['not_covered']} not covered. Recall and MRR use the answerable questions only.",
        f"- Courses: {courses}.",
        f"- Models: base `{comparison.base.model_name}`, fine-tuned "
        f"`{comparison.fine_tuned.model_name}`, reranker `{comparison.reranker_model}`. Both "
        f"embedding models search the same {chunk_config} chunks.",
        *training_lines(comparison.training),
        f"- Machine: {comparison.environment['platform']}, "
        f"{comparison.environment['cpu_count']} CPUs.",
        f"- Command: `{comparison.command}`",
        code_version_line(comparison.git),
        "",
    ]


def one_question_points(comparison: Comparison) -> str:
    count = len(answerable_results(comparison.base.results[0].questions))
    return "n/a" if count == 0 else f"{100 / count:.1f}"


def results_lines(comparison: Comparison) -> list[str]:
    return [
        "## Results",
        "",
        *results_table(comparison),
        "",
        "Mean search time is per question, after one untimed search per course and mode.",
        "",
    ]


def difference_lines(comparison: Comparison) -> list[str]:
    return [
        "## Fine-tuned minus base",
        "",
        *difference_table(comparison),
        "",
        f"Recall differences are in percentage points; one answerable question is "
        f"{one_question_points(comparison)} points. better, same and worse count answerable "
        "questions by the rank of their first correct chunk.",
        "",
    ]


def definition_lines() -> list[str]:
    return [
        "## Definitions",
        "",
        f"- {CORRECT_CHUNK_RULE}",
        f"- {RECALL_RULE}",
        f"- {MRR_RULE}",
        f"- {RANK_CHANGE_RULE}",
        f"- Language: {LANGUAGE_RULE}",
        "",
    ]


def summary_markdown(comparison: Comparison) -> str:
    created = comparison.created_at.strftime("%Y-%m-%d %H:%M")
    lines = [
        f"# Base and fine-tuned embedding models on the dev set, {created} UTC",
        "",
        *data_lines(comparison),
        *results_lines(comparison),
        *difference_lines(comparison),
        "## By language",
        "",
    ]
    for language in LANGUAGES:
        lines += language_section(comparison, language)
    lines += [
        "## Questions whose rank changed",
        "",
        *changed_question_lines(comparison),
        *definition_lines(),
        "The questions and the retrieved chunk text for each model and mode, worst questions "
        "first, are in `traces/`, which is not committed.",
        "",
    ]
    return "\n".join(lines)


def trace_title(run: ModelRun, result: ConfigurationResult) -> str:
    return f"{run.role} model ({run.model_name}), {result.configuration.label}, dev set"


def write_comparison(output_root: Path, comparison: Comparison) -> Path:
    run_folder = output_root / comparison.created_at.strftime(FOLDER_TIME_FORMAT)
    run_folder.mkdir(parents=True)
    write_json(run_folder / "results.json", results_document(comparison))
    (run_folder / "summary.md").write_text(summary_markdown(comparison), encoding="utf-8")
    traces_folder = run_folder / "traces"
    traces_folder.mkdir()
    for run in (comparison.base, comparison.fine_tuned):
        for result in run.results:
            path = traces_folder / f"{run.role}-{result.configuration.slug}.md"
            path.write_text(trace_markdown(trace_title(run, result), result), encoding="utf-8")
    return run_folder
