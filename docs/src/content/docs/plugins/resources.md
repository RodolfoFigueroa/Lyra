---
title: Resources and runtime context
description: Share file or database clients across a session with BaseIO and PostgresIO, and use RunContext for logging, scratch files, and progress.
contentType: How-to
sidebar: { label: "Resources and runtime context" }
---

Use a `BaseIO` resource to share configured file readers, service clients, and credentials across nodes within a session, and accept `context: RunContext` in metric functions for structured logging, scratch storage, and progress updates.

## Define an I/O resource

Define an input/output (I/O) resource subclassing `BaseIO` to encapsulate external data access. This example (`resource_example.py`) reads a local Parquet file into a `DataFrame` (requiring `pandas` and a Parquet engine such as `pyarrow`).

First import the SDK types for `resource_example.py`:

```python title="resource_example.py"
from pathlib import Path
from typing import Annotated

import pandas as pd
import pandera.pandas as pa

from lyra.runtime.local import LocalRunner
from lyra.sdk import (
    BaseIO,
    IOConfig,
    Origin,
    PluginDefinition,
    Resource,
    ResourceConfig,
    metric,
)
```

Declare the resource settings model and `DataFrameIO`, wrapping the complete read inside `with self.operation("read_parquet"):`:

```python title="resource_example.py" {5-6,9-10}
class FileSettings(IOConfig):
    directory: Path


class DataFrameIO(BaseIO[FileSettings]):
    config_model = FileSettings

    def read_parquet(self, name: str) -> pd.DataFrame:
        with self.operation("read_parquet"):
            return pd.read_parquet(self.config.directory / name)
```

Finish reading and decoding inside the `self.operation(...)` block so Lyra records the operation’s duration and outcome without serializing the return value. For custom settings, declare both `BaseIO[FileSettings]` (for static typing of `self.config`) and `config_model = FileSettings` (for runtime validation); omit both when a resource needs no configuration.

Next declare the output schema for `observations`:

```python title="resource_example.py"
observation_schema = pa.DataFrameSchema(
    {
        "value": pa.Column(
            float,
            description="Demonstration value.",
            metadata={"unit": None},
        )
    },
    strict=True,
)
```

Bind `shared_files` in `@metric`, declare the file as a direct `Origin` because the metric reads it directly, and register both in `PluginDefinition`:

```python title="resource_example.py" {4,9,16}
@metric(
    code_revision="1",
    name="observations",
    origins=(Origin(id="example-observations", revision="1"),),
    description="Read observations from a Parquet file.",
    outputs={"observations": observation_schema},
)
def observations(
    files: Annotated[DataFrameIO, Resource("shared_files")],
) -> pd.DataFrame:
    return files.read_parquet("observations.parquet")


plugin = PluginDefinition(
    metrics=[observations],
    resources={"shared_files": DataFrameIO},
)
```

Keep file writes out of module import scope so inspecting or importing your plugin has no filesystem side effects. Add a helper to create the sample Parquet file and run `observations` through `LocalRunner.from_definitions()`:

```python title="resource_example.py" {12-17}
def write_sample_data(directory: Path) -> Path:
    directory.mkdir(parents=True, exist_ok=True)
    pd.DataFrame({"value": [20.0, 80.0, 40.0]}).to_parquet(
        directory / "observations.parquet", index=False
    )
    return directory


def main() -> pd.DataFrame:
    data_dir = write_sample_data(Path("example-data").resolve())
    runner = LocalRunner.from_definitions(
        {"example": plugin},
        resource_config={
            "shared_files": ResourceConfig(config={"directory": str(data_dir)})
        },
    )
    tables = runner.run("observations").tables
    print(tables["observations"])
    return tables["observations"]


if __name__ == "__main__":
    main()
```

Run `uv run python resource_example.py` to generate `example-data/observations.parquet` and print the three observation rows. For server deployments, configure the same registration name in `lyra.toml` using TOML, pointing `directory` at your mounted `example-data` folder:

```toml
[resources.shared_files.config]
directory = "/path/to/example-data"
```

Update `Origin.revision` whenever the file’s contents change. Don’t repeat direct origins on metrics that receive data only through location providers or upstream metric outputs.

## Compose resources

Declare a dependency on another resource as an annotated class attribute. Here `ObservationAccess` depends on `shared_files`, and `RegionalObservationAccess` inherits that dependency:

```python title="resource_example.py" {2,8}
class ObservationAccess(BaseIO):
    files: Annotated[DataFrameIO, Resource("shared_files")]

    def observations(self) -> pd.DataFrame:
        return self.files.read_parquet("observations.parquet")


class RegionalObservationAccess(ObservationAccess):
    pass
```

