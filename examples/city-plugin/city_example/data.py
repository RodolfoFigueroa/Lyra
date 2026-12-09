"""Locate and read the bundled GeoParquet city fixtures."""

from importlib.resources import files

import geopandas as gpd

CITY_REVISION = "fixture_1"


def streets_path() -> str:
    """Return the filesystem path to the bundled streets GeoParquet file.

    Returns:
        A local file path independent of the working directory.
    """
    return str(files("city_example").joinpath("data/streets.parquet"))


def blocks_path() -> str:
    """Return the filesystem path to the bundled blocks GeoParquet file.

    Returns:
        A local file path independent of the working directory.
    """
    return str(files("city_example").joinpath("data/blocks.parquet"))


def load_streets() -> gpd.GeoDataFrame:
    """Read the bundled street GeoParquet file directly with GeoPandas.

    Returns:
        A projected frame whose condition score scale runs from zero to one hundred.
    """
    return gpd.read_parquet(streets_path())
