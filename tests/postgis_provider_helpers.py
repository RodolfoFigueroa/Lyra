"""Shared PostGIS declarations, configuration and isolated backend fixtures."""

from typing import Annotated
from unittest.mock import MagicMock, Mock

import pandas as pd
import pytest
import sqlglot as sg
from ibis.backends.postgres import Backend
from sqlglot import expressions as sge

from lyra.data.interventions import Intervention
from lyra.runtime.planning.provider_preparation import PreparedProviderInput
from lyra.runtime.planning.provider_registry import compile_provider_registry
from lyra.runtime.resources import ResourceScope
from lyra.sdk import (
    Origin,
    PluginDefinition,
    PostGISLocationProvider,
    PostgresIO,
    Resource,
    ResourceConfig,
    SecretReference,
)
from lyra.sdk.provider_schema import ProviderSchema
from lyra.sdk.query_schema import compile_query_schema
from tests.provider_schema_helpers import declaration, frame


class Places(PostGISLocationProvider):
    id = "places"
    code_revision = "1"
    origins = (Origin(id="city", revision="1"),)
    schema = declaration()
    db_schema = "city data"
    table = "places"
    database: Annotated[PostgresIO, Resource("database")]


def database_config() -> dict[str, ResourceConfig]:
    return {
        "database": ResourceConfig(
            config={"host": "db", "database": "city", "user": "reader"},
            secrets={"password": SecretReference(env="TEST_POSTGIS_PASSWORD")},
        )
    }


def setup(
    provider: type[Places] = Places,
) -> tuple[PreparedProviderInput, ResourceScope]:
    resources = {"places_binding": provider, "database": PostgresIO}
    registry = compile_provider_registry(
        {"city": PluginDefinition(resources=resources)}
    )
    scope = ResourceScope(resources, database_config())
    return PreparedProviderInput(
        "places", frozenset({"a", "b"}), registry["places"]
    ), scope


def native_postgres(
    monkeypatch: pytest.MonkeyPatch, provider: type[Places] = Places
) -> tuple[MagicMock, MagicMock]:
    """Keep native compilation/batch conversion and fake only service boundaries."""
    native = Backend()
    connection = MagicMock()
    monkeypatch.setattr(native, "con", connection, raising=False)
    monkeypatch.setattr(native, "reconnect", Mock())
    query = compile_query_schema(ProviderSchema(provider.schema).schema)
    monkeypatch.setattr(native, "get_schema", Mock(return_value=query.schema))
    monkeypatch.setattr("ibis.backends.postgres.Backend", Mock(return_value=native))
    monkeypatch.setenv("TEST_POSTGIS_PASSWORD", "fixture")
    return connection, connection.cursor.return_value.__enter__.return_value


def change(catalog: str = Places.id, count: int = 42) -> Intervention:
    return Intervention(
        id="plan",
        catalog=catalog,
        revision=str(count),
        add=frame()
        .iloc[:1]
        .assign(location_id="007", count=pd.Series([count], dtype="Int64")),
        remove=["a"],
    )


def statements(cursor: MagicMock, prefix: str) -> list[str]:
    return [
        sql
        for entry in cursor.execute.call_args_list
        if (sql := entry.args[0]).startswith(prefix)
    ]


def table_names(sql: list[str]) -> list[tuple[str, str]]:
    return [
        (table.db, table.name)
        for statement in sql
        for table in sg.parse_one(statement, dialect="postgres").find_all(sge.Table)
    ]
