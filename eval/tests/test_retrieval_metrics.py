import pytest

from eval.retrieval.metrics import (
    first_correct_rank,
    is_correct_chunk,
    mean_reciprocal_rank,
    ranges_overlap,
    recall_at,
    score_ranks,
)
from eval.retrieval.questions import AnswerRange

ANSWER = [AnswerRange(lecture_number=3, start_seconds=100.0, end_seconds=160.0)]


@pytest.mark.parametrize(
    ("chunk_start", "chunk_end", "overlaps"),
    [
        (90.0, 135.0, True),
        (140.0, 185.0, True),
        (110.0, 150.0, True),
        (80.0, 200.0, True),
        (55.0, 100.0, False),
        (160.0, 205.0, False),
        (10.0, 55.0, False),
    ],
)
def test_ranges_overlap_only_when_they_share_more_than_an_instant(
    chunk_start: float, chunk_end: float, overlaps: bool
) -> None:
    assert ranges_overlap(chunk_start, chunk_end, 100.0, 160.0) is overlaps


def test_a_chunk_is_correct_when_it_overlaps_a_correct_range_in_the_same_lecture() -> None:
    assert is_correct_chunk(3, 90.0, 135.0, ANSWER)


def test_a_chunk_at_the_right_time_in_another_lecture_is_not_correct() -> None:
    assert not is_correct_chunk(4, 90.0, 135.0, ANSWER)


def test_a_chunk_is_correct_when_it_overlaps_any_of_several_correct_ranges() -> None:
    ranges = [*ANSWER, AnswerRange(lecture_number=7, start_seconds=0.0, end_seconds=30.0)]

    assert is_correct_chunk(7, 20.0, 65.0, ranges)


def test_no_chunk_is_correct_for_a_not_covered_question() -> None:
    assert not is_correct_chunk(3, 90.0, 135.0, [])


def test_first_correct_rank_counts_from_one() -> None:
    assert first_correct_rank([False, True, True]) == 2
    assert first_correct_rank([True]) == 1


def test_first_correct_rank_is_none_when_no_result_is_correct() -> None:
    assert first_correct_rank([False, False]) is None
    assert first_correct_rank([]) is None


def test_recall_at_k_is_the_share_of_questions_with_a_correct_chunk_in_the_first_k() -> None:
    first_ranks = [1, 3, None, 6]

    assert recall_at(first_ranks, 1) == 0.25
    assert recall_at(first_ranks, 5) == 0.5
    assert recall_at(first_ranks, 10) == 0.75


def test_mean_reciprocal_rank_counts_a_missed_question_as_zero() -> None:
    assert mean_reciprocal_rank([1, 3, None, 6]) == pytest.approx((1 + 1 / 3 + 0 + 1 / 6) / 4)


def test_metrics_of_no_questions_are_not_available_rather_than_zero() -> None:
    scores = score_ranks([])

    assert scores.question_count == 0
    assert scores.recall == {1: None, 5: None, 10: None}
    assert scores.mean_reciprocal_rank is None


def test_score_ranks_reports_every_recall_and_the_mrr() -> None:
    scores = score_ranks([2, None])

    assert scores.question_count == 2
    assert scores.recall == {1: 0.0, 5: 0.5, 10: 0.5}
    assert scores.mean_reciprocal_rank == 0.25
