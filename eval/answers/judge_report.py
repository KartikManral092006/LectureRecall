import json
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

from eval.answers.agreement import (
    AGREEMENT_RULE,
    KAPPA_PARADOX_NOTE,
    KAPPA_RULE,
    CriterionAgreement,
    criterion_agreement,
)
from eval.answers.answer_report import CallCounts, calls_document, judge_document
from eval.answers.judge import (
    JUDGE_CRITERIA,
    JUDGE_MAX_OUTPUT_TOKENS,
    JUDGE_PROMPT_VERSION,
    JUDGE_SYSTEM_PROMPT_SHA256,
    JUDGE_TEMPERATURE,
    JudgeCase,
    Judgement,
    JudgeResult,
)
from eval.answers.labels import LabeledAnswer, case_lines
from eval.records import FOLDER_TIME_FORMAT, file_sha256, write_json
from eval.retrieval.report import percent


class ValidationFileError(Exception):
    pass


@dataclass(frozen=True)
class ValidationRun:
    created_at: datetime
    command: str
    git: dict[str, Any]
    labels_path: Path
    judge_model: str
    minimum_kappa: float
    labeled: list[LabeledAnswer]
    cases: dict[str, JudgeCase]
    results: dict[str, JudgeResult]
    calls: CallCounts


@dataclass(frozen=True)
class Disagreement:
    question_id: str
    criterion: str
    owner: int
    judge: int
    reason: str


@dataclass(frozen=True)
class JudgeValidation:
    folder: Path
    judge_model: str
    prompt_version: str
    system_prompt_sha256: str
    acceptable: bool
    agreement: dict[str, Any]


def judged_pairs(run: ValidationRun) -> list[tuple[LabeledAnswer, Judgement]]:
    pairs = []
    for labeled in run.labeled:
        judgement = run.results[labeled.question_id].judgement
        if judgement is not None:
            pairs.append((labeled, judgement))
    return pairs


def agreements(run: ValidationRun) -> list[CriterionAgreement]:
    pairs = judged_pairs(run)
    if not pairs:
        return []
    return [
        criterion_agreement(
            criterion,
            [judgement.score_of(criterion) for _, judgement in pairs],
            [labeled.labels[criterion] for labeled, _ in pairs],
        )
        for criterion in JUDGE_CRITERIA
    ]


def poor_criteria(run: ValidationRun) -> list[str]:
    return [
        agreement.criterion
        for agreement in agreements(run)
        if not agreement.is_acceptable(run.minimum_kappa)
    ]


def is_acceptable(run: ValidationRun) -> bool:
    return bool(agreements(run)) and not poor_criteria(run)


def disagreements(run: ValidationRun) -> list[Disagreement]:
    found = []
    for labeled, judgement in judged_pairs(run):
        for criterion in JUDGE_CRITERIA:
            score = judgement.scores[criterion]
            if score.score != labeled.labels[criterion]:
                found.append(
                    Disagreement(
                        labeled.question_id,
                        criterion,
                        labeled.labels[criterion],
                        score.score,
                        score.reason,
                    )
                )
    return found


def unreadable_ids(run: ValidationRun) -> list[str]:
    return [
        labeled.question_id
        for labeled in run.labeled
        if run.results[labeled.question_id].judgement is None
    ]


def agreement_document(agreement: CriterionAgreement, minimum_kappa: float) -> dict[str, Any]:
    confusion = agreement.confusion
    return {
        "answers": agreement.answers,
        "agreement": round(agreement.agreement, 4),
        "kappa": agreement.reported_kappa,
        "confusion": {
            "both_1": confusion.both_yes,
            "both_0": confusion.both_no,
            "judge_1_owner_0": confusion.judge_yes_owner_no,
            "judge_0_owner_1": confusion.judge_no_owner_yes,
        },
        "acceptable": agreement.is_acceptable(minimum_kappa),
    }


def disagreement_document(disagreement: Disagreement) -> dict[str, Any]:
    return {
        "question_id": disagreement.question_id,
        "criterion": disagreement.criterion,
        "owner": disagreement.owner,
        "judge": disagreement.judge,
        "judge_reason": disagreement.reason,
    }


def answers_document(run: ValidationRun) -> list[dict[str, Any]]:
    return [
        {
            "question_id": labeled.question_id,
            "answer_text": labeled.answer,
            "owner": labeled.labels,
            "judge": judge_document(run.results[labeled.question_id]),
        }
        for labeled in run.labeled
    ]


