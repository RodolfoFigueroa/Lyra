---
title: MCP payload examples
description: Inspect canonical Model Context Protocol (MCP) tool requests, named-target submissions, job responses, and Arrow download payloads.
contentType: Reference
sidebar: { label: "MCP payload examples" }
---

Use these Model Context Protocol (MCP) payloads as canonical wire references for tool arguments and `structuredContent` responses. For job, description, and report inspections, read `structuredContent.result`. Argument-validation failures set `isError: true` with text details; see [Connect an AI assistant with MCP](../../use/mcp/) for the workflow and [MCP tools](../generated/mcp/) for complete schemas.

## Submit a metric or named targets

Pass a single metric request to `lyra_run_metric`, or pass a nonempty `targets` mapping to `lyra_run_targets` to evaluate multiple requests under one `job_id` (top-level `interventions` and `reuse` apply across all targets):

```json {3-4}
{
  "metric": "city_street_maintenance",
  "inputs": {"streets": {"provider": "city_streets", "ids": ["street-1"]}},
  "parameters": {"condition_threshold": 50}
}
```

```json {2,4-19}
{
  "name": "lyra_run_targets",
  "arguments": {
    "targets": {
      "threshold_50": {
        "metric": "city_street_maintenance",
        "inputs": {
          "streets": {"provider": "city_streets", "ids": ["street-1"]}
        },
        "parameters": {"condition_threshold": 50}
      },
      "threshold_75": {
        "metric": "city_street_maintenance",
        "inputs": {
          "streets": {"provider": "city_streets", "ids": ["street-1"]}
        },
        "parameters": {"condition_threshold": 75}
      }
    }
  }
}
```

Both submission tools return the same job handoff:

```json
{
  "job_id": "12345678901234567890123456789012",
  "next_tool": "lyra_get_job_result"
}
```

## Submit an inline street proposal

Include `interventions` in `lyra_run_metric`, `lyra_run_targets`, or `POST /jobs` to add or remove provider records for one run. This request excludes `street-1` and measures a proposed 150&nbsp;m street:

```json {3-14}
{
  "metric": "city_street_lengths",
  "inputs": {"streets": {"provider": "city_streets", "ids": ["proposed-1"]}},
  "interventions": [{
    "catalog": "city_streets",
    "id": "street-extension",
    "revision": "1",
    "add": [{
      "location_id": "proposed-1",
      "geometry": "LINESTRING (500050 2100000, 500050 2100150)",
      "condition_score": 20.0
    }],
    "remove": ["street-1"]
  }]
}
```

