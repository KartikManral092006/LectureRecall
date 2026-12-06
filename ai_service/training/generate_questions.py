import argparse
import json
import os
import sys
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

import psycopg

from ai_service.answers import token_cost
from ai_service.chunking import DEFAULT_CHUNK_CONFIG, parse_chunk_config
from ai_service.llm import GroqClient, LLMClient, LLMResponse, LLMUnavailableError
from ai_service.settings import LLMSettings, SettingsError, read_llm_settings, read_required_setting
from ai_service.training.synthetic_questions import (
    GENERATION_SYSTEM_PROMPT,
    PROMPT_VERSION,
    GenerationFormatError,
    ParsedReply,
    SourceChunk,
    generation_user_prompt,
    parse_generated_questions,
)
from eval.records import print_progress

DEFAULT_TRAINING_FOLDER = Path("data/training")
GENERATED_FILE_NAME = "generated.jsonl"
CALL_LOG_FILE_NAME = "calls.jsonl"
SOURCE_CHUNKS_SQL = """
SELECT chunks.id, lectures.number, chunks.chunk_index, chunks.text
  FROM chunks
  JOIN lectures ON lectures.id = chunks.lecture_id
  JOIN courses ON courses.id = lectures.course_id
 WHERE courses.code = %(course_code)s
   AND chunks.chunk_config = %(chunk_config)s
 ORDER BY lectures.number, chunks.chunk_index
"""


class GenerationError(Exception):
    pass


@dataclass(frozen=True)
class GenerationConfig:
    chunks_per_call: int = 5
    max_calls: int = 20
    seconds_between_calls: float = 20.0
    max_output_tokens: int = 2048


@dataclass(frozen=True)
class GenerationRequest:
    course_code: str
    chunk_config: str
    course_folder: Path
    config: GenerationConfig


@dataclass(frozen=True)
class GenerationTools:
    llm: LLMClient
    llm_settings: LLMSettings
    sleep: Callable[[float], None]
    report_progress: Callable[[str], None]


@dataclass(frozen=True)
class GenerationSummary:
    calls: int
    chunks_finished: int
    questions: int
    chunks_left: int
    unreadable_replies: int
    input_tokens: int
    output_tokens: int
    cost_usd: Decimal
    stopped_because: str | None


@dataclass
class GenerationTally:
    calls: int = 0
    chunks_finished: int = 0
    questions: int = 0
    unreadable_replies: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    cost_usd: Decimal = Decimal(0)


def load_source_chunks(
    connection: psycopg.Connection, course_code: str, chunk_config: str
) -> list[SourceChunk]:
    rows = connection.execute(
        SOURCE_CHUNKS_SQL, {"course_code": course_code, "chunk_config": chunk_config}
    ).fetchall()
    return [SourceChunk(*row) for row in rows]


def finished_chunk_ids(generated_path: Path) -> set[int]:
    if not generated_path.exists():
        return set()
    chunk_ids: set[int] = set()
    lines = generated_path.read_text(encoding="utf-8").splitlines()
    for line_number, line in enumerate(lines, start=1):
        if not line.strip():
            continue
        try:
            chunk_ids.add(int(json.loads(line)["chunk_id"]))
        except (json.JSONDecodeError, KeyError, TypeError, ValueError) as error:
            raise GenerationError(
                f"{generated_path} line {line_number} is not a generated chunk ({error}). "
                "Delete that line and run again."
            ) from error
    return chunk_ids


def append_lines(path: Path, documents: list[dict[str, Any]]) -> None:
    text = "".join(json.dumps(document, ensure_ascii=False) + "\n" for document in documents)
    with path.open("a", encoding="utf-8") as handle:
        handle.write(text)


def chunk_document(
    request: GenerationRequest,
    chunk: SourceChunk,
    questions: list[dict[str, str]],
    llm_model: str,
) -> dict[str, Any]:
    return {
        "chunk_id": chunk.chunk_id,
        "course": request.course_code,
        "lecture_number": chunk.lecture_number,
        "chunk_index": chunk.chunk_index,
        "chunk_config": request.chunk_config,
        "passage": chunk.text,
        "questions": questions,
        "llm_model": llm_model,
        "prompt_version": PROMPT_VERSION,
        "created_at": datetime.now(UTC).isoformat(),
    }


