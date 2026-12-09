---
title: Troubleshoot a deployment
description: Diagnose startup failures, missing metrics, queued work, and worker graph failures from symptoms and job diagnostics.
contentType: Troubleshooting
sidebar: { label: "Troubleshoot a deployment" }
---

Start from the symptom you observe, then narrow the cause with health probes, `lyra-admin` diagnostics, and structured worker logs.

## Start with a short inspection

Gather live state before restarting services so you can pinpoint where the failure occurred:

1. Check `GET /live` and `GET /ready`.
2. Run `uv run lyra-admin status` to verify the API version, Valkey health, catalog fingerprint, and queue settings.
3. Run `uv run lyra-admin catalog show` and verify the requested metric appears.
4. Run `uv run lyra-admin queue show` and check for active workers in `observed_workers`.
5. Read worker startup logs and `uv run lyra-admin jobs get your_job_id_here` for failing jobs.

Use [Monitor and administer a deployment](../monitoring/) for connection options (or substitute `docker compose exec api lyra-admin` inside the Compose example).

## Diagnose startup and discovery

When the API or worker fails to boot or a metric is absent from `/metrics`, check these deployment causes:

| Symptom | Diagnosis and fix |
| --- | --- |
| Process exits during startup | Check `lyra.toml` syntax with `uv run lyra-admin config validate`, confirm `LYRA_AGENT_API_KEY` and `LYRA_ADMIN_API_KEY` are distinct and set on the API, and verify mounted paths exist |
| `/live` succeeds but `/ready` returns `degraded` | Verify Valkey is running, reachable at `valkey.url`, and not rejecting connections; completed jobs stay readable from SQLite while Valkey is down |
| `/ready` returns HTTP 503 (`not_ready`) | Verify the API has read/write access to `result_store_path` and its parent directory on local single-host storage |
| Metric is absent from the catalog | Confirm the distribution is installed in the image, enabled under `[[plugins.installed]]`, exports its `lyra.plugins` entry point, and registers the metric as public (`private=False`) |
| Worker fails to start | Inspect worker logs for plugin import failures, duplicate node or provider names, and invalid dependency graphs |

The API validates the complete plugin catalog at startup before accepting traffic. An empty catalog is valid, but startup stops on:

- Invalid plugin definitions or schemas
- Duplicate metric, operation, or provider names
- Invalid dependency graphs or ambiguous canonical routes

Both the API and workers must run the same plugin versions and configuration. For plugin resource startup or acquisition errors, verify `[resources.resource_name.config]` and `[resources.resource_name.secrets]` on workers using [Configure plugin resources](../configuration/#configure-plugin-resources).

## Diagnose submission and execution

`POST /jobs` runs full schema and Pydantic validation (including cross-field model validators) synchronously before enqueueing work. Use the HTTP status or worker `error.type` to isolate the failure:

| Symptom or `error.type` | Diagnosis and fix |
| --- | --- |
| Job stays `queued` | Run `uv run lyra-admin workers list`; inspect worker logs if no worker has a fresh heartbeat, or wait if all workers are busy |
| `POST /jobs` returns HTTP 404 or HTTP 422 | Check the metric name, required parameters, cross-field validation rules, provider selections, and intervention schemas against `GET /metrics/{name}` |
| Job fails with `bound_plan` | The worker’s compiled catalog produced a different computation plan than the API recorded at submission; align API and worker plugin versions and `lyra.toml`, then run [Update a deployment safely](../updates/) |
| Job fails with `location_resolution` | Read `node`, `path` (the failing input name), `ids`, `reason`, `receiving_input`, and `target_paths`; check worker logs, provider credentials, unknown IDs, and base-dataset intervention conflicts |
| Job fails with `invalid_input` | Read `node`, `path`, and `message`; verify worker plugin definitions match the API catalog |
| Job fails with `invalid_result` | Read `node`, `path`, `failures`, and `truncated`; fix output keys, DataFrame/GeoDataFrame dtypes, CRS, or JSON serialization in the plugin |
| Job fails with `resource_configuration` | Read `path` (the failing resource name) and check its `[resources.resource_name]` settings and secret files or environment variables on workers |
| Job fails with `concurrent_metric_failures` | Read `entries` (one failure record per failed parallel branch, each carrying `node`, `dependency_path`, `receiving_input`, and `target_paths` for named jobs) and resolve each underlying error |
| Job fails with `worker` | Inspect worker logs for the full traceback on `node`, verify external source availability, and review plugin connection settings |

Fix the underlying input, configuration, or plugin error before submitting a new job; retrying an identical failing payload reproduces the failure.

## Diagnose a graph failure

Inspect `node`, `dependency_path`, `receiving_input`, and (for named-target jobs) `target_paths` in `uv run lyra-admin jobs get your_job_id_here`, then find the matching `job_id` and `node` in worker JSON logs for the full Python traceback. Because one worker executes the entire graph, verify that worker containers have every plugin, resource credential, and network route the failing node needs.

When `worker.max_parallel_metrics` is `1` (the default), execution stops after the first failing node. When `worker.max_parallel_metrics > 1`, Lyra stops launching new metric handlers after a failure, drains already-running handlers without waking downstream dependents, and reports multiple failures together under `concurrent_metric_failures` (`entries`).

Worker jobs evaluate transiently and commit atomically only after full validation, so a failed job writes nothing to SQLite and leaves earlier saved results intact. Submitting a new job always starts fresh rather than resuming a failed node.

## Distinguish missing results from active work

Completed job statuses, structured errors, outputs, and reports stay readable in SQLite by `job_id` even when Valkey is down. Restore Valkey connectivity to inspect queued or running jobs, check worker heartbeats, or accept new submissions.

A client-side wait timeout leaves the server job running; reconnect with the same `job_id` instead of submitting a duplicate job. Read [Monitor jobs and handle failures](../../use/jobs/) and [Read, download, and export results](../../use/results/) for consumer recovery, and follow [Update a deployment safely](../updates/) before reopening traffic after a fix.
