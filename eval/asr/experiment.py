import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from faster_whisper import WhisperModel

from ai_service.transcription import (
    TranscriptSegment,
    audio_duration_seconds,
    choose_prompt_terms,
    glossary_prompt,
    iter_transcribed_windows,
    never_stop,
    read_audio_window,
    transcribe_samples,
    whisper_token_counter,
)
from eval.asr.clips import Clip, EvaluationDataError
from eval.asr.metrics import TermCount, WordErrorCounts, compare_words, count_terms
from eval.asr.normalization import normalize_after_script, normalize_before_script

WARM_UP_SECONDS = 30.0


@dataclass(frozen=True)
class AsrConfig:
    model_name: str
    use_glossary: bool

    @property
    def label(self) -> str:
        glossary = "glossary prompt" if self.use_glossary else "no prompt"
        return f"{self.model_name}, {glossary}"

    @property
    def slug(self) -> str:
        glossary = "glossary" if self.use_glossary else "no-prompt"
        return f"{self.model_name}-{glossary}"


@dataclass(frozen=True)
class PreparedClip:
    clip: Clip
    wav_path: Path
    audio_seconds: float
    reference_before: str
    reference_after: str


@dataclass(frozen=True)
class Transcription:
    segments: tuple[TranscriptSegment, ...]
    language: str | None
    processing_seconds: float


@dataclass(frozen=True)
class ClipResult:
    clip_id: str
    audio_seconds: float
    processing_seconds: float
    language: str | None
    segments: tuple[TranscriptSegment, ...]
    hypothesis_text: str
    hypothesis_before: str
    hypothesis_after: str
    wer_before: WordErrorCounts
    wer_after: WordErrorCounts
    terms: dict[str, TermCount]


@dataclass(frozen=True)
class ConfigResult:
    config: AsrConfig
    device: str
    compute_type: str
    model_load_seconds: float
    prompt_terms: tuple[str, ...]
    clips: tuple[ClipResult, ...]


def configurations(model_names: list[str]) -> list[AsrConfig]:
    return [
        AsrConfig(model_name, use_glossary)
        for model_name in model_names
        for use_glossary in (False, True)
    ]


def prepare_clip(
    clip: Clip, wav_path: Path, convert_audio: Callable[[Path, Path], None]
) -> PreparedClip:
    convert_audio(clip.audio_path, wav_path)
    reference_before = normalize_before_script(clip.reference_text)
    reference_after = normalize_after_script(clip.reference_text)
    if not reference_before or not reference_after:
        raise EvaluationDataError(f"the reference of {clip.clip_id} has no words")
    return PreparedClip(
        clip, wav_path, audio_duration_seconds(wav_path), reference_before, reference_after
    )


def normalize_terms(terms: list[str]) -> dict[str, str]:
    normalized: dict[str, str] = {}
    seen: set[str] = set()
    for term in terms:
        normalized_term = normalize_after_script(term)
        if normalized_term and normalized_term not in seen:
            seen.add(normalized_term)
            normalized[term] = normalized_term
    return normalized


def warm_up(model: WhisperModel, wav_path: Path) -> None:
    samples = read_audio_window(wav_path, 0.0, WARM_UP_SECONDS)
    transcribe_samples(model, samples, None, never_stop)


def transcribe_clip(
    model: WhisperModel, prepared: PreparedClip, prompt: str | None
) -> Transcription:
    started = time.perf_counter()
    windows = list(iter_transcribed_windows(model, prepared.wav_path, prompt))
    processing_seconds = time.perf_counter() - started
    segments = tuple(segment for window in windows for segment in window.segments)
    return Transcription(segments, windows[0].language, processing_seconds)


def score_clip(
    prepared: PreparedClip, transcription: Transcription, normalized_terms: dict[str, str]
) -> ClipResult:
    hypothesis_text = " ".join(segment.text for segment in transcription.segments)
    hypothesis_before = normalize_before_script(hypothesis_text)
    hypothesis_after = normalize_after_script(hypothesis_text)
    comparison_after = compare_words(prepared.reference_after, hypothesis_after)
    return ClipResult(
        clip_id=prepared.clip.clip_id,
        audio_seconds=prepared.audio_seconds,
        processing_seconds=transcription.processing_seconds,
        language=transcription.language,
        segments=transcription.segments,
        hypothesis_text=hypothesis_text,
        hypothesis_before=hypothesis_before,
        hypothesis_after=hypothesis_after,
        wer_before=compare_words(prepared.reference_before, hypothesis_before).counts,
        wer_after=comparison_after.counts,
        terms=count_terms(comparison_after, normalized_terms),
    )


def run_model(
    model_name: str,
    load_model: Callable[[str], WhisperModel],
    prepared_clips: list[PreparedClip],
    glossary_terms: list[str],
    report_progress: Callable[[str], None],
) -> list[ConfigResult]:
    started = time.perf_counter()
    model = load_model(model_name)
    model_load_seconds = time.perf_counter() - started
    warm_up(model, prepared_clips[0].wav_path)
    prompt_terms = tuple(choose_prompt_terms(glossary_terms, whisper_token_counter(model)))
    normalized_terms = normalize_terms(glossary_terms)
    results = []
    for config in configurations([model_name]):
        prompt = (
            glossary_prompt(list(prompt_terms)) if config.use_glossary and prompt_terms else None
        )
        clip_results = []
        for prepared in prepared_clips:
            report_progress(f"{config.label}: {prepared.clip.clip_id}")
            transcription = transcribe_clip(model, prepared, prompt)
            clip_results.append(score_clip(prepared, transcription, normalized_terms))
        results.append(
            ConfigResult(
                config=config,
                device=str(model.model.device),
                compute_type=str(model.model.compute_type),
                model_load_seconds=model_load_seconds,
                prompt_terms=prompt_terms if config.use_glossary else (),
                clips=tuple(clip_results),
            )
        )
    return results
