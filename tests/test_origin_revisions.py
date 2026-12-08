"""Read immutable releases across runs and reopen independent captured reads."""

from pathlib import Path
from typing import Any

import geopandas as gpd
import pandas as pd
import pytest
from typing_extensions import override

from lyra.contracts.metric_scope import Granularity
from lyra.data.interventions import Intervention
from lyra.runtime.local import LocalRunner
from lyra.runtime.results import ResultStore, RunResult
from lyra.sdk import (
    Dependency,
    LocationDependency,
    Origin,
    PluginDefinition,
    location_operation,
    metric,
)
from test_support.location_operations import Places
from tests.cache_helpers import SCHEMA
from tests.metric_execution_helpers import schema
from tests.sqlite_helpers import database

__all__ = ["database"]


@pytest.mark.parametrize("granularity", ["full", "per_location"])
def test_independent_releases(tmp_path: Path, granularity: Granularity) -> None:
    calls = []

    class Schools(Places):
        id = "schools"
        origins = (Origin(id="schools", revision="September"),)

        @override
        def resolve(self, ids: list[str]) -> gpd.GeoDataFrame:
            calls.append(self.id)
            return super().resolve(ids)

    class Streets(Schools):
        id = "streets"

    def run(network: str | None, options: dict[str, Any], path: Path) -> RunResult:
        class Network(Streets):
            origins = (Origin(id="network", revision=network),)
            code_revision = None

            @override
            def resolve(self, ids: list[str]) -> gpd.GeoDataFrame:
                value = {"June": 1, "July": 2}.get(network or "", len(calls))
                return super().resolve(ids).assign(count=value)

        @location_operation(
            name="nearby",
            description="Reachable streets",
            inputs={"schools": LocationDependency(provider="schools")},
            target_provider="streets",
            canonical=True,
            **options,
        )
        def nearby(schools: gpd.GeoDataFrame) -> dict:
            calls.append("nearby")
            return dict.fromkeys(schools.location_id, ("nearby-street",))

        @metric(
            name="score",
            description="Score the reachable streets",
            granularity=granularity,
            inputs={"streets": LocationDependency(provider="streets", primary=True)},
            outputs={"data": schema()},
            **options,
        )
        def score(streets: gpd.GeoDataFrame) -> pd.DataFrame:
            calls.append("score")
            return pd.DataFrame(
                {
                    "location_id": streets.location_id,
                    "row_key": "score",
                    "value": streets["count"],
                }
            )

        runner = LocalRunner.from_definitions(
            {
                "test": PluginDefinition(
                    metrics=[score],
                    location_operations=[nearby],
                    resources={"schools": Schools, "streets": Network},
                )
            },
            result_store_path=path,
        )
        return runner.run(
            "score", inputs={"streets": {"provider": "schools", "ids": ["a"]}}
        )

    path = tmp_path / "values"
    assert run("June", {}, path).tables["data"].value.tolist() == [1]
    calls.clear()
    Schools.code_revision = None
    assert run("June", {"code_revision": None}, path).tables["data"].value.tolist() == [
        1
    ]
    assert calls == []
    july = run("July", {}, path)
    assert calls == ["nearby", "streets", "score"]
    assert {
        origin.identity for node in july.report.nodes for origin in node.origins
    } == {("schools", "September"), ("network", "July")}
    pd.testing.assert_frame_equal(
        july.tables["data"], run("July", {}, tmp_path / "fresh").tables["data"]
    )
    calls.clear()
    Schools.code_revision = "2"
    run("July", {}, path)
    assert calls == ["schools", "nearby", "score"]
    calls.clear()
    live = [run(None, {}, path) for _ in range(2)]
    assert calls == ["nearby", "streets", "score"] * 2
    assert live[0].tables["data"].value.item() != live[1].tables["data"].value.item()


