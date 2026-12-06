from dataclasses import dataclass
from pathlib import Path

AUDIO_EXTENSIONS = (".wav", ".mp3", ".m4a", ".flac", ".ogg", ".mp4")
REFERENCE_EXTENSION = ".txt"


class EvaluationDataError(ValueError):
    pass


@dataclass(frozen=True)
class Clip:
    clip_id: str
    audio_path: Path
    reference_text: str


def list_audio_files(folder: Path) -> list[Path]:
    return sorted(
        path
        for path in folder.iterdir()
        if path.is_file() and path.suffix.lower() in AUDIO_EXTENSIONS
    )


def duplicate_audio_problems(audio_paths: list[Path]) -> list[str]:
    names_by_clip: dict[str, list[str]] = {}
    for path in audio_paths:
        names_by_clip.setdefault(path.stem, []).append(path.name)
    return [
        f"{' and '.join(names)} are two audio files for one clip"
        for names in names_by_clip.values()
        if len(names) > 1
    ]


def find_reference_files(folder: Path) -> dict[str, Path]:
    return {
        path.stem: path
        for path in folder.iterdir()
        if path.is_file() and path.suffix.lower() == REFERENCE_EXTENSION
    }


def pairing_problems(audio_files: dict[str, Path], reference_files: dict[str, Path]) -> list[str]:
    problems = [
        f"{audio_files[clip_id].name} has no {clip_id}{REFERENCE_EXTENSION}"
        for clip_id in sorted(audio_files.keys() - reference_files.keys())
    ]
    problems += [
        f"{reference_files[clip_id].name} has no audio file"
        for clip_id in sorted(reference_files.keys() - audio_files.keys())
    ]
    return problems


def read_reference(path: Path) -> str:
    text = path.read_text(encoding="utf-8").strip()
    if not text:
        raise EvaluationDataError(f"{path.name} is empty")
    return text


def load_clips(folder: Path) -> list[Clip]:
    if not folder.is_dir():
        raise EvaluationDataError(f"{folder} is not a folder")
    audio_paths = list_audio_files(folder)
    audio_files = {path.stem: path for path in audio_paths}
    reference_files = find_reference_files(folder)
    problems = duplicate_audio_problems(audio_paths) + pairing_problems(
        audio_files, reference_files
    )
    if problems:
        raise EvaluationDataError("; ".join(problems))
    if not audio_files:
        raise EvaluationDataError(f"{folder} has no clips")
    return [
        Clip(clip_id, audio_files[clip_id], read_reference(reference_files[clip_id]))
        for clip_id in sorted(audio_files)
    ]
