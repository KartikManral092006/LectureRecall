import threading
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

import psycopg
from faster_whisper import WhisperModel

from ai_service.chunking import DEFAULT_CHUNK_CONFIG, ChunkConfig
from ai_service.embeddings import EmbeddingModel
from ai_service.llm import LLMClient
from ai_service.settings import WorkerSettings
from ai_service.transcription import WINDOW_SECONDS, StopRequestedError

GLOSSARY_FOLDER = Path(__file__).resolve().parent.parent / "data" / "glossary"
SECONDS_BETWEEN_LLM_CALLS = 20.0


def leave_processing_queue_alone() -> None:
    return None


@dataclass(frozen=True)
class JobContext:
    connection: psycopg.Connection
    settings: WorkerSettings
    stop_requested: threading.Event
    load_speech_model: Callable[[str], WhisperModel]
    load_embedding_model: Callable[[str], EmbeddingModel]
    run_program: Callable[[list[str]], None]
    glossary_folder: Path = GLOSSARY_FOLDER
    transcription_window_seconds: float = WINDOW_SECONDS
    chunk_config: ChunkConfig = DEFAULT_CHUNK_CONFIG
    llm: LLMClient | None = None
    seconds_between_llm_calls: float = SECONDS_BETWEEN_LLM_CALLS
    clear_processing_queue: Callable[[], None] = leave_processing_queue_alone


def require_llm(context: JobContext) -> LLMClient:
    if context.llm is None:
        raise ValueError("This worker was started without LLM_API_KEY.")
    return context.llm


def pause_between_llm_calls(context: JobContext) -> None:
    if context.stop_requested.wait(context.seconds_between_llm_calls):
        raise StopRequestedError("The worker is stopping.")
