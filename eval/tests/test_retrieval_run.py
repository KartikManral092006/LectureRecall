import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import psycopg
import pytest

from ai_service.chunking import ChunkConfig
from ai_service.lectures import mark_lecture_transcribed
from ai_service.search import SEARCH_MODES
from ai_service.tests.fakes import (
    FakeEmbedder,
    FakeReranker,
    create_course,
    create_lecture,
    lecture_status,
)
from ai_service.transcript_store import insert_segments
from ai_service.transcription import TranscriptSegment
from eval.readme_results import retrieval_lines
from eval.retrieval.build_chunks import build_course_chunks
from eval.retrieval.experiment import SearchConfiguration, SearchModels
from eval.retrieval.final import earlier_final_runs
from eval.retrieval.final import main as final_main
from eval.retrieval.questions import RetrievalDataError
from eval.retrieval.run import EvaluationRequest, EvaluationTools, run_evaluation

LECTURE_ONE = [
    TranscriptSegment(0.0, 20.0, "Welcome to the course on operating systems."),
    TranscriptSegment(20.0, 40.0, "A semaphore is a counter that processes wait on and signal."),
    TranscriptSegment(40.0, 60.0, "Busy waiting means a process spins in a loop while it waits."),
    TranscriptSegment(60.0, 80.0, "A mutex lets only one process into the critical section."),
]
LECTURE_TWO = [
    TranscriptSegment(0.0, 20.0, "Paging splits memory into fixed size pages and frames."),
    TranscriptSegment(20.0, 40.0, "The translation lookaside buffer caches page table entries."),
    TranscriptSegment(40.0, 60.0, "A page fault happens when a page is not in memory."),
    TranscriptSegment(60.0, 80.0, "Thrashing happens when the working set does not fit."),
]
SHORT_CHUNKS = ChunkConfig(20.0, 0.0)
LONG_CHUNKS = ChunkConfig(40.0, 0.0)
HEADER = "question_id,question,course,lecture,start_seconds,end_seconds"
DEV_LINES = [
    "d1,semaphore counter kya hai,CS-OS,1,20,40",
    "d2,translation lookaside buffer,CS-OS,2,20,40",
    "d3,पेज फॉल्ट कब होता है,CS-OS,2,40,60",
    "d4,What is a quantum computer?,CS-OS,not_covered,,",
]
TEST_LINES = ["t1,mutex critical section,CS-OS,1,60,80"]


@dataclass
class IndexedCourse:
    course_id: int
    questions_folder: Path
    output_folder: Path
    embedder: FakeEmbedder
    model_loads: list[str] = field(default_factory=list)


def write_questions(folder: Path, dev_lines: list[str], test_lines: list[str]) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    for name, lines in (("dev.csv", dev_lines), ("test.csv", test_lines)):
        (folder / name).write_text("\n".join([HEADER, *lines]) + "\n", encoding="utf-8")


def add_transcribed_lecture(
    connection: psycopg.Connection,
    course_id: int,
    number: int,
    segments: list[TranscriptSegment],
) -> int:
    lecture_id = create_lecture(connection, course_id, number=number)
    insert_segments(connection, lecture_id, "small", segments, 0)
    mark_lecture_transcribed(connection, lecture_id, "small")
    return lecture_id


@pytest.fixture
def indexed_course(connection: psycopg.Connection, tmp_path: Path) -> IndexedCourse:
    embedder = FakeEmbedder()
    course_id = create_course(connection, "CS-OS")
    add_transcribed_lecture(connection, course_id, 1, LECTURE_ONE)
    add_transcribed_lecture(connection, course_id, 2, LECTURE_TWO)
    build_course_chunks(
        connection, "CS-OS", [SHORT_CHUNKS, LONG_CHUNKS], embedder.model, lambda message: None
    )
    write_questions(tmp_path / "questions", DEV_LINES, TEST_LINES)
    return IndexedCourse(course_id, tmp_path / "questions", tmp_path / "results", embedder)


