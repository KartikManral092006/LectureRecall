import pytest

from eval.asr.metrics import (
    TermCount,
    WordErrorCounts,
    add_counts,
    add_term_counts,
    compare_words,
    count_terms,
    real_time_factor,
    term_error_rate,
)
from eval.asr.normalization import normalize_after_script, normalize_before_script


def test_word_error_rate_counts_substitutions_deletions_and_insertions() -> None:
    counts = compare_words("a mutex protects the buffer", "a mute ex protects buffer").counts

    assert counts == WordErrorCounts(substitutions=1, deletions=1, insertions=1, hits=3)
    assert counts.reference_words == 5
    assert counts.rate == pytest.approx(3 / 5)


def test_word_error_rate_is_zero_for_an_exact_transcription() -> None:
    assert compare_words("wait and signal", "wait and signal").counts.rate == 0.0


def test_word_error_rate_counts_every_word_as_deleted_when_nothing_was_transcribed() -> None:
    counts = compare_words("wait and signal", "").counts

    assert counts == WordErrorCounts(substitutions=0, deletions=3, insertions=0, hits=0)
    assert counts.rate == 1.0


def test_word_error_rate_can_exceed_one_when_words_are_invented() -> None:
    assert compare_words("deadlock", "dead lock here").counts.rate == pytest.approx(3.0)


def test_corpus_word_error_rate_divides_all_errors_by_all_reference_words() -> None:
    short_clip = compare_words("a b", "x b").counts
    long_clip = compare_words("a b c d e f g h", "a b c d e f g h").counts

    total = add_counts([short_clip, long_clip])

    assert total.errors == 1
    assert total.reference_words == 10
    assert total.rate == pytest.approx(0.1)


def test_script_normalization_removes_errors_caused_only_by_writing_hindi_in_devanagari() -> None:
    reference = "semaphore ek counter ki tarah kaam karta hai."
    transcription = "semaphore एक counter की तरह काम करता है।"

    before = compare_words(
        normalize_before_script(reference), normalize_before_script(transcription)
    )
    after = compare_words(normalize_after_script(reference), normalize_after_script(transcription))

    assert before.counts.rate == pytest.approx(6 / 8)
    assert after.counts.rate == 0.0


def test_term_count_finds_a_correctly_transcribed_multi_word_term() -> None:
    comparison = compare_words("we lock the critical section first", "we lock the critical section")

    counts = count_terms(comparison, {"critical section": "critical section"})

    assert counts == {"critical section": TermCount(occurrences=1, correct=1)}


def test_term_count_marks_a_term_wrong_when_any_of_its_words_is_wrong() -> None:
    comparison = compare_words(
        "the translation lookaside buffer caches pages",
        "the translation look aside buffer caches pages",
    )

    counts = count_terms(comparison, {"TLB": "translation lookaside buffer"})

    assert counts == {"TLB": TermCount(occurrences=1, correct=0)}


def test_term_count_judges_each_occurrence_where_it_appears_in_the_reference() -> None:
    comparison = compare_words(
        "mutex first then mutex again", "mutex first then mute ex again mutex"
    )

    counts = count_terms(comparison, {"mutex": "mutex"})

    assert counts == {"mutex": TermCount(occurrences=2, correct=1)}


def test_term_count_reports_zero_occurrences_for_terms_not_in_the_reference() -> None:
    comparison = compare_words("paging and segmentation", "paging and segmentation")

    counts = count_terms(comparison, {"semaphore": "semaphore"})

    assert counts == {"semaphore": TermCount(occurrences=0, correct=0)}


def test_term_error_rate_is_the_share_of_term_occurrences_missed() -> None:
    first_clip = {"mutex": TermCount(2, 1), "semaphore": TermCount(1, 1)}
    second_clip = {"mutex": TermCount(1, 1), "semaphore": TermCount(0, 0)}

    totals = add_term_counts([first_clip, second_clip])

    assert totals == {"mutex": TermCount(3, 2), "semaphore": TermCount(1, 1)}
    assert term_error_rate(totals) == pytest.approx(1 / 4)


def test_term_error_rate_is_undefined_when_no_term_occurs() -> None:
    assert term_error_rate({"mutex": TermCount(0, 0)}) is None
    assert term_error_rate({}) is None


def test_real_time_factor_divides_processing_time_by_audio_length() -> None:
    assert real_time_factor(processing_seconds=30.0, audio_seconds=120.0) == 0.25