def results_document(run: ValidationRun) -> dict[str, Any]:
    results = list(run.results.values())
    return {
        "area": "judge",
        "question_set": "dev",
        "created_at": run.created_at.isoformat(),
        "command": run.command,
        "git": run.git,
        "labels": {
            "file": str(run.labels_path),
            "sha256": file_sha256(run.labels_path),
            "answers": len(run.labeled),
        },
        "judge": {
            "model": run.judge_model,
            "prompt_version": JUDGE_PROMPT_VERSION,
            "system_prompt_sha256": JUDGE_SYSTEM_PROMPT_SHA256,
            "temperature": JUDGE_TEMPERATURE,
            "max_output_tokens": JUDGE_MAX_OUTPUT_TOKENS,
        },
        "minimum_kappa": run.minimum_kappa,
        "acceptable": is_acceptable(run),
        "agreement": {
            agreement.criterion: agreement_document(agreement, run.minimum_kappa)
            for agreement in agreements(run)
        },
        "unreadable_judge_replies": unreadable_ids(run),
        "disagreements": [disagreement_document(item) for item in disagreements(run)],
        "llm_calls": calls_document(run.calls),
        "judge_input_tokens": sum(result.input_tokens for result in results),
        "judge_output_tokens": sum(result.output_tokens for result in results),
        "definitions": {
            "agreement": AGREEMENT_RULE,
            "kappa": KAPPA_RULE,
            "kappa_paradox": KAPPA_PARADOX_NOTE,
            "judge_criteria": JUDGE_CRITERIA,
        },
        "answers": answers_document(run),
    }


def table_cell(text: str) -> str:
    return " ".join(text.split()).replace("|", "\\|")


def verdict_lines(run: ValidationRun) -> list[str]:
    if not agreements(run):
        return ["**No answer could be judged**: every judge reply was unreadable.", ""]
    poor = poor_criteria(run)
    if not poor:
        return [f"Cohen's kappa is at least {run.minimum_kappa:g} on every criterion.", ""]
    return [
        f"**Agreement is poor**: Cohen's kappa is below {run.minimum_kappa:g} (or cannot be "
        f"computed) on {', '.join(poor)}. Read every disagreement below before using the judge "
        "any further. python -m eval.final refuses this validation unless "
        "--accept-poor-agreement is given.",
        "",
    ]


def header_lines(run: ValidationRun) -> list[str]:
    created = run.created_at.strftime("%Y-%m-%d %H:%M")
    return [
        f"# Judge validation on the dev set, {created} UTC",
        "",
        *verdict_lines(run),
        f"- Labels: `{run.labels_path}` (sha256 {file_sha256(run.labels_path)[:12]}), filled "
        f"in by the owner. Labeled answers: {len(run.labeled)}.",
        f"- Judge: `{run.judge_model}`, prompt version {JUDGE_PROMPT_VERSION}, temperature "
        f"{JUDGE_TEMPERATURE:g}.",
        f"- LLM calls in this run: provider calls {run.calls.provider_calls}, replies from "
        f"eval/cache/ {run.calls.cached_replies}.",
        f"- Command: `{run.command}`",
        f"- Code: commit {run.git.get('commit')}"
        + (" with uncommitted changes" if run.git.get("uncommitted_changes") else ""),
        "",
    ]


def kappa_cell(agreement: CriterionAgreement) -> str:
    return "not computable" if agreement.kappa is None else f"{agreement.kappa:.2f}"


def agreement_lines(run: ValidationRun) -> list[str]:
    lines = [
        f"| criterion | answers | agreement | Cohen's kappa | both 1 | both 0 | judge 1, owner 0 "
        f"| judge 0, owner 1 | kappa at least {run.minimum_kappa:g} |",
        "|---|---|---|---|---|---|---|---|---|",
    ]
    for agreement in agreements(run):
        confusion = agreement.confusion
        verdict = "yes" if agreement.is_acceptable(run.minimum_kappa) else "**no**"
        lines.append(
            f"| {agreement.criterion} | {agreement.answers} | {percent(agreement.agreement)} "
            f"| {kappa_cell(agreement)} | {confusion.both_yes} | {confusion.both_no} "
            f"| {confusion.judge_yes_owner_no} | {confusion.judge_no_owner_yes} | {verdict} |"
        )
    unreadable = unreadable_ids(run)
    lines += ["", f"Unreadable judge replies (left out): {', '.join(unreadable) or 'none'}."]
    return lines


