from ai_service.search import SEARCH_MODES, ChunkScores

REFUSAL_SCORE_NAMES = {
    "keyword": "BM25 score",
    "vector": "cosine similarity",
    "hybrid": "cosine similarity",
    "hybrid_rerank": "reranker score",
}


def refusal_score_of_hit(scores: ChunkScores, mode: str) -> float | None:
    if mode == "keyword":
        return scores.keyword
    if mode in ("vector", "hybrid"):
        return scores.vector
    if mode == "hybrid_rerank":
        return scores.rerank
    raise ValueError(f"Unknown search mode {mode!r}. Use one of: {', '.join(SEARCH_MODES)}")


def best_score(hit_scores: list[ChunkScores], mode: str) -> float | None:
    candidates = [refusal_score_of_hit(chunk_scores, mode) for chunk_scores in hit_scores]
    known_scores = [score for score in candidates if score is not None]
    if not known_scores:
        return None
    return max(known_scores)


def should_refuse(score: float | None, threshold: float) -> bool:
    return score is None or score < threshold
