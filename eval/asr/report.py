import json
from dataclasses import asdict, dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

from eval.asr.experiment import ClipResult, ConfigResult, PreparedClip
from eval.asr.metrics import (
    TermCount,
    WordErrorCounts,
    add_counts,
    add_term_counts,
    real_time_factor,
    term_error_rate,
)
from eval.asr.normalization import AFTER_DESCRIPTION, BEFORE_DESCRIPTION

FOLDER_TIME_FORMAT = "%Y-%m-%dT%H-%M-%SZ"
TERM_ERROR_DESCRIPTION = (
    "Share of glossary-term occurrences in the references whose words were not all matched "
    "in the word alignment, after script normalization."
)
TIMING_DESCRIPTION = (
    "Real-time factor = transcription seconds / audio seconds. Model loading and one "
    "30-second warm-up per model are not counted."
)


@dataclass(frozen=True)
class RunInfo:
    created_at: datetime
    command: str
    git: dict[str, Any]
    environment: dict[str, Any]
    clips_folder: str
    glossary_path: str
    glossary_terms: list[str]
    prepared_clips: list[PreparedClip]
    results: list[ConfigResult]


def counts_document(counts: WordErrorCounts) -> dict[str, Any]:
    return {
        "wer": round(counts.rate, 4),
        "substitutions": counts.substitutions,
        "deletions": counts.deletions,
        "insertions": counts.insertions,
        "reference_words": counts.reference_words,
    }


def rounded_rate(rate: float | None) -> float | None:
    return None if rate is None else round(rate, 4)


def terms_document(term_counts: dict[str, TermCount]) -> dict[str, Any]:
    present = {term: count for term, count in term_counts.items() if count.occurrences}
    return {
        "occurrences": sum(count.occurrences for count in present.values()),
        "correct": sum(count.correct for count in present.values()),
        "term_error_rate": rounded_rate(term_error_rate(present)),
        "per_term": {term: asdict(count) for term, count in present.items()},
    }


def total_processing_seconds(result: ConfigResult) -> float:
    return sum(clip.processing_seconds for clip in result.clips)


def total_audio_seconds(result: ConfigResult) -> float:
    return sum(clip.audio_seconds for clip in result.clips)


def config_real_time_factor(result: ConfigResult) -> float:
    return real_time_factor(total_processing_seconds(result), total_audio_seconds(result))


def config_term_counts(result: ConfigResult) -> dict[str, TermCount]:
    return add_term_counts(clip.terms for clip in result.clips)


def clip_document(clip: ClipResult) -> dict[str, Any]:
    term_counts = terms_document(clip.terms)
    return {
        "id": clip.clip_id,
        "audio_seconds": round(clip.audio_seconds, 3),
        "processing_seconds": round(clip.processing_seconds, 3),
        "detected_language": clip.language,
        "wer_before_script_normalization": counts_document(clip.wer_before),
        "wer_after_script_normalization": counts_document(clip.wer_after),
        "term_occurrences": term_counts["occurrences"],
        "terms_correct": term_counts["correct"],
    }


def config_document(result: ConfigResult) -> dict[str, Any]:
    return {
        "label": result.config.label,
        "model": result.config.model_name,
        "glossary_prompt": result.config.use_glossary,
        "prompt_terms": list(result.prompt_terms),
        "device": result.device,
        "compute_type": result.compute_type,
        "model_load_seconds": round(result.model_load_seconds, 3),
        "processing_seconds": round(total_processing_seconds(result), 3),
        "audio_seconds": round(total_audio_seconds(result), 3),
        "real_time_factor": round(config_real_time_factor(result), 4),
        "wer_before_script_normalization": counts_document(
            add_counts(clip.wer_before for clip in result.clips)
        ),
        "wer_after_script_normalization": counts_document(
            add_counts(clip.wer_after for clip in result.clips)
        ),
        "terms": terms_document(config_term_counts(result)),
        "clips": [clip_document(clip) for clip in result.clips],
    }


def results_document(run: RunInfo) -> dict[str, Any]:
    return {
        "area": "asr",
        "created_at": run.created_at.isoformat(),
        "command": run.command,
        "git": run.git,
        "environment": run.environment,
        "data": {
            "clips_folder": run.clips_folder,
            "clip_count": len(run.prepared_clips),
            "audio_seconds": round(sum(clip.audio_seconds for clip in run.prepared_clips), 3),
            "clip_ids": [prepared.clip.clip_id for prepared in run.prepared_clips],
        },
        "glossary": {
            "path": run.glossary_path,
            "term_count": len(run.glossary_terms),
            "terms": run.glossary_terms,
        },
        "normalization": {"before": BEFORE_DESCRIPTION, "after": AFTER_DESCRIPTION},
        "term_error_rate": TERM_ERROR_DESCRIPTION,
        "timing": TIMING_DESCRIPTION,
        "configurations": [config_document(result) for result in run.results],
    }


def percent(rate: float | None) -> str:
    return "n/a" if rate is None else f"{rate * 100:.1f}%"


