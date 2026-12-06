import argparse
import os
import shlex
import sys
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

import psycopg

from ai_service.settings import SettingsError
from eval.answers.answer_report import CallCounts, JudgeUse
from eval.answers.answer_run import judge_case, judge_cases
from eval.answers.answer_summary import write_answer_run
from eval.answers.judge import JUDGE_TEMPERATURE
from eval.answers.judge_report import (
    JudgeValidation,
    ValidationFileError,
    read_validation,
    validation_problems,
)
from eval.answers.llm_cache import (
    CachedLLMClient,
    CacheFileError,
    add_pacing_arguments,
    cached_groq_client,
    checked_pacing,
)
from eval.answers.run import (
    AnswerEvaluationRequest,
    AnswerEvaluationTools,
    answer_evaluation_tools,
    answer_question_set,
    run_and_report,
    run_info,
)
from eval.answers.settings import read_answer_evaluation_settings, read_judge_model
from eval.retrieval.final import REPEAT_REFUSED_MESSAGE, earlier_final_runs
from eval.retrieval.validate import DEFAULT_QUESTIONS_FOLDER, print_problems

DEFAULT_OUTPUT_FOLDER = Path("eval/results/final")


@dataclass(frozen=True)
class FinalJudge:
    llm: CachedLLMClient
    model: str
    validation: JudgeValidation
    accepted_poor_agreement: bool


def final_run(
    connection: psycopg.Connection,
    request: AnswerEvaluationRequest,
    tools: AnswerEvaluationTools,
    judge: FinalJudge,
    repeated_final: bool,
) -> Path:
    created_at = datetime.now(UTC)
    answered = answer_question_set(connection, request, tools)
    cases = {
        answer.question.question_id: judge_case(answer)
        for answer in answered.answers
        if answer.outcome.status == "answered"
    }
    results = judge_cases(judge.llm, cases, tools.report_progress)
    judge_use = JudgeUse(
        model=judge.model,
        validation_folder=judge.validation.folder,
        validation_agreement=judge.validation.agreement,
        accepted_poor_agreement=judge.accepted_poor_agreement and not judge.validation.acceptable,
        results=results,
        calls=CallCounts(judge.llm.provider_calls, judge.llm.cached_replies),
    )
    run = run_info(
        created_at, request, tools, answered, judge=judge_use, repeated_final=repeated_final
    )
    return write_answer_run(request.output_folder, run)


def parse_arguments(arguments: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="python -m eval.final",
        description="The final test result: run the configuration chosen on the dev set on the "
        "test questions, for search, refusals, answer quality (with the validated judge), cost "
        "and latency. Sends lecture excerpts to the LLM provider.",
    )
    parser.add_argument(
        "--judge-validation",
        type=Path,
        required=True,
        help="a folder written by python -m eval.answers.validate_judge",
    )
    parser.add_argument(
        "--accept-poor-agreement",
        action="store_true",
        help="use the judge although its agreement with your labels was below the minimum",
    )
    parser.add_argument("--questions", type=Path, default=DEFAULT_QUESTIONS_FOLDER)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT_FOLDER)
    parser.add_argument(
        "--allow-repeat",
        action="store_true",
        help="run although a final test result already exists; the summary says so",
    )
    add_pacing_arguments(parser)
    return parser.parse_args(arguments)


def main(arguments: list[str] | None = None) -> int:
    given_arguments = sys.argv[1:] if arguments is None else arguments
    options = parse_arguments(given_arguments)
    earlier_runs = earlier_final_runs(options.output)
    if earlier_runs and not options.allow_repeat:
        print(REPEAT_REFUSED_MESSAGE.format(folder=earlier_runs[-1]), file=sys.stderr)
        return 1
    try:
        pacing = checked_pacing(options)
        settings = read_answer_evaluation_settings(os.environ)
        judge_model = read_judge_model(os.environ)
        validation = read_validation(options.judge_validation)
        tools = answer_evaluation_tools(settings, pacing, options.cache)
        judge_llm = cached_groq_client(
            settings.llm.api_key, judge_model, JUDGE_TEMPERATURE, options.cache, pacing
        )
    except (ValueError, SettingsError, CacheFileError, ValidationFileError) as error:
        print(f"Cannot run the final evaluation: {error}", file=sys.stderr)
        return 1
    problems = validation_problems(validation, judge_model, options.accept_poor_agreement)
    if problems:
        print("Cannot run the final evaluation.", file=sys.stderr)
        print_problems(problems)
        return 1
    request = AnswerEvaluationRequest(
        question_set_name="test",
        questions_folder=options.questions,
        output_folder=options.output,
        command=shlex.join(["python", "-m", "eval.final", *given_arguments]),
    )
    judge = FinalJudge(judge_llm, judge_model, validation, options.accept_poor_agreement)
    return run_and_report(
        lambda connection: final_run(connection, request, tools, judge, bool(earlier_runs)),
        settings.retrieval.database_url,
    )


if __name__ == "__main__":
    sys.exit(main())
