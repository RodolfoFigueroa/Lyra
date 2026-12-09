"""Table-producing metrics for street maintenance and block reporting."""

import json

import geopandas as gpd
import pandas as pd
from pydantic import Field

from city_example.calculations import calculate_lengths, calculate_maintenance
from city_example.schemas import (
    BLOCKS,
    CONDITIONS,
    LENGTHS,
    MAINTENANCE,
    MEMBERSHIP,
    STREETS,
    SUMMARY,
)
from lyra.sdk import Dependency, Input, LocationDependency, MetricParameters, metric


# docs:start parameters
class MaintenanceParameters(MetricParameters):
    """Caller-controlled maintenance policy for the demonstration."""

    condition_threshold: int = Field(
        default=50,
        ge=0,
        le=100,
        description="Maintain streets with a condition score below this value.",
    )


# docs:end parameters


# docs:start lengths
@metric(
    code_revision="1",
    name="city_street_lengths",
    description="Centerline length in meters for each selected street.",
    inputs={"streets": LocationDependency(provider=STREETS)},
    outputs={"lengths": LENGTHS},
)
def street_lengths(streets: gpd.GeoDataFrame) -> pd.DataFrame:
    """Measure selected street geometry.

    Returns:
        One identified length for every selected street.
    """
    return calculate_lengths(streets)


# docs:end lengths


# docs:start conditions
@metric(
    code_revision="1",
    name="city_street_conditions",
    private=True,
    description="Read the bundled condition score for each selected street.",
    inputs={"streets": LocationDependency(provider=STREETS)},
    outputs={"conditions": CONDITIONS},
)
def street_conditions(streets: gpd.GeoDataFrame) -> pd.DataFrame:
    """Extract condition observations without changing row identities.

    Returns:
        Street identifiers and their synthetic condition observations.
    """
    unique = streets.drop_duplicates("location_id")
    rows = unique[["location_id", "condition_score"]]
    return pd.DataFrame(rows).rename(columns={"location_id": "street_id"})


# docs:end conditions


# docs:start maintenance
@metric(
    code_revision="1",
    name="city_street_maintenance",
    description="Street maintenance workload at the chosen threshold.",
    inputs={
        "streets": LocationDependency(provider=STREETS),
        "lengths": Dependency("lengths", producer="city_street_lengths"),
        "conditions": Dependency(
            "conditions",
            producer="city_street_conditions",
        ),
    },
    outputs={"maintenance": MAINTENANCE},
)
def street_maintenance(
    streets: gpd.GeoDataFrame,
    parameters: MaintenanceParameters,
    lengths: pd.DataFrame,
    conditions: pd.DataFrame,
) -> pd.DataFrame:
    """Combine identified lengths and conditions.

    Returns:
        All selected streets, including those requiring no maintenance.
    """
    del streets
    threshold = parameters.condition_threshold
    return calculate_maintenance(lengths, conditions, threshold)


# docs:end maintenance


# docs:start membership
@metric(
    code_revision="1",
    name="city_street_membership",
    private=True,
    description="Explicit street allocation weights for the selected blocks.",
    inputs={"blocks": LocationDependency(provider=BLOCKS)},
    outputs={"membership": MEMBERSHIP},
)
def street_membership(blocks: gpd.GeoDataFrame) -> pd.DataFrame:
    """Select membership rows covered by the block dataset revision.

    Returns:
        Explicit allocations, including half shares for the shared street.
    """
    rows = [entry for raw in blocks.allocations for entry in json.loads(raw)]
    frame = pd.DataFrame(rows, columns=["block_id", "street_id", "weight"])
    dtypes = {"block_id": "str", "street_id": "str", "weight": "float64"}
    return frame.astype(dtypes)


# docs:end membership


# docs:start bindings
selected_streets = LocationDependency(
    operation="city_streets_for_blocks",
).bind(blocks=Input("blocks"))

block_inputs = {
    "blocks": LocationDependency(provider=BLOCKS),
    "maintenance": Dependency(
        "maintenance",
        producer="city_street_maintenance",
    ).bind(streets=selected_streets),
    "membership": Dependency("membership", producer="city_street_membership"),
}
# docs:end bindings


# docs:start block_maintenance
@metric(
    code_revision="1",
    name="city_block_maintenance",
    description="Allocated street lengths and maintenance workload per block.",
    inputs=block_inputs,
    outputs={"summary": SUMMARY},
)
def block_maintenance(
    blocks: gpd.GeoDataFrame,
    parameters: MaintenanceParameters,
    maintenance: pd.DataFrame,
    membership: pd.DataFrame,
) -> pd.DataFrame:
    """Aggregate explicitly, including zero rows for blocks without streets.

    Returns:
        One weighted workload summary per selected block, in request order.
    """
    del parameters
    joined = membership.merge(
        maintenance,
        on="street_id",
        validate="many_to_one",
    )
    weighted = joined.assign(
        allocated_length_m=joined.length_m * joined.weight,
        maintenance_length_m=joined.maintenance_length_m * joined.weight,
    )
    columns = ["allocated_length_m", "maintenance_length_m"]
    totals = weighted.groupby("block_id")[columns].sum()
    return (
        totals.reindex(list(blocks.location_id), fill_value=0.0)
        .rename_axis("block_id")
        .reset_index()
    )


# docs:end block_maintenance
