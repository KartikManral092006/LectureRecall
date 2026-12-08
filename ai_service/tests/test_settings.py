from decimal import Decimal

import pytest

from ai_service.settings import (
    EmbeddingSettings,
    LLMSettings,
    QuestionLimits,
    SettingsError,
    load_api_settings,
    load_worker_settings,
)

VALID_ENVIRONMENT = {
    "DATABASE_URL": "postgresql://user:password@localhost:5442/lecturerecall",
    "STORAGE_ROOT": "./storage",
    "INTERNAL_API_TOKEN": "f" * 64,
    "ASR_MODEL": "small",
    "EMBEDDING_MODEL": "intfloat/multilingual-e5-base",
    "EMBEDDING_DIMENSIONS": "768",
    "RERANKER_MODEL": "cross-encoder/mmarco-mMiniLMv2-L12-H384-v1",
    "QUESTIONS_PER_USER_PER_DAY": "20",
    "QUESTIONS_GLOBAL_PER_DAY": "300",
}
LLM_ENVIRONMENT = {
    **VALID_ENVIRONMENT,
    "LLM_API_KEY": "gsk_test_key",
    "LLM_MODEL": "openai/gpt-oss-120b",
    "LLM_INPUT_PRICE_PER_MTOK": "0.33",
    "LLM_OUTPUT_PRICE_PER_MTOK": "0.71",
}


def test_api_settings_load_when_all_values_are_valid() -> None:
    settings = load_api_settings(VALID_ENVIRONMENT)

    assert settings.database_url == VALID_ENVIRONMENT["DATABASE_URL"]
    assert settings.storage_root == "./storage"
    assert settings.internal_api_token == "f" * 64
    assert settings.embedding == EmbeddingSettings("intfloat/multilingual-e5-base", 768)
    assert settings.reranker_model == "cross-encoder/mmarco-mMiniLMv2-L12-H384-v1"


def test_api_settings_have_no_llm_when_the_key_is_missing_or_a_placeholder() -> None:
    placeholder = {**VALID_ENVIRONMENT, "LLM_API_KEY": "change-me", "LLM_MODEL": "change-me"}

    assert load_api_settings(VALID_ENVIRONMENT).llm is None
    assert load_api_settings(placeholder).llm is None


def test_api_settings_read_the_llm_model_and_prices_when_a_key_is_set() -> None:
    settings = load_api_settings(LLM_ENVIRONMENT)

    assert settings.llm == LLMSettings(
        api_key="gsk_test_key",
        model="openai/gpt-oss-120b",
        input_price_per_million_tokens=Decimal("0.33"),
        output_price_per_million_tokens=Decimal("0.71"),
    )
    assert "gsk_test_key" not in repr(settings)


def test_api_settings_fail_when_a_key_is_set_without_a_model() -> None:
    environment = {**LLM_ENVIRONMENT, "LLM_MODEL": "change-me"}

    with pytest.raises(SettingsError, match="LLM_MODEL is not set"):
        load_api_settings(environment)


@pytest.mark.parametrize("price", ["-0.1", "free", "NaN", "Infinity", ""])
def test_api_settings_fail_when_a_price_is_not_a_positive_amount(price: str) -> None:
    environment = {**LLM_ENVIRONMENT, "LLM_OUTPUT_PRICE_PER_MTOK": price}

    with pytest.raises(SettingsError, match="LLM_OUTPUT_PRICE_PER_MTOK"):
        load_api_settings(environment)


def test_api_settings_read_the_daily_question_limits() -> None:
    environment = {**VALID_ENVIRONMENT, "QUESTIONS_PER_USER_PER_DAY": "0"}

    assert load_api_settings(environment).question_limits == QuestionLimits(0, 300)


@pytest.mark.parametrize("limit", ["-1", "ten", "2.5", ""])
def test_api_settings_fail_when_a_question_limit_is_not_a_whole_number(limit: str) -> None:
    environment = {**VALID_ENVIRONMENT, "QUESTIONS_GLOBAL_PER_DAY": limit}

    with pytest.raises(SettingsError, match="QUESTIONS_GLOBAL_PER_DAY"):
        load_api_settings(environment)


