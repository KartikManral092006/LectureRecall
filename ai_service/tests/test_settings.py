import pytest

from ai_service.settings import (
    EmbeddingSettings,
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
}


def test_api_settings_load_when_all_values_are_valid() -> None:
    settings = load_api_settings(VALID_ENVIRONMENT)

    assert settings.database_url == VALID_ENVIRONMENT["DATABASE_URL"]
    assert settings.storage_root == "./storage"
    assert settings.internal_api_token == "f" * 64
    assert settings.embedding == EmbeddingSettings("intfloat/multilingual-e5-base", 768)
    assert settings.reranker_model == "cross-encoder/mmarco-mMiniLMv2-L12-H384-v1"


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


def test_worker_settings_run_every_job_kind_by_default() -> None:
    settings = load_worker_settings(VALID_ENVIRONMENT)

    assert settings.job_kinds == ("extract_audio", "transcribe", "chunk_and_embed")
    assert settings.asr_model == "small"
    assert settings.embedding == EmbeddingSettings("intfloat/multilingual-e5-base", 768)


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
