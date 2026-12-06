from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

from ai_service.refusal import REFUSAL_SCORE_NAMES, should_refuse
from eval.answers.thresholds import (
    SUGGESTION_RULE,
    ScoredQuestion,
    ThresholdRow,
    suggested_row,
    threshold_row,
    threshold_rows,
)
from eval.records import FOLDER_TIME_FORMAT, file_sha256, write_json
from eval.retrieval.database import CourseLectures
from eval.retrieval.experiment import QuestionResult, SearchConfiguration
from eval.retrieval.metrics import RESULTS_PER_QUESTION
from eval.retrieval.questions import QuestionSet
from eval.retrieval.report import course_document

THRESHOLD_DIGITS = 4


@dataclass(frozen=True)
class RefusalRun:
    created_at: datetime
    command: str
    git: dict[str, Any]
    environment: dict[str, Any]
    question_set: QuestionSet
    courses: list[CourseLectures]
    embedding_model: str
    reranker_model: str
    configuration: SearchConfiguration
    current_threshold: float
    results: tuple[QuestionResult, ...]
    scored: list[ScoredQuestion]

    @property
    def rows(self) -> list[ThresholdRow]:
        return threshold_rows(self.scored)

    @property
    def suggestion(self) -> ThresholdRow:
        return suggested_row(self.rows)

    @property
    def current(self) -> ThresholdRow:
        return threshold_row(self.scored, self.current_threshold)

    @property
    def score_name(self) -> str:
        return REFUSAL_SCORE_NAMES[self.configuration.mode]


def refusal_rule(run: RefusalRun) -> str:
    return (
        f"A question is refused when the best {run.score_name} among its top "
        f"{RESULTS_PER_QUESTION} results is below the threshold, or when search returns nothing."
    )


def row_document(row: ThresholdRow) -> dict[str, Any]:
    return {
        "threshold": round(row.threshold, THRESHOLD_DIGITS),
        "correct_refusals": row.correct_refusals,
        "not_covered": row.not_covered_count,
        "wrongly_refused_answerable": row.wrong_refusals,
        "answerable": row.answerable_count,
        "correct_refusal_rate": round(row.correct_refusal_rate, 4),
        "wrongly_refused_rate": round(row.wrong_refusal_rate, 4),
        "balance": round(row.balance, 4),
    }


def question_document(question: ScoredQuestion) -> dict[str, Any]:
    return {
        "question_id": question.question_id,
        "answerable": question.answerable,
        "score": None if question.score is None else round(question.score, THRESHOLD_DIGITS),
        "first_correct_rank": question.first_correct_rank,
    }


def results_document(run: RefusalRun) -> dict[str, Any]:
    questions = run.question_set.questions
    answerable_count = sum(question.answerable for question in questions)
    return {
        "area": "refusal",
        "question_set": run.question_set.name,
        "created_at": run.created_at.isoformat(),
        "command": run.command,
        "git": run.git,
        "environment": run.environment,
        "data": {
            "questions_file": str(run.question_set.path),
            "sha256": file_sha256(run.question_set.path),
            "questions": len(questions),
            "answerable": answerable_count,
            "not_covered": len(questions) - answerable_count,
        },
        "courses": [course_document(course) for course in run.courses],
        "models": {"embedding": run.embedding_model, "reranker": run.reranker_model},
        "search": {
            "chunk_config": run.configuration.chunk_config.name,
            "mode": run.configuration.mode,
            "results_per_question": RESULTS_PER_QUESTION,
            "refusal_score": run.score_name,
        },
        "rules": {"refusal": refusal_rule(run), "suggestion": SUGGESTION_RULE},
        "current": row_document(run.current),
        "suggested": row_document(run.suggestion),
        "thresholds": [row_document(row) for row in run.rows],
        "questions": [question_document(question) for question in run.scored],
    }


def count_cell(count: int, total: int) -> str:
    return f"{count}/{total} ({100 * count / total:.1f}%)"


def row_cells(row: ThresholdRow) -> str:
    return (
        f"{row.threshold:.{THRESHOLD_DIGITS}f} | "
        f"{count_cell(row.correct_refusals, row.not_covered_count)} | "
        f"{count_cell(row.wrong_refusals, row.answerable_count)} | {row.balance:.3f}"
    )


def question_ids(questions: list[ScoredQuestion]) -> str:
    return ", ".join(question.question_id for question in questions) or "none"


