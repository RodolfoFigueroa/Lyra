"""Independently runnable registration checkpoints for the tutorial."""

import geopandas as gpd
import pandas as pd

from city_example.calculations import calculate_lengths, calculate_maintenance
from city_example.data import load_streets
from city_example.metrics import (
    MaintenanceParameters,
    street_conditions,
    street_lengths,
    street_maintenance,
)
from city_example.plugin import create_plugin, streets_for_blocks
from city_example.provider import (
    CITY_ORIGIN,
    CityBlockProvider,
    CityStreetProvider,
)
from city_example.schemas import FIXTURE_LENGTHS, MAINTENANCE, STREETS
from lyra.sdk import LocationDependency, PluginDefinition, metric


# docs:start first
@metric(
    code_revision="1",
    name="city_street_lengths",
    description="Centerline lengths for all three streets in the bundled city.",
    origins=(CITY_ORIGIN,),
    outputs={"lengths": FIXTURE_LENGTHS},
)
def fixture_lengths() -> pd.DataFrame:
    """Expose the existing calculation over a fixed fixture.

    Returns:
        Three identified lengths, measured in projected meters.
    """
    return calculate_lengths(load_streets())


# docs:end first


def first_plugin() -> PluginDefinition:
    """Return the first calculation without location selection."""
    return PluginDefinition(metrics=[fixture_lengths])


def selected_plugin() -> PluginDefinition:
    """Return street selection without the later maintenance graph."""
    return PluginDefinition(
        metrics=[street_lengths],
        resources={"city_streets": CityStreetProvider},
    )


# docs:start register_direct
@metric(
    code_revision="1",
    name="city_street_maintenance",
    description="Street maintenance workload at the chosen threshold.",
    inputs={"streets": LocationDependency(provider=STREETS, primary=True)},
    outputs={"maintenance": MAINTENANCE},
    granularity="per_location",
)
# docs:end register_direct
# docs:start direct
def direct_maintenance(
    streets: gpd.GeoDataFrame, parameters: MaintenanceParameters
) -> pd.DataFrame:
    """Adapt the calculation before introducing explicit graph dependencies.

    Returns:
        One maintenance decision per selected street.
    """
    unique = streets.drop_duplicates("location_id").reset_index(drop=True)
    conditions = pd.DataFrame(
        {
            "location_id": unique["location_id"],
            "row_key": pd.Series(["street"] * len(unique), dtype="str"),
            "condition_score": unique["condition_score"],
        }
    )
    return calculate_maintenance(
        street_lengths(streets),
        conditions,
        parameters.condition_threshold,
    )


# docs:end direct


def parameters_plugin() -> PluginDefinition:
    """Return the parameterized calculation with its own provider."""
    return PluginDefinition(
        metrics=[street_lengths, direct_maintenance],
        resources={"city_streets": CityStreetProvider},
    )


def dependencies_plugin() -> PluginDefinition:
    """Return only the street table graph for the dependency chapter."""
    return PluginDefinition(
        metrics=[street_lengths, street_conditions, street_maintenance],
        resources={"city_streets": CityStreetProvider},
    )


def canonical_plugin() -> PluginDefinition:
    """Return the street graph with canonical spatial block-to-street routing."""
    return PluginDefinition(
        metrics=[street_lengths, street_conditions, street_maintenance],
        location_operations=[streets_for_blocks],
        resources={
            "city_streets": CityStreetProvider,
            "city_blocks": CityBlockProvider,
        },
    )


def checkpoint(chapter: int) -> PluginDefinition:
    """Return exactly the definitions introduced through a chapter.

    Returns:
        An independent plugin definition, including its required provider.

    Raises:
        ValueError: If the chapter is outside the runnable sequence.
    """
    factories = {
        1: first_plugin,
        2: selected_plugin,
        3: parameters_plugin,
        4: dependencies_plugin,
        5: canonical_plugin,
        6: create_plugin,
        7: create_plugin,
        8: create_plugin,
    }
    if chapter in factories:
        return factories[chapter]()
    message = "Runnable chapters are numbered 1 through 8."
    raise ValueError(message)
