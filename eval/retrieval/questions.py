import csv
import re
from dataclasses import dataclass
from pathlib import Path

from ai_service.search_text import comparable_text
from eval.retrieval.language import has_letters

QUESTION_COLUMNS = ["question_id", "question", "course", "lecture", "start_seconds", "end_seconds"]
NOT_COVERED = "not_covered"
MAX_QUESTION_LENGTH = 500
WHOLE_NUMBER_PATTERN = re.compile(r"\d+")
SECONDS_PATTERN = re.compile(r"\d+(\.\d+)?")
TIME_FORMAT_HINT = (
    "write seconds (872 or 872.5), minutes:seconds (14:32) or hours:minutes:seconds (1:02:03)"
)


class RetrievalDataError(Exception):
    def __init__(self, problems: list[str]) -> None:
        super().__init__("\n".join(problems))
        self.problems = problems


@dataclass(frozen=True)
class AnswerRange:
    lecture_number: int
    start_seconds: float
    end_seconds: float


@dataclass(frozen=True)
class Question:
    question_id: str
    text: str
    course_code: str
    ranges: tuple[AnswerRange, ...]
    line_number: int

    @property
    def answerable(self) -> bool:
        return bool(self.ranges)


@dataclass(frozen=True)
class QuestionSet:
    name: str
    path: Path
    questions: tuple[Question, ...]


@dataclass(frozen=True)
class QuestionRow:
    line_number: int
    question_id: str
    text: str
    course_code: str
    lecture: str
    start: str
    end: str


def parse_seconds(text: str) -> float:
    parts = text.strip().split(":")
    well_formed = (
        len(parts) <= 3
        and all(WHOLE_NUMBER_PATTERN.fullmatch(part) for part in parts[:-1])
        and SECONDS_PATTERN.fullmatch(parts[-1]) is not None
    )
    if not well_formed:
        raise ValueError(f"{text!r} is not a time: {TIME_FORMAT_HINT}")
    numbers = [float(part) for part in parts]
    if any(number >= 60 for number in numbers[1:]):
        raise ValueError(f"{text!r} has minutes or seconds of 60 or more after a colon")
    hours, minutes, seconds = [0.0] * (3 - len(numbers)) + numbers
    return hours * 3600 + minutes * 60 + seconds


def row_from_cells(line_number: int, cells: list[str]) -> QuestionRow:
    question_id, text, course_code, lecture, start, end = (cell.strip() for cell in cells)
    return QuestionRow(line_number, question_id, text, course_code.upper(), lecture, start, end)


def read_rows(path: Path) -> tuple[list[QuestionRow], list[str]]:
    rows: list[QuestionRow] = []
    problems: list[str] = []
    with path.open(encoding="utf-8-sig", newline="") as handle:
        reader = csv.reader(handle)
        header = [cell.strip() for cell in next(reader, [])]
        if header != QUESTION_COLUMNS:
            return [], [f"{path.name}: the first line must be {','.join(QUESTION_COLUMNS)}"]
        for cells in reader:
            if not any(cell.strip() for cell in cells):
                continue
            if len(cells) != len(QUESTION_COLUMNS):
                problems.append(
                    f"{path.name} line {reader.line_num}: expected {len(QUESTION_COLUMNS)} "
                    f"columns, found {len(cells)}"
                )
                continue
            rows.append(row_from_cells(reader.line_num, cells))
    return rows, problems


def group_rows(
    file_name: str, rows: list[QuestionRow]
) -> tuple[list[list[QuestionRow]], list[str]]:
    groups: dict[str, list[QuestionRow]] = {}
    problems: list[str] = []
    for row in rows:
        if not row.question_id:
            problems.append(f"{file_name} line {row.line_number}: question_id is empty")
            continue
        group = groups.setdefault(row.question_id, [])
        if group and (row.text, row.course_code) != (group[0].text, group[0].course_code):
            problems.append(
                f"{file_name} line {row.line_number}: {row.question_id} has a different question "
                f"or course than on line {group[0].line_number}"
            )
            continue
        group.append(row)
    return list(groups.values()), problems


def required_field_problems(where: str, row: QuestionRow) -> list[str]:
    problems = []
    if not row.text:
        problems.append(f"{where}: the question is empty")
    elif not has_letters(row.text):
        problems.append(f"{where}: the question has no Latin or Devanagari letters")
    if len(row.text) > MAX_QUESTION_LENGTH:
        problems.append(f"{where}: the question is longer than {MAX_QUESTION_LENGTH} characters")
    if not row.course_code:
        problems.append(f"{where}: course is empty")
    return problems


def parse_range(where: str, row: QuestionRow) -> tuple[AnswerRange | None, list[str]]:
    if not WHOLE_NUMBER_PATTERN.fullmatch(row.lecture) or int(row.lecture) == 0:
        return None, [f"{where}: lecture must be a lecture number or {NOT_COVERED}"]
    try:
        start_seconds = parse_seconds(row.start)
        end_seconds = parse_seconds(row.end)
    except ValueError as error:
        return None, [f"{where}: {error}"]
    if start_seconds >= end_seconds:
        return None, [f"{where}: start_seconds must be before end_seconds"]
    return AnswerRange(int(row.lecture), start_seconds, end_seconds), []


def answer_ranges(
    file_name: str, rows: list[QuestionRow]
) -> tuple[tuple[AnswerRange, ...], list[str]]:
    if any(row.lecture.lower() == NOT_COVERED for row in rows):
        if len(rows) > 1:
            return (), [
                f"{file_name} line {rows[0].line_number}: a {NOT_COVERED} question has one row"
            ]
        if rows[0].start or rows[0].end:
            return (), [f"{file_name} line {rows[0].line_number}: {NOT_COVERED} has no times"]
        return (), []
    ranges: list[AnswerRange] = []
    problems: list[str] = []
    for row in rows:
        answer_range, range_problems = parse_range(f"{file_name} line {row.line_number}", row)
        problems += range_problems
        if answer_range is not None:
            ranges.append(answer_range)
    return tuple(ranges), problems


def question_from_rows(
    file_name: str, rows: list[QuestionRow]
) -> tuple[Question | None, list[str]]:
    first = rows[0]
    problems = required_field_problems(f"{file_name} line {first.line_number}", first)
    ranges, range_problems = answer_ranges(file_name, rows)
    problems += range_problems
    if problems:
        return None, problems
    return Question(first.question_id, first.text, first.course_code, ranges, first.line_number), []


def duplicate_text_problems(question_set: QuestionSet) -> list[str]:
    first_by_text: dict[str, Question] = {}
    problems: list[str] = []
    for question in question_set.questions:
        earlier = first_by_text.setdefault(comparable_text(question.text), question)
        if earlier is not question:
            problems.append(
                f"{question_set.path.name} line {question.line_number}: {question.question_id} "
                f"is the same question as {earlier.question_id} (line {earlier.line_number})"
            )
    return problems


def read_question_set(path: Path, name: str) -> tuple[QuestionSet, list[str]]:
    if not path.is_file():
        return QuestionSet(name, path, ()), [f"{path} does not exist"]
    rows, problems = read_rows(path)
    groups, group_problems = group_rows(path.name, rows)
    problems += group_problems
    questions: list[Question] = []
    for group in groups:
        question, question_problems = question_from_rows(path.name, group)
        problems += question_problems
        if question is not None:
            questions.append(question)
    question_set = QuestionSet(name, path, tuple(questions))
    if not rows and not problems:
        problems.append(f"{path.name} has no questions")
    return question_set, problems + duplicate_text_problems(question_set)
