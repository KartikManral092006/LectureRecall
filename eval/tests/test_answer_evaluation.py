import csv
import json
from dataclasses import dataclass, field
from decimal import Decimal
from pathlib import Path

import psycopg
import pytest

from ai_service.answers import AnswerConfig
from ai_service.chunking import DEFAULT_CHUNK_CONFIG
from ai_service.lectures import mark_lecture_transcribed
from ai_service.settings import LLMSettings
from ai_service.tests.fakes import (
    FakeEmbedder,
    FakeLLMClient,
    FakeReranker,
    create_course,
    create_lecture,
)
from ai_service.transcript_store import insert_segments
from ai_service.transcription import TranscriptSegment
from eval.answers.answer_run import EvaluationStoppedError
from eval.answers.judge import JUDGE_CRITERIA, JUDGE_PROMPT_VERSION, JUDGE_SYSTEM_PROMPT_SHA256
from eval.answers.judge_report import read_validation
from eval.answers.llm_cache import CachedLLMClient, CallPacing
from eval.answers.run import AnswerEvaluationRequest, AnswerEvaluationTools, evaluate_dev_answers
from eval.answers.validate_judge import ValidationRequest, ValidationTools, validate_judge
from eval.final import FinalJudge, final_run
from eval.final import main as final_main
from eval.readme_results import answer_lines
from eval.retrieval.build_chunks import build_course_chunks
from eval.retrieval.experiment import SearchModels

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
TEST_LINES = [
    "t1,page fault memory,CS-OS,1,40,60",
    "t2,blockchain consensus mining,CS-OS,not_covered,,",
]
CONFIG = AnswerConfig(refusal_threshold=1.0)
LLM_SETTINGS = LLMSettings("unused", "fake-llm", Decimal("0.33"), Decimal("0.71"))
COST_OF_ONE_CALL = Decimal("0.000401")
COST_STEP = Decimal("0.000001")


def judge_reply(faithful: int, citations_correct: int, answers_question: int) -> str:
    scores = [faithful, citations_correct, answers_question]
    return json.dumps(
        {
            criterion: {"score": score, "reason": f"{criterion} checked."}
            for criterion, score in zip(JUDGE_CRITERIA, scores, strict=True)
        }
    )


@dataclass
class EvaluationFixture:
    folder: Path
    embedder: FakeEmbedder
    sleeps: list[float] = field(default_factory=list)

    @property
    def labels_path(self) -> Path:
        return self.folder / "labels" / "dev-answers.csv"

    def request(self, question_set_name: str, output_name: str) -> AnswerEvaluationRequest:
        return AnswerEvaluationRequest(
            question_set_name,
            self.folder / "questions",
            self.folder / output_name,
            f"command for {output_name}",
            CONFIG,
        )

    def llm(
        self,
        provider: FakeLLMClient,
        model: str = "fake-llm",
        temperature: float = 0.6,
        max_calls: int = 10,
    ) -> CachedLLMClient:
        return CachedLLMClient(
            provider,
            model,
            temperature,
            self.folder / "cache.jsonl",
            CallPacing(max_calls, 5.0),
            self.sleeps.append,
        )

    def tools(self, llm: CachedLLMClient) -> AnswerEvaluationTools:
        def load_models() -> SearchModels:
            return SearchModels(self.embedder.model(), FakeReranker().reranker())

        return AnswerEvaluationTools(
            "fake-embedder", load_models, llm, LLM_SETTINGS, lambda message: None
        )

    def run_dev(self, connection: psycopg.Connection, llm: CachedLLMClient, name: str) -> Path:
        request = self.request("dev", name)
        return evaluate_dev_answers(connection, request, self.tools(llm), self.labels_path)


def write_questions(folder: Path) -> None:
    folder.mkdir(parents=True)
    for name, lines in (("dev.csv", DEV_LINES), ("test.csv", TEST_LINES)):
        (folder / name).write_text("\n".join([HEADER, *lines]) + "\n", encoding="utf-8")