def term_cell(term_counts: dict[str, TermCount]) -> str:
    present = {term: count for term, count in term_counts.items() if count.occurrences}
    occurrences = sum(count.occurrences for count in present.values())
    missed = occurrences - sum(count.correct for count in present.values())
    return f"{percent(term_error_rate(present))} ({missed} of {occurrences} missed)"


def configuration_table(run: RunInfo) -> list[str]:
    lines = [
        "| model | glossary prompt | WER before | WER after | term error rate | RTF |"
        " transcription time | device |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for result in run.results:
        wer_before = add_counts(clip.wer_before for clip in result.clips).rate
        wer_after = add_counts(clip.wer_after for clip in result.clips).rate
        lines.append(
            f"| {result.config.model_name} | {'yes' if result.config.use_glossary else 'no'} "
            f"| {percent(wer_before)} | {percent(wer_after)} "
            f"| {term_cell(config_term_counts(result))} "
            f"| {config_real_time_factor(result):.2f} "
            f"| {total_processing_seconds(result):.0f} s "
            f"| {result.device} ({result.compute_type}) |"
        )
    return lines


def term_table(run: RunInfo) -> list[str]:
    per_config = [config_term_counts(result) for result in run.results]
    terms = [term for term, count in per_config[0].items() if count.occurrences]
    if not terms:
        return ["No glossary term appears in the references."]
    header = "| term | " + " | ".join(result.config.label for result in run.results) + " |"
    lines = [header, "|---|" + "---|" * len(run.results)]
    for term in terms:
        cells = [f"{counts[term].correct}/{counts[term].occurrences}" for counts in per_config]
        lines.append(f"| {term} | " + " | ".join(cells) + " |")
    return lines


def clip_table(run: RunInfo) -> list[str]:
    header = "| clip | seconds | " + " | ".join(result.config.label for result in run.results)
    lines = [header + " |", "|---|---|" + "---|" * len(run.results)]
    for position, prepared in enumerate(run.prepared_clips):
        cells = [percent(result.clips[position].wer_after.rate) for result in run.results]
        lines.append(
            f"| {prepared.clip.clip_id} | {prepared.audio_seconds:.0f} | "
            + " | ".join(cells)
            + " |"
        )
    return lines


def summary_markdown(run: RunInfo) -> str:
    audio_minutes = sum(clip.audio_seconds for clip in run.prepared_clips) / 60
    environment = run.environment
    lines = [
        f"# Transcription evaluation, {run.created_at.strftime('%Y-%m-%d %H:%M')} UTC",
        "",
        f"- Clips: {len(run.prepared_clips)} from `{run.clips_folder}`, "
        f"{audio_minutes:.1f} minutes of audio. Every configuration used the same clips.",
        f"- Glossary: `{run.glossary_path}`, {len(run.glossary_terms)} terms.",
        f"- Machine: {environment['platform']}, {environment['cpu_count']} CPUs; "
        f"faster-whisper {environment['faster_whisper']}.",
        f"- Command: `{run.command}`",
        f"- Code: commit {run.git.get('commit')}"
        + (" with uncommitted changes" if run.git.get("uncommitted_changes") else ""),
        "",
        "## Every configuration",
        "",
        *configuration_table(run),
        "",
        f"- WER before: {BEFORE_DESCRIPTION}",
        f"- WER after: {AFTER_DESCRIPTION}",
        f"- Term error rate: {TERM_ERROR_DESCRIPTION}",
        f"- RTF: {TIMING_DESCRIPTION} Below 1 is faster than real time.",
        "",
        "## Glossary terms (correct / occurrences, after script normalization)",
        "",
        *term_table(run),
        "",
        "## WER after script normalization, per clip",
        "",
        *clip_table(run),
        "",
        "Transcripts and references for each clip are in `traces/`, which is not committed.",
        "",
    ]
    return "\n".join(lines)


def trace_document(prepared: PreparedClip, clip: ClipResult) -> dict[str, Any]:
    return {
        "clip_id": clip.clip_id,
        "reference": prepared.clip.reference_text,
        "reference_before_script_normalization": prepared.reference_before,
        "reference_after_script_normalization": prepared.reference_after,
        "transcription": clip.hypothesis_text,
        "transcription_before_script_normalization": clip.hypothesis_before,
        "transcription_after_script_normalization": clip.hypothesis_after,
        "segments": [asdict(segment) for segment in clip.segments],
    }


def write_json(path: Path, document: dict[str, Any]) -> None:
    path.write_text(json.dumps(document, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def write_traces(run_folder: Path, run: RunInfo) -> None:
    for result in run.results:
        config_folder = run_folder / "traces" / result.config.slug
        config_folder.mkdir(parents=True)
        for prepared, clip in zip(run.prepared_clips, result.clips, strict=True):
            write_json(config_folder / f"{clip.clip_id}.json", trace_document(prepared, clip))


def write_run(output_root: Path, run: RunInfo) -> Path:
    run_folder = output_root / run.created_at.strftime(FOLDER_TIME_FORMAT)
    run_folder.mkdir(parents=True)
    write_json(run_folder / "results.json", results_document(run))
    (run_folder / "summary.md").write_text(summary_markdown(run), encoding="utf-8")
    write_traces(run_folder, run)
    return run_folder
