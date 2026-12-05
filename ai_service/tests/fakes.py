import threading
import wave
from dataclasses import dataclass
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import psycopg

from ai_service.job_context import JobContext
from ai_service.settings import WorkerSettings
from ai_service.transcription import SAMPLE_RATE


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
        job_kinds=("extract_audio", "transcribe"),
        asr_model=asr_model,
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
) -> JobContext:
    speech_model = model or FakeWhisperModel()
    return JobContext(
        connection=connection,
        settings=fake_worker_settings(storage_root, database_url),
        stop_requested=stop_event or threading.Event(),
        load_speech_model=lambda model_name: speech_model,
        run_program=run_program or (lambda arguments: None),
        glossary_folder=glossary_folder or storage_root / "no-glossary",
        transcription_window_seconds=window_seconds,
    )
