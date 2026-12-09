---
title: Execution reports and provenance
description: Inspect what Lyra accepted, computed, reused, or skipped in an ExecutionReport or NamedExecutionReport, and contrast reports with runner.inspect().
contentType: Conceptual
sidebar: { label: "Execution reports and provenance" }
---

An `ExecutionReport` is the durable record of what Lyra accepted, executed, reused, or skipped for a completed run. Local runs return it in `result.report`, and server clients fetch it by job ID through [execution report endpoints](../../use/results/#read-an-execution-report).

## Read a concrete execution report

Every successful run commits an `ExecutionReport` alongside its result description, even when every node hits the cache or returns an empty table. Running `city_street_maintenance` on `street-1` with `condition_threshold=50` against an empty store produces this structure (column schema details abbreviated):

```json
{
  "job_id": "80c608ca61de477086919cf351ce3f85",
  "status": "succeeded",
  "request": {
    "metric": "city_street_maintenance",
    "inputs": {
      "streets": {"provider": "city_streets", "ids": ["street-1"]}
    },
    "parameters": {"condition_threshold": 50},
    "interventions": []
  },
  "root_use_id": "u4",
  "nodes": [
    {"use_id": "u1", "node_id": "city_streets",
     "kind": "provider", "outcome": "executed"},
    {"use_id": "u2", "node_id": "city_street_lengths",
     "kind": "metric", "outcome": "executed"},
    {"use_id": "u3", "node_id": "city_street_conditions",
     "kind": "metric", "outcome": "executed"},
    {"use_id": "u4", "node_id": "city_street_maintenance",
     "kind": "metric", "outcome": "executed"}
  ],
  "parameter_bindings": [],
  "intervention_validations": []
}
```

Each entry in `report.nodes` represents one **resolved use**: an invocation of a metric, operation, or provider with specific inputs and resolved parameters (values after validation and defaults). If a comparison metric invokes `block_area` twice with different selections, both uses share `node_id="block_area"` and receive distinct local `use_id`s.

Walk from the root metric to its immediate producers through `report.root_node` and `root.inputs`:

```python {2-3,5-7}
report = result.report
uses = {node.use_id: node for node in report.nodes}
root = report.root_node

for name, binding in root.inputs.items():
    producer = uses[binding.source_use_id]
    print(name, producer.node_id, producer.outcome, binding.output_name)
```

In this snippet, `uses` indexes every resolved use by its local `use_id`. The loop prints each input name, upstream node ID, outcome, and named output (`None` for location inputs).

## Inspect single-metric and named-target reports

Single-metric runs return an `ExecutionReport` with one `request` and one `root_use_id`. Read `report.request` for the normalized metric name, caller `inputs`, resolved `parameters` (including defaults and nulls), and requested `interventions` (each with `add` records, `remove` IDs, and `addition_schema`).

Named-target runs (`targets={...}`) evaluate every requested target in one shared graph and return a `NamedExecutionReport`. Read `report.targets` to map each target name to its root `use_id`, and read `report.requests` for each target’s normalized request. Call `report.for_target(name)` to get an `ExecutionReport` view rooted at one target while sharing the same `nodes` and `parameter_bindings`.

## Follow node fields and parameter bindings

Use these fields on each `ReportNode` and `DataBinding` to trace schemas, ownership, and revisions across the graph:

| Field | Meaning |
| --- | --- |
| `node.node_id`, `node.kind` | Registered name and kind: `metric`, `operation`, or `provider` |
| `node.parameters` | Resolved parameter values for this use |
| `node.primary_input` | Primary location input name, operation source name, or `None` for unpartitioned metrics |
| `node.inputs` | Named `DataBinding` entries linking `source_use_id`, `output_name`, and `provider_scope` |
| `node.outputs` | Named `ReportOutput` descriptions with `scope`, `table_schema`, and `owner_scope` |
| `node.code_revision` | Declared implementation revision, or `None` when omitted |
| `node.origins` | Direct `Origin` declarations (`id`, `revision`, `description`), deduplicated; empty on operations |

When interventions apply, `provider_scope` is an effective scope pairing `base` (the original provider scope) with `intervention` (the catalog, set ID, and revision label).

Read `report.parameter_bindings` to trace forwarded parameters between uses. Each binding records `source_use_id`, `source_parameter`, `target_use_id`, and `target_parameter` for both explicit `Input(...)` bindings and matching-name forwarding.

## Interpret the four outcomes

Each `node.outcome` summarizes whether Lyra ran that node, reused cached values, did both, or skipped it during this evaluation:

| `node.outcome` | Observed work for this use |
| --- | --- |
| `executed` | Ran computation or acquisition without reusing cached values |
| `reused` | Satisfied the use from cached values without executing it |
| `mixed` | Reused some partitions and executed missing ones |
| `skipped` | Needed neither execution nor reuse |

For example, a `per_location` metric that reuses blocks A and B while computing C reports `mixed`. Reusing a downstream metric can skip an upstream node that no other branch needs, even if that upstream node declares an unversioned origin (`Origin.revision=None`). A metric function that runs and returns zero rows still reports `executed`.

For runs with interventions, check `report.intervention_validations` to inspect each set’s `membership_lookup` stage. An `executed` value means Lyra queried the base provider to verify additions and removals, while `skipped` means Lyra reused a prior validation for that versioned baseline and intervention content.

## Read operation targets and stages

Location-operation nodes populate `node.operation` (metrics and providers set it to `None`) to separate target metadata from the stages that ran:

| Field | Meaning |
| --- | --- |
| `target_scope` | Effective scope of the catalog the operation selects from |
| `target_adapter` | Managed query adapter (`parquet`, `postgis`, or `None`) |
| `selector` | `executed`, `skipped`, or `not_applicable` when no target selector is configured |
| `target_query` | `executed`, `skipped`, or `not_applicable` when no target selector is configured |
| `mapping` | `executed` or `skipped` for the mapping callback |

A selector-backed operation that computes missing partitions reports `executed` for all three stages, and `skipped` for all three on a complete cache hit. An operation without a `target_selector` reports `not_applicable` for `selector` and `target_query`, and `executed` or `skipped` for `mapping`.

## Separate saved reports from transient diagnostics

`ExecutionReport` and `runner.inspect()` serve different purposes and use different vocabularies:

- **`ExecutionReport` / `NamedExecutionReport`**: durable, SQLite-saved provenance committed atomically with a **succeeded** run. Reopen it later from a local store or fetch it remotely by job ID to audit inputs, revisions, and the four node outcomes.
- **`runner.inspect()`**: transient, in-memory diagnostics for the **latest local attempt** only, replaced on the next run. Because failed runs commit no `ExecutionReport`, call `runner.inspect()` for `accepted` metadata, input row counts, `execution.succeeded`, and low-level event labels (`started`, `completed`, `cache_hit`, `partial_hit`, `shared_reuse`).

On a server, job status and download payloads expose job-scoped `provenance` containing the `accepted` plan plus available `execution` observations, including partial observations captured before a failure. Access to those diagnostics follows [terminal job history](../lifecycle/#terminal-job-history).
