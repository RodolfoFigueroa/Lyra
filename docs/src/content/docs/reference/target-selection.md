---
title: Target selection rules
description: Look up target_selector signatures, supported Ibis filters, spatial parameters, and correspondence mapping rules.
contentType: Reference
sidebar: { label: "Target selection rules" }
---

Use this reference when adding `target_selector` to a `@location_operation`. The selector filters one [managed provider](../../plugins/location-providers/#use-managed-parquet-and-postgis-providers), Lyra materializes the matching candidates, and the mapping callback assigns target IDs to each source location.

The examples below assume two registered managed providers:

| Provider ID | Records | CRS |
| --- | --- | --- |
| `managed_blocks` | Blocks with `location_id` and `geometry` | EPSG:4326 |
| `managed_trees` | Trees with `location_id`, `geometry`, and numeric `height` in meters | EPSG:32614, meter distance units |

## Callback arguments

Lyra invokes both callbacks by position with these arguments:

| Callback | First argument | Second argument | Return value |
| --- | --- | --- | --- |
| Target selector | Source `GeoDataFrame` | Unbound `ibis.expr.types.Table` | Filtered Ibis table |
| Mapping callback | Source `GeoDataFrame` | Candidate `GeoDataFrame` | `dict[str, tuple[str, ...]]` |

The unbound Ibis table exposes the target provider’s schema without reading rows. Lyra executes the returned expression through the target backend before calling the mapping callback.

Positional parameter names can differ between callbacks and from the `inputs` key (for example, declare `blocks`, select with `(sources, trees)`, and map with `(records, pool)`), while `.bind()` always uses `blocks`. Both callbacks either omit keyword-only `parameters` or annotate it with the exact same `MetricParameters` subclass; see [Operation callback signatures](../parameters/#operation-callback-signatures).

## Supported filters

Return the supplied Ibis table unchanged or apply row filters that preserve every registered column and value:

```python title="target_selection.py" {6,10}
import geopandas as gpd
import ibis.expr.types as ir


def select_all_trees(sources: gpd.GeoDataFrame, trees: ir.Table) -> ir.Table:
    return trees


def select_tall_trees(sources: gpd.GeoDataFrame, trees: ir.Table) -> ir.Table:
    return trees.filter(trees.height > 5)
```

Selectors must return an `ibis.expr.types.Table` rather than a bare Boolean predicate. Supported filter expressions include:

- Comparisons and Boolean composition
- Null checks and membership in literal collections
- Row-wise spatial predicates supported by the provider’s backend

Chained `.filter()` calls are supported, and only predicates evaluating to true select a row under backend SQL null semantics.

Lyra rejects these expression forms instead of falling back to Python filtering:

- Other relations, joins, and subqueries
- Aggregates and window functions
- Projections and computed columns
- Unions, sorting, limits, offsets, and sampling
- Raw SQL expressions and user-defined functions

Never materialize the symbolic Ibis table inside the selector with `execute()`, `to_pandas()`, or similar calls.

## Spatial filters and parameters

Spatial predicates require coordinates and distance units matching the target CRS. Reproject source geometries explicitly in both callbacks whenever source and target CRSs differ; Lyra never reprojects or converts units automatically.

Define shared height and distance thresholds in meters with a `MetricParameters` subclass:

```python title="target_selection.py"
import ibis
import ibis.expr.datatypes as dt
from pydantic import Field
from lyra.sdk import LocationDependency, MetricParameters, location_operation


class TreeParameters(MetricParameters):
    minimum_height: float = Field(
        5.0, ge=0, description="Exclusive minimum height in meters."
    )
    maximum_distance: float = Field(
        100.0, ge=0, description="Inclusive distance limit in meters."
    )
```

This selector reprojects blocks into `EPSG:32614` before filtering nearby trees. Set the geometry literal’s SRID to match the target CRS after reprojection; assigning an SRID alone does not transform coordinates:

```python title="target_selection.py" {6-13}
def select_nearby_trees(
    sources: gpd.GeoDataFrame, trees: ir.Table, *, parameters: TreeParameters
) -> ir.Table:
    if sources.empty:
        return trees.filter([False])
    projected = sources.to_crs("EPSG:32614")
    area = ibis.literal(
        projected.geometry.union_all(), type=dt.GeoSpatial(srid=32614)
    )
    return trees.filter(
        trees.height > parameters.minimum_height,
        trees.geometry.d_within(area, distance=parameters.maximum_distance),
    )
```

## Mapping and correspondence rules

Return every candidate your mapping callback needs from `target_selector`, then assign each source location its tuple of target IDs (its **correspondence** pairs) in the decorated mapping callback:

```python title="target_selection.py" {6-8,15-25}
@location_operation(
    name="nearby_trees",
    code_revision="1",
    description="Map blocks to mature trees within the requested distance.",
    inputs={"blocks": LocationDependency(provider="managed_blocks")},
    target_provider="managed_trees",
    target_selector=select_nearby_trees,
    granularity="per_location",
)
def nearby_trees(
    records: gpd.GeoDataFrame, pool: gpd.GeoDataFrame,
    *, parameters: TreeParameters,
) -> dict[str, tuple[str, ...]]:
    distinct = records.drop_duplicates("location_id")
    if pool.empty:
        return dict.fromkeys(distinct.location_id, ())
    projected = distinct.to_crs("EPSG:32614")
    limit = parameters.maximum_distance
    pairs = zip(projected.location_id, projected.geometry, strict=True)
    return {
        block_id: tuple(
            sorted(pool.loc[pool.geometry.distance(g) <= limit, "location_id"])
        )
        for block_id, g in pairs
    }
```

Returned correspondence mappings must satisfy four rules:

- Every key belongs to the supplied source `location_id` values
- Every target ID belongs to this invocation’s validated candidate pool
- Each source tuple contains unique target IDs
- Multiple sources may share the same target ID

Lyra forwards the validated candidate records directly without a second exact-ID lookup (unlike an [ID-only location operation](../../plugins/location-operations/)). Deduplicate incoming source records when your operation consumes an upstream correspondence that can repeat a source ID, unless your logic depends on incoming pairs.

With computation granularity `granularity="per_location"`, both callbacks together must produce the exact same mapping for each source regardless of other sources in the batch. For example, to pick the three nearest schools within 2&nbsp;km of each block, select all schools within 2&nbsp;km of any supplied block in the selector, then sort each block’s eligible schools by distance and `location_id` in the mapper and keep the first three.

## Interventions, empty selections, and revisions

When a run applies interventions (temporary record additions or removals) to the target catalog, the selector’s Ibis table represents the effective dataset containing remaining base records plus additions, so one filter tests both in the backend. For PostGIS target providers queried with interventions, grant the database role `TEMPORARY` privileges as documented in [PostGIS relation configuration](../../plugins/location-providers/#postgis-relation-configuration).

Lyra handles empty selections and errors according to source and candidate counts:

| Condition | Behavior |
| --- | --- |
| Empty source selection | Skips both callbacks and candidate query; returns an empty mapping |
| Nonempty sources, zero matching candidates | Calls the mapping callback with a typed empty candidate `GeoDataFrame` preserving schema and CRS |
| Acquisition or validation failure | Fails the operation instead of returning an empty mapping |

With zero candidates, return empty tuples (or omit source keys) to accept empty matches, or raise a domain error if matches are required.

Keep both callbacks purely computational: neither callback can declare `Resource(...)` dependencies, direct `origins`, metric dependencies, or extra location inputs, and neither should read files or call external services. Because the target provider is fixed on the decorator and selectors have no separate expression hash, bump `code_revision` whenever selector or mapping behavior changes.
