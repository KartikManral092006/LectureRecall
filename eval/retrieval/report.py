from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

from ai_service.search import CANDIDATES_PER_LIST, RERANK_CANDIDATES, RRF_K, ChunkScores
from eval.records import FOLDER_TIME_FORMAT, file_sha256, write_json
from eval.retrieval.database import CourseLectures
from eval.retrieval.experiment import ConfigurationResult, QuestionResult, RetrievedChunk
from eval.retrieval.language import LANGUAGE_RULE, LANGUAGES
from eval.retrieval.metrics import (
    CORRECT_CHUNK_RULE,
    K_VALUES,
    MRR_RULE,
    RECALL_RULE,
    RESULTS_PER_QUESTION,
    RetrievalScores,
    score_ranks,
)
from eval.retrieval.questions import AnswerRange, QuestionSet


@dataclass(frozen=True)
class RunInfo:
    created_at: datetime
    command: str
    git: dict[str, Any]
    environment: dict[str, Any]
    question_set: QuestionSet
    courses: list[CourseLectures]
    embedding_model: str
    reranker_model: str
    results: list[ConfigurationResult]
    repeated_final: bool = False

    @property
    def is_final(self) -> bool:
        return self.question_set.name == "test"


def answerable_results(results: tuple[QuestionResult, ...]) -> list[QuestionResult]:
    return [result for result in results if result.question.answerable]


def scores_of(results: list[QuestionResult]) -> RetrievalScores:
    return score_ranks([result.first_correct_rank for result in results])


def results_in_language(results: tuple[QuestionResult, ...], language: str) -> list[QuestionResult]:
    return [result for result in answerable_results(results) if result.language == language]


def rounded(value: float | None) -> float | None:
    return None if value is None else round(value, 4)


def scores_document(scores: RetrievalScores) -> dict[str, Any]:
    document: dict[str, Any] = {"questions": scores.question_count}
    for k in K_VALUES:
        document[f"recall_at_{k}"] = rounded(scores.recall[k])
    document["mrr"] = rounded(scores.mean_reciprocal_rank)
    return document


def chunk_scores_document(scores: ChunkScores) -> dict[str, float]:
    values = {
        "keyword": scores.keyword,
        "vector": scores.vector,
        "fused": scores.fused,
        "rerank": scores.rerank,
    }
    return {name: round(value, 4) for name, value in values.items() if value is not None}


def hit_document(chunk: RetrievedChunk) -> dict[str, Any]:
    return {
        "chunk_id": chunk.chunk_id,
        "lecture_number": chunk.lecture_number,
        "start_seconds": round(chunk.start_seconds, 3),
        "end_seconds": round(chunk.end_seconds, 3),
        "correct": chunk.correct,
        "scores": chunk_scores_document(chunk.scores),
    }


def question_document(result: QuestionResult) -> dict[str, Any]:
    return {
        "id": result.question.question_id,
        "language": result.language,
        "answerable": result.question.answerable,
        "first_correct_rank": result.first_correct_rank,
        "search_milliseconds": round(1000 * result.search_seconds, 1),
        "hits": [hit_document(chunk) for chunk in result.retrieved],
    }


def configuration_document(result: ConfigurationResult) -> dict[str, Any]:
    return {
        "chunk_config": result.configuration.chunk_config.name,
        "mode": result.configuration.mode,
        "chunks": result.chunks.count,
        "mean_chunk_seconds": rounded(result.chunks.mean_seconds),
        "mean_search_milliseconds": round(result.mean_search_milliseconds, 1),
        "answerable": scores_document(scores_of(answerable_results(result.questions))),
        "by_language": {
            language: scores_document(scores_of(results_in_language(result.questions, language)))
            for language in LANGUAGES
        },
        "questions": [question_document(question) for question in result.questions],
    }


def course_document(course: CourseLectures) -> dict[str, Any]:
    return {
        "code": course.code,
        "id": course.course_id,
        "index_version": course.index_version,
        "lectures": len(course.lectures),
        "transcribed_lectures": len(course.transcribed_numbers),
        "transcript_models": course.transcript_models,
    }


def question_data_document(
    question_set: QuestionSet, first_results: tuple[QuestionResult, ...]
) -> dict[str, Any]:
    questions = question_set.questions
    answerable = [question for question in questions if question.answerable]
    return {
        "questions_file": str(question_set.path),
        "sha256": file_sha256(question_set.path),
        "questions": len(questions),
        "answerable": len(answerable),
        "not_covered": len(questions) - len(answerable),
        "answerable_by_language": {
            language: len(results_in_language(first_results, language)) for language in LANGUAGES
        },
    }


def data_document(run: RunInfo) -> dict[str, Any]:
    return question_data_document(run.question_set, run.results[0].questions)


