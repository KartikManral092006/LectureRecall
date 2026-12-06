from dataclasses import dataclass

import psycopg
import pytest

from ai_service.chunk_store import bump_course_index_version, replace_chunks
from ai_service.chunking import DEFAULT_CHUNK_CONFIG, Chunk
from ai_service.keyword_index import KeywordIndex, KeywordIndexCache, RankedChunk
from ai_service.romanize import romanize
from ai_service.search import (
    SEARCH_MODES,
    SearchQuery,
    SearchTools,
    reciprocal_rank_fusion,
    search,
)
from ai_service.tests.fakes import FakeEmbedder, FakeReranker, create_course, create_lecture

SEMAPHORE_TEXT = "A semaphore is a counter that processes wait on and signal."
RACE_TEXT = "दो प्रोसेस एक साथ डेटा बदलते हैं तो race condition होती है।"
PAGING_TEXT = "Paging splits memory into fixed size pages and frames."
TLB_TEXT = "The translation lookaside buffer caches recent page table entries."
OTHER_COURSE_TEXT = "Semaphore notes that belong to another course."


@dataclass(frozen=True)
class SearchFixture:
    course_id: int
    other_course_id: int
    chunk_ids: dict[str, int]
    embedder: FakeEmbedder
    reranker: FakeReranker
    tools: SearchTools


def save_lecture_chunks(
    connection: psycopg.Connection, lecture_id: int, texts: list[str], embedder: FakeEmbedder
) -> None:
    chunks = [
        Chunk(index, index * 40.0, index * 40.0 + 45.0, text, romanize(text))
        for index, text in enumerate(texts)
    ]
    vectors = embedder.encode(["passage: " + text for text in texts])
    replace_chunks(connection, lecture_id, DEFAULT_CHUNK_CONFIG.name, chunks, vectors, "fake")
    bump_course_index_version(connection, lecture_id)


def chunk_ids_by_text(connection: psycopg.Connection) -> dict[str, int]:
    return {text: chunk_id for chunk_id, text in connection.execute("SELECT id, text FROM chunks")}


@pytest.fixture
def indexed_courses(connection: psycopg.Connection) -> SearchFixture:
    embedder = FakeEmbedder()
    reranker = FakeReranker()
    course_id = create_course(connection, "CS-OS")
    synchronization = create_lecture(connection, course_id, number=1)
    memory = create_lecture(connection, course_id, number=2)
    save_lecture_chunks(connection, synchronization, [SEMAPHORE_TEXT, RACE_TEXT], embedder)
    save_lecture_chunks(connection, memory, [PAGING_TEXT, TLB_TEXT], embedder)
    other_course_id = create_course(connection, "CS-DB")
    other_lecture = create_lecture(connection, other_course_id, number=1)
    save_lecture_chunks(connection, other_lecture, [OTHER_COURSE_TEXT], embedder)
    embedder.encoded_texts.clear()
    tools = SearchTools(
        embedding_model=embedder.model("fake"),
        reranker=reranker.reranker(),
        keyword_indexes=KeywordIndexCache(),
    )
    return SearchFixture(
        course_id, other_course_id, chunk_ids_by_text(connection), embedder, reranker, tools
    )


def run_search(
    connection: psycopg.Connection,
    fixture: SearchFixture,
    question: str,
    mode: str,
    limit: int = 10,
) -> list[str]:
    hits = search(connection, fixture.tools, SearchQuery(fixture.course_id, question, mode, limit))
    return [hit.chunk.text for hit in hits]


def test_reciprocal_rank_fusion_adds_one_over_k_plus_rank_from_every_list() -> None:
    keyword_ranking = [1, 2, 3]
    vector_ranking = [3, 1, 4]

    fused = reciprocal_rank_fusion([keyword_ranking, vector_ranking], k=60)

    assert [item.chunk_id for item in fused] == [1, 3, 2, 4]
    assert fused[0].score == pytest.approx(1 / 61 + 1 / 62)
    assert fused[1].score == pytest.approx(1 / 63 + 1 / 61)
    assert fused[2].score == pytest.approx(1 / 62)
    assert fused[3].score == pytest.approx(1 / 63)


def test_reciprocal_rank_fusion_breaks_a_tie_by_the_smaller_chunk_id() -> None:
    fused = reciprocal_rank_fusion([[9], [4]])

    assert fused == [RankedChunk(4, 1 / 61), RankedChunk(9, 1 / 61)]


def test_keyword_index_finds_devanagari_text_from_a_romanized_question() -> None:
    index = KeywordIndex(
        [1, 2, 3], [romanize(RACE_TEXT), romanize(PAGING_TEXT), romanize(TLB_TEXT)]
    )

    ranked = index.rank("ek saath badalte", limit=10)

    assert [item.chunk_id for item in ranked] == [1]
    assert ranked[0].score > 0


