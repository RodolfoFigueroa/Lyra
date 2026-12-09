---
title: Select locations and interventions
description: Select accepted provider IDs, apply temporary scenario interventions, and understand automatic location routing and failures.
contentType: How-to
sidebar: { label: "Select locations and interventions" }
---

Supply a named location selection (`{"provider": "...", "ids": [...]}`) for every [location input](../../plugins/authoring/#declare-spatial-inputs) a metric declares. To test what-if scenarios without modifying base data, pass **interventions** (temporary record additions or removals for one run, such as removing `"street-1"` and adding `"proposed-1"`). Local and server runs enforce the same rules.

## Inspect accepted sources

Check a metric’s contract before constructing selections so you pick valid provider IDs and schemas:

| Endpoint | What to inspect |
| --- | --- |
| `GET /metrics` | Public metric summaries with `accepted_selections` per caller-supplied input |
| `GET /metrics/{name}` | Each input’s `target_provider` in `location_inputs`, plus its schema and `accepted_sources` in `providers` |
| `GET /data-types` | Shared `location_selection_schema` |

The Python client (`client.catalog.metric()`) and Model Context Protocol (MCP) tool `lyra_get_metric` expose the same contract.

## Supply each named selection

Provide a provider ID from `accepted_selections` and a list of nonempty string record IDs (or `[]` for an empty selection):

```json
{"provider": "city_streets", "ids": ["street-1"]}
```

Lyra keeps the first occurrence of each ID in the order you pass. Matching IDs or column names don’t make records interchangeable across providers: a [provider scope](../../plugins/location-providers/#define-revision-coverage) qualifies records by provider ID, `code_revision`, and origins.

Supply every named input independently, including reference context. When a metric expects both blocks and lots, pass both selections and verify their coverage. See [Define location providers](../../plugins/location-providers/) for multi-input provider examples.

## Prepare changes for a catalog

Group all additions and removals for one provider into a single entry in `interventions`. Set `catalog` to the target provider ID, assign a provenance `id` and `revision`, and include at least one change:

| Change | Requirements |
| --- | --- |
| Add records (`add`) | Include every declared column, including nullable attributes. Each `location_id` must be unique within `add` and absent from the base dataset. |
| Remove records (`remove`) | List distinct string IDs that exist in the base dataset. |
| Replace a record | Remove the original ID and add the replacement under a new ID. Other records keep pointing to the original ID. |

Prepare each addition using the provider’s column types, units, and CRS, reprojecting geometry before submission when needed. If an earlier run used a record you want to copy, read it from the [saved location inputs](../results/#read-location-inputs-and-export-geoparquet).

The `id` and `revision` fields label provenance in execution reports; Lyra identifies equivalent interventions by their base provider scope plus validated addition records and removal IDs. Omit `interventions` or pass `[]` to run against the base dataset.

During preparation, Lyra validates every target provider and addition schema. Before computing or reusing results, Lyra checks added and removed IDs against the base dataset, even for providers the metric never reads, and reuses that validation check for matching [versioned scopes and validated changes](../../concepts/caching-and-revisions/#identify-a-dataset-with-interventions). Pass a [Python `Intervention`](../local-execution/#run-with-a-street-proposal) locally or with the Python client, or send [inline JSON over HTTP or MCP](../../reference/mcp-payloads/#submit-an-inline-street-proposal).

## Understand automatic selection

When you select an input’s target provider directly, Lyra resolves its records straight from that provider. When you select an alternate accepted source provider, Lyra follows its [canonical route](../../plugins/location-operations/#offer-canonical-public-selection) of location operations to derive the target provider records.

Automatic routing preserves the metric’s declared row granularity: selecting blocks for a street metric still produces street rows. Lyra deduplicates derived target IDs across a batch without aggregating results, and locks the selected route at submission so execution stays reproducible. Read [Derive and route locations](../../plugins/location-operations/) for examples of routing and multi-input selection.

## Handle selection failures

Preparation rejects malformed selections before job creation or provider acquisition. During execution, providers resolve IDs under the captured provider scope and operations derive target records:

| Condition | Outcome |
| --- | --- |
| Malformed selection, unsupported provider, or inline geometry in an ID selection | Rejected synchronously at preparation (HTTP 422 on a server) |
| Unknown record ID | Execution fails with the affected input, source scope, and unresolved IDs |
| Empty primary input (including a zero-match canonical route) on a location-scoped metric | Lyra skips the metric function and returns typed empty outputs |
| Empty input on an unpartitioned metric, or an empty non-primary input | Lyra invokes the metric function with a typed empty GeoDataFrame |
| Unavailable revision or invalid provider output | Execution fails |

Providers supply records in their declared CRS, and metric functions perform any needed reprojection. Continue to [Read, download, and export results](../results/) for spatial output encoding or [Run plugins locally](../local-execution/#supply-id-selections) for local selection options.