def test_api_settings_fail_when_the_reranker_is_still_a_placeholder() -> None:
    environment = {**VALID_ENVIRONMENT, "RERANKER_MODEL": "change-me-chosen-in-phase-3a"}

    with pytest.raises(SettingsError, match="RERANKER_MODEL is not set"):
        load_api_settings(environment)


@pytest.mark.parametrize("dimensions", ["0", "2001", "768.0", "seven", "²"])
def test_api_settings_fail_when_embedding_dimensions_is_not_a_size_pgvector_can_index(
    dimensions: str,
) -> None:
    environment = {**VALID_ENVIRONMENT, "EMBEDDING_DIMENSIONS": dimensions}

    with pytest.raises(SettingsError, match="EMBEDDING_DIMENSIONS must be a whole number"):
        load_api_settings(environment)


def test_worker_settings_do_not_need_the_internal_token() -> None:
    environment = dict(VALID_ENVIRONMENT)
    del environment["INTERNAL_API_TOKEN"]

    settings = load_worker_settings(environment)

    assert settings.storage_root == "./storage"


def test_api_settings_fail_when_token_is_missing() -> None:
    environment = {**VALID_ENVIRONMENT, "INTERNAL_API_TOKEN": ""}

    with pytest.raises(SettingsError, match="INTERNAL_API_TOKEN"):
        load_api_settings(environment)


def test_api_settings_fail_when_token_is_a_placeholder() -> None:
    environment = {**VALID_ENVIRONMENT, "INTERNAL_API_TOKEN": "change-me-" + "x" * 40}

    with pytest.raises(SettingsError, match="INTERNAL_API_TOKEN is not set"):
        load_api_settings(environment)


def test_api_settings_fail_when_token_is_too_short() -> None:
    environment = {**VALID_ENVIRONMENT, "INTERNAL_API_TOKEN": "short-token"}

    with pytest.raises(SettingsError, match="at least 32 characters"):
        load_api_settings(environment)


def test_worker_settings_fail_when_database_url_is_missing() -> None:
    environment = {"STORAGE_ROOT": "./storage"}

    with pytest.raises(SettingsError, match="DATABASE_URL"):
        load_worker_settings(environment)


def test_worker_settings_run_only_the_pipeline_job_kinds_by_default_without_an_llm_key() -> None:
    settings = load_worker_settings(VALID_ENVIRONMENT)

    assert settings.job_kinds == ("extract_audio", "transcribe", "chunk_and_embed")
    assert settings.asr_model == "small"
    assert settings.embedding == EmbeddingSettings("intfloat/multilingual-e5-base", 768)
    assert settings.llm is None


def test_worker_settings_also_run_the_generation_job_kinds_by_default_with_an_llm_key() -> None:
    settings = load_worker_settings(LLM_ENVIRONMENT)

    assert settings.job_kinds == (
        "extract_audio",
        "transcribe",
        "chunk_and_embed",
        "generate_notes",
        "generate_quiz",
    )
    assert settings.llm.model == "openai/gpt-oss-120b"


def test_worker_settings_fail_when_generation_job_kinds_are_listed_without_an_llm_key() -> None:
    environment = {**VALID_ENVIRONMENT, "WORKER_JOB_KINDS": "generate_notes"}

    with pytest.raises(SettingsError, match="LLM_API_KEY is not set"):
        load_worker_settings(environment)


def test_worker_settings_need_no_llm_when_generation_job_kinds_are_left_out() -> None:
    environment = {**LLM_ENVIRONMENT, "WORKER_JOB_KINDS": "chunk_and_embed"}

    settings = load_worker_settings(environment)

    assert settings.job_kinds == ("chunk_and_embed",)
    assert settings.llm is None


