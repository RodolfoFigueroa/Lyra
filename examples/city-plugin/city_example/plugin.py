"""Register the complete city graph with canonical block-to-street routing."""

import json

import geopandas as gpd

from city_example.metrics import (
    block_maintenance,
    street_conditions,
    street_lengths,
    street_maintenance,
    street_membership,
)
from city_example.provider import CityBlockProvider, CityStreetProvider
from city_example.schemas import BLOCKS, STREETS
from lyra.sdk import LocationDependency, PluginDefinition, location_operation


# docs:start selector
@location_operation(
    code_revision="1",
    name="city_streets_for_blocks",
    canonical=True,
    description="Select each street belonging to any supplied block once.",
    inputs={"blocks": LocationDependency(provider=BLOCKS)},
    target_provider=STREETS,
)
def streets_for_blocks(blocks: gpd.GeoDataFrame) -> dict[str, tuple[str, ...]]:
    """Return each block's street IDs for target resolution."""
    return {
        identifier: tuple(entry["id"] for entry in json.loads(records))
        for identifier, records in zip(
            blocks.location_id, blocks.street_records, strict=True
        )
    }


# docs:end selector


def create_plugin() -> PluginDefinition:
    """Return the complete plugin with canonical block-to-street routing."""
    return PluginDefinition(
        metrics=[
            street_lengths,
            street_conditions,
            street_maintenance,
            street_membership,
            block_maintenance,
        ],
        location_operations=[streets_for_blocks],
        resources={
            "city_streets": CityStreetProvider,
            "city_blocks": CityBlockProvider,
        },
    )
