"""Named consumers share complete producer units as membership becomes known."""

from collections import Counter
from pathlib import Path

import geopandas as gpd
import pandas as pd
import pytest
from pydantic import Field
from typing_extensions import override

from lyra.contracts.metric_scope import Granularity
from lyra.runtime.local import LocalRunner
from lyra.sdk import (
    Dependency,
    Input,
    LocationDependency,
    Origin,
    PluginDefinition,
    location_operation,
    metric,
)
from lyra.sdk.parameters import MetricParameters
from test_support.location_operations import Places
from tests.metric_execution_helpers import schema
from tests.provider_execution_helpers import provider_execution_definitions


@pytest.mark.parametrize("limit", [1, 2])
@pytest.mark.parametrize("policy", ["full", "per_location"])
@pytest.mark.parametrize("reverse", [False, True])
def test_overlapping_producer_bindings(
    tmp_path: Path, policy: Granularity, limit: int, *, reverse: bool
) -> None:
    visited = []
    mapped = []

    @location_operation(
        name="neighbors",
        description="Related places",
        granularity="per_location",
        inputs={"places": LocationDependency(provider="source")},
        target_provider="target",
    )
    def neighbors(places: gpd.GeoDataFrame) -> dict:
        mapped.extend(places.location_id)
        return {k: (("shared", k) if k != "B" else ()) for k in places.location_id}

    @metric(
        name="measure",
        description="Measure places",
        granularity=policy,
        inputs={
            "places": LocationDependency(provider="source", primary=True),
            "references": LocationDependency(provider="target"),
            "near": LocationDependency(operation="neighbors").bind(
                places=Input("places")
            ),
        },
        outputs={"counts": schema(), "matches": schema()},
    )
    def measure(
        places: gpd.GeoDataFrame, references: gpd.GeoDataFrame, near: gpd.GeoDataFrame
    ) -> dict:
        visited.extend(places.location_id)
        ids = set(places.location_id)
        assert set(zip(near.source_location_id, near.location_id, strict=True)) == {
            (k, target) for k in ids - {"B"} for target in ("shared", k)
        }
        value = len(references) + (sum(map(ord, ids)) if policy == "full" else 0)
        counts = pd.DataFrame(
            {"location_id": places.location_id, "row_key": "one", "value": value}
        )
        return {"counts": counts, "matches": counts.loc[counts.location_id != "B"]}

    @metric(
        name="summary",
        description="Expose measured rows",
        inputs={
            "places": LocationDependency(provider="source", primary=True),
            "references": LocationDependency(provider="target"),
            "counts": Dependency("counts", producer="measure"),
            "matches": Dependency("matches", producer="measure"),
        },
        outputs={"counts": schema(), "matches": schema()},
    )
    def summary(
        places: gpd.GeoDataFrame,
        references: gpd.GeoDataFrame,
        counts: pd.DataFrame,
        matches: pd.DataFrame,
    ) -> dict:
        assert set(counts.location_id) == set(places.location_id)
        assert (counts.value >= len(references)).all()
        return {"counts": counts, "matches": matches}

    runner = LocalRunner.from_definitions(
        {
            "providers": provider_execution_definitions([])["providers"],
            "metrics": PluginDefinition(
                metrics=[measure, summary], location_operations=[neighbors]
            ),
        },
        result_store_path=tmp_path / "values",
        max_parallel_metrics=limit,
    )

    def target(ids: str, references: str) -> dict:
        return {
            "metric": "summary",
            "inputs": {
                "places": {"provider": "source", "ids": list(ids)},
                "references": {"provider": "target", "ids": list(references)},
            },
        }

    targets = {"ab": target("AB", "X"), "bc": target("BC", "X")}
    if reverse:
        targets = dict(reversed(targets.items()))
    targets["changed"] = target("BC", "XY")
    with runner.session() as session:
        result = session.evaluate(targets=targets, reuse=False)
        assert Counter(visited) == Counter(
            "ABCBC" if policy == "per_location" else "ABBCBC"
        )
        assert Counter(mapped) == Counter("ABC")
        for name, request in targets.items():
            expected = session.evaluate(
                "summary", inputs=request["inputs"], reuse=False
            )
            actual = result.targets[name].tables
            assert actual.keys() == expected.tables.keys() == {"counts", "matches"}
            for output, table in expected.tables.items():
                pd.testing.assert_frame_equal(
                    actual[output].sort_values("location_id").reset_index(drop=True),
                    table.sort_values("location_id").reset_index(drop=True),
                )
            ids = request["inputs"]["places"]["ids"]
            value = len(request["inputs"]["references"]["ids"]) + (
                sum(map(ord, ids)) if policy == "full" else 0
            )
            assert actual["counts"].value.tolist() == [value] * len(ids)
            assert set(actual["matches"].location_id) == set(ids) - {"B"}


