import json
import threading
import wave
from pathlib import Path

import numpy as np
import pytest

from ai_service.tests.fakes import FakeWhisperModel, write_silent_wav
from ai_service.transcription import (
    SAMPLE_RATE,
    StopRequestedError,
    TranscriptSegment,
    audio_duration_seconds,
    choose_prompt_terms,
    extract_audio_arguments,
    finish_window,
    glossary_prompt,
    iter_transcribed_windows,
    read_audio_window,
    read_glossary_terms,
    transcribe_to_file,
    transcript_file_contents,
)


def write_counting_wav(path: Path, sample_count: int) -> None:
    with wave.open(str(path), "wb") as audio:
        audio.setnchannels(1)
        audio.setsampwidth(2)
        audio.setframerate(SAMPLE_RATE)
        audio.writeframes(np.arange(sample_count, dtype=np.int16).tobytes())


def count_words(text: str) -> int:
    return len(text.split())


def test_extract_audio_arguments_ask_ffmpeg_for_16_khz_mono_wav() -> None:
    arguments = extract_audio_arguments(Path("in/video.mp4"), Path("out/audio.wav.partial"))

    assert arguments[0] == "ffmpeg"
    assert arguments[arguments.index("-ar") + 1] == "16000"
    assert arguments[arguments.index("-ac") + 1] == "1"
    assert arguments[arguments.index("-c:a") + 1] == "pcm_s16le"
    assert arguments[-3:] == ["-f", "wav", "out/audio.wav.partial"]


def test_audio_duration_seconds_reads_the_wav_header(tmp_path: Path) -> None:
    audio_path = tmp_path / "audio.wav"
    write_silent_wav(audio_path, 12.5)

    assert audio_duration_seconds(audio_path) == 12.5


def test_read_audio_window_returns_only_the_requested_samples(tmp_path: Path) -> None:
    audio_path = tmp_path / "audio.wav"
    write_counting_wav(audio_path, SAMPLE_RATE * 3)

    samples = read_audio_window(audio_path, start_seconds=1.0, duration_seconds=0.5)

    assert len(samples) == SAMPLE_RATE // 2
    assert samples.dtype == np.float32
    assert samples[0] == pytest.approx(SAMPLE_RATE / 32768.0)


def test_read_audio_window_returns_a_short_window_at_the_end_of_the_audio(tmp_path: Path) -> None:
    audio_path = tmp_path / "audio.wav"
    write_silent_wav(audio_path, 2.0)

    assert len(read_audio_window(audio_path, 1.5, 10.0)) == SAMPLE_RATE // 2
    assert len(read_audio_window(audio_path, 5.0, 10.0)) == 0


def test_read_audio_window_refuses_audio_that_is_not_16_khz_mono(tmp_path: Path) -> None:
    audio_path = tmp_path / "stereo.wav"
    with wave.open(str(audio_path), "wb") as audio:
        audio.setnchannels(2)
        audio.setsampwidth(2)
        audio.setframerate(44_100)
        audio.writeframes(b"\x00" * 400)

    with pytest.raises(ValueError, match="16 kHz mono"):
        read_audio_window(audio_path, 0.0, 1.0)


def test_read_glossary_terms_skips_blank_lines_and_trims_spaces(tmp_path: Path) -> None:
    glossary_path = tmp_path / "CS-OS.txt"
    glossary_path.write_text("semaphore\n\n  page table  \nmutex\n", encoding="utf-8")

    assert read_glossary_terms(glossary_path) == ["semaphore", "page table", "mutex"]


def test_read_glossary_terms_returns_nothing_when_there_is_no_glossary(tmp_path: Path) -> None:
    assert read_glossary_terms(tmp_path / "missing.txt") == []


def test_glossary_prompt_lists_the_terms_after_a_label() -> None:
    assert glossary_prompt(["semaphore", "mutex"]) == "Glossary: semaphore, mutex."


def test_choose_prompt_terms_stops_before_the_token_limit() -> None:
    terms = ["semaphore", "mutex", "page table", "deadlock"]

    chosen = choose_prompt_terms(terms, count_words, max_tokens=4)

    assert chosen == ["semaphore", "mutex"]
    assert count_words(glossary_prompt(chosen)) <= 4


def test_finish_window_keeps_every_segment_in_the_last_window() -> None:
    segments = [TranscriptSegment(0.0, 5.0, "a"), TranscriptSegment(50.0, 59.0, "b")]

    window = finish_window(segments, 100.0, 160.0, "en", window_seconds=60, margin_seconds=30)

    assert window.is_last
    assert [segment.start_seconds for segment in window.segments] == [100.0, 150.0]
    assert window.next_start_seconds == 160.0


def test_finish_window_drops_segments_near_the_cut_and_restarts_after_the_last_kept() -> None:
    segments = [
        TranscriptSegment(0.0, 12.0, "kept"),
        TranscriptSegment(15.0, 29.0, "kept"),
        TranscriptSegment(31.0, 45.0, "too close to the cut"),
        TranscriptSegment(46.0, 60.0, "cut"),
    ]

    window = finish_window(segments, 100.0, 1000.0, "en", window_seconds=60, margin_seconds=30)

    assert not window.is_last
    assert [segment.text for segment in window.segments] == ["kept", "kept"]
    assert window.next_start_seconds == 129.0


def test_finish_window_moves_on_when_a_window_has_no_complete_segment() -> None:
    window = finish_window([], 100.0, 1000.0, None, window_seconds=60, margin_seconds=30)

    assert window.segments == ()
    assert window.next_start_seconds == 130.0