def read_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def sheet_rows(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def label_sheet(path: Path, labels: tuple[str, str, str]) -> None:
    rows = sheet_rows(path)
    for row in rows:
        row.update(zip(JUDGE_CRITERIA, labels, strict=True))
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def write_validation_result(folder: Path, acceptable: bool) -> Path:
    folder.mkdir(parents=True)
    document = {
        "area": "judge",
        "judge": {
            "model": "fake-judge",
            "prompt_version": JUDGE_PROMPT_VERSION,
            "system_prompt_sha256": JUDGE_SYSTEM_PROMPT_SHA256,
        },
        "acceptable": acceptable,
        "agreement": {criterion: {"kappa": 0.8} for criterion in JUDGE_CRITERIA},
    }
    (folder / "results.json").write_text(json.dumps(document), encoding="utf-8")
    return folder


@pytest.fixture
def evaluation(connection: psycopg.Connection, tmp_path: Path) -> EvaluationFixture:
    embedder = FakeEmbedder()
    course_id = create_course(connection, "CS-OS")
    lecture_id = create_lecture(connection, course_id, number=1)
    insert_segments(connection, lecture_id, "small", SEGMENTS, 0)
    mark_lecture_transcribed(connection, lecture_id, "small")
    build_course_chunks(
        connection, "CS-OS", [DEFAULT_CHUNK_CONFIG], embedder.model, lambda message: None
    )
    embedder.encoded_texts.clear()
    write_questions(tmp_path / "questions")
    return EvaluationFixture(tmp_path, embedder)


def test_dev_run_reports_refusals_cost_and_latency_and_writes_the_labeling_sheet(
    connection: psycopg.Connection, evaluation: EvaluationFixture
) -> None:
    llm = evaluation.llm(FakeLLMClient(["A semaphore is a counter [1].", "NOT_COVERED"]))

    run_folder = evaluation.run_dev(connection, llm, "answers")

    results = read_json(run_folder / "results.json")
    assert (results["area"], results["question_set"], results["final_test_result"]) == (
        "answers",
        "dev",
        False,
    )
    assert results["refusals"] == {
        "not_covered_questions": 1,
        "correct_refusals": 1,
        "correct_refusals_by_threshold": 1,
        "correct_refusal_rate": 1.0,
        "answerable_questions": 2,
        "wrong_refusals": 1,
        "wrong_refusals_by_threshold": 0,
        "wrong_refusal_rate": 0.5,
    }
    assert results["outcomes"] == {
        "answered": 1,
        "not_covered (below_refusal_threshold)": 1,
        "not_covered (llm_not_covered)": 1,
    }
    expected_cost = (COST_OF_ONE_CALL * 2 / 3).quantize(COST_STEP)
    assert results["cost"]["mean_cost_usd_per_question"] == str(expected_cost)
    assert results["latency"]["mean_latency_milliseconds"] is not None
    assert results["answer_quality"] is None
    assert results["configuration"]["refusal_threshold"] == 1.0
    assert results["llm_calls"]["answers"] == {"provider_calls": 2, "cached_replies": 0}
    assert evaluation.sleeps == [5.0]
    assert "processes wait on and signal" not in (run_folder / "results.json").read_text()
    assert "processes wait on and signal" in (run_folder / "traces" / "answers.md").read_text()
    assert "page fault memory" not in " ".join(evaluation.embedder.encoded_texts)
    assert connection.execute("SELECT count(*) FROM answers").fetchone()[0] == 0
    summary = (run_folder / "summary.md").read_text(encoding="utf-8")
    assert summary.startswith("# Answer evaluation on the dev set")
    assert "| correct refusal rate (not_covered questions) | 100.0% | 1 of 1 | 1 |" in summary

    rows = sheet_rows(evaluation.labels_path)
    assert [row["question_id"] for row in rows] == ["d1"]
    assert rows[0]["answer"] == "A semaphore is a counter [1]."
    assert all(rows[0][criterion] == "" for criterion in JUDGE_CRITERIA)
    excerpts = evaluation.labels_path.with_name("dev-answers-excerpts.md").read_text()
    assert excerpts.startswith("# How to label")
    assert "A semaphore is a counter that processes wait on and signal." in excerpts


def test_a_second_dev_run_takes_every_reply_from_the_cache_and_keeps_the_sheet(
    connection: psycopg.Connection, evaluation: EvaluationFixture
) -> None:
    first_llm = evaluation.llm(FakeLLMClient(["A semaphore is a counter [1].", "NOT_COVERED"]))
    first = read_json(evaluation.run_dev(connection, first_llm, "first") / "results.json")
    sheet_before = evaluation.labels_path.read_text(encoding="utf-8")

    second_llm = evaluation.llm(FakeLLMClient([]))
    second_folder = evaluation.run_dev(connection, second_llm, "second")

    second = read_json(second_folder / "results.json")
    assert second["outcomes"] == first["outcomes"]
    assert second["llm_calls"]["answers"] == {"provider_calls": 0, "cached_replies": 2}
    assert evaluation.labels_path.read_text(encoding="utf-8") == sheet_before
    assert "kept the existing" in (second_folder / "summary.md").read_text(encoding="utf-8")


def test_the_dev_run_stops_without_writing_results_when_the_call_limit_is_reached(
    connection: psycopg.Connection, evaluation: EvaluationFixture
) -> None:
    llm = evaluation.llm(FakeLLMClient(["A semaphore is a counter [1]."]), max_calls=1)

    with pytest.raises(EvaluationStoppedError, match="after answering 1 of 3 questions"):
        evaluation.run_dev(connection, llm, "answers")

    assert not (evaluation.folder / "answers").exists()
    assert not evaluation.labels_path.exists()


def test_judge_validation_compares_the_judge_with_the_owner_labels(
    connection: psycopg.Connection, evaluation: EvaluationFixture
) -> None:
    answer_llm = evaluation.llm(FakeLLMClient(["A semaphore is a counter [1].", "NOT_COVERED"]))
    evaluation.run_dev(connection, answer_llm, "answers")
    label_sheet(evaluation.labels_path, ("1", "1", "0"))
    judge_provider = FakeLLMClient([judge_reply(1, 1, 1)], model="fake-judge")
    judge_llm = evaluation.llm(judge_provider, model="fake-judge", temperature=0.0)
    request = ValidationRequest(evaluation.labels_path, evaluation.folder / "judge", "validate")

    run_folder = validate_judge(
        connection, request, ValidationTools(judge_llm, "fake-judge", lambda message: None)
    )

    results = read_json(run_folder / "results.json")
    assert results["judge"]["model"] == "fake-judge"
    assert results["agreement"]["answers_question"]["agreement"] == 0.0
    assert results["agreement"]["faithful"]["kappa"] is None
    assert results["acceptable"] is False
    assert results["disagreements"] == [
        {
            "question_id": "d1",
            "criterion": "answers_question",
            "owner": 0,
            "judge": 1,
            "judge_reason": "answers_question checked.",
        }
    ]
    assert "processes wait on and signal" in judge_provider.prompts[0].user_prompt
    assert "**Agreement is poor**" in (run_folder / "summary.md").read_text(encoding="utf-8")
    disagreement_trace = (run_folder / "traces" / "disagreements.md").read_text()
    assert "processes wait on and signal" in disagreement_trace


def test_the_final_run_scores_the_test_set_with_the_validated_judge(
    connection: psycopg.Connection, evaluation: EvaluationFixture
) -> None:
    validation = read_validation(write_validation_result(evaluation.folder / "judge", True))
    answer_llm = evaluation.llm(FakeLLMClient(["Page faults happen when pages are missing [1]."]))
    judge_llm = evaluation.llm(
        FakeLLMClient([judge_reply(1, 1, 1)], model="fake-judge"),
        model="fake-judge",
        temperature=0.0,
    )
    judge = FinalJudge(judge_llm, "fake-judge", validation, accepted_poor_agreement=False)

    run_folder = final_run(
        connection, evaluation.request("test", "final"), evaluation.tools(answer_llm), judge, False
    )

    results = read_json(run_folder / "results.json")
    assert (results["area"], results["question_set"], results["final_test_result"]) == (
        "final",
        "test",
        True,
    )
    assert results["models"] == {
        "embedding": "fake-embedder",
        "reranker": "fake-reranker",
        "llm": "fake-llm",
        "judge": "fake-judge",
    }
    assert results["retrieval"]["answerable"]["recall_at_10"] == 1.0
    assert results["refusals"]["correct_refusal_rate"] == 1.0
    assert results["refusals"]["wrong_refusal_rate"] == 0.0
    quality = results["answer_quality"]
    assert quality["share_scored_1"] == dict.fromkeys(JUDGE_CRITERIA, 1.0)
    assert quality["answers_judged"] == 1
    assert quality["accepted_poor_agreement"] is False
    expected_cost = (COST_OF_ONE_CALL / 2).quantize(COST_STEP)
    assert results["cost"]["mean_cost_usd_per_question"] == str(expected_cost)
    assert "semaphore counter" not in " ".join(evaluation.embedder.encoded_texts)
    assert "not in memory" not in (run_folder / "results.json").read_text(encoding="utf-8")
    assert "not in memory" in (run_folder / "traces" / "answers.md").read_text(encoding="utf-8")
    summary = (run_folder / "summary.md").read_text(encoding="utf-8")
    assert summary.startswith("# FINAL TEST RESULT")
    assert "**This is the final test result**" in summary
    assert "Cohen's kappa: faithful 0.80" in summary
    assert "| every criterion | 100.0% |" in summary
    readme_table = "\n".join(answer_lines(run_folder.parent))
    assert "| judge scored 1 on every criterion | 100.0% |" in readme_table
    assert f"| average cost per question | ${expected_cost} |" in readme_table


def test_the_final_command_refuses_to_use_the_test_set_twice(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    earlier = tmp_path / "final" / "2026-12-06T10-00-00Z"
    earlier.mkdir(parents=True)
    (earlier / "results.json").write_text(json.dumps({"question_set": "test"}), encoding="utf-8")

    exit_code = final_main(
        ["--judge-validation", str(tmp_path / "judge"), "--output", str(tmp_path / "final")]
    )

    assert exit_code == 1
    assert "A final test result already exists" in capsys.readouterr().err
