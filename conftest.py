import os
import re
from collections.abc import Iterator
from pathlib import Path

import psycopg
import pytest
from psycopg.conninfo import conninfo_to_dict, make_conninfo

DEFAULT_TEST_DATABASE_URL = (
    "postgresql://lecturerecall:lecturerecall@localhost:5442/lecturerecall_test"
)
MIGRATIONS_FOLDER = Path(__file__).resolve().parent / "database" / "migrations"
TEST_EMBEDDING_DIMENSIONS = "768"
APPLICATION_TABLES = [
    "users",
    "courses",
    "lectures",
    "jobs",
    "transcript_segments",
]


def configured_test_database_url() -> str:
    return os.environ.get("TEST_DATABASE_URL", DEFAULT_TEST_DATABASE_URL)


def require_test_database_name(database_url: str) -> str:
    name = conninfo_to_dict(database_url).get("dbname", "")
    if not name.endswith("_test"):
        raise RuntimeError(f"Refusing to recreate {name!r}: test database names must end in _test.")
    return name


def recreate_database(database_url: str) -> None:
    name = require_test_database_name(database_url)
    server_url = make_conninfo(database_url, dbname="postgres")
    with psycopg.connect(server_url, autocommit=True, connect_timeout=3) as connection:
        connection.execute(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)')
        connection.execute(f'CREATE DATABASE "{name}"')


def migration_sql(path: Path) -> str:
    sql = path.read_text(encoding="utf-8")
    return re.sub(r"\{\{\s*EMBEDDING_DIMENSIONS\s*\}\}", TEST_EMBEDDING_DIMENSIONS, sql)


def apply_migrations(database_url: str) -> None:
    with psycopg.connect(database_url, autocommit=True) as connection:
        for path in sorted(MIGRATIONS_FOLDER.glob("*.sql")):
            connection.execute(migration_sql(path))


@pytest.fixture(scope="session")
def database_url() -> str:
    url = configured_test_database_url()
    try:
        recreate_database(url)
    except psycopg.OperationalError as error:
        message = (
            f"No test database ({error.__class__.__name__}). Start postgres with "
            "docker compose up -d postgres, or set TEST_DATABASE_URL."
        )
        if os.environ.get("REQUIRE_TEST_DATABASE") == "1":
            pytest.fail(message)
        pytest.skip(message)
    apply_migrations(url)
    return url


@pytest.fixture
def connection(database_url: str) -> Iterator[psycopg.Connection]:
    with psycopg.connect(database_url, autocommit=True) as test_connection:
        tables = ", ".join(APPLICATION_TABLES)
        test_connection.execute(f"TRUNCATE {tables} RESTART IDENTITY CASCADE")
        yield test_connection
