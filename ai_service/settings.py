import os
from collections.abc import Mapping
from dataclasses import dataclass

PLACEHOLDER_PREFIX = "change-me"
MINIMUM_TOKEN_LENGTH = 32


class SettingsError(Exception):
    pass


@dataclass(frozen=True)
class WorkerSettings:
    database_url: str
    storage_root: str


@dataclass(frozen=True)
class ApiSettings:
    database_url: str
    storage_root: str
    internal_api_token: str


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


def load_worker_settings(environment: Mapping[str, str] = os.environ) -> WorkerSettings:
    return WorkerSettings(
        database_url=read_required_setting(environment, "DATABASE_URL"),
        storage_root=read_required_setting(environment, "STORAGE_ROOT"),
    )


def load_api_settings(environment: Mapping[str, str] = os.environ) -> ApiSettings:
    return ApiSettings(
        database_url=read_required_setting(environment, "DATABASE_URL"),
        storage_root=read_required_setting(environment, "STORAGE_ROOT"),
        internal_api_token=read_internal_api_token(environment),
    )
