import threading
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

import psycopg
from faster_whisper import WhisperModel

from ai_service.settings import WorkerSettings
from ai_service.transcription import WINDOW_SECONDS

GLOSSARY_FOLDER = Path(__file__).resolve().parent.parent / "data" / "glossary"


@dataclass(frozen=True)
class JobContext:
    connection: psycopg.Connection
    settings: WorkerSettings
    stop_requested: threading.Event
    load_speech_model: Callable[[str], WhisperModel]
    run_program: Callable[[list[str]], None]
    glossary_folder: Path = GLOSSARY_FOLDER
    transcription_window_seconds: float = WINDOW_SECONDS
