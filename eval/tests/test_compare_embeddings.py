import json
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import psycopg
import pytest

from ai_service.chunking import ChunkConfig
from ai_service.embed_chunks import embed_course_chunks
from ai_service.embeddings import EmbeddingModel
from ai_service.lectures import mark_lecture_transcribed
from ai_service.tests.fakes import FakeEmbedder, FakeReranker, create_course, create_lecture
from ai_service.training.train_embeddings import (
    TrainingFiles,
    TrainingRun,
    TrainingSettings,
    data_document,
    settings_document,
)
from ai_service.transcript_store import insert_segments
from ai_service.transcription import TranscriptSegment
from eval.readme_results import fine_tuning_rows
from eval.retrieval.build_chunks import build_course_chunks
from eval.retrieval.compare_embeddings import (
    ComparisonRequest,
    ComparisonTools,
    compare_embeddings,
)
from eval.retrieval.embedding_report import RankChange
from eval.retrieval.questions import RetrievalDataError

LECTURES = {
    1: [
        TranscriptSegment(0.0, 20.0, "Welcome to the course on operating systems."),
        TranscriptSegment(
            20.0, 40.0, "A semaphore is a counter that processes wait on and signal."
        ),
        TranscriptSegment(40.0, 60.0, "A mutex lets only one process into the critical section."),
    ],
    2: [
        TranscriptSegment(0.0, 20.0, "Paging splits memory into fixed size pages and frames."),
        TranscriptSegment(
            20.0, 40.0, "The translation lookaside buffer caches page table entries."
        ),
        TranscriptSegment(40.0, 60.0, "A page fault happens when a page is not in memory."),
    ],
}
CHUNKS = ChunkConfig(20.0, 0.0)
HEADER = "question_id,question,course,lecture,start_seconds,end_seconds"
DEV_LINES = [
    "d1,semaphore counter kya hai,CS-OS,1,20,40",
    "d2,translation lookaside buffer,CS-OS,2,20,40",
    "d3,पेज फॉल्ट कब होता है,CS-OS,2,40,60",
    "d4,What is a quantum computer?,CS-OS,not_covered,,",
]
TEST_LINES = ["t1,mutex critical section,CS-OS,1,40,60"]
MANIFEST = {
    "source": {"questions": 120, "chunks_with_questions": 40, "llm_models": ["fake-llm"]},
    "leakage_filter": {
        "removed_total": 3,
        "similarity_threshold": 0.9,
        "removed": {
            "exact_eval_match": 1,
            "near_eval_match": 0,
            "similar_eval_embedding": 2,
            "synthetic_duplicate": 0,
        },
    },
}


@dataclass
class ComparedCourse:
    folder: Path
    fine_tuned_name: str
    base: FakeEmbedder
    fine_tuned: FakeEmbedder
    model_loads: list[str] = field(default_factory=list)


def write_questions(folder: Path) -> None:
    folder.mkdir(parents=True)
    for name, lines in (("dev.csv", DEV_LINES), ("test.csv", TEST_LINES)):
        (folder / name).write_text("\n".join([HEADER, *lines]) + "\n", encoding="utf-8")


def write_training_settings(model_folder: Path, data_folder: Path) -> None:
    data_folder.mkdir()
    files = TrainingFiles(
        data_folder / "train.jsonl", data_folder / "validation.jsonl", model_folder, data_folder
    )
    pair = {"anchor": "query: semaphore kya hai", "positive": "passage: A semaphore counts."}
    for path in (files.train, files.validation):
        path.write_text(json.dumps(pair) + "\n", encoding="utf-8")
    run = TrainingRun(
        model=None,
        log_history=[{"eval_loss": 0.8, "epoch": 1.0}, {"train_loss": 0.9, "epoch": 1.0}],
        best_checkpoint="/tmp/checkpoints/checkpoint-12",
        seconds=61.0,
    )
    data = data_document(files, [pair], [pair], MANIFEST)
    document = settings_document(
        model_folder.name, TrainingSettings(), data, run, datetime.now(UTC)
    )
    model_folder.mkdir()
    (model_folder / "training_settings.json").write_text(json.dumps(document), encoding="utf-8")


@pytest.fixture
def compared_course(connection: psycopg.Connection, tmp_path: Path) -> ComparedCourse:
    course_id = create_course(connection, "CS-OS")
    for number, segments in LECTURES.items():
        lecture_id = create_lecture(connection, course_id, number=number)
        insert_segments(connection, lecture_id, "small", segments, 0)
        mark_lecture_transcribed(connection, lecture_id, "small")
    base = FakeEmbedder()
    build_course_chunks(connection, "CS-OS", [CHUNKS], base.model, lambda message: None)
    fine_tuned = FakeEmbedder()
    model_folder = tmp_path / "multilingual-e5-base-lecturerecall-test"
    embed_course_chunks(
        connection, "CS-OS", CHUNKS.name, str(model_folder), fine_tuned.model, lambda text: None
    )
    write_training_settings(model_folder, tmp_path / "training-data")
    write_questions(tmp_path / "questions")
    return ComparedCourse(tmp_path, str(model_folder), base, fine_tuned)