@pytest.mark.usefixtures("database")
@pytest.mark.parametrize("budget", [0, 268435456])
def test_unversioned_provider_captures_and_membership(
    tmp_path: Path, budget: int
) -> None:
    capacities = iter([400, 401, 450, 451])
    membership = []

    class Schools(Places):
        id = "schools"
        origins = (Origin(id="schools"),)

        @override
        def existing_ids(self, ids: list[str]) -> set[str]:
            membership.append(ids)
            return set(ids)

        @override
        def resolve(self, ids: list[str]) -> gpd.GeoDataFrame:
            return super().resolve(ids).assign(count=next(capacities))

    @metric(
        name="capacity",
        description="Read school capacity",
        inputs={"first": LocationDependency(provider="schools")},
        outputs={"data": SCHEMA},
    )
    def capacity(first: gpd.GeoDataFrame) -> pd.DataFrame:
        return pd.DataFrame({"value": first["count"]})

    @metric(
        name="comparison",
        description="Compare observed capacities",
        inputs={
            "first": LocationDependency(provider="schools"),
            "second": LocationDependency(provider="schools"),
            "shared": Dependency("data", producer="capacity"),
        },
        outputs={"data": SCHEMA},
    )
    def comparison(
        first: gpd.GeoDataFrame, second: gpd.GeoDataFrame, shared: pd.DataFrame
    ) -> pd.DataFrame:
        assert first["count"].tolist() == shared.value.tolist()
        return pd.DataFrame({"value": [first["count"].item(), second["count"].item()]})

    path = tmp_path / "values"
    runner = LocalRunner.from_definitions(
        {
            "test": PluginDefinition(
                metrics=[capacity, comparison], resources={"schools": Schools}
            )
        },
        session_cache_bytes=budget,
        result_store_path=path,
    )
    selection = {"provider": "schools", "ids": ["a"]}
    with runner.session() as session:
        trials = [
            session.evaluate(
                "comparison",
                inputs={"first": selection, "second": selection},
                interventions=[
                    Intervention(
                        catalog="schools", id="close", revision="1", remove=["b"]
                    )
                ],
            )
            for _ in range(2)
        ]
        runs = [session.publish(trial) for trial in reversed(trials)]
    assert membership == [["b"], ["b"]]
    path.touch()  # The in-process store fake does not create a database file.
    with ResultStore.open(path) as reader:
        for result, expected in zip(runs, ([450, 451], [400, 401]), strict=True):
            assert result.tables["data"].value.tolist() == expected
            assert {o.identity for n in result.report.nodes for o in n.origins} == {
                ("schools", None)
            }
            assert (
                reader.read_table(result.report.job_id, "data").value.tolist()
                == expected
            )
            assert [
                reader.read_location_input(result.report.job_id, name)["count"].item()
                for name in ("first", "second")
            ] == expected


@pytest.mark.usefixtures("database")
def test_direct_unversioned_metric_shared_then_refreshed(tmp_path: Path) -> None:
    values = iter([10, 20])

    @metric(
        name="sample",
        description="Read live sample",
        origins=[Origin(id="network")],
        outputs={"data": SCHEMA},
    )
    def sample() -> pd.DataFrame:
        return pd.DataFrame({"value": [next(values)]})

    @metric(
        name="score",
        description="Combine shared sample",
        outputs={"data": SCHEMA},
        inputs={
            key: Dependency("data", producer="sample") for key in ("left", "right")
        },
    )
    def score(left: pd.DataFrame, right: pd.DataFrame) -> pd.DataFrame:
        return left + right

    path = tmp_path / "values"
    runner = LocalRunner.from_definitions(
        {"test": PluginDefinition(metrics=[sample, score])}, result_store_path=path
    )
    runs = [runner.run("score") for _ in range(2)]
    path.touch()  # The in-process store fake does not create a database file.
    with ResultStore.open(path) as reader:
        assert [
            reader.read_table(run.report.job_id, "data").value.item() for run in runs
        ] == [20, 40]
