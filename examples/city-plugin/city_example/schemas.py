"""Executable contracts for city locations and named result tables."""

import pandera.pandas as pa
from pandera.engines.geopandas_engine import Geometry


def location_schema(
    attributes: dict[str, pa.Column] | None = None,
) -> pa.DataFrameSchema:
    """Return a strict projected schema for a provider's complete records."""
    return pa.DataFrameSchema(
        {
            "location_id": pa.Column(
                str,
                unique=True,
                checks=pa.Check(lambda values: values.str.len().gt(0), name="nonempty"),
                description="Record identifier",
                metadata={"unit": None},
            ),
            "geometry": pa.Column(
                Geometry(crs="EPSG:32614"),
                checks=pa.Check(
                    lambda values: values.is_valid & ~values.is_empty,
                    name="valid_geometry",
                ),
                description="Projected geometry",
                metadata={"unit": None},
            ),
            **(attributes or {}),
        },
        strict=True,
    )


STREET_SCHEMA = location_schema(
    {
        "condition_score": pa.Column(
            "float64",
            description="Synthetic condition: 0 is worst, 100 is best",
            metadata={"unit": "dimensionless"},
        ),
    }
)
# docs:start block_schema
BLOCK_SCHEMA = location_schema()
# docs:end block_schema
STREETS = "city_streets"
BLOCKS = "city_blocks"

# docs:start fixture_lengths
FIXTURE_LENGTHS = pa.DataFrameSchema(
    {
        "street_id": pa.Column(
            "str", description="Street identifier", metadata={"unit": None}
        ),
        "length_m": pa.Column(
            "float64",
            description="Centerline length in meters",
            metadata={"unit": "m"},
        ),
    },
    strict=True,
    metadata={
        "meaning": "Street lengths",
        "granularity": "One row per street",
    },
)
# docs:end fixture_lengths

# docs:start lengths
LENGTHS = pa.DataFrameSchema(
    {
        "location_id": pa.Column(
            "str",
            description="Owning street identifier",
            metadata={"unit": None},
        ),
        "row_key": pa.Column(
            "str",
            description="Row key within the street",
            metadata={"unit": None},
        ),
        "length_m": pa.Column(
            "float64",
            description="Centerline length in meters",
            metadata={"unit": "m"},
        ),
    },
    unique=["location_id", "row_key"],
    strict=True,
    metadata={
        "meaning": "Street lengths",
        "granularity": "One row per street",
    },
)
# docs:end lengths

CONDITIONS = pa.DataFrameSchema(
    {
        "location_id": pa.Column(
            "str", description="Owning street identifier", metadata={"unit": None}
        ),
        "row_key": pa.Column(
            "str", description="Row key within the street", metadata={"unit": None}
        ),
        "condition_score": pa.Column(
            "float64",
            description="Synthetic condition: 0 is worst, 100 is best",
            metadata={"unit": "dimensionless"},
        ),
    },
    unique=["location_id", "row_key"],
    strict=True,
)
MAINTENANCE = pa.DataFrameSchema(
    LENGTHS.columns
    | CONDITIONS.columns
    | {
        "needs_maintenance": pa.Column(
            "bool",
            description="Condition is below the chosen threshold",
            metadata={"unit": None},
        ),
        "maintenance_length_m": pa.Column(
            "float64",
            description="Full street length if maintenance is needed, otherwise zero",
            metadata={"unit": "m"},
        ),
    },
    unique=["location_id", "row_key"],
    strict=True,
    metadata={"meaning": "Maintenance workload", "granularity": "One row per street"},
)
# docs:start membership
MEMBERSHIP = pa.DataFrameSchema(
    {
        "location_id": pa.Column(
            "str",
            description="Owning block identifier",
            metadata={"unit": None},
        ),
        "row_key": pa.Column(
            "str",
            description="Intersecting street identifier",
            metadata={"unit": None},
        ),
        "weight": pa.Column(
            "float64",
            description="Share of street length inside this block",
            metadata={"unit": "dimensionless"},
        ),
    },
    unique=["location_id", "row_key"],
    strict=True,
)
# docs:end membership
SUMMARY = pa.DataFrameSchema(
    {
        "location_id": pa.Column(
            "str", description="Owning block identifier", metadata={"unit": None}
        ),
        "row_key": pa.Column(
            "str", description="Row key within the block", metadata={"unit": None}
        ),
        "allocated_length_m": pa.Column(
            "float64", description="Weighted street length", metadata={"unit": "m"}
        ),
        "maintenance_length_m": pa.Column(
            "float64",
            description="Weighted maintenance workload",
            metadata={"unit": "m"},
        ),
    },
    unique=["location_id", "row_key"],
    strict=True,
    metadata={
        "meaning": "Allocated maintenance workload",
        "granularity": "One row per block",
    },
)
