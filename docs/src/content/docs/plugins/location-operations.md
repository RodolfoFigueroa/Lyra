---
title: Derive and route locations
description: Map source locations to target-provider records, configure canonical routes and tie-breaking preferences, and filter managed targets.
contentType: How-to
sidebar: { label: "Derive and route locations" }
---

Use a `@location_operation` when one calculation needs target-provider records derived from a caller’s source selection, or when callers should be able to select a broader geography (such as blocks) for a street metric. [Location providers](../location-providers/) resolve exact IDs, location operations return source-to-target ID mappings, and metrics compute output tables.

## Derive locations inside a graph

This runnable example (`derived_example.py`) derives streets from blocks using the in-memory fixtures in `examples/location-plugin` (`location_plugin.graph`, which uses block IDs `b1`, `b2`, `b-empty` in `EPSG:3857`, separate from `examples/city-plugin`). Create `derived_example.py` at the repository root with these imports:

```python title="derived_example.py"
import geopandas as gpd
import pandas as pd
from location_plugin.graph import (
    BLOCKS,
    SCORES,
    STREETS,
    BlockProvider,
    StreetProvider,
    membership,
    street_mapping,
    street_score,
)
from lyra.runtime.local import LocalRunner
from lyra.sdk import (
    Dependency,
    Input,
    LocationDependency,
    PluginDefinition,
    location_operation,
    metric,
)
```

Declare `@location_operation` with one provider input in `inputs` and a fixed `target_provider`. An ID-only operation callback accepts one positional source `GeoDataFrame` and optional keyword-only `parameters: YourParameters`:

```python title="derived_example.py" {5-6,8-9}
@location_operation(
    code_revision="1",
    name="select_streets",
    description="Select streets belonging to selected blocks.",
    inputs={"blocks": LocationDependency(provider=BLOCKS)},
    target_provider=STREETS,
)
def select_streets(blocks: gpd.GeoDataFrame) -> dict[str, tuple[str, ...]]:
    return street_mapping(blocks)
```

Return a `dict[str, tuple[str, ...]]` mapping each source ID to a tuple of target IDs (an empty tuple represents a source with no matches). When multiple sources select the same target, Lyra preserves each source/target pair, called a **correspondence** (for example, `("b1", "s2")` and `("b2", "s2")`), and attaches `source_location_id` alongside the target’s `location_id`.

Bind `select_streets` through a `LocationDependency`:

```python title="derived_example.py" {2}
selected = LocationDependency(operation="select_streets").bind(
    blocks=Input("blocks"),
)
```

Attach `@metric` directly to `block_score` and pass `selected` to `street_score`’s inputs. Because both street arguments bind the same operation invocation, Lyra runs `select_streets` once and reuses its validated output:

```python title="derived_example.py" {5-11}
@metric(
    code_revision="1",
    name="block_score",
    description="Aggregate derived street scores with membership weights.",
    inputs={
        "blocks": LocationDependency(provider=BLOCKS),
        "scores": Dependency("street_scores", producer="street_score").bind(
            streets=selected, surroundings=selected
        ),
        "members": Dependency("membership", producer="street_membership"),
    },
    outputs={"block_scores": SCORES},
)
def block_score(
    blocks: gpd.GeoDataFrame,
    scores: pd.DataFrame,
    members: pd.DataFrame,
) -> pd.DataFrame:
    joined = members.merge(scores, left_on="street_id", right_on="id")
    totals = (joined.score * joined.weight).groupby(joined.block_id).sum()
    ids = pd.Series(blocks.location_id, dtype="str")
    scores_col = pd.Series(
        [float(totals.get(key, 0.0)) for key in ids], dtype="float64"
    )
    return pd.DataFrame({"id": ids, "score": scores_col})
```

Every `Input(...)` nested in `block_score`’s declaration reads `block_score`’s resolved inputs (here `Input("blocks")` feeds `select_streets` even though `street_score` declares no `blocks` argument). Location operations cannot declare table dependencies or dependency bindings; explicit parameter bindings belong on the consuming metric’s `Dependency` or `LocationDependency`. See [Connect metrics and dependencies](../dependencies/) for nested binding examples.

Register the providers, operation, and metrics, then run `block_score` with public block IDs:

```python title="derived_example.py" {7-20}
plugin = PluginDefinition(
    metrics=[membership, street_score, block_score],
    location_operations=[select_streets],
    resources={"blocks": BlockProvider, "streets": StreetProvider},
)
runner = LocalRunner.from_definitions({"city_example": plugin})
tables = runner.run(
    "block_score",
    inputs={
        "blocks": {
            "provider": "city_blocks",
            "ids": ["b1", "b2", "b-empty"],
        }
    },
).tables
assert tables["block_scores"].to_dict("records") == [
    {"id": "b1", "score": 4.5},
    {"id": "b2", "score": 4.5},
    {"id": "b-empty", "score": 0.0},
]
```

Run the script from the repository root with `examples/location-plugin` on `PYTHONPATH`:

```sh
PYTHONPATH=examples/location-plugin uv run python derived_example.py
```

`b-empty` resolves to a block with no streets, so `block_score` produces `0.0`. Both local and server runs validate request structure up front, resolve IDs during execution, and report the failing node and input name if any target ID is missing.

## Resolve existing target records

Every target ID returned by a location operation must exist in its declared `target_provider`. Lyra resolves those complete target provider records, preserving the target schema and provider scope even when all source groups are empty; missing target IDs fail acquisition.

In `examples/location-plugin/location_plugin/graph.py`, `site_buffers` maps site IDs to precomputed 10&nbsp;m buffer records in `analysis_buffers`. The provider owns the projected buffer geometry while the operation computes only the ID mapping, and `site_coverage` forwards selected sites through that operation:

```python {2-4}
areas = Dependency("buffer_areas", producer="buffer_area").bind(
    buffers=LocationDependency(operation="site_buffers").bind(
        sites=Input("sites"),
    ),
)
```

Callers submit site IDs from `analysis_sites`, and your plugin owns any reprojection, geometry repair, or spatial algorithm needed inside metrics.

## Offer canonical public selection

Set `canonical=True` on `@location_operation` so Lyra can select the operation automatically whenever a caller’s provider (or a bound dependency’s provider) differs from an input’s required provider:

```python {4}
@location_operation(
    code_revision="1",
    name="city_streets_for_blocks",
    canonical=True,
    description="Select streets belonging to each block.",
    inputs={"blocks": LocationDependency(provider="city_blocks")},
    target_provider="city_streets",
)
def streets_for_blocks(blocks: gpd.GeoDataFrame) -> dict[str, tuple[str, ...]]:
    return street_mapping(blocks)
```

A canonical location operation must follow these rules:

- Declare one provider input in `inputs` and one `target_provider` ID
- Declare defaults on every field of its `MetricParameters` model if it accepts `parameters` (noncanonical operations invoked through explicit `LocationDependency(operation=...)` bindings may have required parameters)
- Compute purely from its allowed inputs without resources, direct origins, or table dependencies
- Accept one positional source `GeoDataFrame` (or `(source, candidates)` when using `target_selector`) and optional keyword-only `parameters`

Automatic canonical operations always use their own parameter defaults and never inherit matching metric parameters. Selecting a broader source (such as blocks for a street metric) supplies street records to the metric and keeps the metric’s declared output row granularity. Downstream metrics should handle empty tables, deduplicate `location_id` when computing once per target, or preserve correspondences with distinct [row keys](../outputs/#declare-location-ownership).

Across all enabled plugins, Lyra picks the canonical route with the fewest operations. Preparation rejects missing routes, untied shortest-route ties, and execution cycles before queuing a job or reading provider data. Because alternative routes can yield different target sets, Lyra locks in the accepted route for the run even if another path has saved results.

## Choose a route when shortest paths tie

When two shortest canonical routes connect the same source and target providers, break the tie by passing `route_preferences` to `PluginDefinition` as sequences of decorated operation functions in execution order:

```python {5}
plugin = PluginDefinition(
    metrics=[block_count],
    location_operations=[select_streets, alternate_streets],
    resources={"blocks": CapabilityBlocks, "streets": CapabilityStreets},
    route_preferences=[(select_streets,)],
)
```

Lyra infers the source provider from the first operation and the target provider from the last, and applies that preference across all metrics. Lyra rejects empty sequences, unknown or noncanonical operations, disconnected hops where one operation’s target doesn’t match the next operation’s source, routes longer than a shortest path, and conflicting preferences for the same provider pair.

## Filter candidates with a target selector and choose granularity

Attach `target_selector` to `@location_operation` when your mapping needs target attributes or geometry from a [managed Parquet or PostGIS provider](../location-providers/#use-managed-parquet-and-postgis-providers). Both callbacks use a two-positional-argument signature (plus optional keyword-only `parameters` sharing the same `MetricParameters` class):

- **`target_selector(source, target_relation)`**: receives the source `GeoDataFrame` and a symbolic Ibis table, and returns a filtered Ibis expression
- **Mapping callback `(source, candidates)`**: receives the source `GeoDataFrame` and the materialized candidate `GeoDataFrame`, and returns `dict[str, tuple[str, ...]]`

Set `granularity="per_location"` (the default is `"full"`) when each source location selects identical targets regardless of which other source locations appear in the batch, with all other resolved inputs fixed. This example from `examples/location-plugin/location_plugin/managed.py` finds up to three nearest schools within 2&nbsp;km per block:

```python {7-8,10-12}
@location_operation(
    name="nearest_schools",
    code_revision="1",
    description="Map each block to its three nearest schools within 2 km.",
    inputs={"blocks": LocationDependency(provider=CityBlocks.id)},
    target_provider=Schools.id,
    target_selector=schools_in_range,
    granularity="per_location",
)
def nearest_schools(
    blocks: gpd.GeoDataFrame, candidates: gpd.GeoDataFrame
) -> dict[str, tuple[str, ...]]:
    projected = blocks.drop_duplicates("location_id").to_crs("EPSG:32614")
    groups = {}
    for identifier, geometry in zip(
        projected.location_id, projected.geometry, strict=True
    ):
        distances = candidates.geometry.distance(geometry)
        eligible = candidates.assign(distance=distances).loc[distances <= 2000]
        ranked = eligible.sort_values(["distance", "location_id"])
        groups[identifier] = tuple(ranked.location_id.head(3))
    return groups
```

With `granularity="per_location"`, a cache hit skips both callbacks and the candidate query, including for saved empty groups; on a miss, Lyra runs `target_selector` against the target provider for the uncached sources. See [Target selection rules](../../reference/target-selection/) for supported Ibis filters and intervention overlays, and [Computation granularity](../../concepts/caching-and-revisions/#choose-computation-granularity) for batch reuse semantics.

## Inspect and test location graphs

Inspect operation declarations, canonical flags, and location edges without acquiring resources:

```sh
uv run lyra-plugin describe --project examples/location-plugin --json
uv run lyra-plugin diagram --project examples/location-plugin --detailed
```

Use [isolated plugin tests](../testing/) to verify callbacks and local graphs. In this repository, `examples/location-plugin/tests/test_location_examples.py` exercises `examples/location-plugin` through manifest inspection, local execution, fake-worker submission, empty selections, hybrid summaries, and canonical routing.
