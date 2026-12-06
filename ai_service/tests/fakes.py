import math
import threading
import wave
import zlib
from dataclasses import dataclass
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import psycopg

from ai_service.chunk_store import bump_course_index_version, replace_chunks
from ai_service.chunking import DEFAULT_CHUNK_CONFIG, Chunk
from ai_service.embeddings import EmbeddingModel, Vector
from ai_service.job_context import JobContext
from ai_service.llm import LLMResponse
from ai_service.reranking import Reranker
from ai_service.romanize import romanize
from ai_service.search_text import keyword_tokens
from ai_service.settings import EmbeddingSettings, WorkerSettings
from ai_service.transcription import SAMPLE_RATE

FAKE_EMBEDDING_DIMENSIONS = 768


@dataclass(frozen=True)
class FakeRawSegment:
    start: float
    end: float
    text: str


class FakeTokenizer:
    def encode(self, text: str, add_special_tokens: bool = True) -> SimpleNamespace:
        return SimpleNamespace(ids=text.split())


class FakeWhisperModel:
    def __init__(
        self,
        segment_every_seconds: float = 20.0,
        segment_length_seconds: float = 15.0,
        stop_event: threading.Event | None = None,
        stop_on_call: int | None = None,
        fail_on_call: int | None = None,
    ) -> None:
        self.segment_every_seconds = segment_every_seconds
        self.segment_length_seconds = segment_length_seconds
        self.stop_event = stop_event
        self.stop_on_call = stop_on_call
        self.fail_on_call = fail_on_call
        self.calls: list[dict[str, object]] = []
        self.hf_tokenizer = FakeTokenizer()

    def transcribe(
        self, audio: np.ndarray, initial_prompt: str | None = None, vad_filter: bool = False
    ) -> tuple[object, SimpleNamespace]:
        duration = len(audio) / SAMPLE_RATE
        self.calls.append({"duration": duration, "initial_prompt": initial_prompt})
        call_number = len(self.calls)
        if call_number == self.fail_on_call:
            raise RuntimeError("the speech model crashed")
        if call_number == self.stop_on_call and self.stop_event is not None:
            self.stop_event.set()
        starts = np.arange(0.0, duration, self.segment_every_seconds)
        segments = (
            FakeRawSegment(
                float(start),
                float(min(start + self.segment_length_seconds, duration)),
                f" call {call_number} at {start:g} ",
            )
            for start in starts
        )
        return segments, SimpleNamespace(language="en", duration=duration)


class FakeEmbedder:
    def __init__(self, dimensions: int = FAKE_EMBEDDING_DIMENSIONS) -> None:
        self.dimensions = dimensions
        self.encoded_texts: list[str] = []

    def vector(self, text: str) -> Vector:
        counts = [0.0] * self.dimensions
        for word in keyword_tokens(text):
            counts[zlib.crc32(word.encode()) % self.dimensions] += 1.0
        length = math.sqrt(sum(count * count for count in counts)) or 1.0
        return [count / length for count in counts]

    def encode(self, texts: list[str]) -> list[Vector]:
        self.encoded_texts.extend(texts)
        return [self.vector(text) for text in texts]

    def model(self, name: str = "fake-embedder") -> EmbeddingModel:
        return EmbeddingModel(name, self.dimensions, self.encode, "query: ", "passage: ")


class FakeReranker:
    def __init__(self) -> None:
        self.calls: list[tuple[str, list[str]]] = []

    def score(self, question: str, texts: list[str]) -> list[float]:
        self.calls.append((question, texts))
        question_words = set(keyword_tokens(question))
        return [float(len(question_words & set(keyword_tokens(text)))) for text in texts]

    def reranker(self, name: str = "fake-reranker") -> Reranker:
        return Reranker(name, self.score)


@dataclass(frozen=True)
class RecordedPrompt:
    system_prompt: str
    user_prompt: str
    max_output_tokens: int


class FakeLLMClient:
    def __init__(
        self,
        replies: list[str | Exception] | None = None,
        model: str = "fake-llm",
        input_tokens: int = 1000,
        output_tokens: int = 100,
    ) -> None:
        self.replies = list(replies or [])
        self.model = model
        self.input_tokens = input_tokens
        self.output_tokens = output_tokens
        self.prompts: list[RecordedPrompt] = []

    def complete(self, system_prompt: str, user_prompt: str, max_output_tokens: int) -> LLMResponse:
        self.prompts.append(RecordedPrompt(system_prompt, user_prompt, max_output_tokens))
        if not self.replies:
            raise AssertionError("FakeLLMClient was called more often than replies were scripted.")
        reply = self.replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return LLMResponse(reply, self.input_tokens, self.output_tokens, self.model)


def write_silent_wav(path: Path, duration_seconds: float) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as audio:
        audio.setnchannels(1)
        audio.setsampwidth(2)
        audio.setframerate(SAMPLE_RATE)
        audio.writeframes(b"\x00\x00" * round(duration_seconds * SAMPLE_RATE))


