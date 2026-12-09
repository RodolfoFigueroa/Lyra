"""Keep location example tests offline while preserving result-store behavior."""

import socket

import psycopg
import pytest
import sqlalchemy as sa
from sqlalchemy import event

from test_support.sqlite_engine import SQLiteEngines


@pytest.fixture
def no_external_services(monkeypatch: pytest.MonkeyPatch) -> None:
    def forbidden(*_args: object, **_kwargs: object) -> None:
        pytest.fail("Example tests must use local data and in-process fakes")

    for name in ("connect", "connect_ex", "sendto"):
        monkeypatch.setattr(socket.socket, name, forbidden)
    for name in ("create_connection", "getaddrinfo"):
        monkeypatch.setattr(socket, name, forbidden)
    monkeypatch.setattr(psycopg, "connect", forbidden)
    monkeypatch.setattr(psycopg.Connection, "connect", forbidden)
    monkeypatch.setattr(psycopg.AsyncConnection, "connect", forbidden)
    monkeypatch.setattr(sa, "create_engine", SQLiteEngines())
    monkeypatch.setattr(sa.MetaData, "create_all", lambda *_args, **_kwargs: None)
    monkeypatch.setattr(event, "listen", lambda *_args, **_kwargs: None)
