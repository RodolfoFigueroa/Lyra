from contextlib import nullcontext
from functools import partial
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Literal
from unittest.mock import Mock, call

import geopandas as gpd
import pandas as pd
import pytest
from shapely.geometry import LineString

from lyra.contracts.config import WorkerConfig
from lyra.contracts.errors import ExecutionPersistenceError
from lyra.data.interventions import Intervention
from lyra.runtime import local, session_memo
from lyra.runtime.local import LocalRunner
from lyra.runtime.metric_tables import MetricTables
from lyra.runtime.operation_pairs import OperationPairs
from lyra.runtime.provider_records import ProviderRecords
from lyra.runtime.results import ResultStore
from lyra.runtime.session_memo import MemoOwner, SessionMemo
from lyra.runtime.sqlite_store import SQLiteStore
from lyra.sdk import LocationDependency, PluginDefinition, metric
from test_support.location_operations import Places
from tests.cache_helpers import SCHEMA
from tests.location_cache_graph import SELECTION, setup_graph
from tests.metric_execution_helpers import schema
from tests.sqlite_helpers import Database, database, fail_insert

__all__ = ["database"]


def test_budget_charges_payloads_and_refreshes_lru() -> None:
    def frame(size: int) -> gpd.GeoDataFrame:
        return gpd.GeoDataFrame(
            {"name": ["x" * size]},
            index=["i" * size],
            geometry=[LineString([(x, 0) for x in range(size)])],
        )

    small, large = frame(2), frame(1000)
    probe = SessionMemo(268435456)
    probe.put("a", small)
    charge = probe.used
    probe.put("b", large)
    assert probe.used - charge >= charge + (1000 - 2) * 18
    memo = SessionMemo(2 * charge)
    for key in ("a", "b"):
        memo.put(key, small)
    assert memo.get("a", gpd.GeoDataFrame) is small
    memo.put("c", small)
    memo.put("oversized", large)
    restored = memo.get("oversized", gpd.GeoDataFrame)
    assert restored is not None
    pd.testing.assert_frame_equal(restored, large)
    assert memo.get("b", gpd.GeoDataFrame) is None
    assert memo.get("a", gpd.GeoDataFrame) is small
    assert memo.get("c", gpd.GeoDataFrame) is small
    assert memo.used == charge * 2
    memo.clear()
    assert memo.used == 0


@pytest.mark.usefixtures("database")
@pytest.mark.parametrize("budget", [0, 268435456])
def test_session_hits_precede_durable_lookup(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, budget: int
) -> None:
    membership = Mock(return_value={"x"})
    monkeypatch.setattr(Places, "existing_ids", lambda _self, ids: membership(ids))
    runner, _, _, events, seen, _ = setup_graph(tmp_path)
    memo = SessionMemo(budget)
    make_memo = Mock(return_value=memo)
    monkeypatch.setattr(local, "SessionMemo", make_memo)
    with runner.session() as session:
        make_memo.assert_called_once_with(268435456)
        evaluate = partial(
            session.evaluate,
            "root",
            inputs=SELECTION,
            interventions=[
                Intervention(
                    catalog="cache_source", id="plan", revision="1", remove=["x"]
                )
            ],
        )
        first = evaluate()
        assert first.report.intervention_validations[0].membership_lookup == "executed"
        first.tables["root"].loc[0, "value"] = 99
        seen[0].loc[:, "count"] = 99
        evaluate(reuse=False)
        assert events == ["make", "source", "a"] * 2
        with monkeypatch.context() as patch:
            for cls, method in (
                (MetricTables, "lookup"),
                (ProviderRecords, "lookup"),
                (OperationPairs, "lookup"),
                (SQLiteStore, "has_intervention_validation"),
            ):
                patch.setattr(cls, method, Mock(side_effect=AssertionError(method)))
            last = evaluate()
        assert last.tables["root"].value.tolist() == [1]
        assert last.report.intervention_validations[0].membership_lookup == "skipped"
        assert membership.call_args_list == [call(["x"])] * 2
        assert events == ["make", "source", "a"] * 2
        with monkeypatch.context() as patch:
            patch.setattr(ProviderRecords, "lookup", Mock(side_effect=AssertionError))
            evaluate(parameters={"label": "b"})
        assert events[-1] == "b"
        assert seen[-1]["count"].tolist() == [2]
        session.publish(last)
        assert bool(memo.used) == bool(budget)
    assert memo.used == 0
    events.clear()
    runner.run("source")
    assert not events


