import geopandas as gpd
import pandas as pd

from lyra.runtime.local import LocalRunner
from lyra.sdk.dependencies import LocationDependency
from lyra.sdk.plugin import PluginDefinition, metric
from test_support.location_helpers import (
    fixture_locations,
    node_contract,
    output_schema,
    provider_plugin,
    scoped_payload,
)
from test_support.table_fixtures import value_frame, value_schema
from tests.geometry_fixtures import projected_collection


def test_sdk_passes_resolved_points_to_location_handler() -> None:
    observed: list[gpd.GeoDataFrame] = []

    @metric(
        code_revision="1",
        inputs={"location": LocationDependency(provider="test:units")},
        name="point_contract",
        description="Check point inputs.",
        outputs={"point_contract": value_schema()},
    )
    def handler(location: gpd.GeoDataFrame) -> pd.DataFrame:
        observed.append(location)
        return value_frame(len(location))

    plugin = PluginDefinition(metrics=[handler])
    payload = projected_collection("Point")
    inputs = {
        "location": fixture_locations(
            scoped_payload(payload), schema=output_schema(label=str)
        )
    }
    LocalRunner.from_definitions(
        {
            "test": plugin,
            "provider": provider_plugin(
                node_contract(schema=output_schema(label=str)),
                output_schema(label=str),
                inputs["location"].copy(deep=True),
            ),
        }
    ).run_development(
        "point_contract",
        inputs={
            "location": {
                "provider": "test:units",
                "ids": inputs["location"].iloc[:, 0].tolist(),
            }
        },
    )
    assert len(observed) == 1
    assert isinstance(observed[0], gpd.GeoDataFrame)
    expected = inputs["location"].copy(deep=True).rename(columns={"id": "location_id"})
    pd.testing.assert_frame_equal(observed[0], expected)
