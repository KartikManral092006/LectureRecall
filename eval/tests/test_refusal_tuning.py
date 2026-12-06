import json
from dataclasses import dataclass, field
from pathlib import Path

import psycopg
import pytest

from ai_service.chunking import DEFAULT_CHUNK_CONFIG
from ai_service.lectures import mark_lecture_transcribed
from ai_service.tests.fakes import FakeEmbedder, FakeReranker, create_course, create_lecture
from ai_service.transcript_store import insert_segments
from ai_service.transcription import TranscriptSegment
from eval.answers.thresholds import (
    ScoredQuestion,
    candidate_thresholds,
    suggested_row,
    threshold_row,
    threshold_rows,
)
from eval.answers.tune_refusal import TuningRequest, tune_refusal
from eval.retrieval.build_chunks import build_course_chunks
from eval.retrieval.experiment import SearchModels
from eval.retrieval.questions import RetrievalDataError
from eval.retrieval.run import EvaluationTools

SEGMENTS = [
    TranscriptSegment(0.0, 20.0, "A semaphore is a counter that processes wait on and signal."),
    TranscriptSegment(20.0, 40.0, "The translation lookaside buffer caches page table entries."),
    TranscriptSegment(40.0, 60.0, "A page fault happens when a page is not in memory."),
]
HEADER = "question_id,question,course,lecture,start_seconds,end_seconds"
DEV_LINES = [
    "d1,semaphore counter,CS-OS,1,0,20",
    "d2,translation lookaside buffer,CS-OS,1,20,40",
    "d3,quantum entanglement photons,CS-OS,not_covered,,",
]
TEST_LINES = ["t1,page fault memory,CS-OS,1,40,60"]


def scored(question_id: str, answerable: bool, score: float | None) -> ScoredQuestion:
    return ScoredQuestion(question_id, answerable, score, 1 if answerable else None)


@dataclass
class TuningFixture:
    request: TuningRequest
    embedder: FakeEmbedder
    model_loads: list[str] = field(default_factory=list)

    def tools(self) -> EvaluationTools:
        def load_models() -> SearchModels:
            self.model_loads.append("fake")
            return SearchModels(self.embedder.model(), FakeReranker().reranker())

        return EvaluationTools("fake-embedder", load_models, lambda message: None)


def write_questions(folder: Path, dev_lines: list[str]) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    for name, lines in (("dev.csv", dev_lines), ("test.csv", TEST_LINES)):
        (folder / name).write_text("\n".join([HEADER, *lines]) + "\n", encoding="utf-8")


@pytest.fixture
def tuning(connection: psycopg.Connection, tmp_path: Path) -> TuningFixture:
    embedder = FakeEmbedder()
    course_id = create_course(connection, "CS-OS")
    lecture_id = create_lecture(connection, course_id, number=1)
    insert_segments(connection, lecture_id, "small", SEGMENTS, 0)
    mark_lecture_transcribed(connection, lecture_id, "small")
    build_course_chunks(
        connection, "CS-OS", [DEFAULT_CHUNK_CONFIG], embedder.model, lambda message: None
    )
    embedder.encoded_texts.clear()
    write_questions(tmp_path / "questions", DEV_LINES)
    request = TuningRequest(tmp_path / "questions", tmp_path / "results", "tune")
    return TuningFixture(request, embedder)


def test_candidate_thresholds_are_the_lowest_score_and_every_midpoint() -> None:
    questions = [scored("a", True, 3.0), scored("b", False, -1.0), scored("c", True, 1.0)]

    assert candidate_thresholds(questions) == [-1.0, 0.0, 2.0]


def test_threshold_row_counts_correct_and_wrong_refusals() -> None:
    questions = [
        scored("a", True, 3.0),
        scored("b", True, 0.5),
        scored("c", False, -1.0),
        scored("d", False, 2.0),
    ]

    row = threshold_row(questions, 1.0)

    assert (row.correct_refusals, row.not_covered_count) == (1, 2)
    assert (row.wrong_refusals, row.answerable_count) == (1, 2)
    assert row.balance == pytest.approx(0.0)


def test_a_question_without_results_is_refused_at_every_threshold() -> None:
    questions = [scored("a", True, 2.0), scored("b", False, None)]

    rows = threshold_rows(questions)

    assert [row.correct_refusals for row in rows] == [1]


def test_the_suggestion_maximizes_the_balance_and_prefers_the_lower_threshold_on_a_tie() -> None:
    questions = [
        scored("a", True, 4.0),
        scored("b", True, 1.0),
        scored("c", False, -2.0),
        scored("d", False, 2.0),
    ]

    rows = threshold_rows(questions)
    suggestion = suggested_row(rows)

    assert [row.balance for row in rows] == pytest.approx([0.0, 0.5, 0.0, 0.5])
    assert suggestion.threshold == pytest.approx(-0.5)


def test_tune_refusal_writes_the_suggested_threshold_from_dev_questions_only(
    connection: psycopg.Connection, tuning: TuningFixture
) -> None:
    run_folder = tune_refusal(connection, tuning.request, tuning.tools())

    results = json.loads((run_folder / "results.json").read_text(encoding="utf-8"))
    scores = {question["question_id"]: question["score"] for question in results["questions"]}
    assert scores["d3"] == 0.0
    lowest_answerable = min(scores["d1"], scores["d2"])
    assert results["suggested"]["threshold"] == pytest.approx(lowest_answerable / 2)
    assert results["suggested"]["correct_refusals"] == 1
    assert results["suggested"]["wrongly_refused_answerable"] == 0
    assert results["current"]["threshold"] == 0.0
    assert results["search"] == {
        "chunk_config": "45s_overlap5s",
        "mode": "hybrid_rerank",
        "results_per_question": 10,
        "refusal_score": "reranker score",
    }
    assert "quantum" not in (run_folder / "results.json").read_text(encoding="utf-8")
    assert "page fault memory" not in " ".join(tuning.embedder.encoded_texts)
    summary = (run_folder / "summary.md").read_text(encoding="utf-8")
    assert "| suggested |" in summary
    assert "quantum entanglement photons" in (run_folder / "traces" / "questions.md").read_text(
        encoding="utf-8"
    )


def test_tune_refusal_stops_before_loading_models_without_not_covered_questions(
    connection: psycopg.Connection, tuning: TuningFixture
) -> None:
    write_questions(tuning.request.questions_folder, DEV_LINES[:2])

    with pytest.raises(RetrievalDataError, match="no not_covered questions"):
        tune_refusal(connection, tuning.request, tuning.tools())

    assert tuning.model_loads == []
