import pytest

from ai_service.refusal import (
    REFUSAL_SCORE_NAMES,
    best_score,
    refusal_score_of_hit,
    should_refuse,
)
from ai_service.search import SEARCH_MODES, ChunkScores

SCORES = ChunkScores(keyword=7.5, vector=0.82, fused=0.03, rerank=-1.2)


@pytest.mark.parametrize(
    ("mode", "expected"),
    [("keyword", 7.5), ("vector", 0.82), ("hybrid", 0.82), ("hybrid_rerank", -1.2)],
)
def test_refusal_score_of_hit_uses_the_score_that_belongs_to_each_mode(
    mode: str, expected: float
) -> None:
    assert refusal_score_of_hit(SCORES, mode) == expected


def test_refusal_score_of_hit_refuses_an_unknown_mode() -> None:
    with pytest.raises(ValueError, match="Unknown search mode 'fused'"):
        refusal_score_of_hit(SCORES, "fused")


def test_every_search_mode_has_a_refusal_score_name() -> None:
    assert set(REFUSAL_SCORE_NAMES) == set(SEARCH_MODES)


def test_best_score_takes_the_highest_known_score_and_skips_missing_ones() -> None:
    hits = [ChunkScores(vector=0.4), ChunkScores(), ChunkScores(vector=0.7)]

    assert best_score(hits, "vector") == 0.7
    assert best_score([ChunkScores(keyword=2.0)], "vector") is None
    assert best_score([], "hybrid_rerank") is None


def test_should_refuse_when_the_score_is_missing_or_below_the_threshold() -> None:
    assert should_refuse(None, 0.5)
    assert should_refuse(0.49, 0.5)
    assert not should_refuse(0.5, 0.5)
