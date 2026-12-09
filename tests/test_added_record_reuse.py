"""Cross-scenario reuse at exact-record and catalog-selection boundaries."""

from collections.abc import Callable
from dataclasses import replace
from pathlib import Path
from unittest.mock import Mock, call

import geopandas as gpd
import ibis.expr.types as ir
import pandas as pd
import pytest
from shapely.geometry import Point
from typing_extensions import override

from lyra.contracts.interventions import AcceptedIntervention
from lyra.contracts.provider_scope import EffectiveScope
from lyra.data.intervention_records import accepted_additions
from lyra.data.interventions import Intervention
from lyra.runtime import local, locations
from lyra.runtime.execution import GraphExecutionError
from lyra.runtime.local import LocalRunner
from lyra.runtime.results import ResultStore, RunResult
from lyra.runtime.session_memo import SessionMemo
from lyra.sdk import (
    Input,
    LocationDependency,
    Origin,
    PluginDefinition,
    location_operation,
    metric,
)
from lyra.sdk.managed_provider import ManagedLocationProvider
from lyra.sdk.provider_schema import ProviderSchema
from lyra.sdk.resources import IOConfig
from test_support.location_operations import Places
from tests.cache_helpers import SCHEMA
from tests.frame_assertions import assert_logical_equal
from tests.metric_execution_helpers import schema
from tests.sqlite_helpers import Database, database

__all__ = ["database"]
pytestmark = pytest.mark.usefixtures("database")


def plans() -> tuple[Intervention, Intervention]:
    rows = gpd.GeoDataFrame(
        {"location_id": ["Oak", "Pine"], "count": [20, 35]},
        geometry=[Point(1, 2), Point(5, 2)],
        crs=4326,
    )
    both = Intervention(id="expanded", catalog="schools", revision="1", add=rows)
    return replace(both, id="initial", add=rows.iloc[:1]), both


def school_provider(trace: Mock, release: str = "1") -> type[Places]:
    class Schools(Places, ManagedLocationProvider):
        id = "schools"
        origins = (Origin(id="school-register", revision=release),)

        @override
        def existing_ids(self, ids: list[str]) -> set[str]:
            trace.membership(ids)
            return {"Oak"}.intersection(ids) if release == "2" else set()

        @override
        def select_effective(
            self,
            expression: ir.Table,
            schema: ProviderSchema,
            intervention: AcceptedIntervention,
        ) -> gpd.GeoDataFrame:
            # The fixed baseline is empty and the selector requests every row.
            return accepted_additions(intervention)

    return Schools


