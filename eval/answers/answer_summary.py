from collections.abc import Sequence
from pathlib import Path
from typing import Any

from eval.answers.answer_metrics import (
    CORRECT_REFUSAL_RULE,
    COST_RULE,
    QUALITY_RULE,
    WRONG_REFUSAL_RULE,
    RefusalRates,
    quality_rates,
    refusal_rates,
    status_counts,
    status_label,
)
from eval.answers.answer_report import (
    AnswerRunInfo,
    CallCounts,
    JudgeUse,
    configuration_document,
    cost_document,
    judge_result_of,
    latency_document,
    results_document,
    retrieval_result,
    retrieval_results,
)
from eval.answers.answer_run import LATENCY_RULE, EvaluatedAnswer, judge_case
from eval.answers.judge import JUDGE_CRITERIA, JUDGE_PROMPT_VERSION, JudgeResult
from eval.answers.labels import case_body_lines
from eval.answers.llm_cache import CACHE_RULE
from eval.formatting import code_version_line
from eval.records import FOLDER_TIME_FORMAT, write_json
from eval.retrieval.language import LANGUAGES
from eval.retrieval.metrics import (
    CORRECT_CHUNK_RULE,
    K_VALUES,
    MRR_RULE,
    RECALL_RULE,
    RESULTS_PER_QUESTION,
)
from eval.retrieval.report import (
    answerable_results,
    percent,
    range_text,
    results_in_language,
    score_cells,
    scores_of,
    trace_hit_lines,
)


def title_lines(run: AnswerRunInfo) -> list[str]:
    created = run.created_at.strftime("%Y-%m-%d %H:%M")
    if not run.is_final:
        return [
            f"# Answer evaluation on the dev set, {created} UTC",
            "",
            "Search, refusals, cost and latency of the answer flow on the dev questions. Answer "
            "quality is not scored here: the judge is first checked against the owner's labels "
            "with python -m eval.answers.validate_judge.",
            "",
        ]
    lines = [
        f"# FINAL TEST RESULT: search, answers and refusals on the test set, {created} UTC",
        "",
        "**This is the final test result** for the configuration below, chosen on the dev set. "
        "The test set must not be used to change any choice.",
        "",
    ]
    if run.repeated_final:
        lines += ["**Repeated:** an earlier final test result exists in the same folder.", ""]
    if run.judge is not None and run.judge.accepted_poor_agreement:
        lines += [
            "**The judge's agreement with the owner's labels was below the minimum**, and the "
            "owner chose to use it anyway (--accept-poor-agreement).",
            "",
        ]
    return lines


def configuration_line(run: AnswerRunInfo) -> str:
    config = run.config
    document = configuration_document(run)
    return (
        f"- Configuration: chunks `{run.chunk_config}`, search `{config.search_mode}`, refusal "
        f"threshold {config.refusal_threshold:g} ({document['refusal_score']}), "
        f"{config.chunks_in_prompt} excerpts in the prompt, at most {config.max_output_tokens} "
        f"output tokens, LLM temperature {document['llm_temperature']:g}, reasoning effort "
        f"{document['llm_reasoning_effort']}, prices {document['input_price_per_million_tokens']} "
        f"/ {document['output_price_per_million_tokens']} USD per million input / output tokens."
    )


def data_lines(run: AnswerRunInfo) -> list[str]:
    questions = run.question_set.questions
    answerable = [question for question in questions if question.answerable]
    courses = "; ".join(
        f"{course.code} ({len(course.transcribed_numbers)} transcribed lectures, index version "
        f"{course.index_version})"
        for course in run.courses
    )
    judge = "" if run.judge is None else f", judge `{run.judge.model}`"
    return [
        f"- Questions: `{run.question_set.path}`, {len(questions)} questions: {len(answerable)} "
        f"answerable, {len(questions) - len(answerable)} not covered.",
        f"- Courses: {courses}.",
        f"- Models: embedding `{run.embedding_model}`, reranker `{run.reranker_model}`, LLM "
        f"`{run.llm_model}`{judge}.",
        configuration_line(run),
        f"- Machine: {run.environment['platform']}, {run.environment['cpu_count']} CPUs.",
        f"- Command: `{run.command}`",
        code_version_line(run.git),
        *[f"- {note}" for note in run.notes],
        "",
    ]


def retrieval_lines(run: AnswerRunInfo) -> list[str]:
    results = retrieval_results(run)
    columns = ["questions", "count", *(f"recall@{k}" for k in K_VALUES), "MRR"]
    lines = ["| " + " | ".join(columns) + " |", "|" + "---|" * len(columns)]
    answerable = answerable_results(results)
    lines.append(f"| all answerable | {len(answerable)} | {score_cells(scores_of(answerable))} |")
    for language in LANGUAGES:
        in_language = results_in_language(results, language)
        lines.append(f"| {language} | {len(in_language)} | {score_cells(scores_of(in_language))} |")
    return lines