def test_keyword_index_returns_nothing_when_no_word_of_the_question_appears() -> None:
    index = KeywordIndex([1, 2, 3], [SEMAPHORE_TEXT, PAGING_TEXT, TLB_TEXT])

    assert index.rank("deadlock avoidance", limit=10) == []
    assert index.rank("?!", limit=10) == []


def test_keyword_index_of_a_course_without_chunks_returns_nothing() -> None:
    assert KeywordIndex([], []).rank("semaphore", limit=10) == []


def test_keyword_search_finds_a_devanagari_chunk_from_a_romanized_question(
    connection: psycopg.Connection, indexed_courses: SearchFixture
) -> None:
    hits = search(
        connection,
        indexed_courses.tools,
        SearchQuery(indexed_courses.course_id, "ek saath data badalte", "keyword", 10),
    )

    assert hits[0].chunk.text == RACE_TEXT
    assert hits[0].scores.keyword > 0
    assert hits[0].scores.vector is None
    assert indexed_courses.embedder.encoded_texts == []


def test_vector_search_ranks_chunks_by_similarity_to_the_question(
    connection: psycopg.Connection, indexed_courses: SearchFixture
) -> None:
    hits = search(
        connection,
        indexed_courses.tools,
        SearchQuery(indexed_courses.course_id, "recent page table entries", "vector", 2),
    )

    assert hits[0].chunk.text == TLB_TEXT
    assert hits[0].scores.vector > hits[1].scores.vector
    assert indexed_courses.embedder.encoded_texts == ["query: recent page table entries"]


def test_hybrid_search_fuses_the_keyword_and_vector_rankings(
    connection: psycopg.Connection, indexed_courses: SearchFixture
) -> None:
    hits = search(
        connection,
        indexed_courses.tools,
        SearchQuery(indexed_courses.course_id, "semaphore counter", "hybrid", 10),
    )

    assert hits[0].chunk.text == SEMAPHORE_TEXT
    assert hits[0].scores.fused == pytest.approx(1 / 61 + 1 / 61)
    assert hits[0].scores.keyword > 0
    assert hits[0].scores.vector > 0


def test_hybrid_rerank_orders_the_hybrid_candidates_by_the_reranker_score(
    connection: psycopg.Connection, indexed_courses: SearchFixture
) -> None:
    hits = search(
        connection,
        indexed_courses.tools,
        SearchQuery(indexed_courses.course_id, "page table buffer", "hybrid_rerank", 10),
    )

    assert hits[0].chunk.text == TLB_TEXT
    rerank_scores = [hit.scores.rerank for hit in hits]
    assert rerank_scores == sorted(rerank_scores, reverse=True)
    assert len(indexed_courses.reranker.calls) == 1
    question, candidate_texts = indexed_courses.reranker.calls[0]
    assert question == "page table buffer"
    assert TLB_TEXT in candidate_texts
    assert len(candidate_texts) <= 30


@pytest.mark.parametrize("mode", SEARCH_MODES)
def test_search_returns_only_chunks_of_the_requested_course(
    connection: psycopg.Connection, indexed_courses: SearchFixture, mode: str
) -> None:
    texts = run_search(connection, indexed_courses, "semaphore notes another course", mode)

    assert OTHER_COURSE_TEXT not in texts
    assert texts


def test_search_returns_the_lecture_and_time_of_each_hit(
    connection: psycopg.Connection, indexed_courses: SearchFixture
) -> None:
    hits = search(
        connection,
        indexed_courses.tools,
        SearchQuery(indexed_courses.course_id, "translation lookaside buffer", "keyword", 1),
    )

    chunk = hits[0].chunk
    assert chunk.chunk_id == indexed_courses.chunk_ids[TLB_TEXT]
    assert (chunk.lecture_number, chunk.lecture_title) == (2, "Lecture 2")
    assert (chunk.start_seconds, chunk.end_seconds) == (40.0, 85.0)


def test_search_in_a_course_without_chunks_returns_no_hits(
    connection: psycopg.Connection, indexed_courses: SearchFixture
) -> None:
    empty_course_id = create_course(connection, "CS-EMPTY")

    for mode in SEARCH_MODES:
        query = SearchQuery(empty_course_id, "semaphore", mode, 10)
        assert search(connection, indexed_courses.tools, query) == []


def test_keyword_index_cache_rebuilds_the_index_after_the_course_chunks_change(
    connection: psycopg.Connection, indexed_courses: SearchFixture
) -> None:
    assert run_search(connection, indexed_courses, "deadlock", "keyword") == []
    lecture_id = create_lecture(connection, indexed_courses.course_id, number=3)
    deadlock_text = "Deadlock needs mutual exclusion, hold and wait, and circular wait."

    save_lecture_chunks(connection, lecture_id, [deadlock_text], indexed_courses.embedder)

    assert run_search(connection, indexed_courses, "deadlock", "keyword") == [deadlock_text]
