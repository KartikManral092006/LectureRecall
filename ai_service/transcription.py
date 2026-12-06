import json
import wave
from collections.abc import Callable, Iterator
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

import numpy as np
from faster_whisper import WhisperModel

SAMPLE_RATE = 16_000
SAMPLE_WIDTH_BYTES = 2
WINDOW_SECONDS = 600.0
BOUNDARY_MARGIN_SECONDS = 30.0
MAX_PROMPT_TOKENS = 200
GLOSSARY_PROMPT_PREFIX = "Glossary: "
TRANSCRIPT_FORMAT_VERSION = 1


class StopRequestedError(Exception):
    pass


@dataclass(frozen=True)
class TranscriptSegment:
    start_seconds: float
    end_seconds: float
    text: str


@dataclass(frozen=True)
class TranscribedWindow:
    start_seconds: float
    segments: tuple[TranscriptSegment, ...]
    next_start_seconds: float
    is_last: bool
    language: str | None


def never_stop() -> bool:
    return False


def extract_audio_arguments(video_path: Path, audio_path: Path) -> list[str]:
    return [
        "ffmpeg",
        "-nostdin",
        "-hide_banner",
        "-loglevel",
        "error",
        "-y",
        "-i",
        str(video_path),
        "-vn",
        "-ac",
        "1",
        "-ar",
        str(SAMPLE_RATE),
        "-c:a",
        "pcm_s16le",
        "-f",
        "wav",
        str(audio_path),
    ]


def check_audio_format(audio: wave.Wave_read) -> None:
    is_expected_format = (
        audio.getnchannels() == 1
        and audio.getframerate() == SAMPLE_RATE
        and audio.getsampwidth() == SAMPLE_WIDTH_BYTES
    )
    if not is_expected_format:
        raise ValueError(
            "Audio must be 16 kHz mono 16-bit WAV. Create it with extract_audio_arguments."
        )


def audio_duration_seconds(audio_path: Path) -> float:
    with wave.open(str(audio_path), "rb") as audio:
        check_audio_format(audio)
        return audio.getnframes() / SAMPLE_RATE


def read_audio_window(
    audio_path: Path, start_seconds: float, duration_seconds: float
) -> np.ndarray:
    with wave.open(str(audio_path), "rb") as audio:
        check_audio_format(audio)
        start_frame = min(round(start_seconds * SAMPLE_RATE), audio.getnframes())
        audio.setpos(start_frame)
        frames = audio.readframes(round(duration_seconds * SAMPLE_RATE))
    samples = np.frombuffer(frames, dtype=np.int16)
    return samples.astype(np.float32) / 32768.0


def read_glossary_terms(glossary_path: Path) -> list[str]:
    if not glossary_path.is_file():
        return []
    lines = glossary_path.read_text(encoding="utf-8").splitlines()
    return [line.strip() for line in lines if line.strip()]


def glossary_prompt(terms: list[str]) -> str:
    return GLOSSARY_PROMPT_PREFIX + ", ".join(terms) + "."


def choose_prompt_terms(
    terms: list[str], count_tokens: Callable[[str], int], max_tokens: int = MAX_PROMPT_TOKENS
) -> list[str]:
    chosen: list[str] = []
    for term in terms:
        if count_tokens(glossary_prompt([*chosen, term])) > max_tokens:
            break
        chosen.append(term)
    return chosen


def whisper_token_counter(model: WhisperModel) -> Callable[[str], int]:
    def count_tokens(text: str) -> int:
        encoding = model.hf_tokenizer.encode(" " + text.strip(), add_special_tokens=False)
        return len(encoding.ids)

    return count_tokens


def load_whisper_model(
    model_name: str,
    device: str = "auto",
    compute_type: str = "auto",
    download_root: str | None = None,
) -> WhisperModel:
    return WhisperModel(
        model_name, device=device, compute_type=compute_type, download_root=download_root
    )


def transcribe_samples(
    model: WhisperModel,
    samples: np.ndarray,
    initial_prompt: str | None,
    should_stop: Callable[[], bool],
) -> tuple[list[TranscriptSegment], str | None]:
    raw_segments, info = model.transcribe(samples, initial_prompt=initial_prompt, vad_filter=True)
    segments = []
    for raw_segment in raw_segments:
        if should_stop():
            raise StopRequestedError("Stop requested during transcription.")
        text = raw_segment.text.strip()
        if text:
            segments.append(TranscriptSegment(raw_segment.start, raw_segment.end, text))
    return segments, info.language


def to_lecture_time(
    segment: TranscriptSegment, window_start: float, audio_duration: float
) -> TranscriptSegment:
    start = round(min(window_start + segment.start_seconds, audio_duration), 3)
    end = round(min(window_start + segment.end_seconds, audio_duration), 3)
    return TranscriptSegment(start, max(start, end), segment.text)