def test_independent_unversioned_reads_do_not_share_partitions(tmp_path: Path) -> None:

    observed = []

    class Changing(Places):
        id = "changing"
        origins = (Origin(id="live"),)

        @override
        def resolve(self, ids: list[str]) -> gpd.GeoDataFrame:
            frame = super().resolve(ids).assign(count=len(observed) + 1)
            observed.append(frame)
            return frame

    @metric(
        name="capacity",
        description="Captured capacity",
        granularity="per_location",
        inputs={"places": LocationDependency(provider="changing", primary=True)},
        outputs={"rows": schema()},
    )
    def capacity(places: gpd.GeoDataFrame) -> pd.DataFrame:
        return pd.DataFrame(
            {
                "location_id": places.location_id,
                "row_key": "one",
                "value": places["count"],
            }
        )

    runner = LocalRunner.from_definitions(
        {
            "test": PluginDefinition(
                metrics=[capacity], resources={"changing": Changing}
            )
        },
        result_store_path=tmp_path / "values",
    )
    with runner.session() as session:
        result = session.evaluate(
            targets={
                ids: {
                    "metric": "capacity",
                    "inputs": {"places": {"provider": "changing", "ids": list(ids)}},
                }
                for ids in ("AB", "BC")
            },
            reuse=False,
        )
    expected = [
        int(frame.set_index("location_id").loc["B", "count"])
        for frame in observed
        if "B" in set(frame.location_id)
    ]
    actual = []
    for ids in ("AB", "BC"):
        rows = result.targets[ids].tables["rows"].set_index("location_id")
        assert set(rows.index) == set(ids)
        actual.append(rows.loc["B", "value"])
    assert len(set(expected)) == 2
    assert Counter(actual) == Counter(expected)


class Owners(MetricParameters):
    ids: list[str] = Field(description="Owners to select")


def test_consumers_project_one_complete_producer_binding(tmp_path: Path) -> None:
    calls = []

    @location_operation(
        name="owners",
        description="Select owners",
        inputs={"places": LocationDependency(provider="source")},
        target_provider="target",
    )
    def owners(places: gpd.GeoDataFrame, *, parameters: Owners) -> dict:
        return {k: (k,) if k in parameters.ids else () for k in places.location_id}

    @metric(
        name="total",
        description="Measure the original binding",
        inputs={
            "places": LocationDependency(provider="source"),
            "owners": LocationDependency(
                operation="owners", primary=True, parameters={"ids": list("ABC")}
            ).bind(places=Input("places")),
        },
        outputs={"rows": schema()},
    )
    def total(places: gpd.GeoDataFrame, owners: gpd.GeoDataFrame) -> pd.DataFrame:
        calls.append(set(places.location_id))
        return pd.DataFrame(
            {
                "location_id": owners.location_id,
                "row_key": "total",
                "value": len(places),
            }
        )

    @metric(
        name="view",
        description="View selected owners",
        granularity="per_location",
        inputs={
            "places": LocationDependency(provider="source"),
            "selected": LocationDependency(
                operation="owners",
                primary=True,
                parameters={"ids": Input("parameters.ids")},
            ).bind(places=Input("places")),
            "rows": Dependency("rows", producer="total"),
        },
        outputs={"rows": schema()},
    )
    def view(
        places: gpd.GeoDataFrame,
        selected: gpd.GeoDataFrame,
        rows: pd.DataFrame,
        parameters: Owners,
    ) -> pd.DataFrame:
        assert set(rows.location_id) == set(selected.location_id)
        assert set(places.location_id) == set(selected.source_location_id)
        assert set(selected.location_id) <= set(parameters.ids)
        return rows

    runner = LocalRunner.from_definitions(
        {
            "providers": provider_execution_definitions([])["providers"],
            "metrics": PluginDefinition(
                metrics=[total, view], location_operations=[owners]
            ),
        },
        result_store_path=tmp_path / "values",
    )
    with runner.session() as session:
        result = session.evaluate(
            targets={
                ids: {
                    "metric": "view",
                    "inputs": {"places": {"provider": "source", "ids": list("ABC")}},
                    "parameters": {"ids": list(ids)},
                }
                for ids in ("AB", "BC")
            },
            reuse=False,
        )
    assert calls == [set("ABC")]
    for ids in ("AB", "BC"):
        assert dict(
            result.targets[ids].tables["rows"].set_index("location_id").value
        ) == dict.fromkeys(ids, 3)