@pytest.mark.usefixtures("database")
def test_runner_session_budget_and_bypass(tmp_path: Path) -> None:
    calls = []

    @metric(name="sample", description="Sample", outputs={"data": SCHEMA})
    def sample() -> pd.DataFrame:
        calls.append(1)
        return pd.DataFrame({"value": [len(calls)]})

    plugins = {"p": PluginDefinition(metrics=[sample])}
    assert WorkerConfig().session_cache_bytes == 268435456
    assert WorkerConfig(session_cache_bytes=0).session_cache_bytes == 0
    with pytest.raises(ValueError, match="session_cache_bytes"):
        WorkerConfig(session_cache_bytes=-1)
    with pytest.raises(ValueError, match="session_cache_bytes"):
        LocalRunner.from_definitions(plugins, session_cache_bytes=-1)
    build = partial(
        LocalRunner.from_definitions, plugins, result_store_path=tmp_path / "results"
    )
    for runner, expected in (
        (build(), [1, 2, 1]),
        (build(session_cache_bytes=0), [1, 2, 1]),
    ):
        calls.clear()
        with runner.session() as session:
            results = [
                session.evaluate("sample", reuse=flag) for flag in (True, False, True)
            ]
        assert [item.tables["data"].value.item() for item in results] == expected
        with runner.session() as session:
            assert session.evaluate("sample").tables["data"].value.item() > max(
                expected
            )


def capacity_runner(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    granularity: Literal["full", "per_location"],
    *,
    budget: int = 1_000_000,
) -> tuple[LocalRunner, list[tuple[str, ...]]]:
    work = []

    @metric(
        name="capacity",
        description="Capacity by location",
        granularity=granularity,
        inputs={"places": LocationDependency(provider=Places.id, primary=True)},
        outputs={"data": schema()},
    )
    def capacity(places: gpd.GeoDataFrame) -> pd.DataFrame:
        work.append(tuple(places.location_id))
        return pd.DataFrame(
            {
                "location_id": places.location_id,
                "row_key": "count",
                "value": places["count"],
            }
        )

    definition = PluginDefinition(metrics=[capacity], resources={"places": Places})
    monkeypatch.setattr(
        local, "load_installed_plugin_definition", lambda _name: definition
    )
    path = tmp_path / "store"
    runner = LocalRunner(["sample"], result_store_path=path, session_cache_bytes=budget)
    return runner, work


@pytest.mark.usefixtures("database")
@pytest.mark.parametrize("budget", [0, 1_000_000], ids=["spill", "ram"])
def test_partial_session_hit_publishes_selected_partition(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, budget: int
) -> None:
    runner, work = capacity_runner(tmp_path, monkeypatch, "per_location", budget=budget)
    path = tmp_path / "store"
    with runner.session() as session:
        for ids in (["a", "b"], ["b", "c"]):
            selected = session.evaluate(
                "capacity", inputs={"places": {"provider": Places.id, "ids": ids}}
            )
        saved = session.publish(selected)
    assert work == [("a", "b"), ("c",)]
    path.touch()
    with ResultStore.open(path) as reader:
        assert set(reader.read_table(saved.report.job_id, "data").location_id) == {
            "b",
            "c",
        }
        assert set(
            reader.read_location_input(saved.report.job_id, "places").location_id
        ) == {"b", "c"}


def test_eviction_drops_value_after_last_owner_expires() -> None:
    memo = SessionMemo(4096)
    owner = MemoOwner()
    with memo.evaluating(owner, Mock()):
        memo.put("a", bytes(2000))
    del owner
    with memo.evaluating(MemoOwner(), Mock()):
        memo.put("b", bytes(2000))
        assert memo.get("a", bytes) is None
    memo.clear()