def every_configuration() -> list[SearchConfiguration]:
    return [
        SearchConfiguration(chunk_config, mode)
        for chunk_config in (SHORT_CHUNKS, LONG_CHUNKS)
        for mode in SEARCH_MODES
    ]


def fake_tools(course: IndexedCourse) -> EvaluationTools:
    def load_models() -> SearchModels:
        course.model_loads.append("fake-embedder")
        return SearchModels(course.embedder.model(), FakeReranker().reranker())

    return EvaluationTools("fake-embedder", load_models, lambda message: None)


def evaluate(
    connection: psycopg.Connection,
    course: IndexedCourse,
    question_set_name: str = "dev",
    configurations: list[SearchConfiguration] | None = None,
) -> Path:
    request = EvaluationRequest(
        question_set_name=question_set_name,
        configurations=configurations or every_configuration(),
        questions_folder=course.questions_folder,
        output_folder=course.output_folder,
        command="python -m eval.retrieval.run",
    )
    return run_evaluation(connection, request, fake_tools(course))


def read_results(run_folder: Path) -> dict[str, Any]:
    return json.loads((run_folder / "results.json").read_text(encoding="utf-8"))


def configuration_named(results: dict[str, Any], chunk_config: str, mode: str) -> dict[str, Any]:
    for configuration in results["configurations"]:
        if (configuration["chunk_config"], configuration["mode"]) == (chunk_config, mode):
            return configuration
    raise AssertionError(f"no configuration {chunk_config}, {mode}")


def test_dev_run_scores_every_chunk_config_and_mode_on_the_same_questions(
    connection: psycopg.Connection, indexed_course: IndexedCourse
) -> None:
    results = read_results(evaluate(connection, indexed_course))

    assert results["question_set"] == "dev"
    assert results["final_test_result"] is False
    assert [(item["chunk_config"], item["mode"]) for item in results["configurations"]] == [
        (chunk_config.name, mode)
        for chunk_config in (SHORT_CHUNKS, LONG_CHUNKS)
        for mode in SEARCH_MODES
    ]
    for configuration in results["configurations"]:
        assert [question["id"] for question in configuration["questions"]] == [
            "d1",
            "d2",
            "d3",
            "d4",
        ]
        assert configuration["answerable"]["questions"] == 3
    assert results["data"]["answerable_by_language"] == {"english": 1, "hindi": 1, "hinglish": 1}
    assert indexed_course.model_loads == ["fake-embedder"]


def test_dev_run_scores_keyword_search_from_the_first_correct_rank_of_each_question(
    connection: psycopg.Connection, indexed_course: IndexedCourse
) -> None:
    results = read_results(evaluate(connection, indexed_course))

    keyword = configuration_named(results, "20s_overlap0s", "keyword")

    ranks = {question["id"]: question["first_correct_rank"] for question in keyword["questions"]}
    assert ranks == {"d1": 1, "d2": 1, "d3": None, "d4": None}
    assert keyword["answerable"] == {
        "questions": 3,
        "recall_at_1": 0.6667,
        "recall_at_5": 0.6667,
        "recall_at_10": 0.6667,
        "mrr": 0.6667,
    }
    assert keyword["by_language"]["hindi"]["recall_at_10"] == 0.0
    assert keyword["by_language"]["hinglish"]["recall_at_1"] == 1.0
    assert (keyword["chunks"], keyword["mean_chunk_seconds"]) == (8, 20.0)


def test_dev_run_counts_a_longer_chunk_as_correct_when_it_overlaps_the_answer(
    connection: psycopg.Connection, indexed_course: IndexedCourse
) -> None:
    results = read_results(evaluate(connection, indexed_course))

    keyword = configuration_named(results, "40s_overlap0s", "keyword")

    first_hit = keyword["questions"][0]["hits"][0]
    assert (first_hit["lecture_number"], first_hit["start_seconds"]) == (1, 0.0)
    assert first_hit["end_seconds"] == 40.0
    assert first_hit["correct"] is True
    assert (keyword["chunks"], keyword["mean_chunk_seconds"]) == (4, 40.0)


