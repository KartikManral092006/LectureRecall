import json
from decimal import Decimal
from pathlib import Path
from typing import Any

import psycopg
import pytest

from ai_service.chunking import DEFAULT_CHUNK_CONFIG
from ai_service.llm import LLMUnavailableError
from ai_service.settings import LLMSettings
from ai_service.tests.fakes import (
    FakeEmbedder,
    FakeLLMClient,
    create_course,
    create_lecture,
    save_lecture_chunks,
)
from ai_service.training.generate_questions import (
    CALL_LOG_FILE_NAME,
    GENERATED_FILE_NAME,
    GenerationConfig,
    GenerationError,
    GenerationRequest,
    GenerationSummary,
    GenerationTools,
    generate_questions,
)

CHUNK_TEXTS = [f"Lecture point {number} about semaphores and mutexes." for number in range(7)]
LLM_SETTINGS = LLMSettings(
    api_key="test-key",
    model="fake-llm",
    input_price_per_million_tokens=Decimal("0.33"),
    output_price_per_million_tokens=Decimal("0.71"),
)


def reply_for(chunk_count: int) -> str:
    items = []
    for number in range(1, chunk_count + 1):
        items += [
            {"excerpt": number, "language": "english", "question": f"what is point {number}"},
            {"excerpt": number, "language": "hinglish", "question": f"point {number} kya hai"},
            {"excerpt": number, "language": "hindi", "question": f"बिंदु {number} क्या है"},
        ]
    return json.dumps({"questions": items}, ensure_ascii=False)


def read_lines(path: Path) -> list[dict[str, Any]]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


@pytest.fixture
def chunked_course(connection: psycopg.Connection) -> None:
    course_id = create_course(connection, "CS-OS")
    lecture_id = create_lecture(connection, course_id, number=2, duration_seconds=400.0)
    save_lecture_chunks(connection, lecture_id, CHUNK_TEXTS, FakeEmbedder())


def generation_request(folder: Path, max_calls: int = 10) -> GenerationRequest:
    config = GenerationConfig(chunks_per_call=5, max_calls=max_calls, seconds_between_calls=20.0)
    return GenerationRequest("CS-OS", DEFAULT_CHUNK_CONFIG.name, folder, config)


def generate(
    connection: psycopg.Connection,
    folder: Path,
    llm: FakeLLMClient,
    max_calls: int = 10,
    pauses: list[float] | None = None,
) -> GenerationSummary:
    recorded_pauses = [] if pauses is None else pauses
    tools = GenerationTools(llm, LLM_SETTINGS, recorded_pauses.append, lambda message: None)
    return generate_questions(connection, generation_request(folder, max_calls), tools)


def test_generation_writes_questions_for_every_chunk_and_logs_each_call(
    connection: psycopg.Connection, chunked_course: None, tmp_path: Path
) -> None:
    llm = FakeLLMClient([reply_for(5), reply_for(2)])
    pauses: list[float] = []

    summary = generate(connection, tmp_path, llm, pauses=pauses)

    generated = read_lines(tmp_path / GENERATED_FILE_NAME)
    assert [record["chunk_index"] for record in generated] == list(range(7))
    assert generated[0]["passage"] == CHUNK_TEXTS[0]
    assert generated[0]["lecture_number"] == 2
    assert generated[0]["chunk_config"] == DEFAULT_CHUNK_CONFIG.name
    assert generated[0]["llm_model"] == "fake-llm"
    assert generated[6]["questions"] == [
        {"language": "english", "text": "what is point 2"},
        {"language": "hinglish", "text": "point 2 kya hai"},
        {"language": "hindi", "text": "बिंदु 2 क्या है"},
    ]
    calls = read_lines(tmp_path / CALL_LOG_FILE_NAME)
    assert [(call["input_tokens"], call["cost_usd"], call["error"]) for call in calls] == [
        (1000, "0.000401", None),
        (1000, "0.000401", None),
    ]
    assert pauses == [20.0]
    assert (summary.calls, summary.questions, summary.chunks_left) == (2, 21, 0)
    assert summary.cost_usd == Decimal("0.000802")


def test_generation_continues_where_it_stopped_when_the_llm_fails(
    connection: psycopg.Connection, chunked_course: None, tmp_path: Path
) -> None:
    first = generate(
        connection, tmp_path, FakeLLMClient([reply_for(5), LLMUnavailableError("status 429")])
    )
    second_llm = FakeLLMClient([reply_for(2)])
    second = generate(connection, tmp_path, second_llm)

    assert first.stopped_because == "status 429"
    assert (first.chunks_finished, first.chunks_left) == (5, 2)
    assert len(second_llm.prompts) == 1
    assert "these 2 excerpts" in second_llm.prompts[0].user_prompt
    assert CHUNK_TEXTS[5] in second_llm.prompts[0].user_prompt
    assert CHUNK_TEXTS[0] not in second_llm.prompts[0].user_prompt
    assert (second.chunks_left, second.stopped_because) == (0, None)
    generated = read_lines(tmp_path / GENERATED_FILE_NAME)
    assert [record["chunk_index"] for record in generated] == list(range(7))
    calls = read_lines(tmp_path / CALL_LOG_FILE_NAME)
    assert [call["error"] for call in calls] == [None, "status 429", None]


def test_generation_makes_no_more_calls_than_the_limit(
    connection: psycopg.Connection, chunked_course: None, tmp_path: Path
) -> None:
    llm = FakeLLMClient([reply_for(5)])

    summary = generate(connection, tmp_path, llm, max_calls=1)

    assert (summary.calls, summary.chunks_finished, summary.chunks_left) == (1, 5, 2)


def test_generation_leaves_chunks_for_the_next_run_when_the_reply_is_not_json(
    connection: psycopg.Connection, chunked_course: None, tmp_path: Path
) -> None:
    summary = generate(connection, tmp_path, FakeLLMClient(["Sure! Here are some questions."]), 1)

    assert not (tmp_path / GENERATED_FILE_NAME).exists()
    assert (summary.unreadable_replies, summary.chunks_left) == (1, 7)
    calls = read_lines(tmp_path / CALL_LOG_FILE_NAME)
    assert calls[0]["error"].startswith("The reply is not valid JSON")
    assert calls[0]["input_tokens"] == 1000


def test_generation_marks_a_chunk_done_when_the_model_writes_no_questions_for_it(
    connection: psycopg.Connection, chunked_course: None, tmp_path: Path
) -> None:
    only_first_excerpt = json.dumps(
        {"questions": [{"excerpt": 1, "language": "english", "question": "what is point 1"}]}
    )

    generate(connection, tmp_path, FakeLLMClient([only_first_excerpt]), max_calls=1)

    generated = read_lines(tmp_path / GENERATED_FILE_NAME)
    assert [len(record["questions"]) for record in generated] == [1, 0, 0, 0, 0]


def test_generation_refuses_a_course_without_chunks(
    connection: psycopg.Connection, tmp_path: Path
) -> None:
    create_course(connection, "CS-OS")

    with pytest.raises(GenerationError, match="has no 45s_overlap5s chunks"):
        generate(connection, tmp_path, FakeLLMClient([]))
