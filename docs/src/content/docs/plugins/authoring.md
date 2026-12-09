---
title: Write and register metrics
description: Declare parameters, spatial inputs, computation granularity, revisions, and clear catalog descriptions for Lyra metrics.
contentType: How-to
sidebar: { label: "Write and register metrics" }
---

Define each [metric’s](../../concepts/how-lyra-works/#a-metric-declares-a-calculation) parameters, spatial inputs, output tables, and catalog description so Lyra can validate requests and advertise your calculation. Keep core calculation logic in standalone Python functions and use a `@metric` function to translate validated inputs and outputs. If you’re setting up a brand-new repository, start with the [plugin package template](../packaging/#start-a-new-plugin-from-scratch).

## Combine parameters, spatial inputs, and granularity

A metric function pairs a `MetricParameters` model for caller settings with `LocationDependency` entries for spatial records. First declare the parameter model and output schema:

```python {7-13}
from pydantic import Field, JsonValue

from lyra.sdk import MetricParameters


class MaintenanceParameters(MetricParameters):
    condition_threshold: int = Field(
        default=50,
        ge=0,
        le=100,
        description="Maintain streets scoring below this value.",
        examples=[50, 70],
    )
```

Put defaults on `MetricParameters` fields rather than on handler arguments, and omit the `parameters` argument when a metric has no settings. Use `Field(default_factory=...)` for mutable containers and `JsonValue` (imported from `pydantic`) for nested JSON structures. See [Parameter and handler rules](../../reference/parameters/) for all supported field types, nullability distinctions, and validator rules.

Next declare a strict Pandera output schema with `location_id` and `row_key` so output rows bind to the primary location input:

```python
from typing import Annotated

import geopandas as gpd
import pandas as pd
import pandera.pandas as pa

from lyra.sdk import LocationDependency, metric

MAINTENANCE = pa.DataFrameSchema(
    {
        "location_id": pa.Column(
            str, description="Street ID.", metadata={"unit": None}
        ),
        "row_key": pa.Column(
            str, description="Row key.", metadata={"unit": None}
        ),
        "length_m": pa.Column(
            float, description="Length to maintain.", metadata={"unit": "m"}
        ),
    },
    unique=["location_id", "row_key"],
    strict=True,
)
```

Attach `@metric` directly to the metric function to bind parameters, the primary spatial input, outputs, and computation granularity:

```python {6,8-9}
@metric(
    code_revision="1",
    name="street_maintenance",
    description="Length of selected streets scoring below the threshold.",
    inputs={
        "streets": LocationDependency(provider="city_streets", primary=True),
    },
    outputs={"maintenance": MAINTENANCE},
    granularity="per_location",
)
def street_maintenance(
    streets: Annotated[
        gpd.GeoDataFrame,
        Field(description="Streets in meters with condition_score."),
    ],
    parameters: MaintenanceParameters,
) -> pd.DataFrame:
    needs_work = streets["condition_score"] < parameters.condition_threshold
    return pd.DataFrame(
        {
            "location_id": streets["location_id"],
            "row_key": "maintenance",
            "length_m": streets.geometry.length.where(needs_work, 0.0),
        }
    )
```

Lyra validates parameters and location selections before acquiring data or queuing a server job, and attaches an [execution report](../../concepts/provenance/) to every completed run. Because `LocalRunner` and workers can execute independent metric functions concurrently when `max_parallel_metrics > 1`, treat all shared inputs as read-only and avoid mutating module-level state.

## Declare spatial inputs

Declare each provider input in `inputs` with `LocationDependency(provider="provider_id")` and annotate the matching parameter as `gpd.GeoDataFrame`. Describe what geometry and attributes your calculation expects with `Annotated[gpd.GeoDataFrame, Field(description="...")]` so those requirements appear in request schemas and inspection output.

Each spatial argument receives a `GeoDataFrame` in the provider’s CRS containing:

- `location_id`: the unique record identifier
- `geometry`: the active geometry column
- All attribute columns registered by the provider

Spatial arguments cannot be `None` or carry Python defaults. Copy the frame before editing or reprojecting it. Callers submit selections as `{"provider": "provider_id", "ids": ["street-1"]}`; an empty list is valid, and every supplied ID must be a nonempty string.

To derive locations inside the graph instead of asking callers for them, bind a [location operation](../location-operations/) with `LocationDependency(operation="...").bind(...)`. For external data that a metric reads directly through a resource, declare `origins=(Origin(id="...", revision="..."),)` on `@metric` (importing `Origin` from `lyra.sdk`). Don’t repeat origins for data received through location providers or upstream metric dependencies.

## Choose computation granularity

Computation granularity controls how Lyra partitions work and reuses saved outputs, separate from output [row granularity](../outputs/#declare-a-model):

- **`granularity="full"`** (default): evaluates the entire selection as one batch. Use this when results or schema checks depend on interactions across locations.
- **`granularity="per_location"`**: requires one `LocationDependency(..., primary=True)` input and partitions outputs by `location_id`. Choose it only when each primary location produces identical rows whether evaluated alone or alongside other primary locations, with all other resolved inputs fixed.

Read [Revisions, interventions, and caching](../../concepts/caching-and-revisions/#choose-computation-granularity) for overlapping selection behavior and partition reuse rules.

## Register concrete metrics and factories

Give every registered metric a unique name in `PluginDefinition`. When related metrics share logic with different fixed constants, build them with a Python factory so each concrete metric exposes its own name and schema:

```python
from collections.abc import Callable

import pandas as pd
import pandera.pandas as pa

from lyra.sdk import PluginDefinition, metric

SCORE = pa.DataFrameSchema(
    {
        "value": pa.Column(
            float, description="Scaled score.", metadata={"unit": None}
        ),
    },
    strict=True,
)
```

Define the factory and pass each generated metric function to `PluginDefinition`:

```python {4,16-17}
def score_metric(name: str, factor: float) -> Callable[[], pd.DataFrame]:
    @metric(
        code_revision="1",
        name=name,
        description=f"Score with a fixed multiplier of {factor}.",
        outputs={"score": SCORE},
    )
    def calculate() -> pd.DataFrame:
        return pd.DataFrame({"value": [factor]})

    return calculate


plugin = PluginDefinition(
    metrics=[
        score_metric("score_standard", 1.0),
        score_metric("score_double", 2.0),
    ]
)
```

Run a concrete metric locally by passing its registered name to `LocalRunner.from_definitions()`, or pass the same name in a server job’s `metric` field:

```python
from lyra.runtime.local import LocalRunner

runner = LocalRunner.from_definitions({"example": plugin})
tables = runner.run("score_double").tables
assert tables["score"]["value"].tolist() == [2.0]
```

Connect metrics with explicit `Dependency("score", producer="score_standard")` declarations; matching output names never link metrics automatically.

## Make intermediate metrics private

Metrics are public by default. Set `private=True` on `@metric` to hide an intermediate calculation from public discovery, HTTP submission, and `LocalRunner.run()`.

Public metrics can depend on private metrics, and Lyra executes and reuses them normally. Private metrics still appear in `plugin.describe()` and dependency diagrams. To exercise a private metric directly during development, call `runner.run_development("metric_name", inputs=..., parameters=...)` or invoke the Python function directly in a unit test.

## Assign an implementation revision

Set `code_revision` to an opaque, nonblank string (such as `"1"` or `"2026-04"`) to version a metric’s calculation. Omitting `code_revision` is equivalent to `code_revision=None`, and Lyra compares tokens verbatim (`"2"` and `"02"` are distinct).

Update `code_revision` whenever changes to the handler, helpers, or output schema alter results for the same resolved inputs. See the [revision table in Revisions, interventions, and caching](../../concepts/caching-and-revisions/#keep-cached-results-current) to decide whether to bump `code_revision` or an `Origin.revision`.

## Write useful metric descriptions

Callers rely on catalog metadata to choose a metric, configure its inputs, and interpret returned tables. Write each description around the decision its reader needs to make:

| Field | Explain |
| --- | --- |
| Metric `description` | What the calculation measures, its boundary assumptions, and how to interpret the result |
| Parameter `Field(description=...)` | What the caller chooses and how that choice affects the result |
| Output schema `metadata` | Row `meaning` and row `granularity` (what one row represents); see [output tables](../outputs/) |
| Output column `description` | What each value means, including scale and missing-value rules |
| Provider `description` | What one record represents and which dataset its provider ID selects |
| `Origin(description=...)` | Which external source is read and what data vintage its revision covers |

Put the most informative summary in the opening sentence. Model Context Protocol (MCP) catalog listings abbreviate long metric descriptions, while HTTP `GET /metrics`, individual metric inspection, and `lyra-plugin describe` return the complete text.

Contrast vague metadata with concrete descriptions that state coverage boundaries, data vintage, and parameter meaning:

```python
# Vague: hides boundary coverage, data year, and parameter role
vague_param = Field(default=2025, description="Year.")
vague_metric = "Population."

# Concrete: states boundary rule, vintage, and what the parameter selects
clear_param = Field(
    default=2025,
    description="Census release year for resident counts (2020 to 2025).",
)
clear_metric = (
    "Resident count across full census tracts intersecting the selection, "
    "using 2020 tract boundaries and counts from the requested census year."
)
```

Keep implementation mechanics such as routine reprojection, internal band names, and deployment credentials out of catalog descriptions unless they affect how callers choose inputs or interpret results. Run `uv run lyra-plugin describe` and verify that a caller can understand the metric without opening your repository README.

## Inspect registered definitions

Inspect registered metadata without opening resources or running handlers by calling `plugin.describe(name)` or `plugin.implementation(name)`:

- **`plugin.describe(name)`**: returns a `NodeDescription` whose `manifest` holds `request_schema`, `parameters_schema`, `location_inputs`, and metric `outputs` (or an operation’s `output_contract`).
- **`plugin.implementation(name)`**: returns a `NodeImplementation` exposing `function`, `parameters`, `manifest`, `schemas`, and `accepts_context`.

Unknown node names raise `PluginDefinitionError` (imported from `lyra.contracts.errors`). Use `plugin.resources` to inspect registered resource and `LocationProvider` classes by name.

**Split-plugin caveat**: calling `plugin.describe(name)` or `plugin.implementation(name)` on a standalone `PluginDefinition` resolves only providers and operations registered in that same object. If a metric references a provider registered in a separate `PluginDefinition`, those single-plugin methods raise `ValueError: Unknown provider` (or `ValueError: Unknown location operation`). Inspect cross-plugin definitions through `lyra-plugin describe --include-project ...` in the CLI or compile all involved `PluginDefinition` objects together in a runner.

Continue to [Declare output tables and units](../outputs/) for Pandera contracts and location ownership, or [Package and inspect a plugin](../packaging/) for CLI inspection commands.