def test_worker_settings_fail_when_indexing_without_an_embedding_model() -> None:
    environment = {**VALID_ENVIRONMENT, "EMBEDDING_MODEL": "change-me-chosen-in-phase-3a"}

    with pytest.raises(SettingsError, match="EMBEDDING_MODEL is not set"):
        load_worker_settings(environment)


def test_worker_settings_fail_when_transcribing_without_a_speech_model() -> None:
    environment = {**VALID_ENVIRONMENT, "ASR_MODEL": "change-me-chosen-in-phase-2"}

    with pytest.raises(SettingsError, match="ASR_MODEL is not set.*WORKER_JOB_KINDS=extract_audio"):
        load_worker_settings(environment)


def test_worker_settings_do_not_need_a_speech_model_when_only_extracting_audio() -> None:
    environment = {
        **VALID_ENVIRONMENT,
        "ASR_MODEL": "",
        "EMBEDDING_MODEL": "",
        "WORKER_JOB_KINDS": " extract_audio ",
    }

    settings = load_worker_settings(environment)

    assert settings.job_kinds == ("extract_audio",)
    assert settings.asr_model is None
    assert settings.embedding is None


def test_worker_settings_refuse_an_unknown_job_kind() -> None:
    environment = {**VALID_ENVIRONMENT, "WORKER_JOB_KINDS": "extract_audio,translate"}

    with pytest.raises(SettingsError, match="WORKER_JOB_KINDS must list some of"):
        load_worker_settings(environment)


def test_worker_settings_have_no_dns_server_when_it_is_not_set() -> None:
    settings = load_worker_settings(VALID_ENVIRONMENT)

    assert settings.database_dns_server is None


def test_worker_settings_keep_the_dns_server_when_it_is_an_ip_address() -> None:
    settings = load_worker_settings({**VALID_ENVIRONMENT, "DATABASE_DNS_SERVER": " 1.1.1.1 "})

    assert settings.database_dns_server == "1.1.1.1"


def test_worker_settings_refuse_the_dns_server_when_it_is_a_name() -> None:
    environment = {**VALID_ENVIRONMENT, "DATABASE_DNS_SERVER": "one.one.one.one"}

    with pytest.raises(SettingsError, match="DATABASE_DNS_SERVER must be the IP address"):
        load_worker_settings(environment)


def test_worker_settings_exit_when_idle_only_when_it_is_true() -> None:
    assert load_worker_settings(VALID_ENVIRONMENT).exit_when_idle is False
    assert load_worker_settings(
        {**VALID_ENVIRONMENT, "WORKER_EXIT_WHEN_IDLE": "TRUE"}
    ).exit_when_idle


def test_worker_settings_refuse_exit_when_idle_when_it_is_not_true_or_false() -> None:
    environment = {**VALID_ENVIRONMENT, "WORKER_EXIT_WHEN_IDLE": "yes"}

    with pytest.raises(SettingsError, match="WORKER_EXIT_WHEN_IDLE must be true or false"):
        load_worker_settings(environment)


QUEUE_URL = "https://account.queue.core.windows.net/lecture-processing/messages?sv=1&sig=secret"


def test_worker_settings_keep_the_processing_queue_address_when_it_has_a_token() -> None:
    settings = load_worker_settings({**VALID_ENVIRONMENT, "PROCESSING_QUEUE_URL": QUEUE_URL})

    assert settings.processing_queue_url == QUEUE_URL
    assert "secret" not in repr(settings)


def test_worker_settings_have_no_processing_queue_when_it_is_unset() -> None:
    assert load_worker_settings(VALID_ENVIRONMENT).processing_queue_url is None


def test_worker_settings_refuse_the_processing_queue_address_when_it_has_no_token() -> None:
    environment = {
        **VALID_ENVIRONMENT,
        "PROCESSING_QUEUE_URL": "https://account.queue.core.windows.net/lecture-processing/messages",
    }

    with pytest.raises(SettingsError, match="PROCESSING_QUEUE_URL must be a queue messages"):
        load_worker_settings(environment)
