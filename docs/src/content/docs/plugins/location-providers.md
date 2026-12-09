---
title: Define location providers
description: Declare a location provider schema, resolve exact IDs, use managed Parquet or PostGIS sources, and version provider origins.
contentType: How-to
sidebar: { label: "Define location providers" }
---

A location provider exposes one spatial collection under a public provider ID so callers can select records by ID and metrics receive validated `GeoDataFrame` inputs. Subclass `LocationProvider` for custom sources or use `ParquetLocationProvider` or `PostGISLocationProvider` for managed queryable collections, then register the class in `PluginDefinition.resources`.

## Declare a provider

Import `LocationProvider` and `Origin` from `lyra.sdk` and declare these class attributes on your subclass:

| Attribute | Purpose |
| --- | --- |
| `id` | Stable public provider identifier, such as `"city_streets"` |
| `schema` | Executable Pandera `DataFrameSchema` or `DataFrameModel` with `strict=True` |
| `code_revision` | Optional opaque string revision for retrieval, schema, and membership logic |
| `origins` | Tuple of `Origin` declarations naming direct external data sources (defaults to `()`) |
| `description` | Optional plain-text description shown in discovery catalogs |

Each `Origin(id="...", revision="...", description="...")` identifies one external data source by `(id, revision)`; descriptions, order, and duplicates don’t affect identity. Declare one provider per collection (for example, separate providers for `city_blocks` and `city_streets`), and keep class definitions free of client construction or secret reads so Lyra can inspect plugins offline.

### Declare the record schema

Set `schema` to a Pandera schema with `strict=True` and two required structural columns:

- **`location_id`**: `str` or `string`, `unique=True`, `nullable=False`, and at least one nonempty check (such as `pa.Check.str_length(min_value=1)`)
- **`geometry`**: `Geometry(crs=...)`, `nullable=False`, with an explicit CRS and at least one named geometry check (such as validity and non-emptiness)

Declare a nonblank `description` and `metadata={"unit": ...}` (`None` when unitless) on every column, including all attribute columns. Lyra rejects `coerce=True`, column `default=`, unnamed checks, schema-level `dtype`, optional or regex columns, `parsers`, `drop_invalid_rows=True`, and the reserved attribute names `source_location_id` and `row_key`.

