import csv
from pathlib import Path

import pytest

from eval.answers.labels import (
    LABEL_COLUMNS,
    LabelingError,
    answer_sha256,
    parse_citations,
    read_labels,
)

ANSWER = "A semaphore is a counter [1]. Processes wait on it [1][3]."


def label_row(question_id: str = "d1", labels: tuple[str, str, str] = ("1", "0", "1")) -> dict:
    faithful, citations_correct, answers_question = labels
    return {
        "question_id": question_id,
        "course": "CS-OS",
        "question": "semaphore kya hai",
        "answer": ANSWER,
        "citations": "1:41 3:44",
        "answer_sha256": answer_sha256(ANSWER),
        "faithful": faithful,
        "citations_correct": citations_correct,
        "answers_question": answers_question,
        "notes": "",
    }


def write_sheet(path: Path, rows: list[dict], columns: list[str] = LABEL_COLUMNS) -> Path:
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=columns, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)
    return path


def problems_of(path: Path) -> list[str]:
    with pytest.raises(LabelingError) as error:
        read_labels(path)
    return error.value.problems


def test_read_labels_reads_labels_and_citations(tmp_path: Path) -> None:
    labeled = read_labels(write_sheet(tmp_path / "sheet.csv", [label_row()]))

    assert labeled[0].labels == {"faithful": 1, "citations_correct": 0, "answers_question": 1}
    assert labeled[0].citations == ((1, 41), (3, 44))
    assert labeled[0].line_number == 2


def test_read_labels_lists_every_unlabeled_or_invalid_cell(tmp_path: Path) -> None:
    rows = [label_row("d1", ("", "1", "yes")), label_row("d2", ("1", "1", "1"))]

    problems = problems_of(write_sheet(tmp_path / "sheet.csv", rows))

    assert problems == [
        "sheet.csv line 2 (d1): not labeled yet: faithful",
        "sheet.csv line 2 (d1): answers_question must be 0 or 1, got 'yes'",
    ]


def test_read_labels_refuses_an_answer_edited_after_the_sheet_was_written(tmp_path: Path) -> None:
    row = label_row()
    row["answer"] = ANSWER.replace("counter", "lock")

    problems = problems_of(write_sheet(tmp_path / "sheet.csv", [row]))

    assert "the answer text differs" in problems[0]


def test_read_labels_refuses_a_question_id_twice(tmp_path: Path) -> None:
    problems = problems_of(write_sheet(tmp_path / "sheet.csv", [label_row(), label_row()]))

    assert problems == ["sheet.csv line 3 (d1): the question id appears twice"]


def test_read_labels_refuses_a_different_header(tmp_path: Path) -> None:
    columns = [column for column in LABEL_COLUMNS if column != "notes"]

    problems = problems_of(write_sheet(tmp_path / "sheet.csv", [label_row()], columns))

    assert "must have exactly this header" in problems[0]


def test_read_labels_points_to_the_run_command_when_the_sheet_is_missing(tmp_path: Path) -> None:
    problems = problems_of(tmp_path / "missing.csv")

    assert "python -m eval.answers.run" in problems[0]


def test_parse_citations_needs_number_colon_chunk_id_pairs() -> None:
    assert parse_citations("2:10 5:11") == ((2, 10), (5, 11))
    with pytest.raises(ValueError, match="citation_number:chunk_id"):
        parse_citations("2-10")
    with pytest.raises(ValueError, match="at least one citation"):
        parse_citations("  ")
