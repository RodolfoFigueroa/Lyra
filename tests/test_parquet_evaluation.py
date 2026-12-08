from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Event
from unittest.mock import Mock

import geopandas as gpd
import ibis
import ibis.expr.operations as ops
import ibis.expr.types as ir
import pandas as pd
import pyarrow as pa
import pytest

from lyra.contracts.interventions import AcceptedIntervention
from lyra.data.interventions import Intervention
from lyra.sdk.interventions import accept_interventions
from lyra.sdk.parquet import ParquetConfig
from lyra.sdk.provider_schema import ProviderSchema
from lyra.sdk.query_schema import compile_query_schema
from lyra.sdk.resource_lifecycle import EvaluationCleanup
from tests.parquet_helpers import Places, binary_records, records, source_fixture

__all__ = ["source_fixture"]


class ArrowBackend:
    """Resolve the bound base and overlay table names in a private Arrow catalog."""

    def __init__(self) -> None:
        self.tables: dict[str, pa.Table] = {}
        self.con = Mock(
            register=self.register, unregister=Mock(side_effect=self.tables.pop)
        )
        self.reconnect = Mock()
        self.read_parquet = Mock(side_effect=self.open_base)
        self.disconnect = Mock(side_effect=self.tables.clear)

    def register(self, name: str, data: pa.Table) -> None:
        assert name not in self.tables
        self.tables[name] = data

    def open_base(self, _path: str) -> ir.Table:
        base = binary_records()
        self.register("base", base)
        return ibis.table(ibis.schema(base.schema), name="base")

    def to_pyarrow_batches(
        self, relation: ir.Table, *, limit: None
    ) -> pa.RecordBatchReader:
        assert limit is None
        names = {table.name for table in relation.op().find(ops.UnboundTable)}
        names.remove("base")
        base = self.tables["base"]
        if names:
            additions, removals = sorted(
                (self.tables[name] for name in names),
                key=lambda table: table.num_columns,
                reverse=True,
            )
            removed = set(removals["location_id"].to_pylist())
            base = base.filter(
                [value not in removed for value in base["location_id"].to_pylist()]
            )
            base = pa.concat_tables([base, additions])
        return base.to_reader()


@pytest.fixture
def backends(monkeypatch: pytest.MonkeyPatch) -> list[ArrowBackend]:
    opened = []

    def connect(*, extensions: list[str]) -> ArrowBackend:
        assert extensions == ["spatial"]
        backend = ArrowBackend()
        opened.append(backend)
        return backend

    monkeypatch.setattr("ibis.backends.duckdb.Backend", connect)
    return opened


def change(identifier: str, removed: str) -> AcceptedIntervention:
    additions = records().iloc[:1].assign(location_id=identifier)
    intervention = Intervention(
        id=identifier, catalog=Places.id, revision="1", add=additions, remove=[removed]
    )
    return accept_interventions(
        [intervention], {Places.id: ProviderSchema(Places.schema)}
    )[0]


def query(provider: Places) -> Callable[[AcceptedIntervention], gpd.GeoDataFrame]:
    schema = ProviderSchema(provider.schema)
    target = compile_query_schema(schema.schema).target_relation()
    return lambda intervention: provider.select_effective(target, schema, intervention)


@pytest.mark.parametrize("outcome", ["success", "partial", "uncertain"])
def test_successive_evaluations(
    source: Path,
    backends: list[ArrowBackend],
    monkeypatch: pytest.MonkeyPatch,
    outcome: str,
) -> None:
    config = ParquetConfig(path=str(source))
    provider = Places(config, {})
    provider.setup()
    (original,) = backends
    select = query(provider)
    first, second = change("A", "a"), change("B", "b")
    if outcome == "success":
        with EvaluationCleanup() as scope:
            provider.bind_evaluation(scope)
            assert set(original.tables) == {"base"}
            assert select(first).location_id.tolist() == ["b", "A"]
    else:
        primary = RuntimeError("first registered relation failed")
        if outcome == "uncertain":
            original.con.unregister.side_effect = OSError("unregister failed")

        def fail_after_registration() -> None:
            with EvaluationCleanup() as scope, monkeypatch.context() as patch:
                provider.bind_evaluation(scope)
                patch.setattr(ibis, "table", Mock(side_effect=primary))
                select(first)

        with pytest.raises(RuntimeError) as caught:
            fail_after_registration()
        assert caught.value is primary
        original.con.unregister.assert_called_once()
        if outcome == "uncertain":
            assert any("unregister failed" in note for note in primary.__notes__)
    if outcome == "uncertain":
        original.disconnect.assert_called_once()
    else:
        assert set(original.tables) == {"base"}
        original.disconnect.assert_not_called()
    with EvaluationCleanup() as scope:
        provider.bind_evaluation(scope)
        active = backends[-1]
        assert (active is original) == (outcome != "uncertain")
        schema = ProviderSchema(Places.schema)
        base = provider.select(
            compile_query_schema(schema.schema).target_relation(), schema
        )
        pd.testing.assert_frame_equal(base, records())
        after = select(second)
        assert after.location_id.tolist() == ["a", "B"]
    assert set(active.tables) == {"base"}
    active.read_parquet.assert_called_once()
    provider.close()

    fresh = Places(config, {})
    fresh.setup()
    with EvaluationCleanup() as scope:
        fresh.bind_evaluation(scope)
        pd.testing.assert_frame_equal(after, query(fresh)(second))
    fresh.close()


def test_concurrent_first_queries_share_complete_staging(
    source: Path, backends: list[ArrowBackend]
) -> None:
    provider = Places(ParquetConfig(path=str(source)), {})
    provider.setup()
    (backend,) = backends
    registered, release, started = Event(), Event(), Event()
    intervention = change("new", "a")
    select = query(provider)

    def pause_first(name: str, data: pa.Table) -> None:
        backend.register(name, data)
        if not registered.is_set():
            registered.set()
            assert release.wait(10)

    def concurrent_branch() -> gpd.GeoDataFrame:
        started.set()
        return select(intervention)

    backend.con.register = Mock(side_effect=pause_first)
    with EvaluationCleanup() as scope, ThreadPoolExecutor(2) as pool:
        provider.bind_evaluation(scope)
        first = pool.submit(select, intervention)
        assert registered.wait(10)
        second = pool.submit(concurrent_branch)
        try:
            assert started.wait(10)
            assert not second.done()
        finally:
            release.set()
        assert first.result().location_id.tolist() == ["b", "new"]
        pd.testing.assert_frame_equal(second.result(), first.result())
        assert backend.con.register.call_count == 2
    assert set(backend.tables) == {"base"}
    provider.close()


def test_cleanup_attempts_both_unregisters_and_retires_backend(
    source: Path, backends: list[ArrowBackend]
) -> None:
    provider = Places(ParquetConfig(path=str(source)), {})
    provider.setup()
    (backend,) = backends
    failures = [
        OSError("first unregister failed"),
        ValueError("second unregister failed"),
    ]
    backend.con.unregister.side_effect = failures

    def evaluate() -> None:
        with EvaluationCleanup() as scope:
            provider.bind_evaluation(scope)
            query(provider)(change("added", "a"))

    with pytest.raises(ExceptionGroup) as caught:
        evaluate()
    assert caught.value.exceptions == tuple(failures)
    assert all(provider.resource_name in exc.__notes__[0] for exc in failures)
    backend.disconnect.assert_called_once()
