---
title: Read, download, and export results
description: Load output DataFrames, inspect descriptions and execution reports, export GeoParquet files, and reopen local SQLite results.
contentType: How-to
sidebar: { label: "Read, download, and export results" }
---

Use a completed run’s `job_id` to load output DataFrames, read saved descriptions and [execution reports](../../concepts/provenance/), export GeoParquet files, or reopen local SQLite results. Completed results and reports stay saved in SQLite across runs and plugin updates.

## Choose a result format

Pick the method or HTTP route that matches the format you need for single-metric or named-target runs:

| Need | Python client (`LyraClient`) | HTTP API | Local (`ResultStore`) |
| --- | --- | --- | --- |
| All outputs as DataFrames | `client.results.tables(job_id, target=...)` | `GET /results/{job_id}` and `/tables/download` | `store.read_result(job_id, target=...)` |
| One output as DataFrame or Arrow | `client.results.table(job_id, name, target=...)` or `download_table(...)` | `GET /results/{job_id}/tables/download?output_name=...` | `store.read_table(job_id, name, target=...)` |
| Complete terminal JSON result | `client.results.get(job_id)` or `download(job_id, path)` | `GET /jobs/{job_id}/result` or `/result/download` | Use `read_result()` |
| Bounded summary and preview | `client.results.inspect(job_id)` | `GET /jobs/{job_id}/result/inspection` | Use `describe()` |
| Output and input schemas | `client.results.describe(job_id)` | `GET /results/{job_id}` | `store.describe(job_id, target=...)` or `describe_job(job_id)` |
| Execution report | `client.reports.get(job_id)`, `inspect()`, or `download()` | `GET /executions/{job_id}/report/download` or `/inspection` | `store.read_report(job_id)` |
| Saved location input | `client.results.location_input(job_id, name, target=...)` | `GET /results/{job_id}/location-inputs/download?input_name=...` | `store.read_location_input(job_id, name, target=...)` |
| GeoParquet with metadata | `client.results.export_geoparquet(...)` | Export via client or GeoPandas | `store.export_geoparquet(...)` |

Install only the extras your workflow needs:

- **`lyra[client]`**: submit jobs, download JSON, and save raw Arrow IPC streams
- **`lyra[client,tables]`**: adds pandas, GeoPandas, and PyArrow to decode Arrow streams into DataFrames
- **`lyra[client,data]`**: adds `pyogrio` on top of `lyra[client,tables]` for GeoParquet and other GIS formats
- **`lyra[runtime]`**: includes `lyra[data]` plus local execution and `ResultStore` access

For jobs submitted with named `targets={...}`, pass `target="exact_name"` to every table, location-input, and export call, even when the job has only one named target. Omit `target` for single-metric jobs. With `AsyncLyraClient`, `await` each remote call.

## Read output tables as DataFrames

Load all outputs for a completed job as pandas DataFrames or GeoPandas GeoDataFrames inside a [connected Python client](../python-client/):

```python {1,4-5}
tables = client.results.tables(job_id)
print(tables["maintenance"].head())

single = client.results.table(job_id, "maintenance")
client.results.download_table(job_id, "maintenance", "maintenance.arrow")
```

For a named-target job, pass the target name to load its tables:

```python
target_tables = client.results.tables(job_id, target="threshold_50")
print(target_tables["maintenance"])
```

`client.results.tables()` checks job status once, verifies the saved description, and downloads one Arrow IPC stream per output. Nonspatial outputs decode to pandas DataFrames; spatial outputs decode to GeoPandas GeoDataFrames with their original CRS, declared nullable types, and distinct missing vs. empty geometries. Empty tables preserve their full schema and CRS.

`download_table()` needs only `lyra[client]` and writes an Arrow IPC stream regardless of filename extension. Open a saved stream directly with PyArrow or GeoPandas:

```python {6,10}
import geopandas as gpd
import pyarrow as pa

with open("maintenance.arrow", "rb") as source:
    with pa.ipc.open_stream(source) as reader:
        maintenance = reader.read_all().to_pandas()

with open("inspection_points.arrow", "rb") as source:
    with pa.ipc.open_stream(source) as reader:
        points = gpd.GeoDataFrame.from_arrow(reader.read_all())
```

### Preview or download complete JSON

