---
title: Jobs, timeouts, and terminal history
description: Understand background execution, accepted computation plans, named targets, timeouts, and durable terminal history.
contentType: Conceptual
sidebar: { label: "Jobs, timeouts, and terminal history" }
---

Submitting a request to a Lyra server creates an asynchronous background job that runs after the HTTP response returns. The server tracks active queue state in Valkey through Redis Queue (RQ) and saves terminal status, results, and reports durably in SQLite:

```text
queued → running → succeeded
                 → failed
```

Polling checks the job’s current state; it never drives execution. Every job receives a 32-character lowercase hexadecimal `job_id` that links its RQ queue record, node runtime contexts, and saved SQLite outputs.

## Submission captures the request

When you submit a single metric or named targets (`targets={...}`), the API validates inputs, parameters (including Pydantic cross-field validators), and interventions before accepting the job. Pass `reuse=False` to bypass saved cache lookups for that run.

Before queueing the job in Valkey, the API resolves defaults and saves the accepted computation plan:

- The concrete root metric nodes (one per target for named-target jobs)
- The [canonical route](../graphs/#convert-accepted-public-selections) selected for each named location input
- Resolved parameters (values after validation and defaults) and pinned provider scopes and revisions
- Any requested interventions, shared across all targets in a named-target job

When a worker starts the job, it verifies that its own loaded plugins match the accepted plan before opening resources or running metric functions:

1. It checks that the accepted `job_id` matches the RQ queue record.
2. It re-prepares the request against its catalog and verifies the resolved parameters.
3. It verifies the computation identities, canonical routes, provider scopes, and intervention declarations.

Updating an unrelated plugin lets queued jobs keep running. If a plugin update changes a selected node’s revision, route, or schema, the plans disagree and the worker fails the job immediately with `bound_plan`.

Every submission creates a new job ID without automatic deduplication or retry. If a submission request times out in transit, check whether the server already accepted the job before submitting again.

## Execution has its own deadline

Queued jobs can wait in Valkey indefinitely. Once a worker starts a job, RQ enforces the execution timeout set by `jobs.execution_timeout_seconds`, which defaults to 18000s (five hours).

During execution, the worker opens declared resources inside one [resource scope](../../plugins/resources/#manage-resource-clients-and-credentials), evaluates the full dependency graph transiently, and validates every output table. On success, the worker commits newly computed outputs, provider records, operation mappings, result descriptions, the [execution report](../provenance/), and terminal job status together in one SQLite transaction.

If evaluation or SQLite commit fails, the job writes no new outputs or cached values to SQLite; results from earlier jobs stay intact. The worker records a structured failure payload, including `target_paths` for named targets and `concurrent_metric_failures` for concurrent errors. Python job-handle wait and result methods raise `MetricRunError`.

Progress updates are optional best-effort estimates that a metric function emits during long runs. Always check job `status` to confirm completion rather than waiting for progress fields.

## Client waiting is separate

A client’s wait timeout limits only how long that client polls the server. Timing out, interrupting a synchronous wait, or canceling an asynchronous wait leaves the background worker running.

Save the `job_id` so you can resume polling later; submitting again starts a second independent job. The consumer API exposes no remote cancellation endpoint. Read [Monitor jobs and handle failures](../../use/jobs/) for polling strategies and error handling.

## RQ detects worker failure

RQ tracks worker heartbeats and detects workers that exit or stop responding mid-job. Worker maintenance marks abandoned jobs as failed, though Valkey outages or heavy load can delay detection. API read endpoints never repair or mutate queue state.

Lyra never replays failed jobs automatically. Inspect the structured error and check external data sources before submitting a replacement job.

## Terminal job history

SQLite stores completed job outcomes (`succeeded` and `failed`), structured failure details, full JSON results, tables, descriptions, and execution reports indefinitely. You can fetch any completed job by ID or list terminal jobs by status in the `lyra-admin` CLI even while Valkey is unavailable.

Valkey and RQ keep active queue records and administrator tracebacks for `jobs.rq_retention_seconds`, which defaults to 86400s (one day). Active queued jobs, running jobs, live progress updates, and new job submissions require Valkey. If SQLite is temporarily unreachable when a worker finishes recording a failure, worker maintenance retries persisting the terminal failure while the RQ record remains in Valkey.
