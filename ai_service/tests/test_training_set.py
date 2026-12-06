import argparse
import json
from pathlib import Path
from typing import Any

import pytest

from ai_service.tests.fakes import FakeEmbedder
from ai_service.training.build_training_set import (
    LEAKAGE_REPORT_FILE_NAME,
    MANIFEST_FILE_NAME,
    TRAIN_FILE_NAME,
    VALIDATION_FILE_NAME,
    BuildRequest,
    build_training_set,
)
from ai_service.training.generate_questions import CALL_LOG_FILE_NAME, GENERATED_FILE_NAME
from ai_service.training.leakage import LeakageConfig, SyntheticPair
from ai_service.training.train_embeddings import TrainingDataError as TrainerDataError
from ai_service.training.train_embeddings import (
    check_base_model,
    read_training_pairs,
    warmup_share,
)
from ai_service.training.training_set import (
    TrainingDataError,
    check_one_chunk_config,
    read_call_totals,
    split_by_chunk,
    training_row,
)

QUESTIONS_HEADER = "question_id,question,course,lecture,start_seconds,end_seconds"


def pairs_for_chunks(chunk_count: int) -> list[SyntheticPair]:
    return [
        SyntheticPair(
            f"question {number} about chunk {chunk_id}",
            language,
            chunk_id,
            1,
            chunk_id,
            f"passage of chunk {chunk_id}",
        )
        for chunk_id in range(1, chunk_count + 1)
        for number, language in enumerate(("english", "hinglish", "hindi"))
    ]


def generated_record(chunk_id: int, questions: list[tuple[str, str]]) -> dict[str, Any]:
    return {
        "chunk_id": chunk_id,
        "course": "CS-OS",
        "lecture_number": 1,
        "chunk_index": chunk_id - 1,
        "chunk_config": "45s_overlap5s",
        "passage": f"Passage {chunk_id}: semaphores, mutexes and monitors.",
        "questions": [{"language": language, "text": text} for language, text in questions],
        "llm_model": "fake-llm",
        "prompt_version": "1",
        "created_at": "2026-12-06T10:00:00+00:00",
    }


def write_course_folder(folder: Path, chunk_count: int) -> None:
    folder.mkdir(parents=True)
    records = [
        generated_record(
            chunk_id,
            [
                ("english", f"how is resource number {chunk_id} protected"),
                ("hinglish", f"resource {chunk_id} ko kaise protect karte hain"),
            ],
        )
        for chunk_id in range(1, chunk_count + 1)
    ]
    records[0]["questions"].append({"language": "english", "text": "What is a mutex?"})
    lines = [json.dumps(record, ensure_ascii=False) for record in records]
    (folder / GENERATED_FILE_NAME).write_text("\n".join(lines) + "\n", encoding="utf-8")
    call = {"input_tokens": 1000, "output_tokens": 100, "cost_usd": "0.000401", "error": None}
    (folder / CALL_LOG_FILE_NAME).write_text(json.dumps(call) + "\n", encoding="utf-8")


def write_question_files(folder: Path) -> None:
    folder.mkdir(parents=True)
    dev = [QUESTIONS_HEADER, "d1,semaphore kya hai,CS-OS,1,0,40"]
    test = [QUESTIONS_HEADER, "t1,what is a mutex,CS-OS,1,40,80"]
    (folder / "dev.csv").write_text("\n".join(dev) + "\n", encoding="utf-8")
    (folder / "test.csv").write_text("\n".join(test) + "\n", encoding="utf-8")


def build_request(tmp_path: Path) -> BuildRequest:
    return BuildRequest(
        course_code="CS-OS",
        course_folder=tmp_path / "training" / "CS-OS",
        questions_folder=tmp_path / "questions",
        leakage=LeakageConfig(similarity_threshold=0.99),
        validation_share=0.1,
        seed=42,
        command="python -m ai_service.training.build_training_set --course CS-OS",
    )


def test_split_puts_every_question_of_a_chunk_on_the_same_side() -> None:
    split = split_by_chunk(pairs_for_chunks(20), validation_share=0.1, seed=42)

    train_chunks = {pair.chunk_id for pair in split.train}
    validation_chunks = {pair.chunk_id for pair in split.validation}
    assert len(validation_chunks) == 2
    assert len(split.validation) == 6
    assert len(split.train) == 54
    assert train_chunks.isdisjoint(validation_chunks)


def test_split_is_the_same_every_time_for_the_same_seed() -> None:
    pairs = pairs_for_chunks(30)

    first = split_by_chunk(pairs, validation_share=0.1, seed=7)
    second = split_by_chunk(list(reversed(pairs)), validation_share=0.1, seed=7)

    assert {pair.chunk_id for pair in first.validation} == {
        pair.chunk_id for pair in second.validation
    }


def test_split_puts_at_least_two_chunks_in_validation_when_the_share_is_smaller() -> None:
    split = split_by_chunk(pairs_for_chunks(5), validation_share=0.1, seed=42)

    assert len({pair.chunk_id for pair in split.validation}) == 2
    assert len({pair.chunk_id for pair in split.train}) == 3


def test_split_refuses_when_too_few_chunks_have_questions() -> None:
    with pytest.raises(TrainingDataError, match="Only 2 chunks have questions"):
        split_by_chunk(pairs_for_chunks(2), validation_share=0.1, seed=42)


