import json
import random
from collections import Counter
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path
from typing import Any

from ai_service.training.leakage import EvalQuestion, SyntheticPair
from ai_service.training.synthetic_questions import QUESTION_LANGUAGES
from eval.retrieval.questions import QuestionSet

TRAINING_COLUMNS = ("anchor", "positive")
MINIMUM_VALIDATION_CHUNKS = 2
SPLIT_RULE = (
    "Chunks, not single questions, are split: a shuffled share of the chunks (with a fixed seed), "
    f"and at least {MINIMUM_VALIDATION_CHUNKS}, goes to validation with all of its questions, so "
    "no passage is in both files and the validation loss always has another passage to compare "
    "with."
)


class TrainingDataError(Exception):
    pass


@dataclass(frozen=True)
class TrainingSplit:
    train: list[SyntheticPair]
    validation: list[SyntheticPair]


@dataclass(frozen=True)
class CallTotals:
    calls: int
    failed_calls: int
    input_tokens: int
    output_tokens: int
    cost_usd: Decimal


def pairs_from_record(record: dict[str, Any]) -> list[SyntheticPair]:
    return [
        SyntheticPair(
            question=question["text"],
            language=question["language"],
            chunk_id=int(record["chunk_id"]),
            lecture_number=int(record["lecture_number"]),
            chunk_index=int(record["chunk_index"]),
            passage=record["passage"],
        )
        for question in record["questions"]
    ]


def read_generated_records(path: Path) -> list[dict[str, Any]]:
    if not path.is_file():
        raise TrainingDataError(
            f"{path} does not exist. Generate questions first: "
            "python -m ai_service.training.generate_questions"
        )
    records = []
    for line_number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        if not line.strip():
            continue
        try:
            record = json.loads(line)
            pairs_from_record(record)
        except (json.JSONDecodeError, KeyError, TypeError, ValueError) as error:
            raise TrainingDataError(f"{path} line {line_number}: {error!r}") from error
        records.append(record)
    return records


def pairs_from_records(records: list[dict[str, Any]]) -> list[SyntheticPair]:
    return [pair for record in records for pair in pairs_from_record(record)]


def read_call_records(path: Path) -> list[dict[str, Any]]:
    calls: list[dict[str, Any]] = []
    for line_number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        if not line.strip():
            continue
        try:
            calls.append(json.loads(line))
        except ValueError as error:
            raise TrainingDataError(
                f"{path} line {line_number} is not valid JSON, probably cut off when the "
                "command was stopped. Remove that line and run again."
            ) from error
    return calls


def read_call_totals(path: Path) -> CallTotals:
    if not path.is_file():
        return CallTotals(0, 0, 0, 0, Decimal(0))
    calls = read_call_records(path)
    return CallTotals(
        calls=len(calls),
        failed_calls=len([call for call in calls if call["error"] is not None]),
        input_tokens=sum(call["input_tokens"] for call in calls),
        output_tokens=sum(call["output_tokens"] for call in calls),
        cost_usd=sum((Decimal(call["cost_usd"]) for call in calls), Decimal(0)),
    )


def eval_questions_from(question_sets: list[QuestionSet]) -> list[EvalQuestion]:
    return [
        EvalQuestion(question.question_id, question_set.name, question.text)
        for question_set in question_sets
        for question in question_set.questions
    ]


def validation_chunk_ids(chunk_ids: list[int], validation_share: float, seed: int) -> set[int]:
    shuffled = sorted(chunk_ids)
    random.Random(seed).shuffle(shuffled)
    count = max(MINIMUM_VALIDATION_CHUNKS, round(len(shuffled) * validation_share))
    return set(shuffled[:count])


def check_one_chunk_id_per_passage(pairs: list[SyntheticPair]) -> None:
    chunk_ids_by_passage: dict[str, set[int]] = {}
    for pair in pairs:
        chunk_ids_by_passage.setdefault(pair.passage, set()).add(pair.chunk_id)
    for chunk_ids in chunk_ids_by_passage.values():
        if len(chunk_ids) > 1:
            raise TrainingDataError(
                f"The same passage was generated for chunks {sorted(chunk_ids)}, probably before "
                "and after a re-index. Remove the older records from generated.jsonl so the "
                "passage cannot land in both training and validation."
            )


def check_one_chunk_config(records: list[dict[str, Any]]) -> None:
    chunk_configs = sorted({record["chunk_config"] for record in records})
    if len(chunk_configs) > 1:
        raise TrainingDataError(
            f"generated.jsonl mixes chunk configs {chunk_configs}. Overlapping passages from two "
            "configs could land in both training and validation: keep one config."
        )


def split_by_chunk(pairs: list[SyntheticPair], validation_share: float, seed: int) -> TrainingSplit:
    check_one_chunk_id_per_passage(pairs)
    chunk_ids = sorted({pair.chunk_id for pair in pairs})
    if len(chunk_ids) <= MINIMUM_VALIDATION_CHUNKS:
        raise TrainingDataError(
            f"Only {len(chunk_ids)} chunks have questions. The split needs at least "
            f"{MINIMUM_VALIDATION_CHUNKS + 1}: {MINIMUM_VALIDATION_CHUNKS} for validation and the "
            "rest for training."
        )
    validation_ids = validation_chunk_ids(chunk_ids, validation_share, seed)
    return TrainingSplit(
        train=[pair for pair in pairs if pair.chunk_id not in validation_ids],
        validation=[pair for pair in pairs if pair.chunk_id in validation_ids],
    )


def training_row(pair: SyntheticPair, query_prefix: str, passage_prefix: str) -> dict[str, Any]:
    return {
        "anchor": query_prefix + pair.question,
        "positive": passage_prefix + pair.passage,
        "chunk_id": pair.chunk_id,
        "lecture_number": pair.lecture_number,
        "chunk_index": pair.chunk_index,
        "language": pair.language,
    }


def write_training_file(
    path: Path, pairs: list[SyntheticPair], query_prefix: str, passage_prefix: str
) -> None:
    lines = [
        json.dumps(training_row(pair, query_prefix, passage_prefix), ensure_ascii=False)
        for pair in pairs
    ]
    path.write_text("".join(line + "\n" for line in lines), encoding="utf-8")


def language_counts(pairs: list[SyntheticPair]) -> dict[str, int]:
    counts = Counter(pair.language for pair in pairs)
    return {language: counts[language] for language in QUESTION_LANGUAGES}


def part_document(pairs: list[SyntheticPair]) -> dict[str, Any]:
    return {
        "pairs": len(pairs),
        "chunks": len({pair.chunk_id for pair in pairs}),
        "languages": language_counts(pairs),
    }
