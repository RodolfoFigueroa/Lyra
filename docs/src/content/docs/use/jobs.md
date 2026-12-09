---
title: Monitor jobs and handle failures
description: Poll server jobs, handle progress updates and retries, and diagnose submission or worker failures.
contentType: How-to
sidebar: { label: "Monitor jobs and handle failures" }
---

A server job runs independently after submission. Save its `job_id` to check status, stream progress updates, retry transient polling errors, and diagnose failures for single-metric and named-target runs.

## Follow job status

Check a job’s status through `GET /jobs/{job_id}`, `client.jobs.get(job_id)`, or `handle.status()`. Act on the returned `status` value:

| Status | Next step |
| --- | --- |
| `queued` | Wait for a worker to claim the job |
| `running` | Keep polling; check optional `progress` updates |
| `succeeded` | Read or download results using the same `job_id` |
| `failed` | Inspect `error` before deciding whether to resubmit |

Each status snapshot includes timestamps, optional `progress` or `error`, and either `metric` (for single-metric jobs) or `targets` mapping each target name to its registered metric (for named-target jobs). `JobHandle.targets` exposes the same mapping. Passing `reuse=False` at submission forces fresh execution without changing the job lifecycle.

Result endpoints report job state through their HTTP status:

| Job and result state | Response | Next step |
| --- | --- | --- |
| Queued or running | HTTP 202 with current status (inspections add `job_id` and polling guidance) | Wait and poll again |
| Succeeded with valid data | HTTP 200 with result or inspection | Read or download outputs |
| Failed | HTTP 200 with failure details or inspection | Inspect `error` before retrying |
| Succeeded, but stored data is missing or corrupt | HTTP 500 with `detail.code: "invalid_job_result"` and `retryable: false` | Report a storage integrity error; `GET /jobs/{job_id}` may still succeed if only outputs are damaged |
| Unknown job ID | HTTP 404 | Stop polling and verify the `job_id` |

`/jobs/{job_id}/result/download` adds `Content-Disposition: attachment` only once the job reaches `succeeded` or `failed`. Poll every 5s over HTTP, or follow the 2s interval reported by Model Context Protocol (MCP) inspections.

## Wait with the Python client

Call `handle.wait(timeout=300)` to check status immediately and then poll every 5s with ±10% random jitter. Pass a positive, finite `poll_interval` to `wait()` or `RunOptions` to change the interval.

While a job is active (`queued` or `running`), `client.results.inspect(job_id)` returns its status snapshot without raising. Full-result methods (`handle.result()`, `client.results.get()`, `client.results.download()`, and `client.results.tables()`) raise `JobNotReadyError` (imported from `lyra.api`); inspect `.job_id` and `.snapshot` for current state. A pending download leaves any existing destination file untouched.

Both synchronous and asynchronous `wait()` methods report progress changes, reset the consecutive retry counter after each successful status read, and sleep until the next poll. A finite `timeout` sets a monotonic deadline that `wait()` checks before and after requests; `timeout=None` waits indefinitely, and `timeout=0` expires immediately.

For `client.jobs.run()` and `client.jobs.run_to_file()`, `RunOptions(timeout=...)` covers polling plus the final result transfer. Deadlines never shorten per-request HTTP timeouts or interrupt in-flight network I/O or cleanup. If a local timeout, interrupt, or async cancellation ends your wait, the server job keeps running; Lyra exposes no remote cancellation endpoint.

## Handle a failed job

Lyra validates requests at two distinct stages: synchronous API submission and asynchronous worker execution.

**Submission errors** fail immediately on `POST /jobs` without creating a job:

- **HTTP 404**: the catalog doesn’t register the requested metric name
- **HTTP 422**: parameters (including cross-field Pydantic validators), location selections, or inline interventions fail validation

**Worker execution failures** mark an accepted job `status="failed"`, roll back the evaluation so nothing commits to SQLite, and record a structured `error` object:

| `error.type` | Meaning |
| --- | --- |
| `location_resolution` | Unknown location IDs, base-dataset intervention conflicts, provider acquisition errors, or provider contract violations |
| `invalid_result` | A metric output violated its declared Pandera schema |
| `resource_configuration` | A plugin resource failed to initialize |
| `bound_plan` | The worker’s loaded catalog produced a different computation plan than the API accepted at submission |
| `concurrent_metric_failures` | Multiple independent branches failed under `max_parallel_metrics > 1`; inspect each failure in `error.entries` |
| `worker` | Unexpected error inside a metric function or dependency |

For named-target jobs, a failed invocation includes `error.target_paths`, mapping each affected target name to its root-to-node dependency path.

In Python, `handle.wait()`, `handle.result()`, and `client.results.tables()` raise `MetricRunError` (carrying `.job_id` and `.error`) when a job fails. Call `client.results.get(job_id)` to read the `FailedJobResult` object directly. Operators can inspect full tracebacks through [troubleshooting and administrator diagnostics](../../operate/troubleshooting/).

## Distinguish polling retries from new jobs

Each submission creates a new independent job, and Python clients never retry `POST /jobs` automatically. If a submission times out in transit, verify whether the server accepted it before submitting again.

During `wait()`, the Python client retries up to five consecutive transient polling failures and resets the count after any successful status check:

- Connection failures and request timeouts
- Retryable HTTP 429, HTTP 500, HTTP 502, HTTP 503, and HTTP 504 responses

Retry delays double from 1s across the five attempts (~1s, 2s, 4s, 8s, and 16s) with ±10% random jitter, and a valid `Retry-After` header overrides the computed delay. Authentication errors, invalid payloads, Transport Layer Security (TLS) configuration errors, and non-retryable service errors fail immediately. Exhausting five retries raises `JobPollingError`, and exceeding the wait deadline raises `JobWaitTimeoutError`; neither submits a new job.

## Handle connection and service errors

Import client transport exceptions from `lyra.api`:

- **`DownloadError`**: raised for transport errors, unexpected HTTP statuses (including HTTP 404 on `/jobs/*` endpoints and plain-text HTTP 503 responses), malformed JSON, or invalid response models; inspect `__cause__` for the underlying failure
- **`ServiceUnavailableError`**: raised for structured service-error JSON responses (`detail: {code, message, retryable}`), such as HTTP 500 `invalid_job_result` (`retryable=False`) or structured HTTP 503 responses

Inspect `.code`, `.retryable`, and `.retry_after_seconds` on `ServiceUnavailableError`. Lyra parses `Retry-After` from nonnegative seconds or an HTTP date and sets `retry_after_seconds=None` when missing or invalid. Readiness checks (`client.health.readiness()`) accept both HTTP 200 and HTTP 503 as valid health observations.

## Receive progress callbacks

Pass `on_progress` to `handle.wait()` to receive the first reported `JobProgress` snapshot and each subsequent content change (the client ignores timestamp-only updates). On `AsyncJobHandle`, `wait()` awaits callbacks that return awaitables; any exception raised by your callback propagates to the caller.

Read [Jobs, timeouts, and terminal history](../../concepts/lifecycle/) for server timeouts and worker recovery, or continue to [Read, download, and export results](../results/) to retrieve outputs from completed jobs.