def refusal_lines(rates: RefusalRates) -> list[str]:
    return [
        "| rate | value | questions | refused by the threshold |",
        "|---|---|---|---|",
        f"| correct refusal rate (not_covered questions) | {percent(rates.correct_refusal_rate)} "
        f"| {rates.correct_refusals} of {rates.not_covered_questions} "
        f"| {rates.correct_refusals_by_threshold} |",
        f"| wrong refusal rate (answerable questions) | {percent(rates.wrong_refusal_rate)} "
        f"| {rates.wrong_refusals} of {rates.answerable_questions} "
        f"| {rates.wrong_refusals_by_threshold} |",
    ]


def kappa_text(value: Any) -> str:
    return "not computable" if value is None else f"{value:.2f}"


def validation_line(judge: JudgeUse) -> str:
    kappas = ", ".join(
        f"{criterion} {kappa_text(agreement.get('kappa'))}"
        for criterion, agreement in judge.validation_agreement.items()
    )
    return (
        f"Judge `{judge.model}`, prompt version {JUDGE_PROMPT_VERSION}, checked against the "
        f"owner's labels in `{judge.validation_folder}` (Cohen's kappa: {kappas})."
    )


def quality_lines(judge: JudgeUse) -> list[str]:
    rates = quality_rates(list(judge.results.values()))
    lines = [
        validation_line(judge),
        "",
        "| criterion | scored 1 |",
        "|---|---|",
    ]
    for criterion, rate in rates.criterion_rates.items():
        lines.append(f"| {criterion} | {percent(rate)} |")
    lines += [
        f"| every criterion | {percent(rates.all_criteria_rate)} |",
        "",
        f"Answers judged: {rates.judged_answers}. Unreadable judge replies (left out): "
        f"{rates.unreadable_replies}.",
    ]
    return lines


def cost_latency_lines(answers: Sequence[EvaluatedAnswer]) -> list[str]:
    cost = cost_document(answers)
    latency = latency_document(answers)
    return [
        f"- Average cost per question: {cost['mean_cost_usd_per_question']} USD "
        f"({cost['questions_calling_llm']} of {len(answers)} questions called the LLM; per "
        f"question that called it: {cost['mean_cost_usd_per_question_calling_llm']} USD).",
        f"- Average latency per question: {latency['mean_latency_milliseconds']} ms (questions "
        f"that called the LLM: {latency['mean_latency_milliseconds_calling_llm']} ms; search "
        f"alone: {latency['mean_search_milliseconds']} ms).",
        f"- Answer tokens: {cost['input_tokens']} input, {cost['output_tokens']} output; total "
        f"{cost['total_cost_usd']} USD.",
    ]


def outcome_lines(answers: Sequence[EvaluatedAnswer]) -> list[str]:
    lines = ["| outcome | questions |", "|---|---|"]
    for label, count in status_counts(answers).items():
        lines.append(f"| {label} | {count} |")
    return lines


def calls_line(name: str, calls: CallCounts) -> str:
    return (
        f"- {name}: provider calls {calls.provider_calls}, replies from eval/cache/ "
        f"{calls.cached_replies}."
    )


def question_ids(answers: Sequence[EvaluatedAnswer]) -> str:
    if not answers:
        return "none"
    return ", ".join(answer.question.question_id for answer in answers)


def question_ids_with_status(answers: Sequence[EvaluatedAnswer]) -> str:
    if not answers:
        return "none"
    return ", ".join(
        f"{answer.question.question_id} ({status_label(answer)})" for answer in answers
    )


def failed_criteria(result: JudgeResult | None) -> list[str]:
    if result is None or result.judgement is None:
        return []
    return [criterion for criterion in JUDGE_CRITERIA if result.judgement.score_of(criterion) == 0]


def judge_failure_lines(run: AnswerRunInfo) -> list[str]:
    scored_zero = []
    unreadable = []
    for answer in run.answers:
        result = judge_result_of(run, answer)
        if result is not None and result.judgement is None:
            unreadable.append(answer.question.question_id)
        criteria = failed_criteria(result)
        if criteria:
            scored_zero.append(f"{answer.question.question_id} ({', '.join(criteria)})")
    return [
        f"- Answers the judge scored 0 on a criterion: {', '.join(scored_zero) or 'none'}",
        f"- Unreadable judge replies: {', '.join(unreadable) or 'none'}",
    ]


