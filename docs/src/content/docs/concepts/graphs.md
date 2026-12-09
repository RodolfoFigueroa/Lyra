---
title: Dependency graphs and location routing
description: Understand graph validation, canonical location routing, single-worker scheduling, named targets, and atomic failure handling.
contentType: Conceptual
sidebar: { label: "Dependency graphs and location routing" }
---

Table dependencies and [location bindings](../../plugins/dependencies/#forward-the-required-spatial-inputs) combine into one directed acyclic graph per request. Lyra compiles and validates this graph before opening resources, routes location selections to each required provider, and executes upstream nodes before their consumers.

Metric functions process complete location batches rather than one feature at a time. Your plugin defines joins, weights, spatial algorithms, and which rows appear in each table. For authoring examples, read [Connect metrics and dependencies](../../plugins/dependencies/) and [Derive and route locations](../../plugins/location-operations/).

## Start at the requested metric

Every request targets one public metric (or a mapping of named targets) by registered name. Before reading data, Lyra validates the request and resolves parameter defaults. When a supplied provider differs from what the metric requires, Lyra selects a [canonical route](../../plugins/location-operations/#offer-canonical-public-selection) to bridge them.

Dependencies can trigger canonical routes too whenever a bound input forwards locations from a different provider than the downstream metric expects. Each node keeps its own explicit inputs and parameters; dependencies never add hidden fields to the public request schema. Multiple downstream inputs can consume the same producer, and one metric can return multiple named tables.

```mermaid
flowchart LR
  B["Selected blocks (city_blocks)"] --> OP["city_streets_for_blocks"]
  OP --> S["Resolved streets (city_streets)"]
  B --> MEM["city_street_membership"]
  B --> BM["city_block_maintenance"]
  subgraph Parallel["Independent branches (parallel if max_parallel_metrics > 1)"]
    LEN["city_street_lengths"]
    COND["city_street_conditions"]
  end
  S --> LEN
  S --> COND
  S --> SM["city_street_maintenance"]
  LEN --> SM
  COND --> SM
  SM --> BM
  MEM --> BM
```

In the city example above, selecting blocks for `city_block_maintenance` sends block records along three paths:

- Through `city_streets_for_blocks` to resolve member streets from `city_streets`
- Into `city_street_membership` to extract per-block allocation weights
- Directly into `city_block_maintenance` so blocks with zero streets stay in the summary

## Validate the complete graph

Lyra checks definitions in three distinct stages so configuration errors fail early without wasting data reads. Registration checks local declarations and signatures without requiring external services or upstream packages to be installed.

During catalog compilation, Lyra validates the combined definitions across all enabled plugins for:

- Valid producer output names and location operation references
- Unique node names across plugins
- Cycles across table dependencies and explicit location bindings
- Valid parameter forwarding paths and concrete location bindings
- Parameter model contracts
- Satisfiable canonical operations, route preferences, and unambiguous accepted source providers

The canonical routing graph can contain cycles between providers, such as blocks to streets and streets to blocks. Lyra checks each request’s chosen routes for cycles during preparation. Before opening resources, the executor validates the bound plan, then verifies runtime DataFrame schemas and serialization as outputs arrive.

## Execute a graph on one worker

One worker process runs the complete dependency graph for a submitted job, and `LocalRunner` runs the same graph inside your Python process. Every worker therefore needs all enabled plugins and resource credentials required by the graphs your deployment serves.

By default (`max_parallel_metrics = 1`), Lyra executes ready metric functions sequentially in dependency order. Setting `max_parallel_metrics > 1` on `LocalRunner` or in `lyra.toml` (`worker.max_parallel_metrics`) runs independent ready metric functions concurrently in a thread pool while respecting dependency order. In the city graph above, `city_street_lengths` and `city_street_conditions` can run in parallel once `city_streets` resolves.

Named-target requests evaluate multiple target metrics or parameter scenarios in one shared graph under a single job ID. Identical provider resolutions, location operations, and upstream metric computations execute once and feed every target that needs them.

## Reuse tables within one execution

Within a single run or named-target evaluation, identical metric invocations execute once and share their validated DataFrames across all consumers. Identical location operation invocations likewise share their validated correspondences (source-to-target ID mappings), and multi-output producers share all of their named tables.

As described in [How Lyra works](../how-lyra-works/#isolate-mutations-across-handlers-and-callers), each metric function receives detached copies so editing a frame never corrupts another consumer. Only the requested root metric’s outputs appear in the returned result; intermediate dependency tables stay internal.

## Reuse tables across executions

Lyra saves required final outputs in SQLite automatically and reuses completed computations across runs whenever their computation identities match. Read [Revisions, interventions, and caching](../caching-and-revisions/) for computation granularity, versioned origins, and per-request `reuse=False`.

## Convert accepted public selections

Canonical routing adapts a caller’s location selection to the provider a metric requires without changing what each output row represents. Explicit dependencies control how values aggregate across geographic levels.

In the city plugin, `city_street_maintenance` returns one row per street and accepts `city_blocks` through the canonical operation `city_streets_for_blocks`. The operation preserves every block-to-street pair, including streets shared by two blocks, and `city_street_maintenance` deduplicates street IDs so each street is measured once.

Your request supplies a provider ID and record IDs. Lyra selects the route during preparation, before queueing the job or reading provider records, and uses that pinned route throughout execution.

## Declare methodology explicitly

When you want rows aggregated at a coarser geography, write a metric that declares the dependency and performs the aggregation explicitly. For example, `city_block_maintenance` derives streets through `city_streets_for_blocks`, consumes `city_street_maintenance` and `city_street_membership`, and weights shared streets per block.

Each dependency input declares the provider it expects, and its [binding](../../plugins/dependencies/#forward-the-required-spatial-inputs) forwards locations from the calling metric. If the calling metric supplies blocks to a dependency that requires streets, canonical routing converts the selection automatically. Nested `Input` references always read the inputs of the metric that declares the binding.

Lyra can chain canonical routing before an explicit operation’s source provider and again to reach the receiving input’s provider. When provider IDs already match, Lyra passes the records directly, and it rejects missing or ambiguous routes before reading data. The receiving metric’s [primary input](../../plugins/outputs/#declare-location-ownership) determines which locations own its output rows. Read [canonical selection rules](../../plugins/location-operations/#offer-canonical-public-selection) for eligibility, shortest routes, and tie-breaking.

## Handle graph failures

Both `LocalRunner.run()` and server workers evaluate graphs transiently. Only after the full evaluation succeeds does Lyra commit all outputs, provider records, operation mappings, and the report in one SQLite transaction. A failed `runner.run()` call or server job returns no partial result, writes nothing to SQLite, and never retries automatically.

When `max_parallel_metrics > 1`, a failure stops Lyra from starting new metric functions while draining any in-flight functions to completion without waking their dependents. If one invocation fails, Lyra reports the failing node and dependency path. If multiple concurrent invocations fail, Lyra collects every failure in deterministic order inside `GraphExecutionError.entries` locally or as a `concurrent_metric_failures` error on a server job. For named-target evaluations, diagnostics include `target_paths` mapping each affected target name to the failing dependency path.

Within a manual `EvaluationSession`, validated values computed before a failure stay only in session memory until the session closes. Nothing reaches SQLite until `session.publish()` commits a successful evaluation. Read [atomic commits](../caching-and-revisions/#commit-evaluations-atomically) for storage behavior, [Test a plugin](../../plugins/testing/) for local failure tests, and [Troubleshoot a deployment](../../operate/troubleshooting/#diagnose-a-graph-failure) for worker failures.