def test_finish_window_clamps_timestamps_to_the_end_of_the_audio() -> None:
    segments = [TranscriptSegment(8.0, 12.0, "last words")]

    window = finish_window(segments, 50.0, 60.0, "en", window_seconds=60, margin_seconds=30)

    assert window.segments == (TranscriptSegment(58.0, 60.0, "last words"),)


def test_iter_transcribed_windows_covers_the_audio_with_increasing_timestamps(
    tmp_path: Path,
) -> None:
    audio_path = tmp_path / "audio.wav"
    write_silent_wav(audio_path, 150.0)

    windows = list(
        iter_transcribed_windows(
            FakeWhisperModel(), audio_path, "Glossary: mutex.", window_seconds=60
        )
    )

    starts = [segment.start_seconds for window in windows for segment in window.segments]
    assert windows[-1].is_last
    assert starts == sorted(starts)
    assert len(starts) == len(set(starts))
    assert max(segment.end_seconds for window in windows for segment in window.segments) <= 150.0


def test_iter_transcribed_windows_gives_every_window_the_glossary_prompt(tmp_path: Path) -> None:
    audio_path = tmp_path / "audio.wav"
    write_silent_wav(audio_path, 150.0)
    model = FakeWhisperModel()

    list(iter_transcribed_windows(model, audio_path, "Glossary: mutex.", window_seconds=60))

    assert len(model.calls) > 1
    assert {call["initial_prompt"] for call in model.calls} == {"Glossary: mutex."}
    assert max(call["duration"] for call in model.calls) == 60.0


def test_iter_transcribed_windows_starts_from_a_resume_point(tmp_path: Path) -> None:
    audio_path = tmp_path / "audio.wav"
    write_silent_wav(audio_path, 150.0)

    windows = list(
        iter_transcribed_windows(
            FakeWhisperModel(), audio_path, None, start_seconds=100.0, window_seconds=60
        )
    )

    assert windows[0].start_seconds == 100.0
    assert windows[0].segments[0].start_seconds == 100.0


def test_iter_transcribed_windows_finishes_at_once_when_resuming_at_the_end(
    tmp_path: Path,
) -> None:
    audio_path = tmp_path / "audio.wav"
    write_silent_wav(audio_path, 30.0)
    model = FakeWhisperModel()

    windows = list(iter_transcribed_windows(model, audio_path, None, start_seconds=30.0))

    assert len(windows) == 1
    assert windows[0].is_last
    assert windows[0].segments == ()
    assert model.calls == []


def test_iter_transcribed_windows_stops_between_segments_when_asked(tmp_path: Path) -> None:
    audio_path = tmp_path / "audio.wav"
    write_silent_wav(audio_path, 150.0)
    stop = threading.Event()
    model = FakeWhisperModel(stop_event=stop, stop_on_call=2)

    with pytest.raises(StopRequestedError):
        list(
            iter_transcribed_windows(
                model, audio_path, None, should_stop=stop.is_set, window_seconds=60
            )
        )

    assert len(model.calls) == 2


def test_transcribe_to_file_writes_a_transcript_file_and_removes_the_progress_file(
    tmp_path: Path,
) -> None:
    audio_path = tmp_path / "audio.wav"
    write_silent_wav(audio_path, 150.0)
    output_path = tmp_path / "CS-OS-lecture-001.json"

    transcribe_to_file(
        FakeWhisperModel(),
        audio_path,
        output_path,
        course_code="CS-OS",
        lecture_number=1,
        asr_model="fake-small",
        initial_prompt=None,
        window_seconds=60,
    )

    contents = json.loads(output_path.read_text(encoding="utf-8"))
    assert contents["format_version"] == 1
    assert contents["lecture_number"] == 1
    assert contents["audio_duration_seconds"] == 150.0
    assert contents["segments"][0] == {
        "start_seconds": 0.0,
        "end_seconds": 15.0,
        "text": "call 1 at 0",
    }
    assert sorted(path.name for path in tmp_path.iterdir()) == [
        "CS-OS-lecture-001.json",
        "audio.wav",
    ]


def test_transcribe_to_file_resumes_from_its_progress_file(tmp_path: Path) -> None:
    audio_path = tmp_path / "audio.wav"
    write_silent_wav(audio_path, 150.0)
    options = {
        "course_code": "CS-OS",
        "lecture_number": 1,
        "asr_model": "fake-small",
        "initial_prompt": None,
        "window_seconds": 60,
    }
    uninterrupted_model = FakeWhisperModel()
    transcribe_to_file(uninterrupted_model, audio_path, tmp_path / "uninterrupted.json", **options)
    output_path = tmp_path / "out.json"

    with pytest.raises(RuntimeError, match="crashed"):
        transcribe_to_file(FakeWhisperModel(fail_on_call=3), audio_path, output_path, **options)
    progress_was_saved = (tmp_path / "out.json.progress").is_file()
    resumed_model = FakeWhisperModel()
    transcribe_to_file(resumed_model, audio_path, output_path, **options)

    resumed = json.loads(output_path.read_text(encoding="utf-8"))["segments"]
    uninterrupted = json.loads((tmp_path / "uninterrupted.json").read_text(encoding="utf-8"))
    assert progress_was_saved
    assert [segment["start_seconds"] for segment in resumed] == [
        segment["start_seconds"] for segment in uninterrupted["segments"]
    ]
    assert len(resumed_model.calls) == len(uninterrupted_model.calls) - 2


def test_transcript_file_contents_rounds_the_duration() -> None:
    contents = transcript_file_contents(
        course_code="CS-OS",
        lecture_number=3,
        asr_model="small",
        audio_duration=12.34567,
        segments=[TranscriptSegment(0.0, 1.0, "hello")],
    )

    assert contents["audio_duration_seconds"] == 12.346
    assert contents["segments"] == [{"start_seconds": 0.0, "end_seconds": 1.0, "text": "hello"}]
