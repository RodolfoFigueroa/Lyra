"""Plain Python calculations, independent of Lyra decorators and execution."""

import geopandas as gpd
import pandas as pd


# docs:start lengths
def calculate_lengths(streets: gpd.GeoDataFrame) -> pd.DataFrame:
    """Measure the fixture's projected street geometry.

    Returns:
        Identified lengths in meters, preserving input order.
    """
    streets = streets.drop_duplicates("location_id")
    values = {
        "street_id": streets["location_id"],
        "length_m": streets.geometry.length,
    }
    return pd.DataFrame(values).reset_index(drop=True)


# docs:end lengths


# docs:start maintenance
def calculate_maintenance(
    lengths: pd.DataFrame, conditions: pd.DataFrame, threshold: int
) -> pd.DataFrame:
    """Mark full street lengths whose condition falls below the threshold.

    Returns:
        One row per street, with zero workload at or above the threshold.
    """
    result = lengths.merge(
        conditions, on=["location_id", "row_key"], validate="one_to_one"
    )
    below = result["condition_score"] < threshold
    result["needs_maintenance"] = below.astype(bool)
    result["maintenance_length_m"] = result["length_m"].where(
        result["needs_maintenance"], 0.0
    )
    return result


# docs:end maintenance


# docs:start empty_membership
def _empty_membership() -> pd.DataFrame:
    """Return an empty, typed table for blocks with no matched streets."""
    return pd.DataFrame(
        {
            "location_id": pd.Series(dtype="str"),
            "row_key": pd.Series(dtype="str"),
            "weight": pd.Series(dtype="float64"),
        }
    )


# docs:end empty_membership


# docs:start membership
def calculate_membership(
    blocks: gpd.GeoDataFrame, streets: gpd.GeoDataFrame
) -> pd.DataFrame:
    """Compute each street's length share inside its matched block.

    Returns:
        Block-owned share rows keyed by intersecting street ID.
    """
    if streets.empty:
        return _empty_membership()
    by_block = blocks.drop_duplicates("location_id").set_index("location_id")
    matched = gpd.GeoSeries(
        by_block.geometry.reindex(streets.source_location_id).to_numpy(),
        index=streets.index,
        crs=blocks.crs,
    )
    inside_length = streets.geometry.intersection(matched).length
    shares = inside_length / streets.geometry.length
    return pd.DataFrame(
        {
            "location_id": streets.source_location_id.astype("str"),
            "row_key": streets.location_id.astype("str"),
            "weight": shares.astype("float64"),
        }
    ).reset_index(drop=True)


# docs:end membership


# docs:start block_totals
def calculate_block_totals(
    maintenance: pd.DataFrame, membership: pd.DataFrame
) -> pd.DataFrame:
    """Sum the share of street workload inside each block.

    Returns:
        Allocated and maintenance lengths indexed by block ID.
    """
    joined = membership.merge(
        maintenance,
        left_on="row_key",
        right_on="location_id",
        suffixes=("", "_street"),
        validate="many_to_one",
    )
    weighted = joined.assign(
        allocated_length_m=joined.length_m * joined.weight,
        maintenance_length_m=joined.maintenance_length_m * joined.weight,
    )
    columns = ["allocated_length_m", "maintenance_length_m"]
    return weighted.groupby("location_id")[columns].sum()


# docs:end block_totals
