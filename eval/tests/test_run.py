import json
import shutil
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

from ai_service.tests.fakes import FakeRawSegment, FakeTokenizer, write_silent_wav
from ai_service.transcription import SAMPLE_RATE
from eval.asr.clips import EvaluationDataError
from eval.asr.run import EvaluationTools, main, parse_arguments, run_evaluation
from eval.readme_results import transcription_lines

TRANSCRIPTS_BY_CLIP_SECONDS = {
    2: "Semaphore एक counter है।",
    3: "The mute ex protects the buffer.",
}


class ScriptedWhisperModel:
    def __init__(self) -> None:
        self.prompts: list[str | None] = []
        self.hf_tokenizer = FakeTokenizer()
        self.model = SimpleNamespace(device="cpu", compute_type="int8")

    def transcribe(
        self, audio: np.ndarray, initial_prompt: str | None = None, vad_filter: bool = False
    ) -> tuple[object, SimpleNamespace]:
        self.prompts.append(initial_prompt)
        seconds = round(len(audio) / SAMPLE_RATE)
        segment = FakeRawSegment(0.0, float(seconds), TRANSCRIPTS_BY_CLIP_SECONDS[seconds])
        return iter([segment]), SimpleNamespace(language="hi")


@pytest.fixture
def evaluation_folders(tmp_path: Path) -> dict[str, Path]:
    clips = tmp_path / "clips"
    write_silent_wav(clips / "clip-a.wav", 2.0)
    (clips / "clip-a.txt").write_text("Semaphore ek counter hai.", encoding="utf-8")
    write_silent_wav(clips / "clip-b.wav", 3.0)
    (clips / "clip-b.txt").write_text("The mutex protects the buffer.", encoding="utf-8")
    glossary = tmp_path / "glossary.txt"
    glossary.write_text("semaphore\nmutex\ncritical section\n", encoding="utf-8")
    return {"clips": clips, "glossary": glossary, "output": tmp_path / "results"}


def evaluation_arguments(folders: dict[str, Path]) -> list[str]:
    return [
        "--glossary",
        str(folders["glossary"]),
        "--clips",
        str(folders["clips"]),
        "--models",
        "fake-base,fake-small",
        "--output",
        str(folders["output"]),
    ]


def run_with_fake_models(folders: dict[str, Path]) -> tuple[Path, dict[str, ScriptedWhisperModel]]:
    models: dict[str, ScriptedWhisperModel] = {}
    progress: list[str] = []

    def load_model(model_name: str) -> ScriptedWhisperModel:
        models[model_name] = ScriptedWhisperModel()
        return models[model_name]

    def download_models(names: list[str]) -> None:
        progress.append(f"downloaded {', '.join(names)}")

    tools = EvaluationTools(download_models, load_model, shutil.copyfile, progress.append)
    arguments = parse_arguments(evaluation_arguments(folders))
    run_folder = run_evaluation(arguments, "python -m eval.asr.run", tools)
    return run_folder, models


def test_evaluation_runs_every_model_with_and_without_the_glossary_on_the_same_clips(
    evaluation_folders: dict[str, Path],
) -> None:
    run_folder, _ = run_with_fake_models(evaluation_folders)

    results = json.loads((run_folder / "results.json").read_text(encoding="utf-8"))

    assert [config["label"] for config in results["configurations"]] == [
        "fake-base, no prompt",
        "fake-base, glossary prompt",
        "fake-small, no prompt",
        "fake-small, glossary prompt",
    ]
    for config in results["configurations"]:
        assert [clip["id"] for clip in config["clips"]] == ["clip-a", "clip-b"]
    assert results["data"]["audio_seconds"] == 5.0
    readme_table = "\n".join(transcription_lines(run_folder.parent))
    assert "2 hand-transcribed clips" in readme_table
    assert "| fake-base | no |" in readme_table


def test_evaluation_gives_the_glossary_prompt_only_to_glossary_configurations(
    evaluation_folders: dict[str, Path],
) -> None:
    _, models = run_with_fake_models(evaluation_folders)

    prompts = models["fake-base"].prompts

    assert prompts[0] is None
    assert prompts[1:3] == [None, None]
    assert prompts[3:] == ["Glossary: semaphore, mutex, critical section."] * 2


def test_evaluation_scores_wer_before_and_after_script_normalization_and_terms(
    evaluation_folders: dict[str, Path],
) -> None:
    run_folder, _ = run_with_fake_models(evaluation_folders)

    results = json.loads((run_folder / "results.json").read_text(encoding="utf-8"))
    config = results["configurations"][0]
    clip_a = config["clips"][0]

    assert clip_a["wer_before_script_normalization"]["wer"] == 0.5
    assert clip_a["wer_after_script_normalization"]["wer"] == 0.0
    assert config["wer_after_script_normalization"]["reference_words"] == 9
    assert config["terms"]["per_term"] == {
        "semaphore": {"occurrences": 1, "correct": 1},
        "mutex": {"occurrences": 1, "correct": 0},
    }
    assert config["terms"]["term_error_rate"] == 0.5
    assert config["device"] == "cpu"


def test_evaluation_keeps_transcript_text_out_of_results_and_in_traces(
    evaluation_folders: dict[str, Path],
) -> None:
    run_folder, _ = run_with_fake_models(evaluation_folders)

    results_text = (run_folder / "results.json").read_text(encoding="utf-8")
    trace = json.loads(
        (run_folder / "traces" / "fake-base-glossary" / "clip-b.json").read_text(encoding="utf-8")
    )

    assert "protects" not in results_text
    assert "counter" not in results_text
    assert trace["reference"] == "The mutex protects the buffer."
    assert trace["transcription"] == "The mute ex protects the buffer."


def test_evaluation_summary_has_a_row_for_every_configuration(
    evaluation_folders: dict[str, Path],
) -> None:
    run_folder, _ = run_with_fake_models(evaluation_folders)

    summary = (run_folder / "summary.md").read_text(encoding="utf-8")

    assert "| fake-base | no | 44.4% | 22.2% | 50.0% (1 of 2 missed) |" in summary
    assert "| fake-small | yes |" in summary
    assert "| mutex | 0/1 | 0/1 | 0/1 | 0/1 |" in summary


def test_main_stops_with_a_message_when_the_glossary_is_missing(
    evaluation_folders: dict[str, Path], capsys: pytest.CaptureFixture[str]
) -> None:
    missing = evaluation_folders["glossary"].with_name("missing.txt")

    exit_code = main(
        [
            "--glossary",
            str(missing),
            "--clips",
            str(evaluation_folders["clips"]),
            "--output",
            str(evaluation_folders["output"]),
        ]
    )

    assert exit_code == 1
    assert "glossary" in capsys.readouterr().err
    assert not evaluation_folders["output"].exists()


def test_evaluation_stops_before_transcribing_when_a_model_cannot_be_downloaded(
    evaluation_folders: dict[str, Path],
) -> None:
    loaded: list[str] = []

    def failing_download(names: list[str]) -> None:
        raise EvaluationDataError("could not download fake-small: No space left on device")

    tools = EvaluationTools(failing_download, loaded.append, shutil.copyfile, print)
    arguments = parse_arguments(evaluation_arguments(evaluation_folders))

    with pytest.raises(EvaluationDataError, match="No space left"):
        run_evaluation(arguments, "python -m eval.asr.run", tools)
    assert loaded == []
    assert not evaluation_folders["output"].exists()