This custom provider declares a strict schema, a versioned origin, exact-ID resolution, and base membership lookup for [interventions](../../use/spatial-inputs/#prepare-changes-for-a-catalog):

```python {10-13,17-20}
import geopandas as gpd
import pandera.pandas as pa
from pandera.engines.geopandas_engine import Geometry
from lyra.sdk import LocationProvider, Origin

STREET_SCHEMA = pa.DataFrameSchema(
    {
        "location_id": pa.Column(
            str,
            unique=True,
            nullable=False,
            checks=pa.Check.str_length(min_value=1),
            description="Street identifier.",
            metadata={"unit": None},
        ),
        "geometry": pa.Column(
            Geometry(crs="EPSG:32614"),
            nullable=False,
            checks=pa.Check(lambda s: s.is_valid & ~s.is_empty, name="valid"),
            description="Street centerline in UTM meters.",
            metadata={"unit": None},
        ),
    },
    strict=True,
)
```

Implement `resolve()` and `existing_ids()` on your subclass:

```python {2-5,7-10,12-14}
class CustomStreetProvider(LocationProvider):
    id = "city_streets"
    code_revision = "1"
    origins = (Origin(id="city-inventory", revision="2026-01"),)
    schema = STREET_SCHEMA

    def resolve(self, ids: list[str]) -> gpd.GeoDataFrame:
        with self.operation("resolve"):
            rows = self.load_base_streets()
            return rows.loc[rows["location_id"].isin(ids)].copy()

    def existing_ids(self, ids: list[str]) -> set[str]:
        rows = self.load_base_streets()
        return set(rows.loc[rows["location_id"].isin(ids), "location_id"])
```

## Resolve a batch

Implement synchronous `resolve(self, ids: list[str]) -> gpd.GeoDataFrame` to return one complete row for each requested ID that exists in the dataset, reprojected to the declared CRS with exact column names and types. Lyra passes nonempty, deduplicated IDs, skips `resolve()` for empty selections, and validates every returned frame (including frames from test overrides).

Return **only the rows that exist** when some or all requested IDs are unknown. Lyra compares the returned `location_id` values against the requested IDs and raises `LocationProviderContractError` (from `lyra.contracts.errors`) listing the exact missing or extra IDs.

For real backend or service failures, let the underlying error propagate or raise `LocationAcquisitionError` (from `lyra.contracts.errors`) without embedding credentials. Lyra catches any exception raised inside `resolve()` (other than `ResourceConfigurationError`, also from `lyra.contracts.errors`) and wraps it in `LocationAcquisitionError` carrying all requested IDs and the node input name.

## Look up base membership

Implement synchronous `existing_ids(self, ids: list[str]) -> set[str]` on a custom provider when callers need to submit [interventions](../../use/spatial-inputs/#prepare-changes-for-a-catalog) (temporary record additions or removals for one run). Check the entire base dataset under the same provider scope as `resolve()`, return the subset of requested IDs that exist, and let acquisition errors propagate.

Lyra requests all added and removed IDs in one call and verifies that every addition is absent and every removal exists before running calculations. `ParquetLocationProvider` and `PostGISLocationProvider` inherit `existing_ids()` automatically without creating temporary tables.

## Register, configure, and share resources

Register each provider class in `PluginDefinition.resources` under a resource key. The resource key selects configuration and overrides; public requests and `LocationDependency(provider=...)` declarations use the provider’s public `id`:

```python
from lyra.sdk import PluginDefinition

plugin = PluginDefinition(resources={"city_streets": CustomStreetProvider})
```

A provider-only plugin can omit `metrics` and `location_operations`. Across all enabled plugins, each public `provider` ID must resolve to one registered provider class.

For custom configuration, declare both `LocationProvider[CustomConfig]` (for static typing of `self.config`) and `config_model = CustomConfig` (for runtime validation). Create clients in `setup()`, declare required secrets in `secret_names`, wrap reads in `with self.operation("resolve"):`, and release clients in `close()`.

Declare shared [resource dependencies](../resources/#compose-resources) as annotated class attributes such as `database: Annotated[PostgresIO, Resource("city_db")]`. Within a session, Lyra initializes dependencies first, shares one instance per resource registration across providers and metrics, and closes providers before closing their dependencies. Don’t close injected dependencies inside your provider’s `close()` method.

Always read spatial data inside metrics from the `GeoDataFrame` arguments Lyra passes in so scenario interventions take effect automatically.

## Define revision coverage

A **provider scope** combines three values to identify a dataset, its schema, and its complete membership:

- Public provider `id`
- Provider `code_revision`
- Declared `origins` (`(id, revision)` pairs)

Lyra automatically reuses saved, validated provider records by `(provider_scope, location_id)` whenever every contributing `Origin` declares an immutable `revision` string, fetching only cache-missed IDs. Setting `Origin(id="...", revision=None)` disables cross-evaluation reuse so every evaluation repeats affected membership checks, reads, and downstream computations.

Update `Origin.revision` when external source data changes, and update `code_revision` (or `id`) when retrieval logic, transformations, or schema rules change returned records or membership. See the [revision table in Revisions, interventions, and caching](../../concepts/caching-and-revisions/#keep-cached-results-current) for the full rule set, and [capabilities.py](https://github.com/RodolfoFigueroa/Lyra/blob/main/examples/location-plugin/location_plugin/capabilities.py) for an example with explicit revisions.

## Use managed Parquet and PostGIS providers

Import `ParquetLocationProvider` or `PostGISLocationProvider` from `lyra.sdk` when you want built-in exact-ID resolution, `existing_ids()`, and Ibis [target-selector queries](../../reference/target-selection/) without writing a custom `resolve()` method. See [managed.py](https://github.com/RodolfoFigueroa/Lyra/blob/main/examples/location-plugin/location_plugin/managed.py) for complete schemas alongside `target_selector` operations.

### Parquet file configuration

Subclass `ParquetLocationProvider` with its `id`, `code_revision`, `origins`, and `schema`:

```python {4-8}
from lyra.sdk import Origin, ParquetLocationProvider, ResourceConfig


class Trees(ParquetLocationProvider):
    id = "managed_trees"
    code_revision = "1"
    origins = (Origin(id="city-inventory", revision="2026"),)
    schema = TREE_SCHEMA
```

Pass one local file path in `ResourceConfig` (or `[resources.tree_source.config]` in `lyra.toml`):

```python {2}
resource_config = {
    "tree_source": ResourceConfig(config={"path": "/data/trees.parquet"}),
}
```

Relative paths resolve from the executing process’s working directory; directories, globs, multi-file collections, and remote URLs are rejected. GeoParquet files must match the schema’s CRS, while plain Parquet files with WKB geometry adopt the schema’s CRS.

`ParquetLocationProvider` keeps one embedded DuckDB backend with spatial support across evaluations in a session and disconnects it on session close. When a target selector runs against a catalog with interventions, the provider registers temporary Arrow views for additions and removals and unregisters them when that evaluation finishes, including after failures.

### PostGIS relation configuration

Subclass `PostGISLocationProvider` to read one existing PostgreSQL table, view, or materialized view through a shared [`PostgresIO` resource](../resources/#share-a-postgresql-backend):

```python {6-13}
from typing import Annotated

from lyra.sdk import Origin, PostGISLocationProvider, PostgresIO, Resource


class CityBlocks(PostGISLocationProvider):
    database: Annotated[PostgresIO, Resource("city_db")]
    id = "managed_blocks"
    code_revision = "1"
    origins = (Origin(id="city-inventory", revision="2026"),)
    schema = BLOCK_SCHEMA
    db_schema = "public"
    table = "blocks"
```

Expose every declared column through the relation with unique string `location_id` values and geometry in the declared CRS (create a view when you need computed columns). Read privilege on the relation covers exact-ID resolution, membership checks, and target selectors without interventions.

When a target selector queries a catalog with additions or removals, grant the database role `TEMPORARY` privilege on the database. On the first predicate query for that catalog, the provider loads additions and removals into `pg_temp` temporary tables using the borrowed connection, reuses them throughout the evaluation, and drops every temporary table on that same connection when the evaluation ends, including after partial loads or errors.

## Example: separate provider and metric plugins

This standalone example (`location_example.py`) registers two in-memory `LocationProvider` classes in a provider plugin and consumes them from a separate metrics plugin using `city_blocks` and `city_streets` in `EPSG:32614`. Save these blocks as `location_example.py` and run `uv run python location_example.py`.

First import the SDK and geometry libraries:

```python title="location_example.py"
from typing import Annotated

import geopandas as gpd
import pandas as pd
import pandera.pandas as pa
from pandera.engines.geopandas_engine import Geometry
from pydantic import Field
from shapely.geometry import LineString, box

from lyra.runtime.local import LocalRunner
from lyra.sdk import (
    Dependency,
    Input,
    LocationDependency,
    LocationProvider,
    PluginDefinition,
    metric,
)
```

Define the in-memory records and a lookup helper that returns only the rows matching requested IDs:

```python title="location_example.py" {18-24}
RECORDS = {
    "block": {"block-1": {"geometry": box(0, 0, 100, 100)}},
    "street": {
        "street-1": {
            "parent_block_id": "block-1",
            "length_m": 100.0,
            "geometry": LineString([(0, 0), (100, 0)]),
        },
        "street-2": {
            "parent_block_id": "block-1",
            "length_m": 200.0,
            "geometry": LineString([(0, 50), (200, 50)]),
        },
    },
}


def resolve_records(kind: str, ids: list[str]) -> gpd.GeoDataFrame:
    rows = [
        {"location_id": item_id, **RECORDS[kind][item_id]}
        for item_id in ids
        if item_id in RECORDS[kind]
    ]
    return gpd.GeoDataFrame(rows, geometry="geometry", crs="EPSG:32614")
```

Declare the shared structural columns and strict provider schemas:

```python title="location_example.py" {3-6,10-13}
STRUCTURAL = {
    "location_id": pa.Column(
        str,
        unique=True,
        nullable=False,
        checks=pa.Check.str_length(min_value=1),
        description="Record identifier.",
        metadata={"unit": None},
    ),
    "geometry": pa.Column(
        Geometry(crs="EPSG:32614"),
        nullable=False,
        checks=pa.Check(lambda s: s.is_valid & ~s.is_empty, name="valid_geom"),
        description="Projected geometry.",
        metadata={"unit": None},
    ),
}
```

Extend `STRUCTURAL` for the street attributes and implement the two `LocationProvider` subclasses:

```python title="location_example.py" {1-2}
BLOCK_SCHEMA = pa.DataFrameSchema(STRUCTURAL, strict=True)
STREET_SCHEMA = pa.DataFrameSchema(
    STRUCTURAL
    | {
        "parent_block_id": pa.Column(
            str, description="Parent block ID.", metadata={"unit": None}
        ),
        "length_m": pa.Column(
            float, description="Street length.", metadata={"unit": "m"}
        ),
    },
    strict=True,
)
```

Implement `Blocks` and `Streets` wrapping `resolve_records()` inside `self.operation("resolve")`:

```python title="location_example.py" {2-4,12-14}
class Blocks(LocationProvider):
    id = "city_blocks"
    code_revision = "1"
    schema = BLOCK_SCHEMA

    def resolve(self, ids: list[str]) -> gpd.GeoDataFrame:
        with self.operation("resolve"):
            return resolve_records("block", ids)


class Streets(LocationProvider):
    id = "city_streets"
    code_revision = "1"
    schema = STREET_SCHEMA

    def resolve(self, ids: list[str]) -> gpd.GeoDataFrame:
        with self.operation("resolve"):
            return resolve_records("street", ids)
```

Define the shared output schema for both metrics:

```python title="location_example.py"
LENGTH_OUTPUT = pa.DataFrameSchema(
    {
        "block_id": pa.Column(
            "str",
            description="Parent block identifier.",
            metadata={"unit": None},
        ),
        "length_m": pa.Column(
            "float64", description="Street length.", metadata={"unit": "m"}
        ),
    },
    strict=True,
)
```

Define the `street_lengths` producer metric:

```python title="location_example.py" {5-6}
@metric(
    code_revision="1",
    name="street_lengths",
    description="Read lengths from selected streets.",
    inputs={"location": LocationDependency(provider=Streets.id)},
    outputs={"street_records": LENGTH_OUTPUT},
)
def street_lengths(
    location: Annotated[
        gpd.GeoDataFrame,
        Field(description="Streets with parent_block_id and length_m."),
    ],
) -> pd.DataFrame:
    return pd.DataFrame(location[["parent_block_id", "length_m"]]).rename(
        columns={"parent_block_id": "block_id"}
    )
```

Define `block_length_totals` consuming `street_lengths` with an explicit `.bind()` mapping:

```python title="location_example.py" {8-10}
@metric(
    code_revision="1",
    name="block_length_totals",
    description="Sum street lengths for each selected block.",
    inputs={
        "blocks": LocationDependency(provider=Blocks.id),
        "streets": LocationDependency(provider=Streets.id),
        "records": Dependency(
            "street_records", producer="street_lengths"
        ).bind(location=Input("streets")),
    },
    outputs={"block_totals": LENGTH_OUTPUT},
)
def block_length_totals(
    blocks: gpd.GeoDataFrame,
    streets: gpd.GeoDataFrame,
    records: pd.DataFrame,
) -> pd.DataFrame:
    del streets
    totals = records.groupby("block_id")["length_m"].sum()
    rows = [
        {"block_id": key, "length_m": float(totals.get(key, 0.0))}
        for key in blocks["location_id"]
    ]
    return pd.DataFrame(rows)
```

Register the providers and metrics in separate `PluginDefinition` objects and run them together in `LocalRunner`:

```python title="location_example.py" {1-2,7-13}
plugin = PluginDefinition(metrics=[street_lengths, block_length_totals])
provider = PluginDefinition(resources={"blocks": Blocks, "streets": Streets})
request = {
    "blocks": {"provider": "city_blocks", "ids": ["block-1"]},
    "streets": {"provider": "city_streets", "ids": ["street-1", "street-2"]},
}
runner = LocalRunner.from_definitions(
    {"metrics": plugin, "geography": provider}
)
tables = runner.run("block_length_totals", inputs=request).tables
assert tables["block_totals"].to_dict("records") == [
    {"block_id": "block-1", "length_m": 300.0},
]
```

To test a service-backed provider without external connections, pass a fake subclass in `resource_overrides={"streets": FakeStreets}`; see [Test a plugin](../testing/).
