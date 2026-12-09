"""Keep the standalone example's tests independent of service availability."""

import socket

import duckdb
import pytest
import sqlalchemy as sa
from sqlalchemy import event

from test_support.sqlite_engine import SQLiteEngines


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


@pytest.fixture
def no_external_services(monkeypatch: pytest.MonkeyPatch) -> None:
    """Reject network connections and name resolution in example tests."""

    def forbidden(*_args: object, **_kwargs: object) -> None:
        pytest.fail("Example tests must use local data and in-process fakes")

    for name in ("connect", "connect_ex", "sendto"):
        monkeypatch.setattr(socket.socket, name, forbidden)
    for name in ("create_connection", "getaddrinfo"):
        monkeypatch.setattr(socket, name, forbidden)

    monkeypatch.setattr(sa, "create_engine", SQLiteEngines())
    monkeypatch.setattr(sa.MetaData, "create_all", lambda *_args, **_kwargs: None)
    monkeypatch.setattr(event, "listen", lambda *_args, **_kwargs: None)
