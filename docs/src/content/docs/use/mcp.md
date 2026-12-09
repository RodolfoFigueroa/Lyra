---
title: Connect an AI assistant with MCP
description: Configure an MCP client with your Lyra server and walk through metric discovery, job submission, and result downloads.
contentType: How-to
sidebar: { label: "Connect an AI assistant with MCP" }
---

Connect an AI assistant to a Lyra server over the Model Context Protocol (MCP) Streamable HTTP endpoint to discover metrics, submit single-metric or named-target jobs, inspect bounded previews, and obtain authenticated download links. See the [MCP tool reference](../../reference/generated/mcp/) for full schemas and [MCP payload examples](../../reference/mcp-payloads/) for complete wire payloads.

## Configure your MCP client

Add Lyra’s Streamable HTTP endpoint (ending in `/mcp/`) and your agent key to your MCP client configuration, replacing the hostname and key with values from your operator:

```json
{
  "mcpServers": {
    "lyra": {
      "type": "http",
      "url": "https://lyra.example.com/mcp/",
      "headers": {
        "Authorization": "Bearer your_agent_key_here"
      }
    }
  }
}
```

The examples below assume your operator [enabled `lyra-city-example`](../../operate/plugins/) on the server. When you prompt an assistant such as *“Compare street maintenance length for `street-1` at thresholds 50 and 75”*, it calls Lyra’s tools in four steps.

## Run a metric through MCP

Every assistant session follows the same discover, submit, poll, and retrieve loop using the returned `job_id`.

### 1. Discover a metric

The assistant finds candidate metrics with `lyra_search_metrics` (using task keywords) or lists the catalog with `lyra_list_metrics` (`offset` and `limit` up to 20; restart at `offset=0` if `catalog_fingerprint` changes). It then calls `lyra_get_metric` to read the metric’s contract:

- **`metric.accepted_selections`**: source provider IDs each input accepts
- **`parameters`**: allowed settings, validation rules, and defaults
- **`location_inputs` and `computed_inputs`**: target providers, derived operations, and dependency-supplied inputs
- **`providers` and `outputs`**: record schemas, CRS, `membership_capable` (required for interventions), and output tables

To inspect a metric’s upstream dependencies and consumers without running it, call `lyra_get_metric_dependencies` (returns up to 50 relationships with `omitted_relationships`).

### 2. Submit a metric or named targets

For one metric, call `lyra_run_metric` with `metric`, `inputs`, optional `parameters`, optional `interventions`, and optional `reuse` (default `true`; set `false` to compute fresh values and save the result). Omit optional fields rather than passing explicit `null`:

```json {3-9}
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

To compare multiple selections, metrics, or parameter values under one `job_id`, call `lyra_run_targets` with a nonempty `targets` mapping (request-wide `interventions` and `reuse` apply to all targets):

```json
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

Both submission tools validate inputs synchronously and return a 32-character lowercase hexadecimal `job_id`:

```json
{
  "job_id": "12345678901234567890123456789012",
  "next_tool": "lyra_get_job_result"
}
```

Every call creates a new independent job, so never resubmit automatically after a network timeout.

### 3. Poll and inspect previews

Call `lyra_get_job_result` with `job_id` and read `structuredContent.result`. While `status` is `queued` or `running`, wait 2s before polling again. The tool succeeds (`isError: false`) even when reporting a `failed` job, so always check `status` and `error` (`result.error.target_paths` lists affected dependency paths for named jobs).

For a succeeded job, `lyra_get_job_result` returns output declarations, column summaries, and previews across all outputs (grouped under `result.targets[name].outputs` for named jobs) within a 64&nbsp;KB response limit:

- Previews include at most 5 rows and 20 columns across all targets and outputs, using WGS84 for spatial previews
- Column summaries compute `minimum` and `maximum` only when the column’s declared dtype is in `{"int64", "Int64", "float64", "Float64"}` and `non_null_count > 0`
- `truncation` records omitted rows, columns, strings, or sections; if mandatory identifiers alone exceed 64&nbsp;KB, the tool returns `result_response_too_large`

### 4. Download results, tables, inputs, and reports

Use the same `job_id` with Lyra’s retrieval tools to inspect complete metadata or obtain authenticated HTTP download URLs (fetch every returned URL with `Authorization: Bearer your_agent_key_here`):

| Task | Tool | Notes |
| --- | --- | --- |
| Full terminal JSON download link | `lyra_download_result(job_id)` | Read `structuredContent.lyra_api.url` (groups named jobs under `targets[name]`) |
| Output and input schemas | `lyra_describe_result(job_id)` | Read `structuredContent.result.kind`: `"complete"` or `"preview"` (>64&nbsp;KB) with `download_url` |
| Execution report | `lyra_inspect_report(job_id)` | Read `structuredContent.result.kind`: `"complete"` or `"preview"` (>64&nbsp;KB) with `download_url` |
| One output table as Arrow IPC | `lyra_download_table(job_id, output_name, target=...)` | Returns `job_id`, `output_name`, optional `target`, and `download_url` |
| One location input as Arrow IPC | `lyra_download_location_input(job_id, input_name, target=...)` | Returns `job_id`, `input_name`, optional `target`, and `download_url` |

For named-target jobs, choose names from `description.targets[name]` and pass `target="exact_name"` to `lyra_download_table` and `lyra_download_location_input` (required even for a single-entry mapping); omit `target` for `lyra_run_metric` jobs. For example, request an Arrow link for one output:

```json
{
  "job_id": "12345678901234567890123456789012",
  "output_name": "maintenance"
}
```

Open downloaded Arrow streams with PyArrow or GeoPandas as shown in [Read, download, and export results](../results/#read-output-tables-as-dataframes).

## Handle MCP tool errors

When a tool fails with `isError: true`, check `structuredContent.error.code` (missing or wrongly typed tool arguments return SDK validation errors in text content instead):

| Error code | Meaning |
| --- | --- |
| `result_not_found` | Unknown job ID, target, output name, or location-input name |
| `invalid_target_selection` | You supplied `target` for a single-metric job or omitted it for a named job |
| `location_input_unavailable` | Location input has `availability="not_materialized"`; retrying won’t change it |
| `result_not_ready` | You called `lyra_download_result` while the job was still `queued` or `running` |
| `result_not_downloadable` | The job failed; inspect `result.error` from `lyra_get_job_result` |
| `result_observation_error` | Required stored job metadata or result data is missing or corrupt |
| `result_integrity_error` | Stored table or location-input data is missing or corrupt |
| `report_not_found` | No saved execution report exists for that job ID |
| `report_integrity_error` | Stored report or required relationships are missing or corrupt |
| `result_response_too_large` | Mandatory inspection identifiers or error details exceeded 64&nbsp;KB |

Result lookup errors include `job_id`, `output_name`, `input_name` (`null` on whole-result and output errors), and `target` when supplied. Retry only transient infrastructure errors without resubmitting the job.