def test_exact_capacity_validates_each_plan_and_reuses_matching_rows(
    tmp_path: Path,
) -> None:
    trace = Mock()

    @metric(
        name="capacity",
        description="Read capacity for each school",
        granularity="per_location",
        inputs={"schools": LocationDependency(provider="schools", primary=True)},
        outputs={"rows": schema()},
    )
    def capacity(schools: gpd.GeoDataFrame) -> pd.DataFrame:
        trace.capacity(schools.location_id.tolist())
        return pd.DataFrame(
            {
                "location_id": schools.location_id,
                "row_key": "capacity",
                "value": schools["count"],
            }
        )

    def runner(release: str) -> LocalRunner:
        return LocalRunner.from_definitions(
            {
                "test": PluginDefinition(
                    metrics=[capacity],
                    resources={"schools": school_provider(trace, release)},
                )
            },
            result_store_path=tmp_path / "results",
        )

    local = runner("1")
    oak, both = plans()

    def run(plan: Intervention, *ids: str, reuse: bool = True) -> RunResult:
        return local.run(
            "capacity",
            inputs={"schools": {"provider": "schools", "ids": list(ids)}},
            interventions=[plan],
            reuse=reuse,
        )

    first = run(oak, "Oak")
    second = run(both, "Oak")
    mixed = run(both, "Oak", "Pine")
    assert trace.membership.call_args_list == [call(["Oak"]), call(["Oak", "Pine"])]
    assert trace.capacity.call_args_list == [call(["Oak"]), call(["Pine"])]
    assert mixed.tables["rows"].set_index("location_id").value.to_dict() == {
        "Oak": 20,
        "Pine": 35,
    }
    for plan, result, ids in (
        (oak, first, ["Oak"]),
        (both, second, ["Oak"]),
        (both, mixed, ["Oak", "Pine"]),
    ):
        fresh = run(plan, *ids, reuse=False)
        assert_logical_equal(
            result.tables["rows"].sort_values("location_id").reset_index(drop=True),
            fresh.tables["rows"].sort_values("location_id").reset_index(drop=True),
        )
        assert (
            result.metadata.location_inputs["schools"].provider_scope
            == result.report.intervention_validations[0].scope
        )

    mixed.metadata.store_path.touch()
    with ResultStore.open(mixed.metadata.store_path) as retained:
        rows = retained.read_location_input(mixed.report.job_id, "schools")
        assert rows.set_index("location_id")["count"].to_dict() == {
            "Oak": 20,
            "Pine": 35,
        }

    assert oak.add is not None
    assert run(replace(oak, add=oak.add.assign(count=21)), "Oak").tables[
        "rows"
    ].value.tolist() == [21]
    trace.reset_mock()
    moved = oak.add.set_geometry(gpd.GeoSeries([Point(2, 2)], crs=oak.add.crs))
    run(replace(oak, add=moved), "Oak")
    trace.capacity.assert_called_once_with(["Oak"])
    trace.reset_mock()
    local = runner("2")
    with pytest.raises(GraphExecutionError, match=r"already exist.*Oak"):
        run(oak, "Oak")
    trace.membership.assert_called_once_with(["Oak"])
    trace.capacity.assert_not_called()


@pytest.mark.parametrize(("nearby", "expected"), [(True, [20, 20]), (False, [20, 55])])
def test_catalog_selection_controls_score(
    tmp_path: Path, database: Database, *, nearby: bool, expected: list[int]
) -> None:
    trace = Mock()

    def all_candidates(_blocks: gpd.GeoDataFrame, target: ir.Table) -> ir.Table:
        return target

    @location_operation(
        name="select_schools",
        description="Select schools for each block",
        inputs={"blocks": LocationDependency(provider=Places.id)},
        target_provider="schools",
        target_selector=all_candidates,
    )
    def select_schools(blocks: gpd.GeoDataFrame, candidates: gpd.GeoDataFrame) -> dict:
        groups = {
            key: tuple(
                school
                for school, point in zip(
                    candidates.location_id, candidates.geometry, strict=True
                )
                if not nearby or origin.distance(point) <= 1
            )
            for key, origin in zip(blocks.location_id, blocks.geometry, strict=True)
        }
        trace.mapping(groups)
        return groups

    @metric(
        name="score",
        description="Total capacity of selected schools",
        inputs={
            "blocks": LocationDependency(provider=Places.id),
            "schools": LocationDependency(operation="select_schools").bind(
                blocks=Input("blocks")
            ),
        },
        outputs={"rows": SCHEMA},
    )
    def score(blocks: gpd.GeoDataFrame, schools: gpd.GeoDataFrame) -> pd.DataFrame:
        assert set(schools.source_location_id) == set(blocks.location_id)
        trace.score(
            tuple(zip(schools.source_location_id, schools.location_id, strict=True))
        )
        return pd.DataFrame({"value": [int(schools["count"].sum())]})

    local = LocalRunner.from_definitions(
        {
            "test": PluginDefinition(
                metrics=[score],
                location_operations=[select_schools],
                resources={"blocks": Places, "schools": school_provider(trace)},
            )
        },
        result_store_path=tmp_path / "results",
    )

    def run(plan: Intervention, *, reuse: bool) -> RunResult:
        return local.run(
            "score",
            inputs={"blocks": {"provider": Places.id, "ids": ["block"]}},
            interventions=[plan],
            reuse=reuse,
        )

    results = [run(plan, reuse=True) for plan in plans()]
    assert [result.tables["rows"].value.item() for result in results] == expected
    assert trace.mapping.call_count == trace.score.call_count == 2
    for node in ("select_schools", "score"):
        keys = {
            row["value_key"]
            for row in database.rows["stored_results"]
            if row["node_id"] == node
        }
        assert len(keys) == 2
    if nearby:
        assert trace.score.call_args_list == [call((("block", "Oak"),))] * 2
    for plan, result in zip(plans(), results, strict=True):
        renamed = replace(plan, id="new-label")
        published = run(renamed, reuse=False)
        assert_logical_equal(result.tables["rows"], published.tables["rows"])
        published.metadata.store_path.touch()
        with ResultStore.open(published.metadata.store_path) as reader:
            for saved, label in ((published, renamed.id), (result, plan.id)):
                scope = (
                    reader.describe(saved.report.job_id)
                    .location_inputs["schools"]
                    .provider_scope
                )
                assert isinstance(scope, EffectiveScope)
                assert scope.intervention.id == label


