---
title: Monitor and administer a deployment
description: Check API health, inspect workers and jobs with lyra-admin or Python admin clients, read JSON logs, and handle worker interruptions.
contentType: How-to
sidebar: { label: "Monitor and administer a deployment" }
---

Check API liveness and readiness, inspect workers, queues, and jobs with the `lyra-admin` CLI or Python administrator clients, read structured JSON logs, and diagnose worker interruptions.

Install `lyra[client]` in the Python environment where you run host `lyra-admin` commands (see [Install Lyra for Python](../../start/installation/#add-lyra-to-an-existing-project)). In the example Compose deployment, the `api` container already includes `lyra[client]` and `LYRA_ADMIN_API_KEY`, so you can substitute `docker compose exec api lyra-admin ...` for `uv run lyra-admin ...`.

## Check liveness and readiness

Use `/live` to verify the API process is running and `/ready` to verify SQLite and Valkey availability:

| Endpoint and status | Meaning | Operator action |
| --- | --- | --- |
| `GET /live` → HTTP 200 (`ok`) | API process is responding | Use for container liveness probes and restart policies |
| `GET /ready` → HTTP 200 (`ready`) | Both SQLite and Valkey responded within `valkey.readiness_timeout_seconds` | Route full read and write traffic |
| `GET /ready` → HTTP 200 (`degraded`) | SQLite is readable, but Valkey is unreachable | Completed jobs stay readable; restore Valkey before routing new job submissions |
| `GET /ready` → HTTP 503 (`not_ready`) | SQLite is unreadable | Remove API from traffic and restore SQLite access |

Check worker heartbeats separately with `lyra-admin workers list` or `queue show` to confirm workers are consuming the queue.

## Connect to the server

Place global connection options and `--json` before the subcommand when invoking `lyra-admin`:

```sh
uv run lyra-admin --host localhost:5219 --no-secure health
uv run lyra-admin --host lyra.example.com --secure status
```

Pass `--host` as `hostname[:port][/base_path]` without a URL scheme. `lyra-admin` defaults to `localhost:5219` over HTTP (`--no-secure` / `secure=False`), whereas `LyraAdminClient` and `AsyncLyraAdminClient` default to HTTPS (`secure=True`); pass `--secure` on the CLI whenever you connect to a remote HTTPS deployment.

Export `LYRA_ADMIN_API_KEY` (or pass `--admin-api-key your_admin_key_here`) for `/admin/*` commands; public health checks and offline configuration validation need no key. Every [HTTP timeout](../../use/python-client/#manage-timeouts-and-cleanup) defaults to 30s, and `--timeout 60` sets all four HTTPX timeouts to 60s.

## Choose an inspection

Pick the subcommand matching the part of the deployment you want to inspect:

| Subcommand | What it returns |
| --- | --- |
| `health` | API readiness status plus Valkey and SQLite health |
| `health --live` | API process liveness and version |
| `status` | API version, Valkey health, metric count, queue, worker concurrency, Redis Queue (RQ) retention, and catalog fingerprint |
| `config-summary` | API process’s subset of loaded configuration (`api_host`, `api_port`, `queue`, `worker.concurrency`, `worker.temp_dir`, `rq_retention_seconds`) with secrets omitted |
| `jobs list --status running` | Page of jobs matching the required `--status` (`queued`, `running`, `succeeded`, or `failed`) |
| `jobs get your_job_id_here` | Job state, queue, worker identity, and administrator failure diagnostics |
| `workers list` / `workers get your_worker_name_here` | Registered worker state, current job, and heartbeat freshness |
| `queue show` | Pending queue depth and worker IDs with fresh heartbeats |
| `plugins list` | Configured plugin distributions, installed versions, and enabled flags |
| `catalog show` | Catalog fingerprint, loaded metric names, and installed plugins |

`jobs list` requires `--status`. List up to 20 running jobs as JSON with:

```sh
uv run lyra-admin --json jobs list --status running --limit 20
```

Add `--offset 20` with the same `--limit` to fetch the next page; see [Inspect saved and active jobs](#inspect-saved-and-active-jobs) for page limits and ordering.

## Inspect workers and the queue

After [connecting the CLI](#connect-to-the-server), check Valkey health, inspect registered workers, and verify pending queue depth:

```sh
uv run lyra-admin health
uv run lyra-admin workers list
uv run lyra-admin --json queue show
```

In `workers list`, check each worker’s current job and heartbeat age against the expected process count in `uv run lyra-admin config-summary`. In `queue show`, `pending_depth` counts waiting jobs; if jobs wait while `observed_workers` is empty, inspect worker startup logs or restore Valkey first.

Before changing packages or configuration, empty waiting jobs during downtime following [Update a deployment safely](../updates/#stop-services-and-empty-the-queue).

## Inspect saved and active jobs

List jobs by lifecycle state and inspect one job’s administrator diagnostics by ID:

```sh
uv run lyra-admin jobs list --status running --limit 20
uv run lyra-admin jobs get your_job_id_here
```

Page through jobs with `--offset` and `--limit` (default `50`, maximum `200`). Ordering depends on the requested status:

- **Queued jobs**: first-in, first-out (FIFO) queue order (requires Valkey)
- **Running jobs**: active RQ registry order (requires Valkey)
- **Completed jobs (`succeeded` or `failed`)**: newest completion first, then descending job ID (served from SQLite even during a Valkey outage)

Concurrent transitions can shorten a page, and job listings have no global cross-status sort or metric filter. `jobs get` returns queue, worker identity, and full administrator failure diagnostics, while public consumer endpoints redact sensitive details.

## Validate configuration offline

Validate a TOML file without connecting to a running server or loading secrets:

```sh
uv run lyra-admin config validate ./lyra.toml
```

See [Validate a configuration file](../configuration/#validate-a-configuration-file) for JSON output and exit codes.

## Use JSON in scripts

With `--json`, `lyra-admin` writes one complete JSON response object to standard output (including `null` fields) and writes structured errors to standard error:

```json
{
  "error": {
    "kind": "usage",
    "message": "Set LYRA_ADMIN_API_KEY or supply --admin-api-key."
  }
}
```

An unhealthy readiness probe can write a JSON payload to standard output and an error object to standard error, so always check the process exit code before treating a call as successful:

| Exit code | Meaning |
| --- | --- |
| `0` | Success or `--help` |
| `1` | Request, response, health, or operation failure |
| `2` | Invalid arguments, invalid configuration, or missing credentials |
| `130` | Interrupted |

Error kinds are `usage`, `request`, `operation`, and `interrupted`. Parse JSON field names rather than display tables in automation; full subcommand options live in the [CLI reference](../../reference/generated/cli/).

## Use an administrator client

Inspect or monitor a server from Python using `LyraAdminClient` (or `AsyncLyraAdminClient` in async code). Unlike the CLI, both Python administrator clients default to HTTPS (`secure=True`); pass `secure=False` for loopback HTTP:

```python
import os

from lyra.api import LyraAdminClient

with LyraAdminClient(
    "lyra.example.com",
    admin_api_key=os.environ["LYRA_ADMIN_API_KEY"],
) as admin:
    status = admin.status()
    workers = admin.workers.list()
```

Use `with` (or `admin.close()` in a `finally` block) to release HTTP connections, and `async with` (or `await admin.aclose()`) for `AsyncLyraAdminClient`, finishing or canceling pending tasks before closing. Configure HTTPX timeouts the same way as consumer clients in [Manage timeouts and cleanup](../../use/python-client/#manage-timeouts-and-cleanup), and inspect available admin resources in the [synchronous client reference](../../api/lyra/api/client/sync/).

## Read structured logs

Lyra’s `lyra.server` logger writes one compact JSON object per line to standard output (`stdout`) by default, or to `logging.file` when configured. Each record includes `timestamp` (UTC), `level`, `logger`, and `message`; worker and plugin logs add `fields` (`job_id` and `node`), and unhandled exceptions include `exception` tracebacks.

Uvicorn’s HTTP access and server loggers and RQ’s supervisor logger emit on their own loggers outside `lyra.server`. Container log collectors capture all streams from `stdout`/`stderr`, whereas `logging.file` captures only `lyra.server` records.

## Understand retention and cleanup

Use these lifetimes when diagnosing timeouts, expired tracebacks, or storage growth:

| State or record | Lifetime |
| --- | --- |
| Queued jobs | No queue-age expiration |
| Running jobs | `jobs.execution_timeout_seconds`, default 18000s (5 hours) |
| RQ queue records and administrator tracebacks | `jobs.rq_retention_seconds`, default 86400s (1 day) |
| Completed job history, tables, descriptions, and reports | Saved indefinitely in SQLite (readable even during Valkey outages) |

Preserve `/lyra_data/results.sqlite3` across updates and follow [Preserve stored results](../configuration/#preserve-stored-results) for online SQLite backups and scratch-directory cleanup.

## Respond to a worker interruption

RQ supervises workers and job child processes using fixed health intervals:

- **Worker time to live (TTL)**: 30s
- **Job monitoring checks**: every 5s
- **Registry maintenance**: every 15s

When a worker exits unexpectedly and stops renewing its 30s TTL, another active worker on the queue detects the expired worker during its next 15s maintenance sweep and marks abandoned jobs failed (Valkey outages or full worker saturation delay maintenance). API read requests never repair queue records, and Lyra never replays failed jobs automatically.

Read [Jobs, timeouts, and terminal history](../../concepts/lifecycle/) and [Troubleshoot a deployment](../troubleshooting/) before resubmitting interrupted work.