def test_spill_failure_preserves_live_entry_and_charge(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    memo = SessionMemo(4096)
    with memo.evaluating(MemoOwner(), Mock()):
        memo.put("a", bytes(2000))
        charge = memo.used
        monkeypatch.setattr(Path, "write_bytes", Mock(side_effect=OSError("disk full")))
        with pytest.raises(OSError, match="disk full"):
            memo.put("b", bytes(2000))
        assert memo.used == charge
        assert memo.get("a", bytes) == bytes(2000)
        assert memo.get("b", bytes) is None
    memo.clear()


@pytest.mark.parametrize("exceptional", [False, True])
def test_shared_evicted_result_survives_retry_and_close(
    tmp_path: Path,
    database: Database,
    monkeypatch: pytest.MonkeyPatch,
    *,
    exceptional: bool,
) -> None:
    calls = []

    @metric(name="counter", description="Counter", outputs={"data": SCHEMA})
    def counter() -> pd.DataFrame:
        calls.append(1)
        return pd.DataFrame({"value": [len(calls)]})

    path = tmp_path / "results"
    runner = LocalRunner.from_definitions(
        {"example": PluginDefinition(metrics=[counter])}, result_store_path=path
    )
    memo = SessionMemo(1_000_000)
    monkeypatch.setattr(local, "SessionMemo", lambda _budget: memo)
    monkeypatch.setattr(
        session_memo, "TemporaryDirectory", partial(TemporaryDirectory, dir=tmp_path)
    )
    with (
        pytest.raises(RuntimeError, match="exceptional exit")
        if exceptional
        else nullcontext(),
        runner.session() as session,
    ):
        first = session.evaluate("counter")
        remaining = session.evaluate("counter")
        assert calls == [1]
        del first
        assert not list(tmp_path.glob("lyra-spill-*"))
        # Leave room for either complete evaluation individually, forcing LRU eviction.
        memo.budget = memo.used + 1024
        session.evaluate("counter", reuse=False)
        directories = list(tmp_path.glob("lyra-spill-*"))
        assert len(directories) == 1
        assert list(directories[0].iterdir())
        with monkeypatch.context() as patch:
            fail_insert(database, patch, "final_results", OSError("report write"))
            with pytest.raises(ExecutionPersistenceError):
                session.publish(remaining)
        saved = session.publish(remaining)
        if exceptional:
            msg = "exceptional exit"
            raise RuntimeError(msg)
    assert not directories[0].exists()
    assert not memo.used
    assert remaining.report == saved.report
    assert remaining.tables["data"].value.item() == 1
    path.touch()
    with ResultStore.open(path) as reader:
        assert (
            reader.read_result(remaining.report.job_id).tables["data"].value.item() == 1
        )


@pytest.mark.parametrize("granularity", ["per_location", "full"])
def test_eviction_spills_only_missing_complete_units(
    tmp_path: Path,
    database: Database,
    monkeypatch: pytest.MonkeyPatch,
    granularity: Literal["full", "per_location"],
) -> None:
    runner, _ = capacity_runner(tmp_path, monkeypatch, granularity)

    def inputs(*ids: str) -> dict:
        return {"places": {"provider": Places.id, "ids": list(ids)}}

    runner.run("capacity", inputs=inputs("a", "b"))
    # A single admission of this size fills RAM and forces all earlier units out.
    pressure = bytes(500_000)
    probe = SessionMemo(1_000_000)
    probe.put("pressure", pressure)
    memo = SessionMemo(probe.used)
    monkeypatch.setattr(local, "SessionMemo", lambda _budget: memo)
    with runner.session() as session:
        trial = session.evaluate("capacity", inputs=inputs("a", "b", "c"))
        with (
            SQLiteStore(tmp_path / "store", read_only=True) as store,
            memo.evaluating(MemoOwner(), store),
        ):
            memo.put("pressure", pressure)
        saved = session.publish(trial)
        # After filling RAM, only session spill can satisfy these typed memo reads.
        metric_parts = []
        record_ids = []
        for row in database.rows["stored_results"]:
            value = memo.get(row["value_key"], object)
            if isinstance(value, gpd.GeoDataFrame):
                record_ids.extend(value.location_id)
            elif value is not None:
                metric_parts.append(
                    tuple(
                        sorted(
                            part["location_id"]
                            for part in database.rows["stored_partitions"]
                            if part["value_key"] == row["value_key"]
                        )
                    )
                )
        assert record_ids == ["c"]
        assert metric_parts == (
            [("c",)] if granularity == "per_location" else [("a", "b", "c")]
        )
        assert set(saved.tables["data"].location_id) == {"a", "b", "c"}


def test_memo_budget_includes_durable_lookup_metadata() -> None:
    # Both admissions hold the same value, but the second owns a large lookup key.
    def lookup(key: str, store: SQLiteStore) -> bool:
        return store.has_intervention_validation(key)

    memo = SessionMemo(4096)
    memo.put("first", value=True)
    first_charge = memo.used
    memo.put("second", value=True, durable=partial(lookup, "x" * 8192))
    assert memo.get("second", bool) is True
    assert memo.get("first", bool) is True
    assert memo.used == first_charge
    memo.clear()
