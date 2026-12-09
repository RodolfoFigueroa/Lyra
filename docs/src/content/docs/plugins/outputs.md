---
title: Declare output tables and units
description: Validate DataFrames and GeoDataFrames with Pandera schemas, units, row metadata, and location ownership.
contentType: How-to
sidebar: { label: "Declare output tables and units" }
---

Declare every output table in a nonempty `outputs` mapping using Pandera `DataFrameModel` subclasses or `DataFrameSchema` objects. Lyra compiles your schemas at registration and validates fresh tables before returning them to consumers or committing them to the result store.

## Declare a model

Use a Pandera `DataFrameModel` or `DataFrameSchema` with `strict=True` to name each column, declare its unit, and record row-level metadata. This model requires unique area codes, coverage fractions between 0 and 1, and informational `meaning` and row `granularity` metadata:

```python {7-11,15-16,20}
import pandera.pandas as pa
from pandera.typing import Series


class Coverage(pa.DataFrameModel):
    class Config:
        strict = True
        metadata = {
            "meaning": "Covered share of each source area",
            "granularity": "One row per source area",
        }

    area_code: Series[str] = pa.Field(
        description="Source area identifier.",
        metadata={"unit": None},
        unique=True,
    )
    coverage: Series[float] = pa.Field(
        description="Fraction of the source area covered.",
        metadata={"unit": "dimensionless"},
        ge=0,
        le=1,
    )
```

Pass the model to `@metric` in `outputs`:

```python {8}
from lyra.sdk import metric


@metric(
    code_revision="1",
    name="coverage",
    description="Coverage fraction by source area.",
    outputs={"coverage": Coverage},
)
def coverage(): ...
```

You can write the same contract with `pa.DataFrameSchema`:

```python {16-20}
coverage_schema = pa.DataFrameSchema(
    {
        "area_code": pa.Column(
            str,
            unique=True,
            description="Source area identifier.",
            metadata={"unit": None},
        ),
        "coverage": pa.Column(
            float,
            checks=[pa.Check.ge(0), pa.Check.le(1)],
            description="Fraction of the source area covered.",
            metadata={"unit": "dimensionless"},
        ),
    },
    strict=True,
    metadata={
        "meaning": "Covered share of each source area",
        "granularity": "One row per source area",
    },
)
```

Schema `metadata["meaning"]` and `metadata["granularity"]` describe **row granularity** (what each output row represents) in generated catalogs and reports. Row granularity is informational metadata, separate from a metric’s **computation granularity** (`granularity="full"` or `"per_location"`).

Every declared column requires:

- A fixed, unique, nonblank string name
- An explicit supported `dtype`
- A nonblank `description`
- A unit entry in `metadata["unit"]` (use `None` when no unit applies, or a Pint unit string; see [Output column units](../../reference/units/))

Supported column dtypes are signed 64-bit integers (`int64`, `Int64`), finite 64-bit floats (`float64`, `Float64`), booleans (`bool`, `boolean`), strings (`str`, `string`), and one optional `geometry` column with a declared CRS. Express dates and categories as strings or numbers.

### Avoid unsupported Pandera constructs

Lyra requires explicit, deterministic contracts and rejects these Pandera features at registration:

- `coerce=True` on the schema or any column (convert dtypes explicitly in your metric function)
- Column `default=` fill values
- Unnamed checks (such as anonymous lambdas without `name=`) or checks with `raise_warning=True`
- Schema-level `dtype=...` declarations
- Explicit index declarations (`index=...`)
- `strict="filter"`, `add_missing_columns=True`, optional columns (`required=False`), regex column names (`regex=True`), `parsers`, and `drop_invalid_rows=True`
- Misused reserved column names (`location_id`, `row_key`, `source_location_id`, or non-geometry `geometry`)

## Validate typed columns, nulls, and checks

Each output must declare at least one column. Return the exact declared columns in any order, preserve columns and dtypes on empty tables, and keep floats finite. Declare `nullable=True` with pandas nullable dtypes (`Int64`, `Float64`, `boolean`) to permit missing values:

```python {4-5}
observations = pa.DataFrameSchema(
    {
        "count": pa.Column(
            "Int64",
            nullable=True,
            description="Observed count.",
            metadata={"unit": "count"},
        ),
    },
    strict=True,
)
```

Both an all-null frame and an empty frame satisfy `observations` when constructed with explicit `dtype="Int64"`:

```python {3-4}
import pandas as pd

all_null = pd.DataFrame({"count": pd.Series([None], dtype="Int64")})
empty = pd.DataFrame({"count": pd.Series([], dtype="Int64")})
```

For cross-column or aggregate rules, write named, read-only, deterministic `pa.Check` functions:

```python {3}
positive_total = pa.Check(
    lambda frame: frame["count"].sum() >= 0,
    name="positive_total",
    description="Total count is nonnegative.",
)
```

