from dataclasses import dataclass, field

import psycopg

from ai_service.chunking import DEFAULT_CHUNK_CONFIG, ChunkConfig
from ai_service.embeddings import EmbeddingModel, embed_query, vector_literal
from ai_service.keyword_index import KeywordIndexCache, RankedChunk
from ai_service.reranking import Reranker

SEARCH_MODES = ("keyword", "vector", "hybrid", "hybrid_rerank")
CANDIDATES_PER_LIST = 50
RERANK_CANDIDATES = 30
RRF_K = 60

VECTOR_SEARCH_SQL = """
SELECT chunks.id, 1 - (chunk_embeddings.embedding <=> %(query)s::vector) AS similarity
  FROM chunk_embeddings
  JOIN chunks ON chunks.id = chunk_embeddings.chunk_id
  JOIN lectures ON lectures.id = chunks.lecture_id
 WHERE lectures.course_id = %(course_id)s
   AND chunks.chunk_config = %(chunk_config)s
   AND chunk_embeddings.embedding_model = %(embedding_model)s
 ORDER BY chunk_embeddings.embedding <=> %(query)s::vector, chunks.id
 LIMIT %(limit)s
"""

CHUNK_DETAILS_SQL = """
SELECT chunks.id, chunks.lecture_id, lectures.number, lectures.title,
       chunks.start_seconds, chunks.end_seconds, chunks.text
  FROM chunks
  JOIN lectures ON lectures.id = chunks.lecture_id
 WHERE chunks.id = ANY(%s) AND lectures.course_id = %s
"""


@dataclass(frozen=True)
class SearchTools:
    embedding_model: EmbeddingModel
    reranker: Reranker
    keyword_indexes: KeywordIndexCache
    chunk_config: ChunkConfig = DEFAULT_CHUNK_CONFIG


@dataclass(frozen=True)
class SearchQuery:
    course_id: int
    question: str
    mode: str
    limit: int


@dataclass
class ChunkScores:
    keyword: float | None = None
    vector: float | None = None
    fused: float | None = None
    rerank: float | None = None


@dataclass
class Ranking:
    chunk_ids: list[int]
    scores: dict[int, ChunkScores] = field(default_factory=dict)


@dataclass(frozen=True)
class ChunkDetails:
    chunk_id: int
    lecture_id: int
    lecture_number: int
    lecture_title: str
    start_seconds: float
    end_seconds: float
    text: str


@dataclass(frozen=True)
class SearchHit:
    chunk: ChunkDetails
    scores: ChunkScores


def reciprocal_rank_fusion(rankings: list[list[int]], k: int = RRF_K) -> list[RankedChunk]:
    fused_scores: dict[int, float] = {}
    for ranking in rankings:
        for rank, chunk_id in enumerate(ranking, start=1):
            fused_scores[chunk_id] = fused_scores.get(chunk_id, 0.0) + 1.0 / (k + rank)
    ordered = sorted(fused_scores.items(), key=lambda item: (-item[1], item[0]))
    return [RankedChunk(chunk_id, score) for chunk_id, score in ordered]


def scores_entry_for(ranking: Ranking, chunk_id: int) -> ChunkScores:
    if chunk_id not in ranking.scores:
        ranking.scores[chunk_id] = ChunkScores()
    return ranking.scores[chunk_id]


def nearest_chunks_by_vector(
    connection: psycopg.Connection, tools: SearchTools, query: SearchQuery, limit: int
) -> list[RankedChunk]:
    query_vector = embed_query(tools.embedding_model, query.question)
    rows = connection.execute(
        VECTOR_SEARCH_SQL,
        {
            "query": vector_literal(query_vector),
            "course_id": query.course_id,
            "chunk_config": tools.chunk_config.name,
            "embedding_model": tools.embedding_model.name,
            "limit": limit,
        },
    ).fetchall()
    return [RankedChunk(chunk_id, float(similarity)) for chunk_id, similarity in rows]