def disagreement_lines(run: ValidationRun) -> list[str]:
    found = disagreements(run)
    if not found:
        return ["None."]
    lines = ["| question | criterion | owner | judge | judge's reason |", "|---|---|---|---|---|"]
    for item in found:
        lines.append(
            f"| {item.question_id} | {item.criterion} | {item.owner} | {item.judge} "
            f"| {table_cell(item.reason)} |"
        )
    return lines


def summary_markdown(run: ValidationRun) -> str:
    lines = [
        *header_lines(run),
        "## Agreement per criterion",
        "",
        *agreement_lines(run),
        "",
        "## Every disagreement",
        "",
        *disagreement_lines(run),
        "",
        "## Definitions",
        "",
        f"- {AGREEMENT_RULE}",
        f"- {KAPPA_RULE}",
        f"- {KAPPA_PARADOX_NOTE}",
        *[f"- {criterion}: {meaning}" for criterion, meaning in JUDGE_CRITERIA.items()],
        "",
        "The answers with a disagreement, their cited excerpts, your labels and the judge's "
        "reasons are in `traces/disagreements.md`, which is not committed.",
        "",
    ]
    return "\n".join(lines)


def disagreement_trace_lines(run: ValidationRun, labeled: LabeledAnswer) -> list[str]:
    judgement = run.results[labeled.question_id].judgement
    lines = case_lines(labeled.question_id, run.cases[labeled.question_id])
    for criterion in JUDGE_CRITERIA:
        score = judgement.scores[criterion] if judgement is not None else None
        judge_text = "unreadable" if score is None else f"{score.score} ({score.reason})"
        lines.append(f"- {criterion}: owner {labeled.labels[criterion]}, judge {judge_text}")
    return [*lines, ""]


def write_traces(run_folder: Path, run: ValidationRun) -> None:
    traces_folder = run_folder / "traces"
    traces_folder.mkdir()
    disagreeing_ids = {item.question_id for item in disagreements(run)}
    lines = ["# Answers where the judge and the owner disagree", ""]
    for labeled in run.labeled:
        if labeled.question_id in disagreeing_ids:
            lines += disagreement_trace_lines(run, labeled)
    (traces_folder / "disagreements.md").write_text("\n".join(lines), encoding="utf-8")


def write_validation(output_root: Path, run: ValidationRun) -> Path:
    run_folder = output_root / run.created_at.strftime(FOLDER_TIME_FORMAT)
    run_folder.mkdir(parents=True)
    write_json(run_folder / "results.json", results_document(run))
    (run_folder / "summary.md").write_text(summary_markdown(run), encoding="utf-8")
    write_traces(run_folder, run)
    return run_folder


def read_validation(folder: Path) -> JudgeValidation:
    path = folder / "results.json"
    if not path.exists():
        raise ValidationFileError(
            f"{path} does not exist. Name a folder that python -m "
            "eval.answers.validate_judge wrote."
        )
    try:
        document = json.loads(path.read_text(encoding="utf-8"))
        if document.get("area") != "judge":
            raise ValueError("it is not a judge validation")
        return JudgeValidation(
            folder=folder,
            judge_model=str(document["judge"]["model"]),
            prompt_version=str(document["judge"]["prompt_version"]),
            system_prompt_sha256=str(document["judge"]["system_prompt_sha256"]),
            acceptable=bool(document["acceptable"]),
            agreement=dict(document["agreement"]),
        )
    except (json.JSONDecodeError, KeyError, TypeError, ValueError) as error:
        raise ValidationFileError(f"{path} is not a judge validation result: {error}") from error


def validation_problems(
    validation: JudgeValidation, judge_model: str, accept_poor_agreement: bool
) -> list[str]:
    problems = []
    if validation.judge_model != judge_model:
        problems.append(
            f"{validation.folder} validated {validation.judge_model}, but JUDGE_MODEL is "
            f"{judge_model}. Validate this judge first."
        )
    prompt_changed = (
        validation.prompt_version != JUDGE_PROMPT_VERSION
        or validation.system_prompt_sha256 != JUDGE_SYSTEM_PROMPT_SHA256
    )
    if prompt_changed:
        problems.append(
            f"The judge prompt changed after {validation.folder} was validated. Validate it again."
        )
    if not validation.acceptable and not accept_poor_agreement:
        problems.append(
            f"The judge's agreement with your labels in {validation.folder} is below the minimum. "
            "Read the disagreements in its summary.md first. To use it anyway, add "
            "--accept-poor-agreement; the final summary will say so."
        )
    return problems
