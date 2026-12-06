import re
from dataclasses import dataclass

NOT_COVERED_REPLY = "NOT_COVERED"
CITATION_PATTERN = re.compile(r"\[(\d+)\]")
LEADING_CITATIONS_PATTERN = re.compile(r"^\s*(\[\d+\]\s*)+")
QUESTION_MARK_EXCLAMATION_DANDA_OR_LINE_BREAK = r"[?!।\n]"
FULL_STOP_NOT_BEFORE_A_DIGIT = r"\.(?!\d)"
FULL_STOP_NOT_AFTER_A_DIGIT = r"(?<!\d)\."
SENTENCE_END_PATTERN = re.compile(
    "|".join(
        [
            QUESTION_MARK_EXCLAMATION_DANDA_OR_LINE_BREAK,
            FULL_STOP_NOT_BEFORE_A_DIGIT,
            FULL_STOP_NOT_AFTER_A_DIGIT,
        ]
    )
)


@dataclass(frozen=True)
class CitationCheck:
    valid: bool
    not_covered: bool
    cleaned_text: str
    cited_numbers: tuple[int, ...]
    removed_citations: tuple[int, ...]
    uncited_sentences: tuple[str, ...]


def remove_unknown_citations(text: str, chunk_count: int) -> tuple[str, list[int]]:
    kept_parts: list[str] = []
    removed: list[int] = []
    position = 0
    for match in CITATION_PATTERN.finditer(text):
        kept_parts.append(text[position : match.start()])
        number = int(match.group(1))
        if 1 <= number <= chunk_count:
            kept_parts.append(match.group(0))
        else:
            removed.append(number)
            kept_parts[-1] = kept_parts[-1].rstrip(" \t")
        position = match.end()
    kept_parts.append(text[position:])
    return "".join(kept_parts).strip(), removed


def has_letter(text: str) -> bool:
    return any(character.isalpha() for character in text)


def split_sentences(text: str) -> list[str]:
    sentences: list[str] = []
    for piece in SENTENCE_END_PATTERN.split(text):
        leading = LEADING_CITATIONS_PATTERN.match(piece)
        if leading and sentences:
            sentences[-1] = f"{sentences[-1]} {leading.group(0).strip()}"
            piece = piece[leading.end() :]
        if has_letter(piece):
            sentences.append(piece.strip())
    return sentences


def cited_numbers_in_order(text: str) -> tuple[int, ...]:
    numbers: list[int] = []
    for match in CITATION_PATTERN.finditer(text):
        number = int(match.group(1))
        if number not in numbers:
            numbers.append(number)
    return tuple(numbers)


def check_citations(text: str, chunk_count: int) -> CitationCheck:
    if text.strip() == NOT_COVERED_REPLY:
        return CitationCheck(False, True, NOT_COVERED_REPLY, (), (), ())
    cleaned_text, removed = remove_unknown_citations(text, chunk_count)
    uncited = tuple(
        sentence
        for sentence in split_sentences(cleaned_text)
        if not CITATION_PATTERN.search(sentence)
    )
    cited_numbers = cited_numbers_in_order(cleaned_text)
    valid = bool(cited_numbers) and not uncited
    return CitationCheck(valid, False, cleaned_text, cited_numbers, tuple(removed), uncited)