def search_document() -> dict[str, Any]:
    return {
        "results_per_question": RESULTS_PER_QUESTION,
        "candidates_per_list": CANDIDATES_PER_LIST,
        "rerank_candidates": RERANK_CANDIDATES,
        "rrf_k": RRF_K,
    }


def definitions_document() -> dict[str, str]:
    return {
        "correct_chunk": CORRECT_CHUNK_RULE,
        "recall_at_k": RECALL_RULE,
        "mrr": MRR_RULE,
        "language": LANGUAGE_RULE,
    }


def results_document(run: RunInfo) -> dict[str, Any]:
    return {
        "area": "retrieval",
        "question_set": run.question_set.name,
        "final_test_result": run.is_final,
        "repeated_final": run.repeated_final,
        "created_at": run.created_at.isoformat(),
        "command": run.command,
        "git": run.git,
        "environment": run.environment,
        "data": data_document(run),
        "courses": [course_document(course) for course in run.courses],
        "models": {"embedding": run.embedding_model, "reranker": run.reranker_model},
        "search": search_document(),
        "definitions": definitions_document(),
        "configurations": [configuration_document(result) for result in run.results],
    }


def percent(rate: float | None) -> str:
    return "n/a" if rate is None else f"{rate * 100:.1f}%"


def mrr_cell(value: float | None) -> str:
    return "n/a" if value is None else f"{value:.3f}"


def score_cells(scores: RetrievalScores) -> str:
    recalls = " | ".join(percent(scores.recall[k]) for k in K_VALUES)
    return f"{recalls} | {mrr_cell(scores.mean_reciprocal_rank)}"


def score_header(last_columns: list[str]) -> list[str]:
    columns = ["chunk config", "mode", *(f"recall@{k}" for k in K_VALUES), "MRR", *last_columns]
    return ["| " + " | ".join(columns) + " |", "|" + "---|" * len(columns)]


def configuration_table(run: RunInfo) -> list[str]:
    lines = score_header(["mean search time"])
    for result in run.results:
        scores = scores_of(answerable_results(result.questions))
        lines.append(
            f"| {result.configuration.chunk_config.name} | {result.configuration.mode} "
            f"| {score_cells(scores)} | {result.mean_search_milliseconds:.0f} ms |"
        )
    return lines


def chunk_table(run: RunInfo) -> list[str]:
    lines = ["| chunk config | chunks | mean chunk length |", "|---|---|---|"]
    seen: set[str] = set()
    for result in run.results:
        name = result.configuration.chunk_config.name
        if name in seen:
            continue
        seen.add(name)
        mean_seconds = result.chunks.mean_seconds
        length = "n/a" if mean_seconds is None else f"{mean_seconds:.1f} s"
        lines.append(f"| {name} | {result.chunks.count} | {length} |")
    return lines


def language_section(run: RunInfo, language: str) -> list[str]:
    count = len(results_in_language(run.results[0].questions, language))
    heading = f"### {language.capitalize()} (answerable questions: {count})"
    if count == 0:
        return [heading, "", "No answerable questions in this language.", ""]
    lines = [heading, "", *score_header([])]
    for result in run.results:
        scores = scores_of(results_in_language(result.questions, language))
        lines.append(
            f"| {result.configuration.chunk_config.name} | {result.configuration.mode} "
            f"| {score_cells(scores)} |"
        )
    return [*lines, ""]


def missed_question_ids(result: ConfigurationResult) -> set[str]:
    return {
        question.question.question_id
        for question in answerable_results(result.questions)
        if question.first_correct_rank is None
    }


def missed_by_every_configuration(run: RunInfo) -> list[QuestionResult]:
    missed_ids = missed_question_ids(run.results[0])
    for result in run.results[1:]:
        missed_ids &= missed_question_ids(result)
    return [
        question
        for question in answerable_results(run.results[0].questions)
        if question.question.question_id in missed_ids
    ]


def missed_lines(run: RunInfo) -> list[str]:
    missed = missed_by_every_configuration(run)
    if not missed:
        return ["None."]
    return [f"- {result.question.question_id} ({result.language})" for result in missed]


def title_lines(run: RunInfo) -> list[str]:
    created = run.created_at.strftime("%Y-%m-%d %H:%M")
    if not run.is_final:
        return [f"# Retrieval evaluation on the dev set, {created} UTC", ""]
    configuration = run.results[0].configuration
    lines = [
        f"# FINAL TEST RESULT: retrieval on the test set, {created} UTC",
        "",
        f"**This is the final test result** for {configuration.label}, the configuration chosen "
        "on the dev set. The test set must not be used to change that choice.",
        "",
    ]
    if run.repeated_final:
        lines += ["**Repeated:** an earlier final test result exists in the same folder.", ""]
    return lines


