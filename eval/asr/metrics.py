from collections.abc import Iterable
from dataclasses import dataclass

import jiwer


@dataclass(frozen=True)
class WordErrorCounts:
    substitutions: int
    deletions: int
    insertions: int
    hits: int

    @property
    def reference_words(self) -> int:
        return self.substitutions + self.deletions + self.hits

    @property
    def errors(self) -> int:
        return self.substitutions + self.deletions + self.insertions

    @property
    def rate(self) -> float:
        return self.errors / self.reference_words


@dataclass(frozen=True)
class TermCount:
    occurrences: int
    correct: int


@dataclass(frozen=True)
class ClipComparison:
    counts: WordErrorCounts
    matched_reference_positions: frozenset[int]
    reference_words: tuple[str, ...]


def compare_words(reference: str, hypothesis: str) -> ClipComparison:
    output = jiwer.process_words(reference, hypothesis)
    counts = WordErrorCounts(
        substitutions=output.substitutions,
        deletions=output.deletions,
        insertions=output.insertions,
        hits=output.hits,
    )
    matched_positions: set[int] = set()
    for chunk in output.alignments[0]:
        if chunk.type == "equal":
            matched_positions.update(range(chunk.ref_start_idx, chunk.ref_end_idx))
    return ClipComparison(counts, frozenset(matched_positions), tuple(reference.split()))


def add_counts(counts: Iterable[WordErrorCounts]) -> WordErrorCounts:
    total = WordErrorCounts(0, 0, 0, 0)
    for count in counts:
        total = WordErrorCounts(
            substitutions=total.substitutions + count.substitutions,
            deletions=total.deletions + count.deletions,
            insertions=total.insertions + count.insertions,
            hits=total.hits + count.hits,
        )
    return total


def term_start_positions(words: tuple[str, ...], term_words: tuple[str, ...]) -> list[int]:
    last_start = len(words) - len(term_words)
    return [
        start
        for start in range(last_start + 1)
        if words[start : start + len(term_words)] == term_words
    ]


def term_was_transcribed(comparison: ClipComparison, start: int, word_count: int) -> bool:
    term_positions = range(start, start + word_count)
    return all(position in comparison.matched_reference_positions for position in term_positions)


def count_term(comparison: ClipComparison, term_words: tuple[str, ...]) -> TermCount:
    starts = term_start_positions(comparison.reference_words, term_words)
    correct = 0
    for start in starts:
        if term_was_transcribed(comparison, start, len(term_words)):
            correct += 1
    return TermCount(occurrences=len(starts), correct=correct)


def count_terms(
    comparison: ClipComparison, normalized_terms: dict[str, str]
) -> dict[str, TermCount]:
    return {
        term: count_term(comparison, tuple(normalized.split()))
        for term, normalized in normalized_terms.items()
        if normalized
    }


def add_term_counts(per_clip: Iterable[dict[str, TermCount]]) -> dict[str, TermCount]:
    totals: dict[str, TermCount] = {}
    for clip_counts in per_clip:
        for term, count in clip_counts.items():
            previous = totals.get(term, TermCount(0, 0))
            totals[term] = TermCount(
                previous.occurrences + count.occurrences, previous.correct + count.correct
            )
    return totals


def term_error_rate(term_counts: dict[str, TermCount]) -> float | None:
    occurrences = sum(count.occurrences for count in term_counts.values())
    if occurrences == 0:
        return None
    correct = sum(count.correct for count in term_counts.values())
    return 1 - correct / occurrences


def real_time_factor(processing_seconds: float, audio_seconds: float) -> float:
    return processing_seconds / audio_seconds
