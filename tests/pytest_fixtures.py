import socket
from collections.abc import Iterator
from importlib import metadata
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

import duckdb
import psycopg
import psycopg2
import pytest
import redis
import redis.asyncio as aioredis
import sqlalchemy
import sqlalchemy.ext.asyncio

from lyra.runtime.sqlite_store import SQLiteStore
from lyra.server import main, worker
from tests.plugin_helpers import DEFINITIONS, PATHS, VERSIONS, fixture_definition
from tests.sqlite_helpers import Database

pytest_plugins = ("tests.client_helpers", "tests.client_scenarios")


@pytest.fixture(scope="session")
def require_duckdb_spatial() -> None:
    """Check local extension metadata before Ibis can attempt installation."""
    with duckdb.connect(
        ":memory:",
        config={
            "autoinstall_known_extensions": False,
            "autoload_known_extensions": False,
        },
    ) as connection:
        installed = connection.execute(
            "SELECT installed FROM duckdb_extensions() WHERE extension_name = 'spatial'"
        ).fetchone()
    if installed != (True,):
        pytest.fail(
            "Install DuckDB spatial before running GeoParquet tests. "
            """Run uv run python -c "import duckdb; duckdb.sql('INSTALL spatial')".""",
            pytrace=False,
        )


def _forbid_service_access(*_args: object, **_kwargs: object) -> None:
    pytest.fail(
        "Tests must mock external resource access; real connections are forbidden"
    )


@pytest.fixture
def no_external_services(monkeypatch: pytest.MonkeyPatch) -> None:
    """Reject unmocked service access, including libpq's native socket path."""
    for name in ("connect", "connect_ex", "sendto"):
        monkeypatch.setattr(socket.socket, name, _forbid_service_access)
    for name in ("create_connection", "getaddrinfo"):
        monkeypatch.setattr(socket, name, _forbid_service_access)
    monkeypatch.setattr(psycopg, "connect", _forbid_service_access)
    monkeypatch.setattr(psycopg2, "connect", _forbid_service_access)
    monkeypatch.setattr(psycopg.Connection, "connect", _forbid_service_access)
    monkeypatch.setattr(psycopg.AsyncConnection, "connect", _forbid_service_access)
    monkeypatch.setattr(sqlalchemy, "create_engine", _forbid_service_access)
    monkeypatch.setattr(
        sqlalchemy.ext.asyncio, "create_async_engine", _forbid_service_access
    )
    monkeypatch.setattr(redis, "from_url", _forbid_service_access)
    monkeypatch.setattr(aioredis, "from_url", _forbid_service_access)


@pytest.fixture
def installed_plugin_metadata(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """Supply metadata only for explicitly registered fixture distributions."""
    original_distribution = metadata.distribution

    def distribution(name: str) -> metadata.Distribution | SimpleNamespace:
        if name in PATHS:
            entry = SimpleNamespace(
                group="lyra.plugins",
                name="plugin",
                value=name,
                load=lambda: lambda: fixture_definition(name),
            )
            return SimpleNamespace(entry_points=[entry])
        return original_distribution(name)

    monkeypatch.setattr(metadata, "distribution", distribution)
    PATHS.clear()
    DEFINITIONS.clear()
    original = metadata.version
    VERSIONS.clear()

    def version(name: str) -> str:
        if name in VERSIONS:
            return VERSIONS[name]
        return original(name)

    monkeypatch.setattr(metadata, "version", version)
    yield
    VERSIONS.clear()
    PATHS.clear()
    DEFINITIONS.clear()


@pytest.fixture
def dummy_valkey_clients(monkeypatch: pytest.MonkeyPatch) -> tuple[Mock, Mock]:
    """Supply independently closeable Valkey clients without service access."""
    synchronous = Mock()
    asynchronous = Mock(aclose=AsyncMock(), ping=AsyncMock(return_value=True))
    monkeypatch.setattr(main, "create_sync_client", Mock(return_value=synchronous))
    monkeypatch.setattr(main, "create_async_client", Mock(return_value=asynchronous))
    return synchronous, asynchronous


@pytest.fixture
def isolate_worker_runtime(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(worker, "_WORKER_RUNTIME", None)


@pytest.fixture
def worker_state(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(worker, "_RUNNER_TEMP_BASE", tmp_path / "scratch")


@pytest.fixture
def executor_sqlite_boundary(
    monkeypatch: pytest.MonkeyPatch,
    request: pytest.FixtureRequest,
    tmp_path: Path,
) -> None:
    """Replace executor-owned SQLite acquisition with transaction-aware fakes."""
    databases: dict[Path, Database] = {}
    default_path = Path.cwd() / ".lyra/results.sqlite3"

    def store(path: Path, *, read_only: bool = False) -> SQLiteStore:
        database = (
            request.getfixturevalue("database")
            if "database" in request.fixturenames
            else databases.setdefault(path.absolute(), Database())
        )
        with (
            patch.object(sqlalchemy, "create_engine", return_value=database.engine),
            patch("lyra.runtime.sqlite_store.event.listen"),
        ):
            # Redirect the production default before any filesystem initialization.
            safe_path = (
                tmp_path / ".lyra/results.sqlite3"
                if path in {default_path, Path.cwd() / ".lyra/results.sqlite3"}
                else path
            )
            return SQLiteStore(safe_path, read_only=read_only)

    if request.module.__name__ in {
        "tests.test_computation_identity",
        "tests.test_receiving_route_execution",
        "tests.test_metric_representation_benchmark",
        "tests.test_executor_validation",
        "tests.test_graph_execution",
        "tests.test_cache_execution",
        "tests.test_canonical_cache",
        "tests.test_execution_storage",
        "tests.test_retained_artifacts",
        "tests.test_provider_execution",
        "tests.test_scoped_execution",
        "tests.test_execution_provenance",
        "tests.test_provider_scope_runtime",
    }:
        monkeypatch.setattr(request.module, "SQLiteStore", store)
    monkeypatch.setattr("tests.location_cache_graph.SQLiteStore", store)
    monkeypatch.setattr("test_support.relational_workload.SQLiteStore", store)
    monkeypatch.setattr("benchmarks.execution.SQLiteStore", store)
    monkeypatch.setattr("lyra.runtime.execution.SQLiteStore", store)
    monkeypatch.setattr("lyra.runtime.local.SQLiteStore", store)
    monkeypatch.setattr("lyra.server.worker.SQLiteStore", store)
    monkeypatch.setattr("tests.retained_job_helpers.SQLiteStore", store)
    monkeypatch.setattr("lyra.runtime.terminal_history.SQLiteStore", store)
    monkeypatch.setattr("lyra.server.terminal_jobs.SQLiteStore", store)
