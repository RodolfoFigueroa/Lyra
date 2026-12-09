"""Fixed projected planting sites on a versioned empty tree catalog."""

from dataclasses import dataclass, field
from pathlib import Path

import geopandas as gpd
import pandas as pd
import pandera.pandas as pa
from pandera.engines.geopandas_engine import Geometry
from shapely.geometry import Point
from typing_extensions import override

from lyra.data.interventions import Intervention
from lyra.runtime.local import EvaluationSession, LocalRunner
from lyra.runtime.results import EvaluationResult
from lyra.sdk import (
    Dependency,
    Input,
    LocationDependency,
    Origin,
    PluginDefinition,
    metric,
)
from lyra.sdk.locations import LocationProvider
from test_support.location_schema import contract, declaration
from test_support.native_providers import native_schema


class Trees(LocationProvider):
    id = "trees"
    origins = (Origin(id="planting-baseline", revision="1"),)
    schema = native_schema(contract(declaration()), "EPSG:3857")

    @override
    def existing_ids(self, ids: list[str]) -> set[str]:
        return set()

    @override
    def resolve(self, ids: list[str]) -> gpd.GeoDataFrame:
        assert not ids, "All selected trees must be supplied by the intervention"
        return gpd.GeoDataFrame({"location_id": []}, geometry=[], crs=3857)


@dataclass
class PlantingTrace:
    canopy_batches: list[list[str]] = field(default_factory=list)
    shade_inputs: list[gpd.GeoDataFrame] = field(default_factory=list)


def runner(path: Path, trace: PlantingTrace | None = None) -> LocalRunner:
    crowns = pa.DataFrameSchema(
        {
            "location_id": pa.Column(
                str, description="Column", metadata={"unit": None}
            ),
            "row_key": pa.Column(str, description="Column", metadata={"unit": None}),
            "geometry": pa.Column(
                Geometry(crs=3857),
                checks=pa.Check(lambda s: s.is_valid, name="valid_geometry"),
                description="Column",
                metadata={"unit": None},
            ),
        },
        strict=True,
        unique=["location_id", "row_key"],
    )

    @metric(
        name="canopy",
        description="Four-metre crown of each planted tree",
        granularity="per_location",
        inputs={"trees": LocationDependency(provider=Trees.id, primary=True)},
        outputs={"crowns": crowns},
    )
    def canopy(trees: gpd.GeoDataFrame) -> gpd.GeoDataFrame:
        if trace is not None:
            trace.canopy_batches.append(trees.location_id.tolist())
        return gpd.GeoDataFrame(
            {"location_id": trees.location_id, "row_key": "crown"},
            geometry=trees.geometry.buffer(4, quad_segs=8),
        )

    @metric(
        name="shade",
        description="Area of the union of all selected crowns in square metres",
        inputs={
            "sites": LocationDependency(provider=Trees.id),
            "crowns": Dependency("crowns", producer="canopy").bind(
                trees=Input("sites")
            ),
        },
        outputs={
            "area": pa.DataFrameSchema(
                {
                    "square_metres": pa.Column(
                        float, description="Column", metadata={"unit": None}
                    )
                },
                strict=True,
            )
        },
    )
    def shade(sites: gpd.GeoDataFrame, crowns: gpd.GeoDataFrame) -> pd.DataFrame:
        if trace is not None:
            assert set(sites.location_id) == set(crowns.location_id)
            trace.shade_inputs.append(crowns)
        return pd.DataFrame({"square_metres": [crowns.geometry.union_all().area]})

    return LocalRunner.from_definitions(
        {
            "planting": PluginDefinition(
                metrics=[canopy, shade], resources={"trees": Trees}
            )
        },
        result_store_path=path,
        session_cache_bytes=2 * 1024**3,
    )


@dataclass
class Plan:
    inputs: dict[str, object]
    intervention: Intervention

    def evaluate(
        self, session: EvaluationSession, *, reuse: bool = True
    ) -> EvaluationResult:
        return session.evaluate(
            "shade", inputs=self.inputs, interventions=[self.intervention], reuse=reuse
        )


def plans(size: int) -> tuple[Plan, Plan]:
    # The spare site is isolated, so replacing a corner changes the union area.
    points = [Point(6 * (i % 10), 6 * (i // 10)) for i in range(size)] + [Point(-20, 0)]
    sites = gpd.GeoDataFrame(
        {"location_id": [f"tree-{i}" for i in range(size + 1)]},
        geometry=points,
        crs=3857,
    )

    def plan(name: str, selected: gpd.GeoDataFrame) -> Plan:
        return Plan(
            {"sites": {"provider": Trees.id, "ids": selected.location_id.tolist()}},
            Intervention(id=name, catalog=Trees.id, revision="1", add=selected),
        )

    return plan("original", sites.iloc[:-1]), plan("swap", sites.iloc[1:])
