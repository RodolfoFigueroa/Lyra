"""Table-producing metrics for street maintenance and block reporting."""

import geopandas as gpd
import pandas as pd
from pydantic import Field

from city_example.calculations import (
    calculate_block_totals,
    calculate_lengths,
    calculate_maintenance,
    calculate_membership,
)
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
    inputs={"streets": LocationDependency(provider=STREETS, primary=True)},
    outputs={"lengths": LENGTHS},
    granularity="per_location",
)
def street_lengths(streets: gpd.GeoDataFrame) -> pd.DataFrame:
    """Measure selected street geometry.

    Returns:
        One location-owned length row for every selected street.
    """
    frame = calculate_lengths(streets)
    frame = frame.rename(columns={"street_id": "location_id"})
    keys = pd.Series(["street"] * len(frame), dtype="str")
    frame.insert(1, "row_key", keys)
    return frame


# docs:end lengths


# docs:start conditions
@metric(
    code_revision="1",
    name="city_street_conditions",
    private=True,
    description="Read the bundled condition score for each selected street.",
    inputs={"streets": LocationDependency(provider=STREETS, primary=True)},
    outputs={"conditions": CONDITIONS},
    granularity="per_location",
)
def street_conditions(streets: gpd.GeoDataFrame) -> pd.DataFrame:
    """Extract condition observations without changing row identities.

    Returns:
        Street identifiers and their synthetic condition observations.
    """
    unique = streets.drop_duplicates("location_id").reset_index(drop=True)
    return pd.DataFrame(
        {
            "location_id": unique["location_id"],
            "row_key": pd.Series(["street"] * len(unique), dtype="str"),
            "condition_score": unique["condition_score"],
        }
    )


# docs:end conditions


# docs:start register_maintenance
@metric(
    code_revision="1",
    name="city_street_maintenance",
    description="Street maintenance workload at the chosen threshold.",
    inputs={
        "streets": LocationDependency(provider=STREETS, primary=True),
        "lengths": Dependency("lengths", producer="city_street_lengths"),
        "conditions": Dependency(
            "conditions",
            producer="city_street_conditions",
        ),
    },
    outputs={"maintenance": MAINTENANCE},
    granularity="per_location",
)
# docs:end register_maintenance
# docs:start maintenance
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


# docs:start bindings
selected_streets = LocationDependency(
    operation="city_streets_for_blocks",
).bind(blocks=Input("blocks"))

block_inputs = {
    "blocks": LocationDependency(provider=BLOCKS, primary=True),
    "maintenance": Dependency(
        "maintenance",
        producer="city_street_maintenance",
    ).bind(streets=selected_streets),
    "membership": Dependency("membership", producer="city_street_membership"),
}
# docs:end bindings


# docs:start membership
@metric(
    code_revision="1",
    name="city_street_membership",
    private=True,
    description="Geometric street length shares for the selected blocks.",
    inputs={
        "blocks": LocationDependency(provider=BLOCKS, primary=True),
        "streets": selected_streets,
    },
    outputs={"membership": MEMBERSHIP},
    granularity="per_location",
)
def street_membership(
    blocks: gpd.GeoDataFrame, streets: gpd.GeoDataFrame
) -> pd.DataFrame:
    """Calculate each intersecting street's length share inside its block.

    Returns:
        Block-owned shares keyed by street ID, including crossing streets.
    """
    return calculate_membership(blocks, streets)


# docs:end membership


# docs:start register_block_maintenance
@metric(
    code_revision="1",
    name="city_block_maintenance",
    description="Allocated street lengths and maintenance workload per block.",
    inputs=block_inputs,
    outputs={"summary": SUMMARY},
    granularity="per_location",
)
# docs:end register_block_maintenance
# docs:start block_maintenance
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
    totals = calculate_block_totals(maintenance, membership)
    ids = list(blocks.drop_duplicates("location_id").location_id)
    summary = totals.reindex(ids, fill_value=0.0)
    summary = summary.rename_axis("location_id").reset_index()
    keys = pd.Series(["summary"] * len(summary), dtype="str")
    summary.insert(1, "row_key", keys)
    summary["location_id"] = summary["location_id"].astype("str")
    return summary[["location_id", "row_key", *totals.columns]]


# docs:end block_maintenance
