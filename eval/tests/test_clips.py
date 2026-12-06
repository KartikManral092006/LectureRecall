from pathlib import Path

import pytest

from eval.asr.clips import EvaluationDataError, load_clips


def write_clip(folder: Path, clip_id: str, audio_suffix: str = ".wav", text: str = "hello") -> None:
    (folder / f"{clip_id}{audio_suffix}").write_bytes(b"audio")
    (folder / f"{clip_id}.txt").write_text(text, encoding="utf-8")


def test_load_clips_pairs_each_audio_file_with_its_reference_in_id_order(tmp_path: Path) -> None:
    write_clip(tmp_path, "clip-02", ".mp3", "second clip")
    write_clip(tmp_path, "clip-01", ".wav", "  first clip\n")
    (tmp_path / "README.md").write_text("transcription rules", encoding="utf-8")

    clips = load_clips(tmp_path)

    assert [clip.clip_id for clip in clips] == ["clip-01", "clip-02"]
    assert clips[0].reference_text == "first clip"
    assert clips[1].audio_path == tmp_path / "clip-02.mp3"


def test_load_clips_lists_every_audio_file_without_a_reference_and_every_orphan_reference(
    tmp_path: Path,
) -> None:
    (tmp_path / "clip-01.wav").write_bytes(b"audio")
    (tmp_path / "clip-02.txt").write_text("text", encoding="utf-8")

    with pytest.raises(EvaluationDataError) as raised:
        load_clips(tmp_path)

    assert "clip-01.wav has no clip-01.txt" in str(raised.value)
    assert "clip-02.txt has no audio file" in str(raised.value)


def test_load_clips_refuses_two_audio_files_for_one_clip(tmp_path: Path) -> None:
    write_clip(tmp_path, "clip-01", ".wav")
    (tmp_path / "clip-01.mp3").write_bytes(b"audio")

    with pytest.raises(EvaluationDataError, match="two audio files for one clip"):
        load_clips(tmp_path)


def test_load_clips_refuses_an_empty_reference(tmp_path: Path) -> None:
    write_clip(tmp_path, "clip-01", text="   \n")

    with pytest.raises(EvaluationDataError, match="clip-01.txt is empty"):
        load_clips(tmp_path)


def test_load_clips_refuses_a_missing_or_empty_folder(tmp_path: Path) -> None:
    with pytest.raises(EvaluationDataError, match="is not a folder"):
        load_clips(tmp_path / "missing")
    with pytest.raises(EvaluationDataError, match="has no clips"):
        load_clips(tmp_path)