def test_dev_run_summary_has_a_row_for_every_configuration_and_each_language(
    connection: psycopg.Connection, indexed_course: IndexedCourse
) -> None:
    summary = (evaluate(connection, indexed_course) / "summary.md").read_text(encoding="utf-8")

    assert summary.startswith("# Retrieval evaluation on the dev set")
    assert "| 20s_overlap0s | keyword | 66.7% | 66.7% | 66.7% | 0.667 |" in summary
    assert "### Hindi (answerable questions: 1)" in summary
    assert "one question is 33.3 percentage points of recall" in summary


def test_dev_run_keeps_question_and_chunk_text_out_of_results_and_in_traces(
    connection: psycopg.Connection, indexed_course: IndexedCourse
) -> None:
    run_folder = evaluate(connection, indexed_course)

    results_text = (run_folder / "results.json").read_text(encoding="utf-8")
    trace = (run_folder / "traces" / "20s_overlap0s-keyword.md").read_text(encoding="utf-8")

    assert "semaphore" not in results_text
    assert "lookaside" not in results_text
    assert "A semaphore is a counter that processes wait on and signal." in trace
    assert "Question: semaphore counter kya hai" in trace
    assert trace.index("## d3") < trace.index("## d1") < trace.index("## d4")


def test_summary_lists_the_answerable_questions_no_configuration_found(
    connection: psycopg.Connection, indexed_course: IndexedCourse
) -> None:
    keyword_only = [SearchConfiguration(SHORT_CHUNKS, "keyword")]

    run_folder = evaluate(connection, indexed_course, configurations=keyword_only)

    summary = (run_folder / "summary.md").read_text(encoding="utf-8")
    assert "- d3 (hindi)" in summary
    assert "- d1 " not in summary


def test_dev_run_stops_before_loading_models_when_a_chunk_config_was_not_built(
    connection: psycopg.Connection, indexed_course: IndexedCourse
) -> None:
    unbuilt = [SearchConfiguration(ChunkConfig(30.0, 5.0), "keyword")]

    with pytest.raises(RetrievalDataError) as raised:
        evaluate(connection, indexed_course, configurations=unbuilt)

    assert raised.value.problems == [
        "CS-OS lectures 1, 2 have no 30s_overlap5s chunks embedded with fake-embedder. Build "
        "them with: python -m eval.retrieval.build_chunks --course CS-OS --chunk-configs "
        "30s_overlap5s"
    ]
    assert indexed_course.model_loads == []
    assert not indexed_course.output_folder.exists()


def test_dev_run_stops_when_a_correct_range_is_in_a_lecture_without_a_transcript(
    connection: psycopg.Connection, indexed_course: IndexedCourse
) -> None:
    create_lecture(connection, indexed_course.course_id, number=3)
    write_questions(
        indexed_course.questions_folder,
        [*DEV_LINES, "d5,deadlock kya hai,CS-OS,3,0,30"],
        TEST_LINES,
    )

    with pytest.raises(RetrievalDataError) as raised:
        evaluate(connection, indexed_course)

    assert raised.value.problems == [
        "d5: lecture 3 of CS-OS has no transcript, so search cannot find this answer"
    ]


def test_dev_run_stops_with_every_question_problem_before_searching(
    connection: psycopg.Connection, indexed_course: IndexedCourse
) -> None:
    write_questions(indexed_course.questions_folder, [*DEV_LINES, "d5,mutex,CS-OS,9,0,30"], [])

    with pytest.raises(RetrievalDataError) as raised:
        evaluate(connection, indexed_course)

    assert raised.value.problems == [
        "test.csv has no questions",
        "dev.csv line 6 (d5): course CS-OS has no lecture 9",
    ]
    assert indexed_course.model_loads == []


