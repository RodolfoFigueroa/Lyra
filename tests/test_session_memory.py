from functools import partial
from pathlib import Path
from unittest.mock import Mock, call

import geopandas as gpd
import pandas as pd
import pytest
from shapely.geometry import LineString

from lyra.contracts.config import WorkerConfig
from lyra.data.interventions import Intervention
from lyra.runtime import local
from lyra.runtime.local import LocalRunner
from lyra.runtime.metric_tables import MetricTables
from lyra.runtime.operation_pairs import OperationPairs
from lyra.runtime.provider_records import ProviderRecords
from lyra.runtime.results import ResultStore
from lyra.runtime.session_memo import SessionMemo
from lyra.runtime.sqlite_store import SQLiteStore
from lyra.sdk import LocationDependency, PluginDefinition, metric
from test_support.location_operations import Places
from tests.cache_helpers import SCHEMA
from tests.location_cache_graph import SELECTION, setup_graph
from tests.metric_execution_helpers import schema
from tests.sqlite_helpers import database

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
    assert memo.get("b", gpd.GeoDataFrame) is None
    assert memo.get("a", gpd.GeoDataFrame) is small
    assert memo.get("c", gpd.GeoDataFrame) is small
    assert memo.used == charge * 2
    memo.clear()
    assert memo.used == 0


@pytest.mark.usefixtures("database")
def test_complete_ram_hits_precede_durable_lookup(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    membership = Mock(return_value={"x"})
    monkeypatch.setattr(Places, "existing_ids", lambda _self, ids: membership(ids))
    runner, _, _, events, seen, _ = setup_graph(tmp_path)
    memo = SessionMemo(268435456)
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
        assert memo.used > 0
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
        (build(session_cache_bytes=0), [1, 2, 3]),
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


@pytest.mark.usefixtures("database")
def test_partial_ram_hit_publishes_selected_partition(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    work = []

    @metric(
        name="capacity",
        description="Capacity by location",
        granularity="per_location",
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
    runner = LocalRunner(
        ["sample"], result_store_path=path, session_cache_bytes=1_000_000
    )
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