Call `client.results.inspect(job_id)` or `GET /jobs/{job_id}/result/inspection` to preview row counts, column summaries, up to five preview rows across all outputs, compact provenance, and a relative `download` path without transferring full tables.

Call `client.results.get(job_id)` or `client.results.download(job_id, "result.json")` (HTTP `GET /jobs/{job_id}/result` or `/result/download`) for the complete JSON result. Spatial outputs in JSON use WGS84 GeoJSON; use Arrow or `client.results.table()` to keep the original CRS.

Read these top-level fields on a complete terminal JSON result:

| Field | Value |
| --- | --- |
| `kind` | `"table"` (single metric), `"targets"` (named targets), or `"failed"` |
| `job_id` | 32-character lowercase hexadecimal job ID |
| `status` | `"succeeded"` or `"failed"` |
| `outputs` | Present when `kind="table"`; maps output names to row arrays or GeoJSON FeatureCollections |
| `output_metadata` | Present when `kind="table"`; schema declarations for each output |
| `targets` | Present when `kind="targets"`; maps each target name to its `outputs` and `output_metadata` |
| `error` | Present when `kind="failed"`; structured execution error details |
| `provenance` | Accepted submission plan and execution observations |

## Read descriptions and execution reports

Fetch schemas and provenance by `job_id` without downloading table rows or rerunning any calculation.

Call `client.results.describe(job_id)` (HTTP `GET /results/{job_id}`) to inspect output schemas, resolved parameters (including defaults), provider ownership (`owner_scope`), and location inputs:

```python {1}
description = client.results.describe(job_id)
print(description.metric_name, description.parameters)
for name, output in description.outputs.items():
    print(name, output.table_schema, output.owner_scope)
```

For single-metric jobs, `describe()` returns a [`ResultDescription`](../../api/lyra/contracts/results/). For named-target jobs, it returns a [`NamedJobDescription`](../../api/lyra/contracts/results/) whose `targets` mapping holds one `ResultDescription` per target name. In Model Context Protocol (MCP), `lyra_describe_result` switches to a preview with an authenticated `download_url` when the response exceeds 64&nbsp;KB.

### Read an execution report

Use `client.reports` to retrieve the complete [`ExecutionReport`](../../api/lyra/contracts/reports/) for single-metric jobs or [`NamedExecutionReport`](../../api/lyra/contracts/reports/) (with `.targets`, `.requests`, and `.for_target(name)`) for named jobs:

```python
report = client.reports.get(job_id)
inspection = client.reports.inspect(job_id)
client.reports.download(job_id, "report.json")
```

Call `reports.get()` whenever you want the complete validated report. Call `reports.inspect()` for a bounded response within 64&nbsp;KB: when `inspection.kind == "complete"`, read `inspection.report`; when `inspection.kind == "preview"`, `inspection.omitted` is `["report"]` and `inspection.download_url` points to the full JSON download under your deployment’s public base URL.

The matching HTTP routes require your agent key:

- **`GET /executions/{job_id}/report/inspection`**: returns a complete report or a fixed preview (HTTP 200) within 64&nbsp;KB
- **`GET /executions/{job_id}/report/download`**: returns the full report as `application/json` with no size limit

In a full JSON job result, `provenance.accepted` mirrors the submission shape: read `provenance.accepted.plan.request` for single-metric jobs or `provenance.accepted.targets[name].request` for named-target jobs. `provenance.execution` contains resolved input summaries and node outcomes, or `null` before execution starts. Read [Execution reports and provenance](../../concepts/provenance/) to interpret node outcomes and cache reuse.

## Read location inputs and export GeoParquet

Retrieve the exact spatial inputs a run consumed, and export spatial outputs or inputs to GeoParquet files with embedded Lyra metadata.

Choose an `input_name` from `description.location_inputs` (or `description.targets[name].location_inputs` for a named job) to inspect the saved selection without querying any provider again:

```python title="read_location_input.py" {3-4}
description = client.results.describe(job_id)
input_description = description.location_inputs[input_name]
frame = client.results.location_input(job_id, input_name)
client.results.download_location_input(job_id, input_name, "input.arrow")
```

