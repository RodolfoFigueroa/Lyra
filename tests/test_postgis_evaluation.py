from concurrent.futures import ThreadPoolExecutor
from threading import Barrier, Event
from typing import Annotated, cast
from unittest.mock import MagicMock, Mock

import geopandas as gpd
import pandas as pd
import pytest

from lyra.contracts.resources import IOConfig
from lyra.runtime.resources import ResourceScope
from lyra.sdk import BaseIO, PostgresIO, Resource
from lyra.sdk.interventions import accept_interventions
from lyra.sdk.postgres import PostgresConfig
from lyra.sdk.provider_schema import ProviderSchema
from lyra.sdk.query_schema import compile_query_schema
from lyra.sdk.resource_lifecycle import EvaluationCleanup
from tests.postgis_provider_helpers import (
    Places,
    change,
    database_config,
    native_postgres,
    statements,
    table_names,
)


class DelegatingReader(BaseIO):
    database: Annotated[PostgresIO, Resource("database")]
    places: Annotated[Places, Resource("places")]

    def ids(self) -> set[str]:
        with self.database.borrow():
            return self.places.existing_ids(["b"])


def test_branches_share_connection_through_result_consumption(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    connection, cursor = native_postgres(monkeypatch)
    consuming, competing, release, second_query = Event(), Event(), Event(), Event()
    outside = Barrier(2, timeout=5)

    def execute(sql: str) -> Mock:
        if "'a'" in sql:
            batches = iter([[("a",)], []])

            def fetch(_size: int) -> list[tuple[str]]:
                consuming.set()
                assert release.wait(5)
                return next(batches)

            return Mock(fetchmany=Mock(side_effect=fetch))
        second_query.set()
        return Mock(fetchmany=Mock(side_effect=[[("b",)], []]))

    cursor.execute.side_effect = execute
    scope = ResourceScope(
        {"database": PostgresIO, "reader": DelegatingReader, "places": Places},
        database_config(),
    )
    with scope.activate(), ThreadPoolExecutor(2) as pool:
        places = cast("Places", scope.get("places"))
        reader = cast("DelegatingReader", scope.get("reader"))

        def first_branch() -> set[str]:
            result = places.existing_ids(["a"])
            outside.wait()
            return result

        def second_branch() -> set[str]:
            competing.set()
            result = reader.ids()
            outside.wait()
            return result

        first = pool.submit(first_branch)
        assert consuming.wait(5)
        second = pool.submit(second_branch)
        try:
            assert competing.wait(5)
            assert not second_query.wait(0.1)
        finally:
            release.set()
        assert first.result() == {"a"}
        assert second.result() == {"b"}
    connection.close.assert_called_once()


class TemporaryTables:
    """Execute generated staging statements against connection-local row lists."""

    def __init__(self, cursor: MagicMock) -> None:
        self.rows: dict[tuple[str, str], list[tuple]] = {}
        self.fail_drop = False
        cursor.execute.side_effect = self.execute
        cursor.copy.side_effect = self.copy

    def execute(self, sql: str) -> Mock:
        names = table_names([sql])
        if sql.startswith("CREATE"):
            (name,) = names
            assert name not in self.rows
            self.rows[name] = []
        elif sql.startswith("DROP"):
            (name,) = names
            if self.fail_drop:
                message = f"failed to drop {name}"
                raise OSError(message)
            del self.rows[name]
        else:
            # The selector reads the staged additions. The only base row, a,
            # is removed in both scenarios.
            additions, removals = sorted(name for name in names if name[0] == "pg_temp")
            assert self.rows[removals] == [("a",)]
            return Mock(fetchmany=Mock(side_effect=[self.rows[additions], []]))
        return Mock()

    def copy(self, sql: str) -> MagicMock:
        (name,) = table_names([sql])
        stream = MagicMock()
        stream.__enter__.return_value.write_row.side_effect = self.rows[name].append
        return stream


@pytest.mark.parametrize("outcome", ["success", "failed", "failed_drops"])
def test_reused_provider_matches_fresh_evaluation(
    monkeypatch: pytest.MonkeyPatch, outcome: str
) -> None:
    config = PostgresConfig(host="fake", database="fake", user="reader")
    schema = ProviderSchema(Places.schema)
    target = compile_query_schema(schema.schema).target_relation()

    def open_provider() -> Places:
        provider = Places(IOConfig(), {})
        provider.database = PostgresIO(config, {"password": "fake"})
        provider.database.setup()
        return provider

    def evaluate(
        provider: Places, count: int, *, fail: bool = False
    ) -> gpd.GeoDataFrame:
        (intervention,) = accept_interventions(
            [change(count=count)], {Places.id: schema}
        )
        with EvaluationCleanup() as cleanup:
            provider.database.bind_evaluation(cleanup)
            provider.bind_evaluation(cleanup)
            result = provider.select_effective(target, schema, intervention)
            assert result["count"].tolist() == [count]
            if fail:
                raise primary
            return result

    primary = ValueError("metric failed after query")
    connection, cursor = native_postgres(monkeypatch)
    original = TemporaryTables(cursor)
    provider = open_provider()
    original.fail_drop = outcome == "failed_drops"
    if outcome == "success":
        evaluate(provider, 41)
    else:
        with pytest.raises(ValueError, match="metric failed") as caught:
            evaluate(provider, 41, fail=True)
        assert caught.value is primary
    assert len(statements(cursor, "DROP")) == 2
    if original.fail_drop:
        assert len(primary.__notes__) == 2
        assert all("failed to drop" in note for note in primary.__notes__)
        connection.close.assert_called_once()
        _, replacement_cursor = native_postgres(monkeypatch)
        active = TemporaryTables(replacement_cursor)
    else:
        assert not original.rows
        connection.close.assert_not_called()
        active = original
    after = evaluate(provider, 97)
    assert not active.rows
    provider.database.close()

    _, fresh_cursor = native_postgres(monkeypatch)
    TemporaryTables(fresh_cursor)
    fresh = open_provider()
    pd.testing.assert_frame_equal(after, evaluate(fresh, 97))
    fresh.database.close()
