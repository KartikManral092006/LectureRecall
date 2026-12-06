from collections.abc import Sequence
from dataclasses import dataclass

from eval.retrieval.questions import AnswerRange

K_VALUES = (1, 5, 10)
RESULTS_PER_QUESTION = max(K_VALUES)
CORRECT_CHUNK_RULE = (
    "A retrieved chunk is correct if it is in the same lecture as one of the question's correct "
    "ranges and the two time ranges overlap by more than an instant (touching ends do not count)."
)
RECALL_RULE = (
    "recall@k: share of answerable questions with at least one correct chunk among the first k "
    "results."
)
MRR_RULE = (
    f"MRR: mean over answerable questions of 1 / rank of the first correct chunk in the top "
    f"{RESULTS_PER_QUESTION}, or 0 when none of them is correct."
)


@dataclass(frozen=True)
class RetrievalScores:
    question_count: int
    recall: dict[int, float | None]
    mean_reciprocal_rank: float | None


def ranges_overlap(
    first_start: float, first_end: float, second_start: float, second_end: float
) -> bool:
    return first_start < second_end and second_start < first_end


def is_correct_chunk(
    lecture_number: int,
    start_seconds: float,
    end_seconds: float,
    answer_ranges: Sequence[AnswerRange],
) -> bool:
    return any(
        answer_range.lecture_number == lecture_number
        and ranges_overlap(
            start_seconds, end_seconds, answer_range.start_seconds, answer_range.end_seconds
        )
        for answer_range in answer_ranges
    )


def first_correct_rank(correct_flags: Sequence[bool]) -> int | None:
    for rank, correct in enumerate(correct_flags, start=1):
        if correct:
            return rank
    return None


def recall_at(first_ranks: Sequence[int | None], k: int) -> float | None:
    if not first_ranks:
        return None
    found = [rank for rank in first_ranks if rank is not None and rank <= k]
    return len(found) / len(first_ranks)


def reciprocal_rank(rank: int | None) -> float:
    return 0.0 if rank is None else 1.0 / rank


def mean_reciprocal_rank(first_ranks: Sequence[int | None]) -> float | None:
    if not first_ranks:
        return None
    return sum(reciprocal_rank(rank) for rank in first_ranks) / len(first_ranks)


def score_ranks(first_ranks: Sequence[int | None]) -> RetrievalScores:
    return RetrievalScores(
        question_count=len(first_ranks),
        recall={k: recall_at(first_ranks, k) for k in K_VALUES},
        mean_reciprocal_rank=mean_reciprocal_rank(first_ranks),
    )