To collect every validation failure at once during unit tests, create a `BoundPlugin` (imported from `lyra.runtime.invocation`) and call `binding.normalize_result(metric_name, frame, lazy=True)`. Catch `MetricResultError` (imported from `lyra.contracts.errors`) and inspect its `failures` list. See [Test a plugin](../testing/#test-a-metric-function-directly) for an executable test example.

## Declare spatial outputs

To return a `GeoDataFrame`, declare exactly one column named `geometry` with an explicit CRS and at least one named geometry check:

```python {6-10}
from pandera.engines.geopandas_engine import Geometry

places = pa.DataFrameSchema(
    {
        "geometry": pa.Column(
            Geometry(crs="EPSG:4326"),
            checks=pa.Check(
                lambda s: s.is_valid & s.geom_type.eq("Point"),
                name="valid_points",
            ),
            nullable=True,
            description="Source point location.",
            metadata={"unit": None},
        ),
    },
    strict=True,
)
```

Reproject spatial outputs to the declared CRS before returning them, and keep active geometry and CRS metadata on empty `GeoDataFrame`s. Full JSON results encode spatial outputs as WGS84 GeoJSON, while Arrow IPC streams and `ResultStore` preserve the declared CRS and logical types; see [Read, download, and export results](../../use/results/).

## Return multiple outputs

For a single-output metric, return one `DataFrame` or `GeoDataFrame` directly. For a multi-output metric, return a `dict[str, pd.DataFrame]` whose keys match the declared `outputs` mapping:

```python {11,24}
import geopandas as gpd
import pandas as pd
from lyra.sdk import LocationDependency, metric


@metric(
    code_revision="1",
    name="street_length_report",
    description="Per-street lengths and total length across selected streets.",
    inputs={"streets": LocationDependency(provider="city_streets")},
    outputs={"lengths": LENGTHS, "summary": SUMMARY},
)
def street_length_report(
    streets: gpd.GeoDataFrame,
) -> dict[str, pd.DataFrame]:
    lengths = pd.DataFrame(
        {
            "street_id": streets["location_id"],
            "length_m": streets.geometry.length,
        }
    )
    total = float(lengths["length_m"].sum())
    summary = pd.DataFrame({"total_length_m": [total]})
    return {"lengths": lengths, "summary": summary}
```

Include every declared output key even when one of the tables has zero rows. Lyra validates all returned outputs before downstream consumers or callers receive them.

## Declare location ownership

Mark one `LocationDependency` as `primary=True` to bind output rows to that input’s locations. Every output of a location-scoped metric must declare non-null string `location_id` and `row_key` columns with composite `unique=["location_id", "row_key"]`, and every returned `location_id` must belong to the primary input’s [provider scope](../location-providers/#define-revision-coverage).

Reserve these four column names for structural roles:

- **`location_id`**: required on location-scoped metric outputs; rejected on unpartitioned metric outputs
- **`row_key`**: identifies a row within one `(location_id, output)` partition; rejected on unpartitioned metric outputs
- **`source_location_id`**: forwarded by location operations; always rejected in metric outputs
- **`geometry`**: active geometry column; rejected if given a non-geometry dtype

First declare a location-scoped schema with composite uniqueness and row-granularity metadata:

```python {15-20}
import pandera.pandas as pa

STREET_LENGTHS = pa.DataFrameSchema(
    {
        "location_id": pa.Column(
            str, description="Street ID.", metadata={"unit": None}
        ),
        "row_key": pa.Column(
            str, description="Measurement key.", metadata={"unit": None}
        ),
        "length_m": pa.Column(
            float, description="Street length.", metadata={"unit": "m"}
        ),
    },
    unique=["location_id", "row_key"],
    strict=True,
    metadata={
        "meaning": "Centerline length per street",
        "granularity": "One row per street",
    },
)
```

Then attach `primary=True` and `granularity="per_location"` on `@metric`:

```python {6,8-9}
@metric(
    code_revision="1",
    name="per_street_length",
    description="Centerline length for each selected street.",
    inputs={
        "streets": LocationDependency(provider="city_streets", primary=True),
    },
    outputs={"lengths": STREET_LENGTHS},
    granularity="per_location",
)
def per_street_length(streets: gpd.GeoDataFrame) -> pd.DataFrame:
    return pd.DataFrame(
        {
            "location_id": streets["location_id"],
            "row_key": "length",
            "length_m": streets.geometry.length,
        }
    )
```

With `granularity="per_location"`, Lyra can pass only cache-missed locations to the metric function and combine the freshly validated rows with saved partitions. Keep schema checks valid both on a partial batch and on the combined result; use `granularity="full"` when a check spans all selected locations.

Without a `primary=True` input, the metric is unpartitioned and calculates over the complete selection without binding rows to individual locations. Use unpartitioned metrics for summaries, including summaries over location-scoped dependencies.

### Handle shared targets and references

[Location operations](../location-operations/) can map several source locations to the same target record, forwarding one row per source/target pair with `source_location_id` and `location_id`. Handle duplicates explicitly according to your calculation:

- Deduplicate `location_id` when calculating once per target record
- Keep every pair with distinct `row_key` values (such as `source_location_id`) when calculating pairwise relationships
- Keep independent reference selections complete even if their IDs overlap the primary selection

Update `code_revision` whenever a schema or validation change alters accepted outputs; see [Revisions, interventions, and caching](../../concepts/caching-and-revisions/#keep-cached-results-current). For property-based schema testing, see [Generate valid tables with Hypothesis](../testing/#generate-valid-tables-with-hypothesis).