def data_lines(run: RefusalRun) -> list[str]:
    document = results_document(run)
    data = document["data"]
    courses = "; ".join(
        f"{course.code} (index version {course.index_version})" for course in run.courses
    )
    return [
        f"- Questions: `{data['questions_file']}` (sha256 {data['sha256'][:12]}), "
        f"{data['questions']} questions: {data['answerable']} answerable, "
        f"{data['not_covered']} not covered. One answerable question is "
        f"{100 / data['answerable']:.1f} percentage points of the wrongly-refused rate, one "
        f"not-covered question {100 / data['not_covered']:.1f} points of the correct-refusal rate.",
        f"- Courses: {courses}.",
        f"- Search: {run.configuration.label}, the answer configuration "
        "(`AnswerConfig` in `ai_service/answers.py`).",
        f"- Models: embedding `{run.embedding_model}`, reranker `{run.reranker_model}`.",
        f"- Command: `{run.command}`",
        f"- Code: commit {run.git.get('commit')}"
        + (" with uncommitted changes" if run.git.get("uncommitted_changes") else ""),
        "",
    ]


def outcome_lines(run: RefusalRun) -> list[str]:
    threshold = run.suggestion.threshold
    refused = [question for question in run.scored if should_refuse(question.score, threshold)]
    wrongly_refused = [question for question in refused if question.answerable]
    missed_refusals = [
        question
        for question in run.scored
        if not question.answerable and not should_refuse(question.score, threshold)
    ]
    unfindable = [
        question
        for question in run.scored
        if question.answerable and question.first_correct_rank is None
    ]
    return [
        "At the suggested threshold:",
        "",
        f"- Answerable questions refused: {question_ids(wrongly_refused)}",
        f"- Not-covered questions not refused: {question_ids(missed_refusals)}",
        f"- Answerable questions with no correct chunk in the top {RESULTS_PER_QUESTION} "
        f"(at any threshold): {question_ids(unfindable)}",
        "",
    ]


def summary_markdown(run: RefusalRun) -> str:
    created = run.created_at.strftime("%Y-%m-%d %H:%M")
    header = "| | threshold | correct refusals | answerable refused | J |"
    lines = [
        f"# Refusal threshold tuning on the {run.question_set.name} set, {created} UTC",
        "",
        *data_lines(run),
        "## Result",
        "",
        header,
        "|---|---|---|---|---|",
        f"| current (`AnswerConfig.refusal_threshold`) | {row_cells(run.current)} |",
        f"| suggested | {row_cells(run.suggestion)} |",
        "",
        f"Suggested: {SUGGESTION_RULE}. It is not applied automatically: to use it, change "
        "`refusal_threshold` in `AnswerConfig` (`ai_service/answers.py`) and record the decision "
        "in DECISIONS.md.",
        "",
        *outcome_lines(run),
        "## Every threshold tried",
        "",
        "| threshold | correct refusals | answerable refused | J |",
        "|---|---|---|---|",
        *[f"| {row_cells(row)} |" for row in run.rows],
        "",
        "## Definitions",
        "",
        f"- {refusal_rule(run)}",
        "- Correct refusals: refused not-covered questions out of all not-covered questions.",
        "- Answerable refused: refused answerable questions out of all answerable questions.",
        "- J: the correct-refusal rate minus the answerable-refused rate.",
        "- Thresholds tried: the lowest score (refuses only questions without results) and every "
        "midpoint between two neighbouring scores.",
        "",
        "Every question's text, score and top result, lowest score first, are in `traces/`, which "
        "is not committed.",
        "",
    ]
    return "\n".join(lines)


def sortable_score(question: ScoredQuestion) -> float:
    return float("-inf") if question.score is None else question.score


def score_text(score: float | None) -> str:
    return "none" if score is None else f"{score:.{THRESHOLD_DIGITS}f}"


def trace_markdown(run: RefusalRun) -> str:
    lines = [f"# Refusal scores, {run.configuration.label}, lowest score first", ""]
    results_by_id = {result.question.question_id: result for result in run.results}
    for scored in sorted(run.scored, key=sortable_score):
        result = results_by_id[scored.question_id]
        kind = "answerable" if scored.answerable else "not covered"
        refused = should_refuse(scored.score, run.suggestion.threshold)
        top = result.retrieved[0] if result.retrieved else None
        top_text = (
            "no results"
            if top is None
            else f"lecture {top.lecture_number}, {top.start_seconds:.0f}-{top.end_seconds:.0f} s: "
            f"{top.text}"
        )
        lines += [
            f"## {scored.question_id} ({kind}), score {score_text(scored.score)}, "
            f"{'refused' if refused else 'answered'} at the suggested threshold",
            "",
            f"Question: {result.question.text}",
            "",
            f"Top result: {top_text}",
            "",
        ]
    return "\n".join(lines)


def write_refusal_run(output_root: Path, run: RefusalRun) -> Path:
    run_folder = output_root / run.created_at.strftime(FOLDER_TIME_FORMAT)
    run_folder.mkdir(parents=True)
    write_json(run_folder / "results.json", results_document(run))
    (run_folder / "summary.md").write_text(summary_markdown(run), encoding="utf-8")
    traces_folder = run_folder / "traces"
    traces_folder.mkdir()
    (traces_folder / "questions.md").write_text(trace_markdown(run), encoding="utf-8")
    return run_folder
