import ipaddress
import os
import urllib.parse
from collections.abc import Mapping
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation

PLACEHOLDER_PREFIX = "change-me"
MINIMUM_TOKEN_LENGTH = 32
LARGEST_INDEXABLE_DIMENSIONS = 2000
PIPELINE_JOB_KINDS = ("extract_audio", "transcribe", "chunk_and_embed")
GENERATION_JOB_KINDS = ("generate_notes", "generate_quiz")
WORKER_JOB_KINDS = PIPELINE_JOB_KINDS + GENERATION_JOB_KINDS


class SettingsError(Exception):
    pass


@dataclass(frozen=True)
class EmbeddingSettings:
    model: str
    dimensions: int


@dataclass(frozen=True)
class LLMSettings:
    api_key: str = field(repr=False)
    model: str
    input_price_per_million_tokens: Decimal
    output_price_per_million_tokens: Decimal


@dataclass(frozen=True)
class WorkerSettings:
    database_url: str
    storage_root: str
    job_kinds: tuple[str, ...]
    asr_model: str | None
    embedding: EmbeddingSettings | None
    llm: LLMSettings | None = None
    database_dns_server: str | None = None
    exit_when_idle: bool = False
    processing_queue_url: str | None = field(default=None, repr=False)


@dataclass(frozen=True)
class QuestionLimits:
    per_user_per_day: int
    global_per_day: int


@dataclass(frozen=True)
class ApiSettings:
    database_url: str
    storage_root: str
    internal_api_token: str
    embedding: EmbeddingSettings
    reranker_model: str
    llm: LLMSettings | None
    question_limits: QuestionLimits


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


def default_job_kinds(llm: LLMSettings | None) -> tuple[str, ...]:
    return WORKER_JOB_KINDS if llm is not None else PIPELINE_JOB_KINDS


def read_worker_job_kinds(
    environment: Mapping[str, str], llm: LLMSettings | None = None
) -> tuple[str, ...]:
    raw_value = environment.get("WORKER_JOB_KINDS", "").strip()
    if not raw_value:
        return default_job_kinds(llm)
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


def read_price(environment: Mapping[str, str], name: str) -> Decimal:
    raw_value = read_required_setting(environment, name)
    message = f"{name} must be US dollars per million tokens, like 0.33. Got: {raw_value}"
    try:
        price = Decimal(raw_value)
    except InvalidOperation as error:
        raise SettingsError(message) from error
    if not price.is_finite() or price < 0:
        raise SettingsError(message)
    return price


def read_llm_settings(environment: Mapping[str, str]) -> LLMSettings | None:
    api_key = environment.get("LLM_API_KEY", "").strip()
    if not api_key or api_key.startswith(PLACEHOLDER_PREFIX):
        return None
    return LLMSettings(
        api_key=api_key,
        model=read_required_setting(environment, "LLM_MODEL"),
        input_price_per_million_tokens=read_price(environment, "LLM_INPUT_PRICE_PER_MTOK"),
        output_price_per_million_tokens=read_price(environment, "LLM_OUTPUT_PRICE_PER_MTOK"),
    )


def read_whole_number(environment: Mapping[str, str], name: str) -> int:
    raw_value = read_required_setting(environment, name)
    if not (raw_value.isascii() and raw_value.isdigit()):
        raise SettingsError(f"{name} must be a whole number, 0 or more. Got: {raw_value}")
    return int(raw_value)


def read_question_limits(environment: Mapping[str, str]) -> QuestionLimits:
    return QuestionLimits(
        per_user_per_day=read_whole_number(environment, "QUESTIONS_PER_USER_PER_DAY"),
        global_per_day=read_whole_number(environment, "QUESTIONS_GLOBAL_PER_DAY"),
    )


def worker_llm_settings(job_kinds: tuple[str, ...], llm: LLMSettings | None) -> LLMSettings | None:
    if not any(kind in GENERATION_JOB_KINDS for kind in job_kinds):
        return None
    if llm is None:
        raise SettingsError(
            "WORKER_JOB_KINDS includes generate_notes or generate_quiz, but LLM_API_KEY is not "
            "set. Set it, or leave those kinds out."
        )
    return llm


def read_database_dns_server(environment: Mapping[str, str]) -> str | None:
    raw_value = environment.get("DATABASE_DNS_SERVER", "").strip()
    if not raw_value:
        return None
    try:
        return str(ipaddress.ip_address(raw_value))
    except ValueError as error:
        raise SettingsError(
            f"DATABASE_DNS_SERVER must be the IP address of a DNS server, like 1.1.1.1. "
            f"Got: {raw_value}"
        ) from error


def read_exit_when_idle(environment: Mapping[str, str]) -> bool:
    raw_value = environment.get("WORKER_EXIT_WHEN_IDLE", "").strip().lower()
    if raw_value in ("", "false"):
        return False
    if raw_value == "true":
        return True
    raise SettingsError(f"WORKER_EXIT_WHEN_IDLE must be true or false. Got: {raw_value}")


def is_queue_messages_address(value: str) -> bool:
    address = urllib.parse.urlsplit(value)
    return (
        address.scheme == "https"
        and bool(address.netloc)
        and address.path.endswith("/messages")
        and bool(address.query)
    )


def read_processing_queue_url(environment: Mapping[str, str]) -> str | None:
    raw_value = environment.get("PROCESSING_QUEUE_URL", "").strip()
    if not raw_value or raw_value.startswith(PLACEHOLDER_PREFIX):
        return None
    if not is_queue_messages_address(raw_value):
        raise SettingsError(
            "PROCESSING_QUEUE_URL must be a queue messages address with a SAS token, like "
            "https://<account>.queue.core.windows.net/<queue>/messages?sv=..."
        )
    return raw_value


def load_worker_settings(environment: Mapping[str, str] = os.environ) -> WorkerSettings:
    available_llm = read_llm_settings(environment)
    job_kinds = read_worker_job_kinds(environment, available_llm)
    return WorkerSettings(
        database_url=read_required_setting(environment, "DATABASE_URL"),
        storage_root=read_required_setting(environment, "STORAGE_ROOT"),
        job_kinds=job_kinds,
        asr_model=read_asr_model(environment, job_kinds),
        embedding=read_worker_embedding_settings(environment, job_kinds),
        llm=worker_llm_settings(job_kinds, available_llm),
        database_dns_server=read_database_dns_server(environment),
        exit_when_idle=read_exit_when_idle(environment),
        processing_queue_url=read_processing_queue_url(environment),
    )


def load_api_settings(environment: Mapping[str, str] = os.environ) -> ApiSettings:
    return ApiSettings(
        database_url=read_required_setting(environment, "DATABASE_URL"),
        storage_root=read_required_setting(environment, "STORAGE_ROOT"),
        internal_api_token=read_internal_api_token(environment),
        embedding=read_embedding_settings(environment),
        reranker_model=read_required_setting(environment, "RERANKER_MODEL"),
        llm=read_llm_settings(environment),
        question_limits=read_question_limits(environment),
    )
