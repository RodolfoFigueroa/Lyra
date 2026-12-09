---
title: Run plugins locally
description: Run installed or in-memory plugins from Python with LocalRunner, sessions, named targets, and interventions.
contentType: How-to
sidebar: { label: "Run plugins locally" }
---

Use `LocalRunner` to execute plugins directly inside your Python process and receive pandas DataFrames and GeoPandas GeoDataFrames without running a server. Install `lyra[runtime]` in the same environment as your plugins; if you haven’t run a metric yet, start with [Run your first metric locally](../../start/local/).

## Load an installed plugin

Install Lyra’s runtime, the city plugin, and DuckDB’s spatial extension. Replace `/your_lyra_checkout_here` with your checkout’s absolute path:

```sh
uv add --extra runtime /your_lyra_checkout_here
uv add /your_lyra_checkout_here/examples/city-plugin
uv run python -c "import duckdb; duckdb.sql('INSTALL spatial')"
```

DuckDB caches the `spatial` extension after the first install. If you built your own copy in [Build a city plugin](../../plugins/tutorial/test-and-package/), export its `create_plugin` factory before installing that directory. The `lyra-city-example` package registers `city_street_maintenance`, its upstream metrics, and the `city_streets` and `city_blocks` providers for the bundled data.

Create `run_installed.py` and bind the two providers to their bundled files:

```python title="run_installed.py"
from city_example.data import blocks_path, streets_path
from lyra.runtime.local import LocalRunner
from lyra.sdk import ResourceConfig

runner = LocalRunner(
    plugins=["lyra-city-example"],
    resource_config={
        "city_streets": ResourceConfig(config={"path": streets_path()}),
        "city_blocks": ResourceConfig(config={"path": blocks_path()}),
    },
)
```

Add the request and print its result. Run `uv run python run_installed.py` to see the table and job ID:

```python title="run_installed.py" {1-8,11-12}
result = runner.run(
    "city_street_maintenance",
    inputs={
        "streets": {
            "provider": "city_streets",
            "ids": ["street-1"],
        }
    },
)
tables = result.tables
print(tables["maintenance"])
print(result.metadata.job_id)
print(result.report.request.parameters)
assert result.report.job_id == result.metadata.job_id
```

The `maintenance` table returns one row for `street-1` with both `length_m` and `maintenance_length_m` equal to `100.0`, because its condition score of `20` falls below your threshold of `50`.

Include every distribution required by the dependency graph in `plugins=[...]`; Lyra loads each package through its `lyra.plugins` entry point named `plugin`. For plugin definitions already in memory, use `LocalRunner.from_definitions({"example": plugin})`, where each key names the owning plugin.

Both constructors accept two execution-tuning keywords:

- **`max_parallel_metrics`**: positive integer (default `1`) setting how many independent ready metric functions run concurrently in a thread pool
- **`session_cache_bytes`**: byte limit (default `268435456`, or 256&nbsp;MB) for each session’s in-memory `SessionMemo` before evicting active entries to temporary spill files (`0` spills immediately)

## Supply ID selections

Pass a JSON-compatible mapping for every named location input, containing two keys:

- **`provider`**: the registered provider ID, such as `"city_streets"`
- **`ids`**: a list of nonempty string record IDs (or `[]` for an empty selection)

