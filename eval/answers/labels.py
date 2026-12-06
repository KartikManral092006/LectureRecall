import csv
import random
import re
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from ai_service.answer_prompt import clock_time
from ai_service.search import ChunkDetails
from eval.answers.answer_run import EvaluatedAnswer, judge_case
from eval.answers.judge import JUDGE_CRITERIA, CitedExcerpt, JudgeCase
from eval.records import text_sha256

DEFAULT_LABELS_PATH = Path("eval/data/labels/dev-answers.csv")
LABELING_SAMPLE_SIZE = 50
LABELING_SAMPLE_SEED = 6
ANSWER_COLUMNS = ["question_id", "course", "question", "answer", "citations", "answer_sha256"]
LABEL_COLUMNS = [*ANSWER_COLUMNS, *JUDGE_CRITERIA, "notes"]
CITATION_PATTERN = re.compile(r"(\d+):(\d+)")
SAMPLE_RULE = (
    f"The sheet holds every answered dev question when there are at most "
    f"{LABELING_SAMPLE_SIZE}, otherwise a random sample of {LABELING_SAMPLE_SIZE} "
    f"(seed {LABELING_SAMPLE_SEED}) in dev.csv order."
)


class LabelingError(Exception):
    def __init__(self, problems: list[str]) -> None:
        super().__init__("\n".join(problems))
        self.problems = problems


@dataclass(frozen=True)
class LabeledAnswer:
    line_number: int
    question_id: str
    course_code: str
    question: str
    answer: str
    citations: tuple[tuple[int, int], ...]
    labels: dict[str, int]


def excerpts_path_for(sheet_path: Path) -> Path:
    return sheet_path.with_name(f"{sheet_path.stem}-excerpts.md")


def labeling_sample(answers: Sequence[EvaluatedAnswer]) -> list[EvaluatedAnswer]:
    answered = [answer for answer in answers if answer.outcome.status == "answered"]
    if len(answered) <= LABELING_SAMPLE_SIZE:
        return answered
    chosen = random.Random(LABELING_SAMPLE_SEED).sample(range(len(answered)), LABELING_SAMPLE_SIZE)
    return [answered[index] for index in sorted(chosen)]


def citations_cell(answer: EvaluatedAnswer) -> str:
    return " ".join(
        f"{citation.number}:{answer.prompt_chunks[citation.number - 1].chunk_id}"
        for citation in answer.outcome.citations
    )


def sheet_row(answer: EvaluatedAnswer) -> list[str]:
    answer_text = answer.outcome.answer_text or ""
    return [
        answer.question.question_id,
        answer.question.course_code,
        answer.question.text,
        answer_text,
        citations_cell(answer),
        text_sha256(answer_text),
        *["" for _ in JUDGE_CRITERIA],
        "",
    ]