Direct inputs (`kind="provider"`) hold unique provider records, including any added intervention records that the run selected. Operation-derived inputs (`kind="correspondence"`) hold immediate `(source_location_id, location_id)` pairs with the target’s attributes and geometry, so a target selected by two sources appears twice; read `source_scope` and `provider_scope` to identify both datasets. To see every submitted intervention, read `report.request.interventions`.

Check `input_description.availability` before loading rows:

- **`available`**: returns the complete saved selection, including a typed empty GeoDataFrame for a zero-row selection
- **`not_materialized`**: raises `LocationInputUnavailableError` because execution skipped the input (for example, an unused reference input on a skipped metric)

### Export spatial tables to GeoParquet

Install `lyra[client,data]` (or `lyra[runtime]` locally) to export a spatial output or location input as GeoParquet with its Lyra description embedded in `attrs["lyra"]`. Set `LYRA_SERVER`, `LYRA_AGENT_API_KEY`, and `LYRA_JOB_ID`, then export one spatial output and one location input:

```python title="export_geoparquet.py" {10-15}
import os

from lyra.api import LyraClient

job_id = os.environ["LYRA_JOB_ID"]
with LyraClient(
    os.environ["LYRA_SERVER"],
    agent_api_key=os.environ["LYRA_AGENT_API_KEY"],
) as client:
    client.results.export_geoparquet(job_id, "inspection_points", "output.parquet")
    client.results.export_location_input_geoparquet(job_id, "streets", "input.parquet")
```

`export_geoparquet()` requires a spatial table with an active geometry column and raises `ValueError` on nonspatial tables such as `maintenance`. Pass `target="name"` for named-target jobs. For local SQLite stores, call `store.export_geoparquet(...)` and `store.export_location_input_geoparquet(...)` on `ResultStore`; with `AsyncLyraClient`, `await` both calls.

Open the exported files with GeoPandas and inspect the embedded metadata and originating `job_id`:

```python title="read_export.py" {4-5,9}
import geopandas as gpd

output = gpd.read_parquet("output.parquet")
metadata = output.attrs["lyra"]
selected = metadata["description"]
print(metadata["job_id"], selected["table_schema"], output.crs)

locations = gpd.read_parquet("input.parquet")
input_description = locations.attrs["lyra"]["description"]
print(input_description["kind"], input_description["provider_scope"])
```

Pass `metadata["job_id"]` back to `client.results.describe()` / `client.reports.get()` (or `ResultStore`) to fetch the full description and report for an exported file. To save edited frames or convert to GeoPackage or Shapefile, clear `attrs` first because it describes the unmodified Lyra output:

```python {3-5}
output = gpd.read_parquet("output.parquet").to_crs(4326)
output.attrs.clear()
output.to_parquet("edited.parquet", index=False)
output.to_file("points.gpkg", layer="points", driver="GPKG", index=False)
output.to_file("points.shp", driver="ESRI Shapefile", index=False)
```

Read [Native tables and GeoParquet exports](../../reference/location-artifacts/) for the full metadata contract.

## Reopen a local result

Keep `result.metadata.store_path` and `result.metadata.job_id` from a [local run](../local-execution/) to reopen saved tables, location inputs, descriptions, and reports from SQLite without loading any plugins.

