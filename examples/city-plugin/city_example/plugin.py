"""Register the complete city graph with spatial block-to-street routing."""

import geopandas as gpd
import ibis
import ibis.expr.datatypes as dt
import ibis.expr.types as ir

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


# docs:start target_selector
def intersecting_streets(
    blocks: gpd.GeoDataFrame,
    streets: ir.Table,
) -> ir.Table:
    """Select candidate streets intersecting any requested block.

    Returns:
        A filtered symbolic street relation for DuckDB execution.
    """
    if blocks.empty:
        return streets.filter([False])
    union = blocks.geometry.union_all()
    area = ibis.literal(union, type=dt.GeoSpatial(srid=32614))
    return streets.filter(streets.geometry.intersects(area))


# docs:end target_selector


# docs:start register_selector
@location_operation(
    code_revision="1",
    name="city_streets_for_blocks",
    canonical=True,
    description="Select each street intersecting any supplied block.",
    inputs={"blocks": LocationDependency(provider=BLOCKS)},
    target_provider=STREETS,
    target_selector=intersecting_streets,
    granularity="per_location",
)
# docs:end register_selector
# docs:start selector
def streets_for_blocks(
    blocks: gpd.GeoDataFrame,
    candidates: gpd.GeoDataFrame,
) -> dict[str, tuple[str, ...]]:
    """Map each block to candidate street IDs with positive overlap.

    Returns:
        Each block ID mapped to sorted intersecting street IDs.
    """
    distinct = blocks.drop_duplicates("location_id")
    if candidates.empty:
        return {str(key): () for key in distinct.location_id}
    pairs = zip(distinct.location_id, distinct.geometry, strict=True)
    return {
        str(key): tuple(
            sorted(
                candidates.loc[
                    candidates.geometry.intersection(geom).length > 0,
                    "location_id",
                ]
            )
        )
        for key, geom in pairs
    }


# docs:end selector


def create_plugin() -> PluginDefinition:
    """Return the complete plugin with spatial block-to-street routing."""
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