def test_final_run_scores_one_configuration_on_the_test_set_and_says_so(
    connection: psycopg.Connection, indexed_course: IndexedCourse
) -> None:
    chosen = [SearchConfiguration(SHORT_CHUNKS, "hybrid")]

    run_folder = evaluate(connection, indexed_course, "test", chosen)

    results = read_results(run_folder)
    summary = (run_folder / "summary.md").read_text(encoding="utf-8")
    assert results["question_set"] == "test"
    assert results["final_test_result"] is True
    assert [question["id"] for question in results["configurations"][0]["questions"]] == ["t1"]
    assert summary.startswith("# FINAL TEST RESULT: retrieval on the test set")
    assert "**This is the final test result** for 20s_overlap0s, hybrid" in summary
    readme_table = retrieval_lines(run_folder.parent)
    assert "| 20s_overlap0s | hybrid | all languages | 1 |" in "\n".join(readme_table)


def test_final_command_refuses_to_run_the_test_set_a_second_time(
    connection: psycopg.Connection,
    indexed_course: IndexedCourse,
    capsys: pytest.CaptureFixture[str],
) -> None:
    evaluate(connection, indexed_course, "test", [SearchConfiguration(SHORT_CHUNKS, "hybrid")])

    exit_code = final_main(
        [
            "--mode",
            "keyword",
            "--chunk-config",
            "20s_overlap0s",
            "--questions",
            str(indexed_course.questions_folder),
            "--output",
            str(indexed_course.output_folder),
        ]
    )

    assert exit_code == 1
    assert "A final test result already exists" in capsys.readouterr().err


def test_earlier_final_runs_ignores_dev_runs(
    connection: psycopg.Connection, indexed_course: IndexedCourse
) -> None:
    evaluate(
        connection, indexed_course, configurations=[SearchConfiguration(SHORT_CHUNKS, "vector")]
    )

    assert earlier_final_runs(indexed_course.output_folder) == []


def test_build_course_chunks_builds_every_config_without_changing_lecture_status(
    connection: psycopg.Connection,
) -> None:
    course_id = create_course(connection, "CS-OS")
    transcribed = add_transcribed_lecture(connection, course_id, 1, LECTURE_ONE)
    create_lecture(connection, course_id, number=2)
    progress: list[str] = []

    count = build_course_chunks(
        connection, "CS-OS", [SHORT_CHUNKS, LONG_CHUNKS], FakeEmbedder().model, progress.append
    )

    rows = connection.execute(
        "SELECT chunk_config, count(*) FROM chunks GROUP BY chunk_config ORDER BY chunk_config"
    ).fetchall()
    index_version = connection.execute(
        "SELECT index_version FROM courses WHERE id = %s", [course_id]
    ).fetchone()[0]
    assert count == 1
    assert rows == [("20s_overlap0s", 4), ("40s_overlap0s", 2)]
    assert lecture_status(connection, transcribed) == ("transcribed", "small")
    assert index_version == 2
    assert progress == [
        "CS-OS lecture 1: 4 chunks (20s_overlap0s)",
        "CS-OS lecture 1: 2 chunks (40s_overlap0s)",
    ]


def test_build_course_chunks_replaces_the_chunks_it_built_before(
    connection: psycopg.Connection,
) -> None:
    add_transcribed_lecture(connection, create_course(connection, "CS-OS"), 1, LECTURE_ONE)
    embedder = FakeEmbedder()

    build_course_chunks(connection, "CS-OS", [SHORT_CHUNKS], embedder.model, print)
    build_course_chunks(connection, "CS-OS", [SHORT_CHUNKS], embedder.model, print)

    assert connection.execute("SELECT count(*) FROM chunks").fetchone()[0] == 4
    assert connection.execute("SELECT count(*) FROM chunk_embeddings").fetchone()[0] == 4


def test_build_course_chunks_does_not_load_the_model_when_no_lecture_is_transcribed(
    connection: psycopg.Connection,
) -> None:
    create_lecture(connection, create_course(connection, "CS-OS"), number=1)

    def failing_load() -> None:
        raise AssertionError("the model must not be loaded")

    assert build_course_chunks(connection, "CS-OS", [SHORT_CHUNKS], failing_load, print) == 0