def segments_ending_by(
    segments: list[TranscriptSegment], limit_seconds: float
) -> list[TranscriptSegment]:
    complete = []
    for segment in segments:
        if segment.end_seconds > limit_seconds:
            break
        complete.append(segment)
    return complete


def finish_window(
    relative_segments: list[TranscriptSegment],
    window_start: float,
    audio_duration: float,
    language: str | None,
    window_seconds: float,
    margin_seconds: float,
) -> TranscribedWindow:
    segments = [
        to_lecture_time(segment, window_start, audio_duration) for segment in relative_segments
    ]
    window_end = window_start + window_seconds
    if window_end >= audio_duration:
        return TranscribedWindow(window_start, tuple(segments), audio_duration, True, language)
    keep_until = window_end - margin_seconds
    kept = segments_ending_by(segments, keep_until)
    last_kept_end = kept[-1].end_seconds if kept else window_start
    next_start = last_kept_end if last_kept_end > window_start else keep_until
    return TranscribedWindow(window_start, tuple(kept), next_start, False, language)


def iter_transcribed_windows(
    model: WhisperModel,
    audio_path: Path,
    initial_prompt: str | None,
    *,
    start_seconds: float = 0.0,
    should_stop: Callable[[], bool] = never_stop,
    window_seconds: float = WINDOW_SECONDS,
    margin_seconds: float = BOUNDARY_MARGIN_SECONDS,
) -> Iterator[TranscribedWindow]:
    audio_duration = audio_duration_seconds(audio_path)
    if start_seconds >= audio_duration:
        yield TranscribedWindow(start_seconds, (), audio_duration, True, None)
        return
    window_start = start_seconds
    while True:
        samples = read_audio_window(audio_path, window_start, window_seconds)
        relative_segments, language = transcribe_samples(
            model, samples, initial_prompt, should_stop
        )
        window = finish_window(
            relative_segments,
            window_start,
            audio_duration,
            language,
            window_seconds,
            margin_seconds,
        )
        yield window
        if window.is_last:
            return
        window_start = window.next_start_seconds


def transcript_file_contents(
    *,
    course_code: str,
    lecture_number: int,
    asr_model: str,
    audio_duration: float,
    segments: list[TranscriptSegment],
) -> dict[str, Any]:
    return {
        "format_version": TRANSCRIPT_FORMAT_VERSION,
        "course_code": course_code,
        "lecture_number": lecture_number,
        "asr_model": asr_model,
        "audio_duration_seconds": round(audio_duration, 3),
        "segments": [asdict(segment) for segment in segments],
    }


def write_json_atomically(path: Path, contents: dict[str, Any]) -> None:
    partial_path = path.with_name(path.name + ".partial")
    partial_path.write_text(json.dumps(contents, ensure_ascii=False, indent=1), encoding="utf-8")
    partial_path.replace(path)


def read_file_progress(
    progress_path: Path, asr_model: str
) -> tuple[list[TranscriptSegment], float]:
    if not progress_path.is_file():
        return [], 0.0
    progress = json.loads(progress_path.read_text(encoding="utf-8"))
    if progress.get("asr_model") != asr_model:
        return [], 0.0
    segments = [TranscriptSegment(**segment) for segment in progress["segments"]]
    return segments, float(progress["next_start_seconds"])


def save_file_progress(
    progress_path: Path,
    asr_model: str,
    next_start_seconds: float,
    segments: list[TranscriptSegment],
) -> None:
    progress = {
        "asr_model": asr_model,
        "next_start_seconds": next_start_seconds,
        "segments": [asdict(segment) for segment in segments],
    }
    write_json_atomically(progress_path, progress)


def transcribe_to_file(
    model: WhisperModel,
    audio_path: Path,
    output_path: Path,
    *,
    course_code: str,
    lecture_number: int,
    asr_model: str,
    initial_prompt: str | None,
    window_seconds: float = WINDOW_SECONDS,
) -> None:
    progress_path = output_path.with_name(output_path.name + ".progress")
    segments, start_seconds = read_file_progress(progress_path, asr_model)
    windows = iter_transcribed_windows(
        model,
        audio_path,
        initial_prompt,
        start_seconds=start_seconds,
        window_seconds=window_seconds,
    )
    for window in windows:
        segments.extend(window.segments)
        if not window.is_last:
            save_file_progress(progress_path, asr_model, window.next_start_seconds, segments)
    contents = transcript_file_contents(
        course_code=course_code,
        lecture_number=lecture_number,
        asr_model=asr_model,
        audio_duration=audio_duration_seconds(audio_path),
        segments=segments,
    )
    write_json_atomically(output_path, contents)
    progress_path.unlink(missing_ok=True)