def test_training_row_has_prefixed_anchor_and_positive_and_the_source_chunk() -> None:
    pair = SyntheticPair("semaphore kya hai", "hinglish", 41, 3, 7, "A semaphore is a counter.")

    row = training_row(pair, "query: ", "passage: ")

    assert row == {
        "anchor": "query: semaphore kya hai",
        "positive": "passage: A semaphore is a counter.",
        "chunk_id": 41,
        "lecture_number": 3,
        "chunk_index": 7,
        "language": "hinglish",
    }


def test_build_writes_files_the_training_script_reads_and_removes_a_test_question(
    tmp_path: Path,
) -> None:
    request = build_request(tmp_path)
    write_course_folder(request.course_folder, chunk_count=10)
    write_question_files(request.questions_folder)

    build = build_training_set(request, FakeEmbedder().model("intfloat/multilingual-e5-base"))

    train = read_training_pairs(build.folder / TRAIN_FILE_NAME)
    validation = read_training_pairs(build.folder / VALIDATION_FILE_NAME)
    assert len(train) + len(validation) == 20
    assert len(validation) == 4
    assert train[0]["anchor"].startswith("query: ")
    assert train[0]["positive"].startswith("passage: Passage ")
    assert all("mutex?" not in pair["anchor"] for pair in train + validation)
    manifest = json.loads((build.folder / MANIFEST_FILE_NAME).read_text(encoding="utf-8"))
    assert manifest["base_model"] == "intfloat/multilingual-e5-base"
    assert manifest["source"]["questions"] == 21
    assert manifest["source"]["input_tokens"] == 1000
    assert manifest["source"]["chunks_with_questions"] == 10
    assert manifest["source"]["llm_models"] == ["fake-llm"]
    assert manifest["leakage_filter"]["removed_total"] == 1
    assert manifest["leakage_filter"]["removed"]["exact_eval_match"] == 1
    assert manifest["leakage_filter"]["similarity_threshold"] == 0.99
    assert manifest["eval_questions"]["test"]["questions"] == 1
    assert manifest["split"]["validation"]["chunks"] == 2
    assert manifest["format"]["training_columns"] == ["anchor", "positive"]
    report = (build.folder / LEAKAGE_REPORT_FILE_NAME).read_text(encoding="utf-8")
    assert "exact_eval_match 1.0000: What is a mutex? ~ t1: what is a mutex" in report


def test_build_refuses_to_run_without_the_test_questions(tmp_path: Path) -> None:
    request = build_request(tmp_path)
    write_course_folder(request.course_folder, chunk_count=3)
    write_question_files(request.questions_folder)
    (request.questions_folder / "test.csv").unlink()

    with pytest.raises(TrainingDataError, match="test.csv does not exist"):
        build_training_set(request, FakeEmbedder().model())


def test_training_script_rejects_a_pair_without_a_positive(tmp_path: Path) -> None:
    path = tmp_path / "train.jsonl"
    path.write_text('{"anchor": "query: semaphore kya hai", "positive": " "}\n', encoding="utf-8")

    with pytest.raises(TrainerDataError, match="line 1 needs text in both anchor and positive"):
        read_training_pairs(path)


def test_read_call_totals_adds_up_every_logged_call(tmp_path: Path) -> None:
    calls = tmp_path / "calls.jsonl"
    calls.write_text(
        '{"error": null, "input_tokens": 100, "output_tokens": 20, "cost_usd": "0.001"}\n'
        '{"error": "429", "input_tokens": 0, "output_tokens": 0, "cost_usd": "0"}\n',
        encoding="utf-8",
    )

    totals = read_call_totals(calls)

    assert (totals.calls, totals.failed_calls, totals.input_tokens) == (2, 1, 100)
    assert str(totals.cost_usd) == "0.001"


def test_read_call_totals_names_the_line_when_a_call_record_was_cut_off(tmp_path: Path) -> None:
    calls = tmp_path / "calls.jsonl"
    calls.write_text(
        '{"error": null, "input_tokens": 100, "output_tokens": 20, "cost_usd": "0.001"}\n'
        '{"error": null, "input_tok',
        encoding="utf-8",
    )

    with pytest.raises(TrainingDataError, match="line 2 is not valid JSON"):
        read_call_totals(calls)


def test_warmup_share_accepts_zero_and_refuses_one_or_more() -> None:
    assert warmup_share("0") == 0.0
    assert warmup_share("0.1") == 0.1
    with pytest.raises(argparse.ArgumentTypeError):
        warmup_share("1")


def test_split_refuses_a_passage_that_appears_under_two_chunk_ids() -> None:
    pairs = pairs_for_chunks(6)
    repeated = SyntheticPair("an old question", "english", 99, 1, 99, "passage of chunk 2")

    with pytest.raises(TrainingDataError, match=r"chunks \[2, 99\]"):
        split_by_chunk([*pairs, repeated], 0.2, seed=7)


def test_check_one_chunk_config_refuses_records_from_two_chunk_configs() -> None:
    records = [{"chunk_config": "45s_overlap5s"}, {"chunk_config": "30s_overlap5s"}]

    with pytest.raises(TrainingDataError, match="mixes chunk configs"):
        check_one_chunk_config(records)


def test_check_base_model_refuses_a_training_set_made_for_another_model() -> None:
    manifest = {"base_model": "intfloat/multilingual-e5-base"}

    check_base_model(manifest, "intfloat/multilingual-e5-base")
    check_base_model(None, "any/model")
    with pytest.raises(TrainerDataError, match="Use --base-model intfloat/multilingual-e5-base"):
        check_base_model(manifest, "intfloat/multilingual-e5-small")
