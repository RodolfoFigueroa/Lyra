---
title: Use the Python client
description: Discover metrics, submit single-metric or named-target jobs, and load DataFrames from synchronous or asynchronous Python code.
contentType: How-to
sidebar: { label: "Use the Python client" }
---

Connect to a Lyra server from Python with `LyraClient` or `AsyncLyraClient` to discover metrics, submit background jobs, wait for completion, and load output DataFrames.

Ask your operator for the server address and an agent key, then install the extra matching your task:

- **`lyra[client]`**: submit jobs, poll status, and download JSON or raw Arrow files
- **`lyra[client,tables]`**: adds pandas, GeoPandas, and PyArrow to read tables directly as DataFrames
- **`lyra[client,data]`**: adds `pyogrio` on top of `lyra[client,tables]` for GeoParquet exports and GeoDataFrame interventions

See [Install Lyra for Python](../../start/installation/#add-lyra-to-an-existing-project) for `uv add` commands.

## Connect, discover, and run a job

Export your agent key in `LYRA_AGENT_API_KEY`, save this script as `run_remote.py`, and replace `lyra.example.com` with your server’s hostname:

```python title="run_remote.py" {7-11,16-24}
import os

import httpx

from lyra.api import LyraClient

with LyraClient(
    "lyra.example.com",
    agent_api_key=os.environ["LYRA_AGENT_API_KEY"],
    timeout=httpx.Timeout(30.0, connect=5.0, pool=5.0),
) as client:
    metric = client.catalog.metric("city_street_maintenance")
    print(metric.metric.accepted_selections["streets"])

    inputs = {"streets": {"provider": "city_streets", "ids": ["street-1"]}}
    handle = client.jobs.submit(
        "city_street_maintenance",
        inputs=inputs,
        parameters={"condition_threshold": 50},
    )
    handle.wait(timeout=300)
    tables = client.results.tables(handle.job_id)
    print(tables["maintenance"])
    client.results.download(handle.job_id, "result.json")
```

Run `uv run python run_remote.py`. The script checks which providers `streets` accepts, submits `city_street_maintenance` for `street-1`, polls until completion, loads the `maintenance` DataFrame (where `length_m` and `maintenance_length_m` both equal `100.0`), and saves the full JSON result to `result.json`.

Pass a hostname without a URL scheme; `LyraClient` uses HTTPS by default. For local HTTP, pass `secure=False`, such as `LyraClient("localhost:5219", secure=False, agent_api_key=...)`. Always use a `with` block (or call `client.close()` in a `finally` block) to release HTTP connections.

## Discover metrics and choose a job method

Search the public catalog with `client.catalog.metrics(query="maintenance", limit=20)` and inspect one metric’s inputs, parameters, and outputs with `client.catalog.metric(name)`. Choose the client method that matches how your application manages background jobs:

| Task | Method |
| --- | --- |
| Submit and return acceptance metadata | `client.jobs.create(name, inputs=inputs, parameters=parameters)` |
| Submit and get a handle to poll later | `client.jobs.submit(name, inputs=inputs, parameters=parameters)` |
| Submit, wait, and return JSON result | `client.jobs.run(name, inputs=inputs, parameters=parameters, options=RunOptions(timeout=300))` |
| Submit, wait, and save JSON to disk | `client.jobs.run_to_file(name, path="result.json", inputs=inputs, parameters=parameters, options=RunOptions(timeout=300))` |
| Check a job’s current status | `client.jobs.get(job_id)` |
| Load all output tables as DataFrames | `client.results.tables(job_id)` |
| Fetch complete terminal JSON result | `client.results.get(job_id)` |
| Inspect output summaries and previews | `client.results.inspect(job_id)` |

Import `RunOptions` from `lyra.api`. Omit `inputs` or `parameters` (or pass `None`) to send empty mappings before server validation applies defaults. Every submission creates a new independent job; status lookups and `handle.wait()` observe existing jobs without downloading tables.

To run with a [street proposal](../local-execution/#run-with-a-street-proposal), pass `interventions=[proposal]` to any submission method. Install `lyra[client,data]` when submitting GeoDataFrame additions: the client fetches the metric contract, validates column types and CRS locally, and sends records inline. Removal-only interventions submit directly without discovery.

## Submit named targets

Pass `targets={...}` to any submission method to evaluate multiple selections, metrics, or parameter sets under one `job_id`. Request-wide `interventions` and `reuse` (default `True`; pass `reuse=False` to compute fresh values) apply across all targets:

```python {9-19,22-25}
import os
from lyra.api import LyraClient

inputs = {"streets": {"provider": "city_streets", "ids": ["street-1"]}}
with LyraClient(
    "lyra.example.com",
    agent_api_key=os.environ["LYRA_AGENT_API_KEY"],
) as client:
    handle = client.jobs.submit(
        targets={
            f"threshold_{limit}": {
                "metric": "city_street_maintenance",
                "inputs": inputs,
                "parameters": {"condition_threshold": limit},
            }
            for limit in (50, 70)
        },
        reuse=False,
    )
    handle.wait(timeout=300)
    print(client.jobs.get(handle.job_id).targets)
    tables = client.results.tables(handle.job_id, target="threshold_50")
    streets = client.results.location_input(
        handle.job_id, "streets", target="threshold_50"
    )
```

Pass `target="exact_name"` for table reads, location-input reads, Arrow downloads, and GeoParquet exports, even when you submit only one named target. Call `client.results.get(job_id)` to read every target’s JSON outputs under `result.targets[name].outputs`.

## Reconnect with a saved job ID

Any process with the server address, agent key, and saved `job_id` can read a completed job’s description, report, and tables later. Set `LYRA_SERVER`, `LYRA_AGENT_API_KEY`, `LYRA_JOB_ID`, and `LYRA_OUTPUT_NAME`, then save this script as `read_retained.py`:

```python title="read_retained.py" {11-16}
import os

from lyra.api import LyraClient

job_id = os.environ["LYRA_JOB_ID"]
output_name = os.environ["LYRA_OUTPUT_NAME"]
with LyraClient(
    os.environ["LYRA_SERVER"],
    agent_api_key=os.environ["LYRA_AGENT_API_KEY"],
) as client:
    description = client.results.describe(job_id)
    report = client.reports.get(job_id)
    assert description.job_id == report.job_id == job_id
    table = client.results.table(job_id, output_name)
    client.results.download_table(job_id, output_name, "output.arrow")
    client.reports.download(job_id, "report.json")

print(description.outputs[output_name].owner_scope)
print(table)
```

Run `uv run python read_retained.py`. Returned DataFrames, descriptions, and reports remain usable after closing the client. Read [Read, download, and export results](../results/) for location-input reads, GeoParquet exports, Arrow decoding, and full format guidance.

## Use the asynchronous client

Use `AsyncLyraClient` with `async with` and `await` inside async applications or notebooks. Save this script as `run_remote_async.py`:

```python title="run_remote_async.py" {14-20}
import asyncio
import os

from lyra.api import AsyncLyraClient

inputs = {"streets": {"provider": "city_streets", "ids": ["street-1"]}}


async def main() -> None:
    async with AsyncLyraClient(
        "lyra.example.com",
        agent_api_key=os.environ["LYRA_AGENT_API_KEY"],
    ) as client:
        handle = await client.jobs.submit(
            "city_street_maintenance",
            inputs=inputs,
            parameters={"condition_threshold": 50},
        )
        await handle.wait(timeout=300)
        tables = await client.results.tables(handle.job_id)
        print(tables["maintenance"])


if __name__ == "__main__":
    asyncio.run(main())
```

Run `uv run python run_remote_async.py` (in a notebook with an active event loop, call `await main()` directly). Keep one `AsyncLyraClient` per async application lifecycle so concurrent requests share its connection pool; without `async with`, call `await client.aclose()` in a `finally` block.

## Manage timeouts and cleanup

Pass `timeout` when constructing `LyraClient`, `AsyncLyraClient`, or either administrator client to control HTTPX timeouts:

- Pass a float in seconds to set all HTTP timeouts (default `30.0`)
- Pass an `httpx.Timeout` to configure connect, read, write, and pool limits separately
- Pass `None` to disable HTTP timeouts

A read timeout limits each individual network read rather than total stream duration. Separately, `wait(timeout=...)` limits polling duration, and `RunOptions(timeout=...)` on `run()` or `run_to_file()` covers polling plus the final result transfer. The client checks wait deadlines before and after each operation; in-flight network requests and cleanup still run to completion under their HTTP timeouts, and a local timeout or cancellation leaves the server job running.

Finish or cancel all active tasks before exiting the client context. You can call `close()` or `aclose()` more than once, but you can’t reuse a closed client:

```python {12-18}
import asyncio
from contextlib import suppress

from lyra.api import AsyncLyraClient


async def run_until_stopped(stop: asyncio.Event) -> None:
    async with AsyncLyraClient(
        "lyra.example.com",
        agent_api_key="your_agent_key_here",
    ) as client:
        task = asyncio.create_task(client.jobs.run("example_metric"))
        try:
            await stop.wait()
        finally:
            task.cancel()
            with suppress(asyncio.CancelledError):
                await task
```

## Handle client errors

Both clients validate that `job_id` contains 32 lowercase hexadecimal characters before sending a request. Handle job lifecycle, transport, and lookup errors by exception type:

- **Active jobs**: `client.results.get()`, `download()`, `tables()`, and `handle.result()` raise `JobNotReadyError` (import from `lyra.api`); `client.results.inspect()` returns the active status without raising
- **Failed jobs**: `handle.wait()`, `handle.result()`, and `client.results.tables()` raise `MetricRunError` (`lyra.api`), whereas `client.results.get()` returns the `FailedJobResult` and `client.results.table()` / `download_table()` raise `ResultNotFoundError` (HTTP 404) or `TargetSelectionError` (HTTP 422)
- **Unknown jobs and service errors**: HTTP 404 on `/jobs/*` endpoints and plain-string HTTP 503 responses raise `DownloadError` (`lyra.api`); structured service-error responses such as HTTP 500 `invalid_job_result` raise `ServiceUnavailableError` (`retryable=False`, from `lyra.api`)
- **Result and report lookup errors**: `ResultNotFoundError`, `TargetSelectionError`, `ResultIntegrityError`, `LocationInputUnavailableError`, `ReportNotFoundError`, and `ReportIntegrityError` all come from **`lyra.contracts.errors`** (not `lyra.api`)

Read [Monitor jobs and handle failures](../jobs/) for polling retries and progress callbacks, [Read, download, and export results](../results/) for result formats and GeoParquet exports, and [Monitor and administer a deployment](../../operate/monitoring/#use-an-administrator-client) for `LyraAdminClient`.
