import json
from datetime import UTC, datetime
from pathlib import Path

import psycopg
import pytest

from ai_service.tests.fakes import FakeEmbedder, create_course, create_lecture, save_lecture_chunks
from eval.answers.answer_report import CallCounts
from eval.answers.judge import (
    JUDGE_PROMPT_VERSION,
    JUDGE_SYSTEM_PROMPT_SHA256,
    CriterionScore,
    Judgement,
    JudgeResult,
)
from eval.answers.judge_report import (
    JudgeValidation,
    ValidationFileError,
    ValidationRun,
    agreements,
    disagreements,
    is_acceptable,
    read_validation,
    validation_problems,
)
from eval.answers.labels import LabeledAnswer, LabelingError
from eval.answers.validate_judge import cases_from_labels


def labeled(question_id: str, faithful: int, citations: int, answers: int) -> LabeledAnswer:
    labels = {"faithful": faithful, "citations_correct": citations, "answers_question": answers}
    return LabeledAnswer(2, question_id, "CS-OS", "q", "a [1].", ((1, 7),), labels)


def judged(faithful: int, citations: int, answers: int) -> JudgeResult:
    scores = {
        "faithful": CriterionScore(faithful, "faithful reason"),
        "citations_correct": CriterionScore(citations, "citations reason"),
        "answers_question": CriterionScore(answers, "answers reason"),
    }
    return JudgeResult(Judgement(scores), (), ())


def validation_run(
    owner: dict[str, tuple[int, int, int]], judge: dict[str, JudgeResult], tmp_path: Path
) -> ValidationRun:
    labels_path = tmp_path / "labels.csv"
    labels_path.write_text("labels", encoding="utf-8")
    return ValidationRun(
        created_at=datetime(2026, 12, 6, tzinfo=UTC),
        command="validate",
        git={"commit": "abc", "uncommitted_changes": False},
        labels_path=labels_path,
        judge_model="fake-judge",
        minimum_kappa=0.6,
        labeled=[labeled(question_id, *labels) for question_id, labels in owner.items()],
        cases={},
        results=judge,
        calls=CallCounts(0, 0),
    )


def validation(
    acceptable: bool = True, prompt_sha256: str = JUDGE_SYSTEM_PROMPT_SHA256
) -> JudgeValidation:
    return JudgeValidation(
        folder=Path("eval/results/judge/2026-12-06T10-00-00Z"),
        judge_model="openai/gpt-oss-20b",
        prompt_version=JUDGE_PROMPT_VERSION,
        system_prompt_sha256=prompt_sha256,
        acceptable=acceptable,
        agreement={},
    )


def test_agreement_is_computed_per_criterion_without_unreadable_replies(tmp_path: Path) -> None:
    owner = {"d1": (1, 1, 1), "d2": (0, 1, 1), "d3": (1, 0, 0), "d4": (0, 0, 1), "d5": (1, 1, 1)}
    judge = {
        "d1": judged(1, 1, 1),
        "d2": judged(0, 1, 1),
        "d3": judged(1, 0, 0),
        "d4": judged(1, 0, 1),
        "d5": JudgeResult(None, ("not JSON",), ()),
    }

    run = validation_run(owner, judge, tmp_path)
    by_criterion = {agreement.criterion: agreement for agreement in agreements(run)}

    assert by_criterion["faithful"].answers == 4
    assert by_criterion["faithful"].agreement == pytest.approx(0.75)
    assert by_criterion["faithful"].kappa == pytest.approx(0.5)
    assert by_criterion["citations_correct"].kappa == pytest.approx(1.0)
    assert by_criterion["answers_question"].kappa == pytest.approx(1.0)
    assert not is_acceptable(run)
    assert [
        (item.question_id, item.criterion, item.owner, item.judge) for item in disagreements(run)
    ] == [("d4", "faithful", 0, 1)]


