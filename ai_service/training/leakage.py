from collections.abc import Sequence
from dataclasses import dataclass
from difflib import SequenceMatcher, get_close_matches

import numpy as np

from ai_service.embeddings import EmbeddingModel
from ai_service.search_text import comparable_text

EXACT_EVAL_MATCH = "exact_eval_match"
NEAR_EVAL_MATCH = "near_eval_match"
SIMILAR_EVAL_EMBEDDING = "similar_eval_embedding"
SYNTHETIC_DUPLICATE = "synthetic_duplicate"
REMOVAL_RULES = {
    EXACT_EVAL_MATCH: "The question has the same words as a dev or test question, after "
    "lowercasing, romanizing Devanagari, folding spellings and removing punctuation.",
    NEAR_EVAL_MATCH: "The question's words are nearly the same as a dev or test question's: "
    "difflib similarity ratio at or above the near-duplicate ratio.",
    SIMILAR_EVAL_EMBEDDING: "The cosine similarity between the question's embedding and a dev or "
    "test question's embedding is above the similarity threshold.",
    SYNTHETIC_DUPLICATE: "The question has the same words as an earlier synthetic question that "
    "was kept; the first one stays.",
}
REPORTED_THRESHOLDS = (0.85, 0.88, 0.90, 0.92, 0.95)
EMBEDDING_BATCH_SIZE = 256


@dataclass(frozen=True)
class SyntheticPair:
    question: str
    language: str
    chunk_id: int
    lecture_number: int
    chunk_index: int
    passage: str


@dataclass(frozen=True)
class EvalQuestion:
    question_id: str
    set_name: str
    text: str


@dataclass(frozen=True)
class LeakageConfig:
    similarity_threshold: float = 0.90
    near_duplicate_ratio: float = 0.90


@dataclass(frozen=True)
class ClosestEvalQuestion:
    question_id: str
    similarity: float


@dataclass(frozen=True)
class Removal:
    pair: SyntheticPair
    rule: str
    matched_question_id: str | None
    score: float | None


@dataclass(frozen=True)
class LeakageResult:
    kept: list[SyntheticPair]
    kept_closest: list[ClosestEvalQuestion]
    removed: list[Removal]
    closest: list[ClosestEvalQuestion]

    def removed_by_rule(self) -> dict[str, int]:
        counts = dict.fromkeys(REMOVAL_RULES, 0)
        for removal in self.removed:
            counts[removal.rule] += 1
        return counts

    def above_thresholds(self, thresholds: Sequence[float]) -> dict[float, int]:
        return {
            threshold: len([match for match in self.closest if match.similarity > threshold])
            for threshold in thresholds
        }


def unit_vectors(model: EmbeddingModel, questions: list[str]) -> np.ndarray:
    blocks = [np.zeros((0, model.dimensions), dtype=np.float32)]
    for start in range(0, len(questions), EMBEDDING_BATCH_SIZE):
        batch = [
            model.query_prefix + text for text in questions[start : start + EMBEDDING_BATCH_SIZE]
        ]
        blocks.append(np.array(model.encode(batch), dtype=np.float32))
    vectors = np.concatenate(blocks)
    lengths = np.linalg.norm(vectors, axis=1, keepdims=True)
    return vectors / np.maximum(lengths, 1e-12)


def closest_eval_questions(
    model: EmbeddingModel, pairs: list[SyntheticPair], eval_questions: list[EvalQuestion]
) -> list[ClosestEvalQuestion]:
    if not pairs:
        return []
    synthetic_vectors = unit_vectors(model, [pair.question for pair in pairs])
    eval_vectors = unit_vectors(model, [question.text for question in eval_questions])
    similarities = synthetic_vectors @ eval_vectors.T
    closest_columns = similarities.argmax(axis=1)
    return [
        ClosestEvalQuestion(eval_questions[column].question_id, float(similarities[row, column]))
        for row, column in enumerate(closest_columns)
    ]


def text_match(
    text: str, eval_ids_by_text: dict[str, str], near_duplicate_ratio: float
) -> tuple[str, str, float] | None:
    if text in eval_ids_by_text:
        return EXACT_EVAL_MATCH, eval_ids_by_text[text], 1.0
    matches = get_close_matches(text, eval_ids_by_text.keys(), n=1, cutoff=near_duplicate_ratio)
    if not matches:
        return None
    ratio = SequenceMatcher(None, matches[0], text).ratio()
    return NEAR_EVAL_MATCH, eval_ids_by_text[matches[0]], ratio


def removal_for(
    pair: SyntheticPair,
    closest: ClosestEvalQuestion,
    eval_ids_by_text: dict[str, str],
    config: LeakageConfig,
) -> Removal | None:
    match = text_match(
        comparable_text(pair.question), eval_ids_by_text, config.near_duplicate_ratio
    )
    if match is not None:
        rule, question_id, score = match
        return Removal(pair, rule, question_id, round(score, 4))
    if closest.similarity > config.similarity_threshold:
        return Removal(
            pair, SIMILAR_EVAL_EMBEDDING, closest.question_id, round(closest.similarity, 4)
        )
    return None


def filter_leakage(
    pairs: list[SyntheticPair],
    eval_questions: list[EvalQuestion],
    model: EmbeddingModel,
    config: LeakageConfig,
) -> LeakageResult:
    eval_ids_by_text: dict[str, str] = {}
    for question in eval_questions:
        eval_ids_by_text.setdefault(comparable_text(question.text), question.question_id)
    closest = closest_eval_questions(model, pairs, eval_questions)
    kept: list[SyntheticPair] = []
    kept_closest: list[ClosestEvalQuestion] = []
    removed: list[Removal] = []
    kept_texts: set[str] = set()
    for pair, closest_question in zip(pairs, closest, strict=True):
        removal = removal_for(pair, closest_question, eval_ids_by_text, config)
        text = comparable_text(pair.question)
        if removal is None and text in kept_texts:
            removal = Removal(pair, SYNTHETIC_DUPLICATE, None, None)
        if removal is not None:
            removed.append(removal)
            continue
        kept_texts.add(text)
        kept.append(pair)
        kept_closest.append(closest_question)
    return LeakageResult(kept, kept_closest, removed, closest)