def chunk_documents(
    request: GenerationRequest, batch: list[SourceChunk], parsed: ParsedReply, llm_model: str
) -> list[dict[str, Any]]:
    documents = []
    for number, chunk in enumerate(batch, start=1):
        questions = [
            {"language": question.language, "text": question.text}
            for question in parsed.questions
            if question.excerpt_number == number
        ]
        documents.append(chunk_document(request, chunk, questions, llm_model))
    return documents


def call_document(
    batch: list[SourceChunk],
    response: LLMResponse | None,
    cost_usd: Decimal,
    parsed: ParsedReply | None,
    error: str | None,
) -> dict[str, Any]:
    return {
        "created_at": datetime.now(UTC).isoformat(),
        "chunk_ids": [chunk.chunk_id for chunk in batch],
        "llm_model": None if response is None else response.model,
        "input_tokens": 0 if response is None else response.input_tokens,
        "output_tokens": 0 if response is None else response.output_tokens,
        "cost_usd": str(cost_usd),
        "questions": 0 if parsed is None else len(parsed.questions),
        "dropped_items": 0 if parsed is None else parsed.dropped_items,
        "error": error,
    }


def batches_to_generate(
    chunks: list[SourceChunk], finished_ids: set[int], config: GenerationConfig
) -> list[list[SourceChunk]]:
    remaining = [chunk for chunk in chunks if chunk.chunk_id not in finished_ids]
    batches = [
        remaining[start : start + config.chunks_per_call]
        for start in range(0, len(remaining), config.chunks_per_call)
    ]
    return batches[: config.max_calls]


def generate_batch(
    request: GenerationRequest,
    tools: GenerationTools,
    batch: list[SourceChunk],
    tally: GenerationTally,
) -> None:
    response = tools.llm.complete(
        GENERATION_SYSTEM_PROMPT, generation_user_prompt(batch), request.config.max_output_tokens
    )
    cost_usd = token_cost(response.input_tokens, response.output_tokens, tools.llm_settings)
    tally.calls += 1
    tally.input_tokens += response.input_tokens
    tally.output_tokens += response.output_tokens
    tally.cost_usd += cost_usd
    call_log_path = request.course_folder / CALL_LOG_FILE_NAME
    try:
        parsed = parse_generated_questions(response.text, len(batch))
    except GenerationFormatError as error:
        append_lines(call_log_path, [call_document(batch, response, cost_usd, None, str(error))])
        tally.unreadable_replies += 1
        tools.report_progress(f"{error}; these {len(batch)} chunks get questions on the next run")
        return
    generated_path = request.course_folder / GENERATED_FILE_NAME
    append_lines(generated_path, chunk_documents(request, batch, parsed, response.model))
    append_lines(call_log_path, [call_document(batch, response, cost_usd, parsed, None)])
    tally.chunks_finished += len(batch)
    tally.questions += len(parsed.questions)
    tools.report_progress(f"{len(parsed.questions)} questions for {len(batch)} chunks")


def summary_of(tally: GenerationTally, chunks_left: int, stopped: str | None) -> GenerationSummary:
    return GenerationSummary(
        calls=tally.calls,
        chunks_finished=tally.chunks_finished,
        questions=tally.questions,
        chunks_left=chunks_left,
        unreadable_replies=tally.unreadable_replies,
        input_tokens=tally.input_tokens,
        output_tokens=tally.output_tokens,
        cost_usd=tally.cost_usd,
        stopped_because=stopped,
    )


