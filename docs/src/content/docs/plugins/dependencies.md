---
title: Connect metrics and dependencies
description: Wire producer outputs into consumer metrics, forward or rename parameters, bind spatial inputs, and export dependency diagrams.
contentType: How-to
sidebar: { label: "Connect metrics and dependencies" }
---

Declare a `Dependency` when a metric needs a table produced by another metric. Lyra resolves the dependency graph, runs each producer before its consumers, and passes the validated tables to your metric function. For a step-by-step introduction using the city project, see [Build a city plugin](../tutorial/dependencies/).

## Connect producer and consumer metrics

A producer supplies a named output table, and a consumer requests it with `Dependency(output_name, producer="producer_name")`. Start `maintenance_graph.py` by importing the helper functions, producers, and schemas from `examples/city-plugin`:

```python title="maintenance_graph.py"
import geopandas as gpd
import pandas as pd
from city_example.calculations import calculate_maintenance
from city_example.data import streets_path
from city_example.metrics import (
    MaintenanceParameters,
    street_conditions,
    street_lengths,
)
from city_example.provider import CityStreetProvider
from city_example.schemas import MAINTENANCE, STREETS
from lyra.runtime.local import LocalRunner
from lyra.sdk import (
    Dependency,
    LocationDependency,
    PluginDefinition,
    ResourceConfig,
    metric,
)
```

Next declare `street_maintenance` requesting both upstream outputs in `inputs`:

```python title="maintenance_graph.py" {5-14}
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
```

Add the function directly below the decorator. It receives the tables from both producers:

```python title="maintenance_graph.py" {4-5,8-12}
def street_maintenance(
    streets: gpd.GeoDataFrame,
    parameters: MaintenanceParameters,
    lengths: pd.DataFrame,
    conditions: pd.DataFrame,
) -> pd.DataFrame:
    del streets
    return calculate_maintenance(
        lengths,
        conditions,
        parameters.condition_threshold,
    )
```

All three metrics declare the same `streets` input name, so Lyra forwards the selected streets to both producers automatically. Register the metrics and provider, run the graph locally, and print the resulting table:

```python title="maintenance_graph.py" {5-20}
plugin = PluginDefinition(
    metrics=[street_lengths, street_conditions, street_maintenance],
    resources={"city_streets": CityStreetProvider},
)
runner = LocalRunner.from_definitions(
    {"city": plugin},
    resource_config={
        "city_streets": ResourceConfig(config={"path": streets_path()}),
    },
)
tables = runner.run(
    "city_street_maintenance",
    inputs={
        "streets": {
            "provider": "city_streets",
            "ids": ["street-1"],
        }
    },
).tables
print(tables["maintenance"])
```

Run `uv run python maintenance_graph.py` from `examples/city-plugin`. `tables["maintenance"]` prints `street-1` with `100.0` for `maintenance_length_m` because its length is 100&nbsp;m and its condition score of 20 falls below the default threshold of 50.

Dependencies can cross plugins without importing the producer’s Python module; enable both plugins in the runner or deployment configuration.

## Forward or rename parameters

When a producer declares parameters, Lyra resolves each parameter value in this precedence order:

1. An explicit entry in `Dependency(..., parameters={...})`
2. A parameter with the same name on the consumer, including its default
3. The producer’s own default
4. A preparation error if a required parameter still has no value

To map a consumer parameter with a different name, pass an `Input` path in `parameters=`:

```python {7}
from lyra.sdk import Dependency, Input

inputs = {
    "records": Dependency(
        "example_selected_records",
        producer="example_selected_source",
        parameters={"year": Input("parameters.baseline_year")},
    ),
}
```

Every `Input` path reads a field declared by the metric that owns the dependency declaration. Parameter overrides replace whole fields, including nested objects, and treat `None` as an explicit override. Literal dictionaries in `parameters=` stay plain JSON values even if their keys resemble an `Input` reference.

## Forward the required spatial inputs

When a consumer and producer use different names for the same location selection, connect them with `.bind()`. Lyra checks explicit `.bind()` mappings before forwarding matching input names:

```python {2}
inputs["records"] = inputs["records"].bind(
    streets=Input("selected_streets"),
)
```

`.bind()` returns a new dependency object without mutating the original, so assign the returned value. Chained `.bind()` calls replace only the keywords you pass and preserve earlier bindings.

Follow these rules when binding spatial inputs:

- Use the producer’s declared location input name as the `.bind()` keyword (or the operation’s declared source name when binding a location operation)
- Pass `Input("...")` references or nested `LocationDependency` declarations, never literal values
- Declare any input name referenced by `Input("...")` on the consuming metric, even if the metric forwards it only to a dependency

When the bound selection’s provider differs from what the producer requires, Lyra inserts a [canonical route](../location-operations/#offer-canonical-public-selection) automatically (choosing the shortest path and applying registered tie-breaking preferences). If an explicit binding invokes a location operation whose `target_provider` still differs from the producer’s required provider, Lyra appends a canonical route after the operation. Missing or ambiguous routes fail preparation before any data is acquired.

## Declare derived location bindings

Pass a `LocationDependency(operation=...)` inside `.bind()` when a dependency requires locations derived by one or more [location operations](../location-operations/). Lyra runs nested operations in order before invoking the metric:

```python {6-13}
from lyra.sdk import Dependency, Input, LocationDependency

records = Dependency(output="street_records", producer="street_records").bind(
    streets=LocationDependency(
        operation="select_streets",
        parameters={"year": Input("parameters.year")},
    ).bind(
        region=LocationDependency(
            operation="buffer_region",
            parameters={"distance": 100},
        ).bind(source=Input("lots")),
    ),
)
```

Every `Input` reference in a nested binding reads the resolved inputs of the metric that declares `records`. Derived bindings don’t add public request fields, and location operations themselves cannot declare table dependencies or dependency bindings.

Perform spatial operations such as reprojection, joins, coverage checks, and area calculations directly in your plugin with GeoPandas (for example, `frame.to_crs("EPSG:32614").geometry.area` for areas in square meters). If a downstream metric needs a computed boundary as a table, return it as a `GeoDataFrame` output and consume it through a `Dependency`.

## Inspect the dependency graph

Export a Mermaid diagram from your registered plugin with `lyra-plugin diagram`:

```sh
uv run lyra-plugin diagram --project . --output graph.mmd
uv run lyra-plugin diagram --project . --detailed --output graph.mmd
```

Repeat `--include-project your_project_path_here` to include dependency plugins using paths relative to your working directory, or omit `--output` to print to standard output. Add `--detailed` to include output schemas, units, and dependency input mappings.

Read [Dependency graphs and location routing](../../concepts/graphs/) for execution ordering, parallel branches, and failure handling, or continue to [Derive and route locations](../location-operations/).