def data_lines(run: RunInfo) -> list[str]:
    data = data_document(run)
    languages = ", ".join(
        f"{language} {count}" for language, count in data["answerable_by_language"].items()
    )
    courses = "; ".join(
        f"{course.code} ({len(course.transcribed_numbers)} transcribed lectures, index version "
        f"{course.index_version})"
        for course in run.courses
    )
    one_question = 100 / data["answerable"] if data["answerable"] else 0
    return [
        f"- Questions: `{data['questions_file']}` (sha256 {data['sha256'][:12]}), "
        f"{data['questions']} questions: {data['answerable']} answerable ({languages}), "
        f"{data['not_covered']} not covered. Recall and MRR use the answerable questions only; "
        f"one question is {one_question:.1f} percentage points of recall.",
        f"- Courses: {courses}.",
        f"- Models: embedding `{run.embedding_model}`, reranker `{run.reranker_model}`.",
        f"- Machine: {run.environment['platform']}, {run.environment['cpu_count']} CPUs.",
        f"- Command: `{run.command}`",
        f"- Code: commit {run.git.get('commit')}"
        + (" with uncommitted changes" if run.git.get("uncommitted_changes") else ""),
        "",
    ]


def summary_markdown(run: RunInfo) -> str:
    lines = [
        *title_lines(run),
        *data_lines(run),
        "## Every configuration",
        "",
        *configuration_table(run),
        "",
        "Mean search time is per question, after one untimed search per course and "
        "configuration (which builds the keyword index).",
        "",
        "## Chunk configurations",
        "",
        *chunk_table(run),
        "",
        "## By language",
        "",
    ]
    for language in LANGUAGES:
        lines += language_section(run, language)
    lines += [
        f"## Answerable questions with no correct chunk in the top {RESULTS_PER_QUESTION} "
        "of any configuration",
        "",
        *missed_lines(run),
        "",
        "## Definitions",
        "",
        f"- {CORRECT_CHUNK_RULE}",
        f"- {RECALL_RULE}",
        f"- {MRR_RULE}",
        f"- Language: {LANGUAGE_RULE}",
        "",
        "The questions and the retrieved chunk text for every configuration, worst questions "
        "first, are in `traces/`, which is not committed.",
        "",
    ]
    return "\n".join(lines)


def range_text(answer_range: AnswerRange) -> str:
    return (
        f"lecture {answer_range.lecture_number}, "
        f"{answer_range.start_seconds:g}-{answer_range.end_seconds:g} s"
    )


def worst_first_key(result: QuestionResult) -> tuple[int, int]:
    if result.first_correct_rank is None:
        return (0, 0)
    return (1, -result.first_correct_rank)


def trace_hit_lines(result: QuestionResult) -> list[str]:
    lines = []
    for rank, chunk in enumerate(result.retrieved, start=1):
        verdict = "correct" if chunk.correct else "wrong"
        scores = ", ".join(
            f"{name} {value}" for name, value in chunk_scores_document(chunk.scores).items()
        )
        lines.append(
            f"{rank}. **{verdict}**, lecture {chunk.lecture_number}, "
            f"{chunk.start_seconds:.0f}-{chunk.end_seconds:.0f} s ({scores}): {chunk.text}"
        )
    return lines or ["No results."]


def trace_question_lines(result: QuestionResult) -> list[str]:
    rank = result.first_correct_rank
    ranges = "; ".join(range_text(answer_range) for answer_range in result.question.ranges)
    return [
        f"## {result.question.question_id} ({result.language}), first correct rank: "
        f"{'none' if rank is None else rank}",
        "",
        f"Question: {result.question.text}",
        "",
        f"Correct: {ranges or 'not covered by the lectures'}",
        "",
        *trace_hit_lines(result),
        "",
    ]


def trace_markdown(title: str, result: ConfigurationResult) -> str:
    answerable = sorted(answerable_results(result.questions), key=worst_first_key)
    not_covered = [question for question in result.questions if not question.question.answerable]
    lines = [
        f"# {title}",
        "",
        "Answerable questions come first, worst first: no correct chunk, then the largest rank. "
        "Not-covered questions follow.",
        "",
    ]
    for question in [*answerable, *not_covered]:
        lines += trace_question_lines(question)
    return "\n".join(lines)


def write_traces(run_folder: Path, run: RunInfo) -> None:
    traces_folder = run_folder / "traces"
    traces_folder.mkdir()
    for result in run.results:
        path = traces_folder / f"{result.configuration.slug}.md"
        title = f"{result.configuration.label}, {run.question_set.name} set"
        path.write_text(trace_markdown(title, result), encoding="utf-8")


def write_run(output_root: Path, run: RunInfo) -> Path:
    run_folder = output_root / run.created_at.strftime(FOLDER_TIME_FORMAT)
    run_folder.mkdir(parents=True)
    write_json(run_folder / "results.json", results_document(run))
    (run_folder / "summary.md").write_text(summary_markdown(run), encoding="utf-8")
    write_traces(run_folder, run)
    return run_folder