Register every resource and dependency class in `PluginDefinition.resources`. Override an inherited attribute’s annotation on a subclass if you want it to bind to a different registered resource name.

Before constructing any resource or reading credentials, Lyra validates the resource graph for missing registrations, incompatible types, and dependency cycles. If two plugins share a resource name, they must register the exact same class under that name.

Within one `EvaluationSession` (or one single-run execution), Lyra calls `setup()` once on first use, injects initialized dependencies before calling the dependent’s `setup()`, and shares that instance across all evaluations until the session closes. Keep long-lived connections or read-only indexes on the resource, and keep request-specific state inside individual evaluations.

When a session exits (or if a `setup()` call fails), Lyra attempts to close every acquired resource in reverse acquisition order so injected dependencies remain open while dependent resources close:

- If setup or evaluation already raised an exception, Lyra attaches each cleanup error to that exception via `add_note()`.
- If cleanup fails without a prior error, a single failure propagates with a note naming the resource, and multiple failures raise a `BaseExceptionGroup`.

## Manage resource clients and credentials

Override `setup()` and `close()` when a resource manages network clients or credentials:

- Declare required secret keys in `secret_names = ("token",)` and read resolved values from `self.secrets["token"]`.
- Create and authenticate clients inside `setup()`, never at module import time or inside `__init__()`.
- Release every client in `close()`, including partial state created before `setup()` raised an error.
- Wrap complete reads and downloads (including response consumption) in `with self.operation("..."):` and set timeouts on your client.

Ask your deployment operator to configure matching `[resources.<name>.secrets]` entries in [Configure Lyra, resources, and storage](../../operate/configuration/#configure-plugin-resources).

## Share a PostgreSQL backend

Register `PostgresIO` (imported from `lyra.sdk`) to share one lazily connected Ibis PostgreSQL backend across providers, resources, and metrics in a session:

```python {6,9-11}
from typing import Annotated
from lyra.sdk import BaseIO, PluginDefinition, PostgresIO, Resource


class CityAccess(BaseIO):
    database: Annotated[PostgresIO, Resource("city_db")]


plugin = PluginDefinition(
    resources={"city_db": PostgresIO, "city_access": CityAccess}
)
```

Configure the database connection settings and password secret reference (the default PostgreSQL port is `5432`):

```python {10}
from lyra.sdk import ResourceConfig, SecretReference

resource_config = {
    "city_db": ResourceConfig(
        config={
            "host": "db.example.com",
            "database": "city",
            "user": "lyra",
        },
        secrets={"password": SecretReference(env="CITY_DB_PASSWORD")},
    ),
}
```

Borrow the backend exclusively for each query and finish consuming rows before exiting the `with` block:

- In a **`PostgresIO` subclass**: use `with self.borrow() as backend:` inside your domain query methods.
- In a **dependent resource or provider**: use `with self.database.borrow() as backend:`.

Nested borrows on the same thread reuse the same connection, while concurrent metric threads wait until the outer borrow exits. If an error occurs inside `borrow()`, `PostgresIO` retires the connection after evaluation cleanup and reconnects cleanly for the next evaluation. Don’t call `close()` or `disconnect()` on a borrowed `PostgresIO` instance, and declare direct `origins` on every metric or provider that reads through it.

## Use runtime context

Add `context: RunContext` (imported from `lyra.sdk`) to a metric function signature to access per-run services:

| Attribute or method | Purpose |
| --- | --- |
| `context.job_id` | Identifies the current local run or server job |
| `context.node` | Names the executing metric node |
| `context.logger` | Logs diagnostics with `job_id` and `node` attached in worker logs |
| `context.temp_dir` | Provides a scratch directory for temporary files |
| `context.report_progress(...)` | Sends throttled progress updates while a job runs |

### Log diagnostics and use scratch storage

Call standard Python logging methods on `context.logger` (such as `context.logger.info("Processed %d streets", len(streets))`). Use `context.temp_dir` for intermediate scratch files, and return in-memory `DataFrame` or `GeoDataFrame` outputs rather than returning paths into `temp_dir`. `LocalRunner` cleans up its temporary scratch directory before returning; on servers, operators manage `worker.temp_dir` cleanup.

### Report progress

Call `context.report_progress(...)` to emit optional progress updates during long calculations:

```python
context.report_progress(
    stage="areas",
    current=10,
    total=100,
    unit="areas",
    message="Processed the first 10 areas.",
)
```

`current` must be finite and nonnegative; when supplied, `total` must be finite, positive, and greater than or equal to `current`. Lyra throttles frequent updates using `jobs.progress_min_interval_ms` (default 1000&nbsp;ms), ignores progress persistence errors so calculations keep running, and treats `unit` as a display label separate from output column units.