def generate_questions(
    connection: psycopg.Connection, request: GenerationRequest, tools: GenerationTools
) -> GenerationSummary:
    chunks = load_source_chunks(connection, request.course_code, request.chunk_config)
    if not chunks:
        raise GenerationError(
            f"{request.course_code} has no {request.chunk_config} chunks. Index the course first: "
            f"python -m ai_service.index_lectures --course {request.course_code}"
        )
    request.course_folder.mkdir(parents=True, exist_ok=True)
    finished_ids = finished_chunk_ids(request.course_folder / GENERATED_FILE_NAME)
    remaining_count = len([chunk for chunk in chunks if chunk.chunk_id not in finished_ids])
    tally = GenerationTally()
    for call_number, batch in enumerate(
        batches_to_generate(chunks, finished_ids, request.config), start=1
    ):
        if call_number > 1:
            tools.sleep(request.config.seconds_between_calls)
        try:
            generate_batch(request, tools, batch, tally)
        except LLMUnavailableError as error:
            failure = call_document(batch, None, Decimal(0), None, str(error))
            append_lines(request.course_folder / CALL_LOG_FILE_NAME, [failure])
            return summary_of(tally, remaining_count - tally.chunks_finished, str(error))
    return summary_of(tally, remaining_count - tally.chunks_finished, None)


def summary_lines(summary: GenerationSummary, generated_path: Path) -> list[str]:
    lines = [
        f"Wrote {summary.questions} questions for {summary.chunks_finished} chunks to "
        f"{generated_path} in {summary.calls} LLM calls ({summary.input_tokens} input tokens, "
        f"{summary.output_tokens} output tokens, {summary.cost_usd} USD).",
    ]
    if summary.unreadable_replies:
        lines.append(f"{summary.unreadable_replies} replies were not in the expected format.")
    if summary.stopped_because is not None:
        lines.append(f"Stopped early: {summary.stopped_because}")
    if summary.chunks_left:
        lines.append(
            f"{summary.chunks_left} chunks have no questions yet. Run the same command again "
            "(for example tomorrow, when the daily limit resets) to continue where it stopped."
        )
    else:
        lines.append(
            "Every chunk has questions. Next: python -m ai_service.training.build_training_set"
        )
    return lines


def parse_arguments(arguments: list[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="python -m ai_service.training.generate_questions",
        description="Ask the LLM for student questions about each chunk of a course, for "
        "embedding fine-tuning. This sends lecture transcript text to the LLM provider: "
        "docs/permissions.md must allow it. Safe to stop and run again.",
    )
    parser.add_argument("--course", required=True, help="course code, for example CS-OS-2026")
    parser.add_argument("--chunk-config", default=DEFAULT_CHUNK_CONFIG.name)
    parser.add_argument("--max-calls", type=int, default=GenerationConfig.max_calls)
    parser.add_argument(
        "--seconds-between-calls", type=float, default=GenerationConfig.seconds_between_calls
    )
    parser.add_argument("--training-folder", type=Path, default=DEFAULT_TRAINING_FOLDER)
    return parser.parse_args(arguments)


def request_from_options(options: argparse.Namespace) -> GenerationRequest:
    course_code = options.course.strip().upper()
    chunk_config = parse_chunk_config(options.chunk_config).name
    if options.max_calls < 1 or options.seconds_between_calls < 0:
        raise ValueError("--max-calls must be at least 1 and --seconds-between-calls at least 0")
    config = GenerationConfig(
        max_calls=options.max_calls, seconds_between_calls=options.seconds_between_calls
    )
    return GenerationRequest(
        course_code, chunk_config, options.training_folder / course_code, config
    )


def main(arguments: list[str] | None = None) -> int:
    options = parse_arguments(arguments)
    try:
        request = request_from_options(options)
        database_url = read_required_setting(os.environ, "DATABASE_URL")
        llm_settings = read_llm_settings(os.environ)
    except (ValueError, SettingsError) as error:
        print(error, file=sys.stderr)
        return 1
    if llm_settings is None:
        print("LLM_API_KEY is not set: generating questions needs the LLM.", file=sys.stderr)
        return 1
    llm = GroqClient(api_key=llm_settings.api_key, model=llm_settings.model)
    tools = GenerationTools(llm, llm_settings, time.sleep, print_progress)
    with psycopg.connect(database_url, autocommit=True) as connection:
        try:
            summary = generate_questions(connection, request, tools)
        except GenerationError as error:
            print(error, file=sys.stderr)
            return 1
    print("\n".join(summary_lines(summary, request.course_folder / GENERATED_FILE_NAME)))
    return 0 if summary.stopped_because is None else 1


if __name__ == "__main__":
    sys.exit(main())