def failure_lines(run: AnswerRunInfo) -> list[str]:
    answerable = [answer for answer in run.answers if answer.question.answerable]
    not_covered = [answer for answer in run.answers if not answer.question.answerable]
    lines = [
        f"- Answerable, no correct chunk in the top {RESULTS_PER_QUESTION}: "
        + question_ids([answer for answer in answerable if answer.first_correct_rank is None]),
        "- Answerable, refused: "
        + question_ids_with_status(
            [answer for answer in answerable if answer.outcome.status == "not_covered"]
        ),
        "- Not covered, answered anyway: "
        + question_ids([answer for answer in not_covered if answer.outcome.status == "answered"]),
        "- Fell back to search results: "
        + question_ids_with_status(
            [answer for answer in run.answers if answer.outcome.status == "search_only"]
        ),
    ]
    if run.judge is not None:
        lines += judge_failure_lines(run)
    return lines


def definition_lines() -> list[str]:
    rules = [
        CORRECT_CHUNK_RULE,
        RECALL_RULE,
        MRR_RULE,
        CORRECT_REFUSAL_RULE,
        WRONG_REFUSAL_RULE,
        COST_RULE,
        LATENCY_RULE,
        QUALITY_RULE,
        *[f"{criterion}: {meaning}" for criterion, meaning in JUDGE_CRITERIA.items()],
        CACHE_RULE,
    ]
    return [f"- {rule}" for rule in rules]


def section(heading: str, body: list[str]) -> list[str]:
    return [f"## {heading}", "", *body, ""]


def llm_call_lines(run: AnswerRunInfo) -> list[str]:
    lines = [calls_line("Answers", run.answer_calls)]
    if run.judge is not None:
        lines.append(calls_line("Judge", run.judge.calls))
    return lines


def summary_markdown(run: AnswerRunInfo) -> str:
    lines = [
        *title_lines(run),
        *data_lines(run),
        *section("Search (answerable questions)", retrieval_lines(run)),
        *section("Refusals", refusal_lines(refusal_rates(run.answers))),
    ]
    if run.judge is not None:
        lines += section("Answer quality (LLM judge)", quality_lines(run.judge))
    lines += [
        *section("Cost and latency", cost_latency_lines(run.answers)),
        *section("Outcomes", outcome_lines(run.answers)),
        *section("Questions that failed a check", failure_lines(run)),
        *section("LLM calls in this run", llm_call_lines(run)),
        *section("Definitions", definition_lines()),
        "Questions, answers, the excerpts sent to the LLM and the judge's reasons are in "
        "`traces/answers.md`, which is not committed.",
        "",
    ]
    return "\n".join(lines)


def judge_trace_lines(result: JudgeResult | None) -> list[str]:
    if result is None:
        return []
    if result.judgement is None:
        return [f"Judge reply unreadable: {'; '.join(result.problems)}", ""]
    lines = ["Judge:", ""]
    for criterion, score in result.judgement.scores.items():
        lines.append(f"- {criterion} {score.score}: {score.reason}")
    return [*lines, ""]


def answer_trace_lines(run: AnswerRunInfo, answer: EvaluatedAnswer) -> list[str]:
    ranges = "; ".join(range_text(answer_range) for answer_range in answer.question.ranges)
    lines = [
        f"# {answer.question.question_id} ({answer.language}): {status_label(answer)}",
        "",
        f"Correct place: {ranges or 'not covered by the lectures'}",
        "",
    ]
    if answer.outcome.status == "answered":
        lines += case_body_lines(judge_case(answer))
        lines += judge_trace_lines(judge_result_of(run, answer))
    else:
        lines += [f"Question: {answer.question.text}", ""]
    lines += [
        f"Search results (first correct rank: {answer.first_correct_rank or 'none'}):",
        "",
        *trace_hit_lines(retrieval_result(answer)),
        "",
    ]
    return lines


def write_traces(run_folder: Path, run: AnswerRunInfo) -> None:
    traces_folder = run_folder / "traces"
    traces_folder.mkdir()
    lines = []
    for answer in run.answers:
        lines += answer_trace_lines(run, answer)
    (traces_folder / "answers.md").write_text("\n".join(lines), encoding="utf-8")


def write_answer_run(output_root: Path, run: AnswerRunInfo) -> Path:
    run_folder = output_root / run.created_at.strftime(FOLDER_TIME_FORMAT)
    run_folder.mkdir(parents=True)
    write_json(run_folder / "results.json", results_document(run))
    (run_folder / "summary.md").write_text(summary_markdown(run), encoding="utf-8")
    write_traces(run_folder, run)
    return run_folder