def test_validation_is_acceptable_when_every_criterion_reaches_the_minimum(tmp_path: Path) -> None:
    owner = {"d1": (1, 1, 1), "d2": (0, 0, 0)}
    judge = {"d1": judged(1, 1, 1), "d2": judged(0, 0, 0)}

    assert is_acceptable(validation_run(owner, judge, tmp_path))


def test_validation_is_not_acceptable_when_no_reply_could_be_read(tmp_path: Path) -> None:
    run = validation_run({"d1": (1, 1, 1)}, {"d1": JudgeResult(None, ("x",), ())}, tmp_path)

    assert agreements(run) == []
    assert not is_acceptable(run)


def test_the_final_refuses_a_validation_of_another_judge_model() -> None:
    problems = validation_problems(validation(), "openai/gpt-oss-120b", False)

    assert problems == [
        "eval/results/judge/2026-12-06T10-00-00Z validated openai/gpt-oss-20b, but JUDGE_MODEL is "
        "openai/gpt-oss-120b. Validate this judge first."
    ]


def test_the_final_refuses_a_validation_of_an_older_judge_prompt() -> None:
    problems = validation_problems(validation(prompt_sha256="0" * 64), "openai/gpt-oss-20b", False)

    assert "The judge prompt changed" in problems[0]


def test_the_final_refuses_poor_agreement_unless_the_owner_accepts_it() -> None:
    poor = validation(acceptable=False)

    assert "below the minimum" in validation_problems(poor, "openai/gpt-oss-20b", False)[0]
    assert validation_problems(poor, "openai/gpt-oss-20b", True) == []


def test_read_validation_refuses_a_folder_without_a_judge_result(tmp_path: Path) -> None:
    with pytest.raises(ValidationFileError, match="does not exist"):
        read_validation(tmp_path)
    (tmp_path / "results.json").write_text(json.dumps({"area": "retrieval"}), encoding="utf-8")
    with pytest.raises(ValidationFileError, match="not a judge validation"):
        read_validation(tmp_path)


def first_chunk_id(connection: psycopg.Connection, lecture_id: int) -> int:
    return connection.execute(
        "SELECT min(id) FROM chunks WHERE lecture_id = %s", [lecture_id]
    ).fetchone()[0]


def test_cases_from_labels_builds_a_case_when_every_cited_chunk_exists(
    connection: psycopg.Connection,
) -> None:
    lecture_id = create_lecture(connection, create_course(connection, "CS-OS"))
    save_lecture_chunks(connection, lecture_id, ["A semaphore is a counter."], FakeEmbedder())
    chunk_id = first_chunk_id(connection, lecture_id)
    labels = {"faithful": 1, "citations_correct": 1, "answers_question": 1}
    answer = LabeledAnswer(2, "d1", "CS-OS", "q", "a [1].", ((1, chunk_id),), labels)

    cases = cases_from_labels(connection, [answer])

    assert cases["d1"].excerpts[0].chunk.text == "A semaphore is a counter."


def test_cases_from_labels_lists_stale_chunks_and_unknown_courses_together(
    connection: psycopg.Connection,
) -> None:
    lecture_id = create_lecture(connection, create_course(connection, "CS-OS"))
    save_lecture_chunks(connection, lecture_id, ["A semaphore is a counter."], FakeEmbedder())
    stale_id = first_chunk_id(connection, lecture_id) + 1000
    labels = {"faithful": 1, "citations_correct": 1, "answers_question": 1}
    stale = LabeledAnswer(2, "d1", "CS-OS", "q", "a [1].", ((1, stale_id),), labels)
    unknown_course = LabeledAnswer(3, "d2", "CS-XX", "q", "a [1].", ((1, 5),), labels)

    with pytest.raises(LabelingError) as error:
        cases_from_labels(connection, [stale, unknown_course])

    assert [problem.split(":")[0] for problem in error.value.problems] == ["d1", "d2"]
    assert f"cited chunks {stale_id} of CS-OS were not found" in error.value.problems[0]