Include every declared column in each added record using these JSON encodings (see [intervention validation rules](../../use/spatial-inputs/#prepare-changes-for-a-catalog)):

| Provider column type | JSON representation |
| --- | --- |
| String or `location_id` | String with exact spelling, including leading zeros |
| Signed 64-bit integer | Decimal string, such as `"42"` |
| Finite float | JSON number |
| Boolean | `true` or `false` |
| Geometry | Full-precision WKT in the provider’s CRS |
| Missing nullable value | `null` |

## Poll active and terminal jobs

Call `lyra_get_job_result` with `job_id` and wait `poll_after_seconds` (2s) while `status` is `"queued"` or `"running"` (`queued` omits `started_at` and `progress`):

```json
{
  "result": {
    "job_id": "12345678901234567890123456789012",
    "status": "running",
    "metric": "city_street_maintenance",
    "created_at": "2026-09-24T12:00:00Z",
    "updated_at": "2026-09-24T12:00:03Z",
    "started_at": "2026-09-24T12:00:01Z",
    "progress": {
      "timestamp": "2026-09-24T12:00:03Z",
      "stage": "compute",
      "current": 1,
      "total": 10
    },
    "poll_after_seconds": 2,
    "truncation": {
      "omitted_rows": 0,
      "omitted_columns": 0,
      "shortened_strings": 0,
      "omitted_sections": []
    }
  }
}
```

When a job succeeds, `outputs` (or `targets[name].outputs` for named jobs) contains declarations, column summaries, and previews. This excerpt shows the 100&nbsp;m maintenance workload for `street-1`:

```json
{"outputs": {"maintenance": {"preview": [{"maintenance_length_m": 100.0}]}}}
```

Inspect complete validated terminal JSON fixtures for [a single table result](../../examples/mcp/table-result.json), [multiple spatial and tabular outputs](../../examples/mcp/multiple-outputs.json), and [compact provenance](../../examples/mcp/compact-provenance.json).

For a failed job, `lyra_get_job_result` still succeeds at the tool layer (`isError: false`) and returns `status: "failed"`:

```json
{
  "result": {
    "job_id": "12345678901234567890123456789014",
    "status": "failed",
    "result_kind": "failed",
    "download": "/jobs/12345678901234567890123456789014/result/download",
    "error": {"message": "Execution failed"},
    "truncation": {
      "omitted_rows": 0,
      "omitted_columns": 0,
      "shortened_strings": 0,
      "omitted_sections": []
    }
  }
}
```

## Unknown job

Looking up an unknown `job_id` sets `isError: true` with `code: "result_not_found"` (damaged stored metadata returns `result_observation_error`):

```json
{
  "error": {
    "code": "result_not_found",
    "message": "This job is unknown.",
    "details": {"job_id": "12345678901234567890123456789015"}
  }
}
```

## Download JSON results, descriptions, and reports

`lyra_download_result` returns an authenticated HTTP handoff for a succeeded job (fetch `lyra_api.url` with your agent key; active jobs return `result_not_ready`, and failed jobs return `result_not_downloadable`):

```json
{
  "job_id": "12345678901234567890123456789012",
  "status": "succeeded",
  "format": "json",
  "media_type": "application/json",
  "lyra_api": {
    "method": "GET",
    "url": "https://lyra.example/api/jobs/12345678901234567890123456789012/result/download",
    "authentication": {
      "scheme": "Bearer",
      "credential_env_var": "LYRA_AGENT_API_KEY"
    }
  }
}
```

`lyra_describe_result` and `lyra_inspect_report` return `kind: "complete"` inline when the payload fits within 64&nbsp;KB, or a `kind: "preview"` handoff with an authenticated `download_url`:

```json
{
  "result": {
    "kind": "preview",
    "job_id": "12345678901234567890123456789012",
    "omitted": ["description"],
    "download_url": "https://lyra.example/api/results/12345678901234567890123456789012"
  }
}
```

```json
{
  "result": {
    "kind": "preview",
    "job_id": "12345678901234567890123456789012",
    "metric": "city_street_maintenance",
    "status": "succeeded",
    "omitted": ["report"],
    "download_url": "https://lyra.example/api/executions/12345678901234567890123456789012/report/download"
  }
}
```

## Download Arrow tables and location inputs

Request an Arrow IPC (`application/vnd.apache.arrow.stream`) link with `lyra_download_table`. Include `target` for named-target jobs (even a single-entry mapping) and omit `target` for `lyra_run_metric` jobs:

```json {2,4-6}
{
  "name": "lyra_download_table",
  "arguments": {
    "job_id": "12345678901234567890123456789012",
    "target": "threshold_75",
    "output_name": "maintenance"
  }
}
```

Fetch the returned `download_url` with your agent key:

```json
{
  "job_id": "12345678901234567890123456789012",
  "target": "threshold_75",
  "output_name": "maintenance",
  "download_url": "https://lyra.example/api/results/12345678901234567890123456789012/tables/download?output_name=maintenance&target=threshold_75"
}
```

Request a saved location input with `lyra_download_location_input` (adding `target` for named jobs; the response returns `job_id`, `input_name`, optional `target`, and `download_url` pointing to the [HTTP input-download route](../../use/rest-api/#download-arrow-tables-and-location-inputs)):

```json {2,4-5}
{
  "name": "lyra_download_location_input",
  "arguments": {
    "job_id": "12345678901234567890123456789012",
    "input_name": "streets"
  }
}
```

When a location input has `availability="not_materialized"`, the tool sets `isError: true` with `location_input_unavailable` (and for `result_not_found`, `invalid_target_selection`, or `result_integrity_error`, errors carry `job_id`, `output_name`, `input_name`, and `target` when supplied):

```json {3,5-6}
{
  "error": {
    "code": "location_input_unavailable",
    "message": "The location input was not materialized for this result.",
    "job_id": "12345678901234567890123456789012",
    "input_name": "streets"
  }
}
```