Before loading data, `LocalRunner` verifies that each input accepts the chosen provider, validates your `parameters` (applying defaults), and selects any [canonical route](../../concepts/graphs/#convert-accepted-public-selections). For example, passing `{"provider": "city_blocks", "ids": ["block-1", "block-2"]}` to `city_street_maintenance` routes through `city_streets_for_blocks` and returns three street rows (100&nbsp;m, 0&nbsp;m, and 300&nbsp;m).

During provider resolution, Lyra sends distinct IDs in their first-occurrence order and fails if any ID is unknown. Stored result tables don’t guarantee row order, so align joined tables by declared identifier columns and sort explicitly when display order matters.

Omit `inputs` or `parameters` (or pass `None`) to use an empty mapping before validation, or unpack a request dictionary with `runner.run(metric, **request)`. Enable every plugin that registers a required provider; provider IDs must be unique across enabled plugins.

## Run with a street proposal

Test scenario changes without modifying the underlying dataset by passing an `Intervention` (a temporary set of record additions or removals for one run). Prepare added rows in the provider’s CRS (`EPSG:32614` for `city_streets`), assign each added row a new `location_id`, and list replaced IDs in `remove`:

```python title="street_proposal.py"
import geopandas as gpd
from shapely.geometry import LineString

from city_example.data import streets_path
from lyra.data.interventions import Intervention
from lyra.runtime.local import LocalRunner
from lyra.sdk import ResourceConfig

additions = gpd.GeoDataFrame(
    {"location_id": ["proposed-1"], "condition_score": [20.0]},
    geometry=[LineString([(500050, 2100000), (500050, 2100150)])],
    crs="EPSG:32614",
)
proposal = Intervention(
    catalog="city_streets",
    id="street-extension",
    revision="1",
    add=additions,
    remove=["street-1"],
)
```

Add the request and run it against the proposed street. The intervention supplies the geometry for `proposed-1`:

```python title="street_proposal.py" {1,8-11}
inputs = {"streets": {"provider": "city_streets", "ids": ["proposed-1"]}}
runner = LocalRunner(
    plugins=["lyra-city-example"],
    resource_config={
        "city_streets": ResourceConfig(config={"path": streets_path()}),
    },
)
result = runner.run(
    "city_street_lengths",
    inputs=inputs,
    interventions=[proposal],
)
print(result.tables["lengths"])
```

The `lengths` table returns `proposed-1` with `length_m` equal to `150.0`. Lyra copies your inputs at preparation, so editing `additions` or `proposal` afterward doesn’t alter the run. To submit removals alone, omit `add` or pass a zero-row GeoDataFrame; read [Prepare changes for a catalog](../spatial-inputs/#prepare-changes-for-a-catalog) for full validation rules.

## Compare scenarios in a session

Open an `EvaluationSession` to evaluate two thresholds with the same open resources. Lyra can reuse work during the session. Call `session.publish()` to save the trial you choose.

Create `compare_scenarios.py` with the bundled street provider and a two-street selection:

```python title="compare_scenarios.py"
from city_example.data import streets_path
from lyra.runtime.local import LocalRunner
from lyra.sdk import ResourceConfig

runner = LocalRunner(
    plugins=["lyra-city-example"],
    resource_config={
        "city_streets": ResourceConfig(config={"path": streets_path()}),
    },
)
inputs = {
    "streets": {"provider": "city_streets", "ids": ["street-1", "street-2"]},
}
```

Evaluate both thresholds and publish the trial with the most maintenance work within 150&nbsp;m:

```python title="compare_scenarios.py" {3-9,13-16}
with runner.session() as session:
    trials = [
        session.evaluate(
            "city_street_maintenance",
            inputs=inputs,
            parameters={"condition_threshold": threshold},
        )
        for threshold in (50, 90)
    ]
    tables = [trial.tables["maintenance"] for trial in trials]
    workloads = [table["maintenance_length_m"].sum() for table in tables]
    selected = max(
        (i for i in range(len(trials)) if workloads[i] <= 150),
        key=workloads.__getitem__,
    )
    saved = session.publish(trials[selected])
```

The threshold of 50 fits the budget with 100&nbsp;m of maintenance. Exiting the session closes its resources and deletes session spill files.

### Evaluate named targets together

Use named targets to evaluate multiple requests together. Shared nodes run once in that evaluation, even when `reuse=False` bypasses SQLite and session caches. Start `evaluate_targets.py` with the same street selection:

```python title="evaluate_targets.py"
from city_example.data import streets_path
from lyra.runtime.local import LocalRunner
from lyra.runtime.results import ResultStore
from lyra.sdk import ResourceConfig

runner = LocalRunner(
    plugins=["lyra-city-example"],
    resource_config={
        "city_streets": ResourceConfig(config={"path": streets_path()}),
    },
)
inputs = {
    "streets": {"provider": "city_streets", "ids": ["street-1", "street-2"]},
}
```

Use the two thresholds as target names and evaluate them together. Publish the evaluation, then read the table for `threshold_50`:

```python title="evaluate_targets.py" {3-13,15-18}
with runner.session() as session:
    evaluation = session.evaluate(
        targets={
            f"threshold_{n}": {
                "metric": "city_street_maintenance",
                "inputs": inputs,
                "parameters": {"condition_threshold": n},
            }
            for n in (50, 90)
        },
        reuse=False,
    )
    saved = session.publish(evaluation)

with ResultStore.open(saved.metadata.store_path) as store:
    table = store.read_table(
        saved.metadata.job_id, "maintenance", target="threshold_50"
    )
```

Publishing a named evaluation assigns one `job_id` to every target and maps each target name to its root use ID in `saved.report.targets`. Pass `target="exact_name"` whenever you reopen a named job’s outputs or location inputs, even for a single-entry mapping. For one-shot execution without an explicit session, call `runner.run(targets={...}, reuse=False)`.

## Inspect results and diagnostics

Read outputs, metadata, and provenance directly from the `RunResult` (or `NamedRunResult`) returned by `runner.run()` or `session.publish()`:

- **`result.tables[name]`**: detached DataFrame or GeoDataFrame with declared types, CRS, and fresh `RangeIndex` (for named runs, use `result.targets[target].tables[name]`)
- **`result.metadata`**: resolved parameters, output descriptions, `job_id`, and `store_path`
- **`result.report`**: complete [`ExecutionReport`](../../concepts/provenance/) (or `NamedExecutionReport`) describing accepted bindings and observed work

Call `runner.inspect()` for transient diagnostics from the latest single-metric `run()` or `run_development()` attempt, including observations recorded before an execution failure. Because the next attempt overwrites `runner.inspect()`, rely on `result.report` for durable provenance.

To run a `private=True` metric during development, call `runner.run_development(name, inputs=..., parameters=..., interventions=...)`. It validates the request, runs through the same graph and result store, and returns a `RunResult`.

## Supply runtime services and resources

Each run creates a fresh `RunContext` with a shared temporary directory, structured logger, and progress hook; `LocalRunner` deletes the temporary directory when the run finishes, so return data that doesn’t depend on scratch files.

Configure plugin resources by name with `resource_config`, mapping each registered name to a `ResourceConfig`. For the [Parquet resource example](../../plugins/resources/#define-an-io-resource), pass the directory holding `observations.parquet`:

```python {10-12}
from pathlib import Path

from lyra.contracts.resources import ResourceConfig
from lyra.runtime.local import LocalRunner
from resource_example import plugin

data_dir = Path("example-data").resolve()
runner = LocalRunner.from_definitions(
    {"example": plugin},
    resource_config={
        "shared_files": ResourceConfig(config={"directory": data_dir}),
    },
)
tables = runner.run("observations").tables
```

Pass fake subclasses in `resource_overrides` when writing unit tests; see [Test the complete graph](../../plugins/testing/#test-the-complete-graph). Resources open lazily when first needed, stay shared across providers and metric functions within a run or `EvaluationSession`, and close when that run or session exits.

## Configure the local result store

Every successful `runner.run()`, `session.publish()`, and `runner.run_development()` saves outputs, available location inputs, descriptions, and the execution report to SQLite. The default store path is `.lyra/results.sqlite3` under your working directory; override it with a `pathlib.Path`:

```python {7}
from pathlib import Path

from lyra.runtime.local import LocalRunner

runner = LocalRunner(
    plugins=["lyra-city-example"],
    result_store_path=Path("analysis/results.sqlite3"),
)
```

**`LocalRunner` requires a `pathlib.Path` for `result_store_path`** (passing a `str` raises `AttributeError`), unlike `ResultStore.open()`, which accepts either `str` or `Path`. Both `LocalRunner(...)` and `LocalRunner.from_definitions(...)` resolve relative paths once at creation, so changing the working directory later doesn’t move the store.

Lyra reuses stored provider records, operation mappings, and metric outputs automatically when computation identities, declared `granularity`, and versioned `Origin.revision`s match (pass `reuse=False` to force recomputation). Changing revisions or `granularity` never deletes earlier jobs from SQLite; recreate the runner after editing plugin code. Save `result.metadata.store_path` and `result.metadata.job_id` to [reopen results and location inputs](../results/#reopen-a-local-result).

## Diagnose local failures

Catch the specific exception class to distinguish request validation, plugin loading, execution, and persistence errors:

| Exception | Import path | Cause |
| --- | --- | --- |
| `PreparationError` | `lyra.runtime.planning.preparation` | Subclass of `MetricInputError`; invalid metric, parameters, selections, or interventions before execution starts |
| `MetricInputError` | `lyra.contracts.errors` | Base error for invalid request parameters or inputs |
| `PluginDefinitionError` | `lyra.contracts.errors` | Invalid plugin declaration, schema, or contract |
| `ExecutionPersistenceError` | `lyra.contracts.errors` | SQLite write or commit failed; inspect `.job_id` and `__cause__` |
| `GraphExecutionError` | `lyra.runtime.graph_errors` | Runtime failure inside a provider, operation, resource, or metric; inspect `.node`, `.path`, `.entries`, `.target_paths`, and `__cause__` |
| `UnresolvedLocationIDsError` | `lyra.contracts.errors` | Chained under `GraphExecutionError`; the provider couldn’t resolve one or more requested IDs |
| `LocationAcquisitionError` | `lyra.contracts.errors` | Chained under `GraphExecutionError`; provider setup or query failed |
| `LocationProviderContractError` | `lyra.contracts.errors` | Chained under `GraphExecutionError`; provider returned invalid rows or missing IDs |

When `max_parallel_metrics > 1` and multiple independent branches fail, `GraphExecutionError.entries` lists every failed invocation in deterministic order. On a failed `runner.run()` or `session.publish()`, Lyra rolls back the SQLite transaction so no partial data commits; inside an open `EvaluationSession`, you can retry `session.publish(result)` after a transient storage failure. Because `runner.run()` closes resources after committing, a resource close error propagates while the committed result stays saved in SQLite.