def compare(connection: psycopg.Connection, course: ComparedCourse) -> Path:
    def load_embedding_model(model_name: str) -> EmbeddingModel:
        course.model_loads.append(model_name)
        embedder = course.base if model_name == "fake-embedder" else course.fine_tuned
        return embedder.model(model_name)

    tools = ComparisonTools(
        load_embedding_model, lambda: FakeReranker().reranker(), lambda message: None
    )
    request = ComparisonRequest(
        base_model="fake-embedder",
        fine_tuned_model=course.fine_tuned_name,
        chunk_config=CHUNKS,
        modes=["vector", "hybrid_rerank"],
        questions_folder=course.folder / "questions",
        output_folder=course.folder / "results",
        command="python -m eval.retrieval.compare_embeddings --fine-tuned-model test",
    )
    return compare_embeddings(connection, request, tools)


def read_results(run_folder: Path) -> dict[str, Any]:
    return json.loads((run_folder / "results.json").read_text(encoding="utf-8"))


def test_comparison_scores_both_models_in_each_mode_on_the_dev_questions_only(
    connection: psycopg.Connection, compared_course: ComparedCourse
) -> None:
    results = read_results(compare(connection, compared_course))

    assert (results["question_set"], results["final_test_result"]) == ("dev", False)
    assert [run["role"] for run in results["runs"]] == ["base", "fine-tuned"]
    for run in results["runs"]:
        assert [config["mode"] for config in run["configurations"]] == ["vector", "hybrid_rerank"]
    assert compared_course.model_loads == ["fake-embedder", compared_course.fine_tuned_name]
    assert "query: semaphore counter kya hai" in compared_course.fine_tuned.encoded_texts
    every_query = compared_course.base.encoded_texts + compared_course.fine_tuned.encoded_texts
    assert not any("mutex critical section" in text for text in every_query)
    readme_table = "\n".join(fine_tuning_rows(results))
    assert "| base: fake-embedder |" in readme_table
    assert f"| fine-tuned: {compared_course.fine_tuned_name} |" in readme_table


def test_comparison_of_an_identical_model_shows_no_difference(
    connection: psycopg.Connection, compared_course: ComparedCourse
) -> None:
    results = read_results(compare(connection, compared_course))

    for difference in results["differences"]:
        assert set(difference["fine_tuned_minus_base"].values()) == {0.0}
        assert difference["questions"] == {"better": 0, "worse": 0, "same": 3}
        assert difference["changed_questions"] == []


def test_comparison_summary_names_both_models_and_how_the_model_was_trained(
    connection: psycopg.Connection, compared_course: ComparedCourse
) -> None:
    run_folder = compare(connection, compared_course)

    summary = (run_folder / "summary.md").read_text(encoding="utf-8")
    assert "# Base and fine-tuned embedding models on the dev set" in summary
    assert f"fine-tuned `{compared_course.fine_tuned_name}`" in summary
    assert "Fine-tuned from `intfloat/multilingual-e5-base`: 3 epochs, batch size 32" in summary
    assert "kept checkpoint checkpoint-12 (lowest validation loss)" in summary
    assert "the leakage filter removed 3 (exact match with a dev or test question 1" in summary
    assert "| vector | +0.0 points | +0.0 points | +0.0 points | +0.000 | 0 | 3 | 0 |" in summary
    results_text = (run_folder / "results.json").read_text(encoding="utf-8")
    assert "semaphore is a counter" not in results_text
    trace_names = sorted(path.name for path in (run_folder / "traces").iterdir())
    assert trace_names == [
        f"{role}-{CHUNKS.name}-{mode}.md"
        for role in ("base", "fine-tuned")
        for mode in ("hybrid_rerank", "vector")
    ]


def test_comparison_stops_before_loading_models_when_a_chunk_lacks_a_fine_tuned_embedding(
    connection: psycopg.Connection, compared_course: ComparedCourse
) -> None:
    connection.execute(
        """DELETE FROM chunk_embeddings
            WHERE embedding_model = %s
              AND chunk_id = (SELECT min(chunk_id) FROM chunk_embeddings)""",
        [compared_course.fine_tuned_name],
    )

    with pytest.raises(RetrievalDataError) as raised:
        compare(connection, compared_course)

    assert raised.value.problems == [
        f"CS-OS: 1 {CHUNKS.name} chunks have no embedding from {compared_course.fine_tuned_name}. "
        f"Add them with: python -m ai_service.embed_chunks --course CS-OS --model "
        f"{compared_course.fine_tuned_name} --chunk-config {CHUNKS.name}"
    ]
    assert compared_course.model_loads == []


@pytest.mark.parametrize(
    ("base_rank", "fine_tuned_rank", "kind"),
    [
        (3, 1, "better"),
        (None, 10, "better"),
        (2, None, "worse"),
        (4, 4, "same"),
        (None, None, "same"),
    ],
)
def test_rank_change_compares_the_first_correct_rank_of_both_models(
    base_rank: int | None, fine_tuned_rank: int | None, kind: str
) -> None:
    assert RankChange("d1", "english", base_rank, fine_tuned_rank).kind == kind