def write_labeling_sheet(path: Path, answers: Sequence[EvaluatedAnswer]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(LABEL_COLUMNS)
        writer.writerows(sheet_row(answer) for answer in answers)


def labeling_guide_lines() -> list[str]:
    return [
        "# How to label",
        "",
        "For every row of the CSV, write 1 (yes) or 0 (no) in faithful, citations_correct and "
        "answers_question, using only the question, the answer and its cited excerpts below. "
        "Label every row before you look at any judge score. Do not edit the question, answer, "
        "citations or answer_sha256 columns. notes is optional.",
        "",
        *[f"- **{criterion}**: {meaning}" for criterion, meaning in JUDGE_CRITERIA.items()],
        "",
    ]


def excerpt_lines(excerpt: CitedExcerpt) -> list[str]:
    chunk = excerpt.chunk
    times = f"{clock_time(chunk.start_seconds)} to {clock_time(chunk.end_seconds)}"
    return [
        f"[{excerpt.number}] Lecture {chunk.lecture_number} ({chunk.lecture_title}), {times}:",
        "",
        chunk.text,
        "",
    ]


def case_body_lines(case: JudgeCase) -> list[str]:
    lines = [
        f"Question: {case.question}",
        "",
        f"Answer: {case.answer_text}",
        "",
        "Cited excerpts:",
        "",
    ]
    for excerpt in case.excerpts:
        lines += excerpt_lines(excerpt)
    return lines


def case_lines(question_id: str, case: JudgeCase) -> list[str]:
    return [f"## {question_id}", "", *case_body_lines(case)]


def write_excerpts(path: Path, answers: Sequence[EvaluatedAnswer]) -> None:
    lines = labeling_guide_lines()
    for answer in answers:
        lines += case_lines(answer.question.question_id, judge_case(answer))
    path.write_text("\n".join(lines), encoding="utf-8")


def parse_citations(text: str) -> tuple[tuple[int, int], ...]:
    citations = []
    for item in text.split():
        match = CITATION_PATTERN.fullmatch(item)
        if match is None:
            raise ValueError(f"{item!r} is not citation_number:chunk_id")
        citations.append((int(match.group(1)), int(match.group(2))))
    if not citations:
        raise ValueError("an answered question has at least one citation")
    return tuple(citations)


def label_problems(place: str, row: dict[str, str]) -> list[str]:
    problems = []
    unlabeled = [criterion for criterion in JUDGE_CRITERIA if not row[criterion].strip()]
    if unlabeled:
        problems.append(f"{place}: not labeled yet: {', '.join(unlabeled)}")
    for criterion in JUDGE_CRITERIA:
        value = row[criterion].strip()
        if value and value not in ("0", "1"):
            problems.append(f"{place}: {criterion} must be 0 or 1, got {value!r}")
    return problems


def row_problems(place: str, row: dict[str, str]) -> list[str]:
    problems = label_problems(place, row)
    if text_sha256(row["answer"]) != row["answer_sha256"].strip():
        problems.append(
            f"{place}: the answer text differs from the one the sheet was written with. The "
            "judge must see the answer you labeled, so undo the change."
        )
    try:
        parse_citations(row["citations"])
    except ValueError as error:
        problems.append(f"{place}: citations: {error}")
    return problems


def labeled_answer(line_number: int, row: dict[str, str]) -> LabeledAnswer:
    return LabeledAnswer(
        line_number=line_number,
        question_id=row["question_id"].strip(),
        course_code=row["course"].strip(),
        question=row["question"],
        answer=row["answer"],
        citations=parse_citations(row["citations"]),
        labels={criterion: int(row[criterion].strip()) for criterion in JUDGE_CRITERIA},
    )


def rows_with_first_line_numbers(reader: csv.DictReader) -> list[tuple[int, dict[str, str]]]:
    rows: list[tuple[int, dict[str, str]]] = []
    last_line_read = reader.line_num
    for row in reader:
        cells = {column: row.get(column) or "" for column in LABEL_COLUMNS}
        rows.append((last_line_read + 1, cells))
        last_line_read = reader.line_num
    return rows


def read_sheet_rows(path: Path) -> list[tuple[int, dict[str, str]]]:
    if not path.exists():
        raise LabelingError([f"{path} does not exist. Write it with: python -m eval.answers.run"])
    with path.open(encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        if reader.fieldnames != LABEL_COLUMNS:
            raise LabelingError(
                [f"{path} must have exactly this header: {','.join(LABEL_COLUMNS)}"]
            )
        return rows_with_first_line_numbers(reader)


def read_labels(path: Path) -> list[LabeledAnswer]:
    rows = read_sheet_rows(path)
    problems: list[str] = [] if rows else [f"{path} has no answers to label"]
    seen_ids: set[str] = set()
    for line_number, row in rows:
        place = f"{path.name} line {line_number} ({row['question_id']})"
        problems += row_problems(place, row)
        if row["question_id"] in seen_ids:
            problems.append(f"{place}: the question id appears twice")
        seen_ids.add(row["question_id"])
    if problems:
        raise LabelingError(problems)
    return [labeled_answer(line_number, row) for line_number, row in rows]


def labeled_judge_case(labeled: LabeledAnswer, chunks: dict[int, ChunkDetails]) -> JudgeCase:
    excerpts = tuple(
        CitedExcerpt(number, chunks[chunk_id]) for number, chunk_id in labeled.citations
    )
    return JudgeCase(labeled.question, labeled.answer, excerpts)
