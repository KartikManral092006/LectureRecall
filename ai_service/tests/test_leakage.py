import math

from ai_service.embeddings import EmbeddingModel, Vector
from ai_service.training.leakage import (
    EXACT_EVAL_MATCH,
    NEAR_EVAL_MATCH,
    SIMILAR_EVAL_EMBEDDING,
    SYNTHETIC_DUPLICATE,
    EvalQuestion,
    LeakageConfig,
    SyntheticPair,
    filter_leakage,
)

UNRELATED = [0.0, 1.0]
EVAL_QUESTIONS = [
    EvalQuestion("d1", "dev", "what is a semaphore"),
    EvalQuestion("t1", "test", "when does a page fault happen"),
]


def vector_at_similarity(similarity: float) -> Vector:
    return [similarity, math.sqrt(1.0 - similarity * similarity)]


class ScriptedEmbedder:
    def __init__(self, vectors: dict[str, Vector]) -> None:
        self.vectors = {
            "what is a semaphore": [1.0, 0.0],
            "when does a page fault happen": [1.0, 0.0],
            **vectors,
        }
        self.encoded_texts: list[str] = []

    def encode(self, texts: list[str]) -> list[Vector]:
        self.encoded_texts.extend(texts)
        return [self.vectors.get(text.removeprefix("query: "), UNRELATED) for text in texts]

    def model(self) -> EmbeddingModel:
        return EmbeddingModel("scripted", 2, self.encode, "query: ", "passage: ")


def synthetic(question: str, chunk_id: int = 1) -> SyntheticPair:
    return SyntheticPair(question, "english", chunk_id, 1, chunk_id, f"passage {chunk_id}")


def run_filter(
    questions: list[str],
    vectors: dict[str, Vector] | None = None,
    config: LeakageConfig | None = None,
) -> tuple[list[str], dict[str, tuple[str, str | None]]]:
    embedder = ScriptedEmbedder(vectors or {})
    pairs = [synthetic(question, number) for number, question in enumerate(questions, start=1)]
    result = filter_leakage(pairs, EVAL_QUESTIONS, embedder.model(), config or LeakageConfig())
    kept = [pair.question for pair in result.kept]
    removed = {
        removal.pair.question: (removal.rule, removal.matched_question_id)
        for removal in result.removed
    }
    return kept, removed


def test_filter_removes_an_eval_question_written_with_other_case_and_punctuation() -> None:
    kept, removed = run_filter(["What is a Semaphore?", "how does paging work"])

    assert kept == ["how does paging work"]
    assert removed == {"What is a Semaphore?": (EXACT_EVAL_MATCH, "d1")}


def test_filter_removes_a_near_duplicate_of_a_test_question_by_text_alone() -> None:
    kept, removed = run_filter(["when does a page faults happen", "when is a page table used"])

    assert removed == {"when does a page faults happen": (NEAR_EVAL_MATCH, "t1")}
    assert kept == ["when is a page table used"]


def test_filter_removes_an_embedding_above_the_threshold_and_keeps_one_below() -> None:
    vectors = {
        "semaphore ka matlab kya hai": vector_at_similarity(0.91),
        "mutex aur semaphore mein farak": vector_at_similarity(0.89),
    }

    kept, removed = run_filter(list(vectors), vectors, LeakageConfig(similarity_threshold=0.90))

    assert removed == {"semaphore ka matlab kya hai": (SIMILAR_EVAL_EMBEDDING, "d1")}
    assert kept == ["mutex aur semaphore mein farak"]


def test_filter_removes_more_questions_when_the_similarity_threshold_is_lower() -> None:
    vectors = {
        "semaphore ka matlab kya hai": vector_at_similarity(0.91),
        "mutex aur semaphore mein farak": vector_at_similarity(0.89),
    }

    kept, removed = run_filter(list(vectors), vectors, LeakageConfig(similarity_threshold=0.85))

    assert kept == []
    assert set(removed) == set(vectors)


def test_filter_keeps_the_first_of_two_synthetic_questions_with_the_same_words() -> None:
    embedder = ScriptedEmbedder({})
    pairs = [synthetic("How does paging work?", 1), synthetic("how does paging work", 2)]

    result = filter_leakage(pairs, EVAL_QUESTIONS, embedder.model(), LeakageConfig())

    assert result.kept == [pairs[0]]
    assert [(removal.pair, removal.rule) for removal in result.removed] == [
        (pairs[1], SYNTHETIC_DUPLICATE)
    ]


def test_filter_embeds_questions_with_the_query_prefix() -> None:
    embedder = ScriptedEmbedder({})

    filter_leakage(
        [synthetic("how does paging work")], EVAL_QUESTIONS, embedder.model(), LeakageConfig()
    )

    assert "query: how does paging work" in embedder.encoded_texts
    assert "query: what is a semaphore" in embedder.encoded_texts


def test_filter_reports_counts_by_rule_and_at_other_thresholds() -> None:
    vectors = {
        "semaphore ka matlab kya hai": vector_at_similarity(0.91),
        "mutex aur semaphore mein farak": vector_at_similarity(0.87),
    }
    embedder = ScriptedEmbedder(vectors)
    pairs = [synthetic(question, number) for number, question in enumerate(vectors, start=1)]
    pairs.append(synthetic("what is a semaphore", 3))

    result = filter_leakage(pairs, EVAL_QUESTIONS, embedder.model(), LeakageConfig())

    assert result.removed_by_rule() == {
        EXACT_EVAL_MATCH: 1,
        NEAR_EVAL_MATCH: 0,
        SIMILAR_EVAL_EMBEDDING: 1,
        SYNTHETIC_DUPLICATE: 0,
    }
    assert result.above_thresholds((0.85, 0.90, 0.95)) == {0.85: 3, 0.90: 2, 0.95: 1}
    assert [closest.question_id for closest in result.kept_closest] == ["d1"]


def test_filter_keeps_everything_when_there_are_no_synthetic_questions() -> None:
    result = filter_leakage([], EVAL_QUESTIONS, ScriptedEmbedder({}).model(), LeakageConfig())

    assert (result.kept, result.removed, result.closest) == ([], [], [])