def create_course(connection: psycopg.Connection, code: str = "CS-OS") -> int:
    return connection.execute(
        "INSERT INTO courses (code, title) VALUES (%s, %s) RETURNING id",
        [code, "Operating Systems"],
    ).fetchone()[0]


def create_user(connection: psycopg.Connection, email: str = "student@example.com") -> int:
    return connection.execute(
        "INSERT INTO users (name, email) VALUES (%s, %s) RETURNING id", ["Student", email]
    ).fetchone()[0]


def create_lecture(
    connection: psycopg.Connection,
    course_id: int,
    number: int = 1,
    duration_seconds: float = 150.0,
    audio_path: str | None = None,
) -> int:
    folder = f"courses/CS-OS/lecture-{number:03d}"
    return connection.execute(
        """INSERT INTO lectures (course_id, number, title, video_path, audio_path,
                                 duration_seconds)
           VALUES (%s, %s, %s, %s, %s, %s) RETURNING id""",
        [
            course_id,
            number,
            f"Lecture {number}",
            f"{folder}/video.mp4",
            audio_path,
            duration_seconds,
        ],
    ).fetchone()[0]


def save_lecture_chunks(
    connection: psycopg.Connection,
    lecture_id: int,
    texts: list[str],
    embedder: FakeEmbedder,
    embedding_model: str = "fake",
) -> None:
    chunks = [
        Chunk(index, index * 40.0, index * 40.0 + 45.0, text, romanize(text))
        for index, text in enumerate(texts)
    ]
    vectors = embedder.encode(["passage: " + text for text in texts])
    replace_chunks(
        connection, lecture_id, DEFAULT_CHUNK_CONFIG.name, chunks, vectors, embedding_model
    )
    bump_course_index_version(connection, lecture_id)


def create_job(
    connection: psycopg.Connection,
    lecture_id: int,
    kind: str = "transcribe",
    run_after_seconds_from_now: float = 0.0,
) -> int:
    return connection.execute(
        """INSERT INTO jobs (kind, lecture_id, run_after)
           VALUES (%s, %s, now() + make_interval(secs => %s)) RETURNING id""",
        [kind, lecture_id, run_after_seconds_from_now],
    ).fetchone()[0]


def job_row(connection: psycopg.Connection, job_id: int) -> dict[str, object]:
    row = connection.execute(
        """SELECT status, attempts, last_error, progress,
                  extract(epoch FROM run_after - now()) AS seconds_until_run
             FROM jobs WHERE id = %s""",
        [job_id],
    ).fetchone()
    status, attempts, last_error, progress, seconds_until_run = row
    return {
        "status": status,
        "attempts": attempts,
        "last_error": last_error,
        "progress": progress,
        "seconds_until_run": float(seconds_until_run),
    }


def queued_job_kinds(connection: psycopg.Connection, lecture_id: int) -> list[str]:
    rows = connection.execute(
        "SELECT kind FROM jobs WHERE lecture_id = %s AND status = 'queued' ORDER BY id",
        [lecture_id],
    ).fetchall()
    return [row[0] for row in rows]


def lecture_status(connection: psycopg.Connection, lecture_id: int) -> tuple[str, str | None]:
    return connection.execute(
        "SELECT status, asr_model FROM lectures WHERE id = %s", [lecture_id]
    ).fetchone()


def saved_segments(
    connection: psycopg.Connection, lecture_id: int, asr_model: str
) -> list[tuple[int, float, float, str]]:
    return connection.execute(
        """SELECT segment_index, start_seconds, end_seconds, text FROM transcript_segments
            WHERE lecture_id = %s AND asr_model = %s ORDER BY segment_index""",
        [lecture_id, asr_model],
    ).fetchall()


def fake_worker_settings(
    storage_root: Path, database_url: str = "postgresql://unused", asr_model: str = "fake-small"
) -> WorkerSettings:
    return WorkerSettings(
        database_url=database_url,
        storage_root=str(storage_root),
        job_kinds=("extract_audio", "transcribe", "chunk_and_embed"),
        asr_model=asr_model,
        embedding=EmbeddingSettings(model="fake-embedder", dimensions=FAKE_EMBEDDING_DIMENSIONS),
    )


def make_context(
    connection: psycopg.Connection,
    storage_root: Path,
    model: FakeWhisperModel | None = None,
    *,
    stop_event: threading.Event | None = None,
    run_program: object = None,
    glossary_folder: Path | None = None,
    database_url: str = "postgresql://unused",
    window_seconds: float = 60.0,
    embedder: FakeEmbedder | None = None,
    llm: FakeLLMClient | None = None,
) -> JobContext:
    speech_model = model or FakeWhisperModel()
    embedding_model = (embedder or FakeEmbedder()).model()
    return JobContext(
        connection=connection,
        settings=fake_worker_settings(storage_root, database_url),
        stop_requested=stop_event or threading.Event(),
        load_speech_model=lambda model_name: speech_model,
        load_embedding_model=lambda model_name: embedding_model,
        run_program=run_program or (lambda arguments: None),
        glossary_folder=glossary_folder or storage_root / "no-glossary",
        transcription_window_seconds=window_seconds,
        llm=llm,
        seconds_between_llm_calls=0.0,
    )
