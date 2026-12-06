import os
from collections.abc import Mapping
from dataclasses import dataclass

PLACEHOLDER_PREFIX = "change-me"
MINIMUM_TOKEN_LENGTH = 32
LARGEST_INDEXABLE_DIMENSIONS = 2000
WORKER_JOB_KINDS = ("extract_audio", "transcribe", "chunk_and_embed")


class SettingsError(Exception):
    pass


@dataclass(frozen=True)
class EmbeddingSettings:
    model: str
    dimensions: int


@dataclass(frozen=True)
class WorkerSettings:
    database_url: str
    storage_root: str
    job_kinds: tuple[str, ...]
    asr_model: str | None
    embedding: EmbeddingSettings | None


@dataclass(frozen=True)
class ApiSettings:
    database_url: str
    storage_root: str
    internal_api_token: str
    embedding: EmbeddingSettings
    reranker_model: str


def read_required_setting(environment: Mapping[str, str], name: str) -> str:
    value = environment.get(name, "").strip()
    if not value or value.startswith(PLACEHOLDER_PREFIX):
        raise SettingsError(f"{name} is not set. Copy .env.example to .env and fill it in.")
    return value


def read_internal_api_token(environment: Mapping[str, str]) -> str:
    token = read_required_setting(environment, "INTERNAL_API_TOKEN")
    if len(token) < MINIMUM_TOKEN_LENGTH:
        raise SettingsError(
            f"INTERNAL_API_TOKEN must be at least {MINIMUM_TOKEN_LENGTH} characters. "
            "Generate one with: openssl rand -hex 32"
        )
    return token


def read_worker_job_kinds(environment: Mapping[str, str]) -> tuple[str, ...]:
    raw_value = environment.get("WORKER_JOB_KINDS", "").strip()
    if not raw_value:
        return WORKER_JOB_KINDS
    kinds = tuple(kind.strip() for kind in raw_value.split(",") if kind.strip())
    unknown_kinds = [kind for kind in kinds if kind not in WORKER_JOB_KINDS]
    if unknown_kinds or not kinds:
        raise SettingsError(
            f"WORKER_JOB_KINDS must list some of: {', '.join(WORKER_JOB_KINDS)}. Got: {raw_value}"
        )
    return kinds


def read_asr_model(environment: Mapping[str, str], job_kinds: tuple[str, ...]) -> str | None:
    if "transcribe" not in job_kinds:
        return None
    try:
        return read_required_setting(environment, "ASR_MODEL")
    except SettingsError as error:
        raise SettingsError(
            f"{error} It names the faster-whisper model, for example small. To transcribe "
            "somewhere else instead, set WORKER_JOB_KINDS=extract_audio,chunk_and_embed."
        ) from error


def read_embedding_dimensions(environment: Mapping[str, str]) -> int:
    raw_value = read_required_setting(environment, "EMBEDDING_DIMENSIONS")
    is_whole_number = raw_value.isascii() and raw_value.isdigit()
    if not is_whole_number or not 1 <= int(raw_value) <= LARGEST_INDEXABLE_DIMENSIONS:
        raise SettingsError(
            f"EMBEDDING_DIMENSIONS must be a whole number from 1 to "
            f"{LARGEST_INDEXABLE_DIMENSIONS}. Got: {raw_value}"
        )
    return int(raw_value)


def read_embedding_settings(environment: Mapping[str, str]) -> EmbeddingSettings:
    return EmbeddingSettings(
        model=read_required_setting(environment, "EMBEDDING_MODEL"),
        dimensions=read_embedding_dimensions(environment),
    )


def read_worker_embedding_settings(
    environment: Mapping[str, str], job_kinds: tuple[str, ...]
) -> EmbeddingSettings | None:
    if "chunk_and_embed" not in job_kinds:
        return None
    return read_embedding_settings(environment)


def load_worker_settings(environment: Mapping[str, str] = os.environ) -> WorkerSettings:
    job_kinds = read_worker_job_kinds(environment)
    return WorkerSettings(
        database_url=read_required_setting(environment, "DATABASE_URL"),
        storage_root=read_required_setting(environment, "STORAGE_ROOT"),
        job_kinds=job_kinds,
        asr_model=read_asr_model(environment, job_kinds),
        embedding=read_worker_embedding_settings(environment, job_kinds),
    )


def load_api_settings(environment: Mapping[str, str] = os.environ) -> ApiSettings:
    return ApiSettings(
        database_url=read_required_setting(environment, "DATABASE_URL"),
        storage_root=read_required_setting(environment, "STORAGE_ROOT"),
        internal_api_token=read_internal_api_token(environment),
        embedding=read_embedding_settings(environment),
        reranker_model=read_required_setting(environment, "RERANKER_MODEL"),
    )