def test_fresh_session_reads_published_addition(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def measure(name: str) -> Callable:
        @metric(
            name=name,
            description="Read school capacity",
            inputs={"schools": LocationDependency(provider="schools")},
            outputs={"rows": SCHEMA},
        )
        def capacity(schools: gpd.GeoDataFrame) -> pd.DataFrame:
            return pd.DataFrame({"value": [schools["count"].sum()]})

        return capacity

    runner = LocalRunner.from_definitions(
        {
            "p": PluginDefinition(
                metrics=[measure("one"), measure("two")],
                resources={"schools": school_provider(Mock())},
            )
        },
        result_store_path=tmp_path / "results",
    )
    initial, expanded = plans()
    inputs = {"schools": {"provider": "schools", "ids": ["Oak"]}}
    runner.run("one", inputs=inputs, interventions=[initial])
    decode = Mock(wraps=locations.decode_additions)
    monkeypatch.setattr(locations, "decode_additions", decode)
    with runner.session() as session:
        result = session.evaluate("two", inputs=inputs, interventions=[expanded])
        assert result.tables["rows"].value.tolist() == [20]
        decode.assert_not_called()
        session.evaluate("two", inputs=inputs, interventions=[expanded], reuse=False)
        decode.assert_called_once()


def test_added_record_lookup_metadata_scales_with_record_count(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    @metric(
        name="count",
        description="Count schools",
        inputs={"schools": LocationDependency(provider="schools")},
        outputs={"rows": SCHEMA},
    )
    def count(schools: gpd.GeoDataFrame) -> pd.DataFrame:
        return pd.DataFrame({"value": [len(schools)]})

    runner = LocalRunner.from_definitions(
        {
            "p": PluginDefinition(
                metrics=[count], resources={"schools": school_provider(Mock())}
            )
        },
        result_store_path=tmp_path / "results",
    )
    provider = runner.catalog.provider_registry["schools"]

    def lookup_bytes(size: int) -> int:
        ids = [f"school-{i:04}" for i in range(size)]
        proposal = Intervention(
            id="addition",
            revision="1",
            catalog="schools",
            add=Places(IOConfig(), {}).resolve(ids),
        )
        memo = SessionMemo(2**25)
        admission = Mock(wraps=memo.put)
        with monkeypatch.context() as patch:
            patch.setattr(local, "SessionMemo", Mock(return_value=memo))
            patch.setattr(memo, "put", admission)
            with runner.session() as session:
                result = session.evaluate(
                    "count",
                    inputs={"schools": {"provider": "schools", "ids": ids}},
                    interventions=[proposal],
                )
                assert result.tables["rows"].value.item() == size
        # Measure the combined retrieval metadata, excluding the shared provider.
        checks = [
            entry.kwargs["durable"]
            for entry in admission.call_args_list
            if len(entry.args) > 1
            and isinstance(entry.args[1], gpd.GeoDataFrame)
            and entry.kwargs.get("durable")
        ]
        assert checks
        footprint = SessionMemo(2**28)
        footprint.put("lookups", checks, shared=(provider,))
        return footprint.used

    # A scenario-wide copy for each record would grow quadratically.
    assert lookup_bytes(128) < 6 * lookup_bytes(32)