Install `lyra[runtime]` and the [city plugin](../local-execution/#load-an-installed-plugin), then save these two blocks as `reopen_result.py`. Every run receives a fresh `job_id`, even on a cache hit:

```python title="reopen_result.py" {10-14}
from city_example.data import streets_path
from lyra.runtime.local import LocalRunner
from lyra.sdk import ResourceConfig

runner = LocalRunner(
    plugins=["lyra-city-example"],
    resource_config={
        "city_streets": ResourceConfig(config={"path": streets_path()}),
    },
)
inputs = {"streets": {"provider": "city_streets", "ids": ["street-1"]}}
first = runner.run("city_street_maintenance", inputs=inputs)
second = runner.run("city_street_maintenance", inputs=inputs)
store_path = first.metadata.store_path
job_id = first.metadata.job_id
assert job_id != second.metadata.job_id
```

Open the SQLite file read-only with `ResultStore.open()` to read the description, report, tables, and location inputs:

```python title="reopen_result.py" {4-8}
from lyra.runtime.results import ResultStore

with ResultStore.open(store_path) as store:
    description = store.describe(job_id)
    report = store.read_report(job_id)
    restored = store.read_result(job_id)
    maintenance = store.read_table(job_id, "maintenance")
    streets = store.read_location_input(job_id, "streets")

print(maintenance)
print(streets.geometry)
assert restored.metadata.job_id == job_id
assert restored.report == report
assert description.outputs == restored.metadata.outputs
```

Run `uv run python reopen_result.py`. Choose the `ResultStore` method that matches what you need:

- **`store.describe(job_id, target=...)`**: returns one `ResultDescription` without loading tables or reports
- **`store.describe_job(job_id)`**: returns a `ResultDescription` for single-metric runs or a `NamedJobDescription` for named runs
- **`store.read_report(job_id)`**: returns the complete `ExecutionReport` or `NamedExecutionReport`
- **`store.read_result(job_id, target=...)`**: loads all output tables, metadata, and the report into a `RunResult`
- **`store.read_table(job_id, output_name, target=...)`**: loads one output DataFrame or GeoDataFrame
- **`store.read_location_input(job_id, input_name, target=...)`**: loads one saved location input GeoDataFrame

Exiting the `with` block closes SQLite connections while leaving returned objects usable. Calling a method on a closed `ResultStore` raises `RuntimeError`, and opening a missing path raises `FileNotFoundError` without creating a database file.

## Understand row identity, durability, and errors

Align joined data with declared identifier columns rather than pandas indices, rely on atomic file writes for downloads, and handle lookup exceptions using `lyra.contracts.errors`.

Every returned DataFrame has a fresh `RangeIndex`, and Lyra does not guarantee row order across reads. Join rows by the plugin’s identifier columns (`(location_id, row_key)` within `owner_scope` for [location-scoped outputs](../../plugins/outputs/#declare-location-ownership)) and sort explicitly when display order matters. Because [canonical selection](../../concepts/graphs/#convert-accepted-public-selections) preserves the metric’s row granularity, selecting blocks for a street metric still returns street rows.

Returned DataFrames, descriptions, and reports are detached copies: editing values, geometry, CRS, or attributes never alters saved SQLite rows or later reads. Completed jobs, outputs, descriptions, and reports remain saved in SQLite across code and revision updates; changing revisions or `granularity` never deletes existing jobs.

:::note[Atomic file writes]
Create the destination parent directory before calling `download_table()`, `download_location_input()`, `reports.download()`, `export_geoparquet()`, or `export_location_input_geoparquet()`. Each method writes to a temporary file in the destination directory, atomically replaces the target file only after writing succeeds, returns `None`, and deletes the temporary file on error or cancellation while leaving any existing destination intact.
:::

### Handle lookup failures

All six subclasses of `ResultAccessError` live in **`lyra.contracts.errors`** (not `lyra.api`). Both `ResultStore` and remote Python clients raise these exceptions with structured attributes (`job_id`, `target`, `output_name`, `input_name`):

| Exception (`lyra.contracts.errors`) | HTTP status and code | Cause |
| --- | --- | --- |
| `ResultNotFoundError` | HTTP 404 `result_not_found` | No saved result, target, output, or location input matches |
| `TargetSelectionError` | HTTP 422 `invalid_target_selection` | Subclass of `ResultNotFoundError`; you supplied `target` for a single-metric job or omitted it for a named job |
| `ResultIntegrityError` | HTTP 500 `result_integrity_error` | Required stored result data or relationships are missing or corrupt |
| `LocationInputUnavailableError` | HTTP 409 `location_input_unavailable` | Input has `availability="not_materialized"` |
| `ReportNotFoundError` | HTTP 404 `report_not_found` | No saved execution report matches the job ID |
| `ReportIntegrityError` | HTTP 500 `report_integrity_error` | Required stored report data or relationships are missing or corrupt |

Job-level endpoints (`GET /jobs/{job_id}`, `/result`, `/result/inspection`, and `/result/download`) validate that `job_id` has 32 lowercase hexadecimal characters before lookup. Unknown job IDs return HTTP 404 (raising `DownloadError` in Python clients). Damaged SQLite terminal metadata or missing stored outputs return HTTP 500 with `detail.code: "invalid_job_result"` and `retryable: false`, raising `ServiceUnavailableError` (`retryable=False`) in Python clients.