def rank_by_keywords(
    connection: psycopg.Connection, tools: SearchTools, query: SearchQuery, limit: int
) -> Ranking:
    index = tools.keyword_indexes.index_for(connection, query.course_id, tools.chunk_config.name)
    ranked = index.rank(query.question, limit)
    ranking = Ranking([item.chunk_id for item in ranked])
    for item in ranked:
        scores_entry_for(ranking, item.chunk_id).keyword = item.score
    return ranking


def rank_by_vector(
    connection: psycopg.Connection, tools: SearchTools, query: SearchQuery, limit: int
) -> Ranking:
    ranked = nearest_chunks_by_vector(connection, tools, query, limit)
    ranking = Ranking([item.chunk_id for item in ranked])
    for item in ranked:
        scores_entry_for(ranking, item.chunk_id).vector = item.score
    return ranking


def rank_hybrid(
    connection: psycopg.Connection, tools: SearchTools, query: SearchQuery, limit: int
) -> Ranking:
    keyword = rank_by_keywords(connection, tools, query, CANDIDATES_PER_LIST)
    vector = rank_by_vector(connection, tools, query, CANDIDATES_PER_LIST)
    fused = reciprocal_rank_fusion([keyword.chunk_ids, vector.chunk_ids])[:limit]
    ranking = Ranking([item.chunk_id for item in fused])
    for item in fused:
        scores = scores_entry_for(ranking, item.chunk_id)
        scores.keyword = keyword.scores.get(item.chunk_id, ChunkScores()).keyword
        scores.vector = vector.scores.get(item.chunk_id, ChunkScores()).vector
        scores.fused = item.score
    return ranking


def rank_hybrid_reranked(
    connection: psycopg.Connection, tools: SearchTools, query: SearchQuery
) -> Ranking:
    hybrid = rank_hybrid(connection, tools, query, RERANK_CANDIDATES)
    details = load_chunk_details(connection, query.course_id, hybrid.chunk_ids)
    candidates = [chunk_id for chunk_id in hybrid.chunk_ids if chunk_id in details]
    if not candidates:
        return Ranking([])
    texts = [details[chunk_id].text for chunk_id in candidates]
    rerank_scores = tools.reranker.score(query.question, texts)
    for chunk_id, score in zip(candidates, rerank_scores, strict=True):
        scores_entry_for(hybrid, chunk_id).rerank = float(score)
    hybrid_position = {chunk_id: position for position, chunk_id in enumerate(candidates)}
    reranked = sorted(
        candidates,
        key=lambda chunk_id: (-hybrid.scores[chunk_id].rerank, hybrid_position[chunk_id]),
    )
    return Ranking(reranked[: query.limit], hybrid.scores)


def rank_for_mode(
    connection: psycopg.Connection, tools: SearchTools, query: SearchQuery
) -> Ranking:
    if query.mode == "keyword":
        return rank_by_keywords(connection, tools, query, query.limit)
    if query.mode == "vector":
        return rank_by_vector(connection, tools, query, query.limit)
    if query.mode == "hybrid":
        return rank_hybrid(connection, tools, query, query.limit)
    if query.mode == "hybrid_rerank":
        return rank_hybrid_reranked(connection, tools, query)
    raise ValueError(f"Unknown search mode {query.mode!r}. Use one of: {', '.join(SEARCH_MODES)}")


def load_chunk_details(
    connection: psycopg.Connection, course_id: int, chunk_ids: list[int]
) -> dict[int, ChunkDetails]:
    if not chunk_ids:
        return {}
    rows = connection.execute(CHUNK_DETAILS_SQL, [chunk_ids, course_id]).fetchall()
    return {row[0]: ChunkDetails(*row) for row in rows}


def search(
    connection: psycopg.Connection, tools: SearchTools, query: SearchQuery
) -> list[SearchHit]:
    ranking = rank_for_mode(connection, tools, query)
    details = load_chunk_details(connection, query.course_id, ranking.chunk_ids)
    return [
        SearchHit(details[chunk_id], ranking.scores[chunk_id])
        for chunk_id in ranking.chunk_ids
        if chunk_id in details
    ]
