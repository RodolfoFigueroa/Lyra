---
title: Use the HTTP API
description: Discover metrics, submit single-metric or named-target jobs with curl, poll status, and download results over HTTP.
contentType: How-to
sidebar: { label: "Use the HTTP API" }
---

Call the HTTP API directly with `curl` or any HTTP client to discover metrics, submit background jobs, check status, and download JSON, Arrow IPC streams, and execution reports. For a guided first run, start with [Run your first server job](../../quickstart/); for every route and schema, see the [HTTP API reference](../../reference/generated/http/).

## Authenticate requests

Export your server address and agent key so you can reuse them across requests:

```sh
export LYRA_URL="https://lyra.example.com"
export LYRA_AGENT_API_KEY="your_agent_key_here"
```

Choose the credential required by each endpoint group:

| Endpoint group | Authentication |
| --- | --- |
| Health (`/live`, `/ready`), catalog (`/metrics`), selection schemas (`/data-types`) | Public |
| Jobs (`/jobs`), results (`/results`), reports (`/executions`), Model Context Protocol (MCP) | Agent key (`Authorization: Bearer`) |
| Administration (`/admin`) | Separate administrator key |

Missing or malformed credentials return HTTP 401; an incorrect key returns HTTP 403.

## Read the live contract

List public metrics with `GET /metrics` and inspect one metric’s contract with `GET /metrics/{name}`:

```sh
curl "$LYRA_URL/metrics?query=maintenance&offset=0&limit=20"
curl "$LYRA_URL/metrics/city_street_maintenance"
```

`GET /metrics` accepts `query`, `offset` (zero-based), and `limit` (1 to 100), returning HTTP 200 with `[]` once `offset` reaches the match count. Compare the `ETag` response header across pages and restart at `offset=0` if the catalog fingerprint changes.

Inspect `GET /metrics/{name}` to prepare your submission payload:

| Field | What to read |
| --- | --- |
| `metric.accepted_selections` | Source provider IDs accepted for each caller-supplied input |
| `location_inputs` | Target provider per input, plus `operation` and `source_provider` for derived inputs |
| `providers` | Record schema, CRS, `accepted_sources`, `query_capable`, and `membership_capable` |
| `parameters` | Allowed settings, validation rules, and defaults |
| `computed_inputs` | Inputs from upstream dependencies |
| `outputs` | Declared result tables, column types, and units |

## Submit a metric or named targets

Save a single-metric request body as `request.json` specifying `metric`, named `inputs`, optional `parameters` (omit when defaults satisfy the schema), and optional inline `interventions` (temporary record additions or removals for one run):

```json title="request.json" {3-9}
{
  "metric": "city_street_maintenance",
  "inputs": {
    "streets": {
      "provider": "city_streets",
      "ids": ["street-1"]
    }
  },
  "parameters": {"condition_threshold": 50}
}
```

Submit `request.json` to `POST /jobs` and store the returned 32-character lowercase hexadecimal `job_id`:

```sh
curl -X POST "$LYRA_URL/jobs" \
  -H "Authorization: Bearer $LYRA_AGENT_API_KEY" \
  -H "Content-Type: application/json" \
  -d @request.json

export JOB_ID="your_returned_job_id_here"
```

To compare multiple selections, metrics, or parameter sets under one `job_id`, submit a nonempty `targets` object instead of top-level `metric`. Top-level `interventions` and `reuse` (default `true`; pass `false` to bypass caches and commit fresh values) apply across every target:

```sh
curl -X POST "$LYRA_URL/jobs" \
  -H "Authorization: Bearer $LYRA_AGENT_API_KEY" \
  -H "Content-Type: application/json" \
  -d '{
    "targets": {
      "threshold_40": {
        "metric": "city_street_maintenance",
        "inputs": {
          "streets": {"provider": "city_streets", "ids": ["street-1"]}
        },
        "parameters": {"condition_threshold": 40}
      },
      "threshold_60": {
        "metric": "city_street_maintenance",
        "inputs": {
          "streets": {"provider": "city_streets", "ids": ["street-1"]}
        },
        "parameters": {"condition_threshold": 60}
      }
    },
    "reuse": false
  }'
```

