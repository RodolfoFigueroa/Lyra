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
    result = lengths.merge(conditions, on="street_id", validate="one_to_one")
    below = result["condition_score"] < threshold
    result["needs_maintenance"] = below.astype(bool)
    result["maintenance_length_m"] = result["length_m"].where(
        result["needs_maintenance"], 0.0
    )
    return result


# docs:end maintenance