`POST /jobs` runs full schema and Pydantic validation (including cross-field validators) synchronously before accepting a job: unknown metrics return HTTP 404, and invalid parameters, selections, or interventions return HTTP 422. Accepted requests return HTTP 202 with `job_id` and `links`. Every POST creates an independent job; Lyra never deduplicates repeated submissions.

## Poll status and download JSON or reports

Poll `GET /jobs/{job_id}` every 5s until `status` is `succeeded` or `failed`, then inspect or download JSON results and execution reports:

```sh
curl "$LYRA_URL/jobs/$JOB_ID" \
  -H "Authorization: Bearer $LYRA_AGENT_API_KEY"

curl "$LYRA_URL/jobs/$JOB_ID/result/inspection" \
  -H "Authorization: Bearer $LYRA_AGENT_API_KEY"

curl "$LYRA_URL/jobs/$JOB_ID/result/download" \
  -H "Authorization: Bearer $LYRA_AGENT_API_KEY" \
  -o result.json
```

Fetch the execution report as a bounded 64&nbsp;KB inspection or as a complete JSON download:

```sh
curl "$LYRA_URL/executions/$JOB_ID/report/inspection" \
  -H "Authorization: Bearer $LYRA_AGENT_API_KEY"

curl "$LYRA_URL/executions/$JOB_ID/report/download" \
  -H "Authorization: Bearer $LYRA_AGENT_API_KEY" \
  -o report.json
```

While a job is active, `/result`, `/result/inspection`, and `/result/download` return HTTP 202 with current status. Once terminal, they return HTTP 200 for both `succeeded` and `failed` jobs; check `status` and read [Monitor jobs and handle failures](../jobs/#handle-a-failed-job) for worker execution errors (unknown IDs, intervention conflicts, `bound_plan`, `concurrent_metric_failures`, and `target_paths`).

Full JSON results represent spatial outputs as WGS84 GeoJSON and group named-job outputs under `targets[name]`. Malformed job IDs return HTTP 422, unknown job IDs return HTTP 404, and damaged records in the SQLite result store return HTTP 500 with `detail.code: "invalid_job_result"` and `detail.retryable: false`.

## Download Arrow tables and location inputs

Use `/results/{job_id}` to inspect output and location-input schemas, then stream individual outputs or location inputs as Arrow IPC (`application/vnd.apache.arrow.stream`) preserving original CRS and nullable types:

```sh
curl "$LYRA_URL/results/$JOB_ID" \
  -H "Authorization: Bearer $LYRA_AGENT_API_KEY"

curl -G "$LYRA_URL/results/$JOB_ID/tables/download" \
  -H "Authorization: Bearer $LYRA_AGENT_API_KEY" \
  --data-urlencode "output_name=maintenance" \
  -o maintenance.arrow

curl -G "$LYRA_URL/results/$JOB_ID/location-inputs/download" \
  -H "Authorization: Bearer $LYRA_AGENT_API_KEY" \
  --data-urlencode "input_name=streets" \
  -o streets.arrow
```

For a named-target job, append `--data-urlencode "target=threshold_40"` (required even for a single-entry mapping); omit `target` for single-metric jobs. Open saved `.arrow` files with PyArrow or GeoPandas as shown in [Read, download, and export results](../results/#read-output-tables-as-dataframes).

Check `detail.code` when a `/results/*` or `/executions/*` lookup fails:

| HTTP status | `detail.code` | Meaning |
| --- | --- | --- |
| HTTP 404 | `result_not_found` | Unknown job ID, target, output name, or location-input name |
| HTTP 404 | `report_not_found` | No execution report exists for that job ID |
| HTTP 409 | `location_input_unavailable` | Input has `availability="not_materialized"` |
| HTTP 422 | `invalid_target_selection` | You supplied `target` for a single-metric job or omitted it for a named job |
| HTTP 500 | `result_integrity_error` | Required stored result or input data is missing or corrupt |
| HTTP 500 | `report_integrity_error` | Required stored report data or relationships are missing or corrupt |

Result error payloads include `job_id`, `output_name`, `input_name` (`null` on whole-result and output errors), and `target` when supplied; `location_input_unavailable` returns `job_id` and `input_name`. Omitting required `output_name` or `input_name` query parameters returns HTTP 422.
