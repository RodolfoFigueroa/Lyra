---
title: Revisions, interventions, and caching
description: Understand computation granularity, versioned origins, content-based interventions, session memory spills, and atomic SQLite commits.
contentType: Conceptual
sidebar: { label: "Revisions, interventions, and caching" }
---

Lyra caches validated provider records, location-operation mappings, and metric outputs automatically in SQLite whenever their declared identities and versioned origins match. You control how finely Lyra partitions cached work with `granularity`, isolate temporary scenario edits with interventions, and bypass reuse per request with `reuse=False`.

In the city example, every location selection names a provider ID and record IDs, such as `{"provider": "city_streets", "ids": ["street-1"]}`. Four declarations determine what each cached value represents:

| Declaration | Role | City example |
| --- | --- | --- |
| Provider ID | Names the dataset containing the records | `city_streets` or `city_blocks` |
| Origin ID and revision | Identifies the external data release | `Origin(id="example-city", revision="fixture_1")` |
| `code_revision` | Identifies the implementation of a metric, operation, or provider | `"1"` |
| Metric name | Names the registered calculation | `city_street_maintenance` |

## Choose computation granularity

Computation granularity controls whether Lyra keys a cached computation by the whole selection or by each primary location. Don’t confuse **computation granularity** (`granularity="full" | "per_location"` on `@metric` or `@location_operation`) with **row granularity** (the informational Pandera `metadata={"granularity": ...}` label describing what each table row represents).

Lyra validates computation granularity declarations at startup before opening resources:

| Declaration | Accepted values | Default |
| --- | --- | --- |
| Metric with a `primary=True` location input | `"full"`, `"per_location"` | `"full"` |
| Metric without a primary location input | `"full"` | `"full"` |
| Location operation | `"full"`, `"per_location"` | `"full"` |

With `"full"`, Lyra stores one key for the entire bound selection, so blocks A and B get a different key from B and C. With `"per_location"`, Lyra assigns one key per primary location (or per source location for an operation). Overlapping requests reuse shared locations and compute only misses.

```mermaid
flowchart TD
  subgraph Full["granularity = full"]
    F1["Run 1: blocks A and B"] --> FK1["Compute and save key (A, B)"]
    F2["Run 2: blocks B and C"] --> FK2["Cache miss: compute B and C together"]
  end
  subgraph PerLoc["granularity = per_location"]
    P1["Run 1: blocks A and B"] --> PK1["Save key (A) and key (B)"]
    P2["Run 2: blocks B and C"] --> PK2["Reuse key (B) from SQLite"]
    P2 --> PK3["Compute and save key (C) only"]
  end
```

Choose `granularity="per_location"` only when each primary location produces the same rows regardless of other primary locations in the batch. The miss batch must pass all declared Pandera checks both alone and combined with saved partitions. Composite `(location_id, row_key)` uniqueness fits `"per_location"`, whereas global uniqueness across all selected locations requires `"full"`.

For a location operation backed by a `target_selector`, the independence rule covers both callbacks together. A cache hit skips both callbacks and the candidate query (including cached empty mappings), while a miss queries the complete matching candidate set for the missing source locations.

### Overlapping selections

To see how `"per_location"` narrows work, consider a registered `block_area` metric with a primary `blocks` input and `granularity="per_location"`. Starting from an empty SQLite store, request blocks A and B, then request B and C twice:

```python
first = runner.run(
    "block_area",
    inputs={"blocks": {"provider": "city_blocks", "ids": ["A", "B"]}},
)
selection = {"blocks": {"provider": "city_blocks", "ids": ["B", "C"]}}
second = runner.run("block_area", inputs=selection)
third = runner.run("block_area", inputs=selection)
```

Lyra passes only missing primary locations to the metric function and combines newly computed rows with saved partitions:

| Run | Locations passed to the metric function | Locations in the returned result |
| --- | --- | --- |
| `first` | A and B | A and B |
| `second` | C | B and C |
| `third` | Metric function skipped | B and C |

With the default `granularity="full"`, `second` computes B and C together and `third` reuses that combined result. For an upstream metric bound to A, B, and C, a downstream consumer needing only C handles it according to the upstream granularity: `"full"` reuses or computes the whole A/B/C batch, while `"per_location"` reuses or computes C alone. Independent reference inputs and unpartitioned dependencies always pass their full context.

## Reuse tables across executions

Lyra derives computation keys from declared identities before opening resources or reading data. A full metric hit skips the metric function and any upstream dependency no other branch needs. A location-operation hit restores its correspondence without running its selector, candidate query, or mapping callback.

Each computation key hashes these inputs:

- Node kind and implementation identity `(name, code_revision)`
- [Output ownership](../../plugins/outputs/#declare-location-ownership), computation granularity, and primary-input name
- Resolved parameters (complete values after Pydantic validation and defaults)
- All named input identities, provider scopes, and upstream computation keys
- Direct metric origins, or the target provider scope for a location operation

Reordering location IDs or origins produces the same key, whereas reordering parameter lists changes it. Omitting a parameter produces the same key as passing its default explicitly. Named inputs stay distinct by argument name even when two arguments share the same provider.

Cross-evaluation reuse requires a declared revision on every contributing `Origin`. A versioned origin such as `Origin(id="example-city", revision="fixture_1")` enables reuse across runs in SQLite and `SessionMemo`. Setting `Origin(id="live-feed", revision=None)` (or omitting `revision`) marks the source unversioned, disabling cross-evaluation reuse for that read and its dependents while still sharing that read within one evaluation.

Pass `reuse=False` to `runner.run()`, `session.evaluate()`, or job submission to force fresh execution without changing plugin code. Lyra then skips SQLite and session-cache lookups for providers, intervention checks, operations, and metrics. Identical nodes inside that single evaluation still share work, and validated results still commit when saved.

## Identify a dataset with interventions

An [intervention set](../../use/spatial-inputs/#prepare-changes-for-a-catalog) supplies temporary record additions or removals for one run without modifying the underlying database. Applying those changes to the base provider produces an **effective dataset**.

Lyra derives intervention identity from the base provider scope plus the validated addition records and removal IDs. Renaming the intervention set or reordering its actions produces the same cache key against the same baseline, while execution reports preserve the set ID and revision you submitted.

For direct exact-ID selections on a versioned provider, unaffected base records keep the base provider scope and reuse baseline computations. Each added record carries its own content hash, so two scenarios adding the exact same street (identical ID, geometry, and attributes) reuse that street’s computation even when other edits differ. By contrast, a selector-backed location operation hashes the entire effective catalog scope before querying, because any added or removed candidate can change predicate matches.

## Share memory and disk spills within a session

An `EvaluationSession` keeps initialized resources open and shares validated provider records, operation mappings, and metric values across `session.evaluate()` calls using an in-memory cache called `SessionMemo`. Both `LocalRunner` (`session_cache_bytes`) and deployed workers (`worker.session_cache_bytes`) default to 256&nbsp;MB per session.

When cached values exceed `session_cache_bytes`, `SessionMemo` spills evicted entries needed by active evaluations to temporary disk files. It verifies each file’s SHA-256 digest on reload and deletes the spill directory when the session closes. Setting `session_cache_bytes=0` spills immediately to disk instead of holding entries in memory.

## Commit evaluations atomically

`LocalRunner.run()`, `session.publish()`, and server worker jobs evaluate graphs transiently in memory (and session spill files) without writing partial state to SQLite. After the full evaluation passes validation, Lyra commits all new provider records, operation mappings, metric tables, input bindings, descriptions, and the report in one SQLite transaction.

If any metric function fails or the SQLite transaction fails, nothing from that evaluation is written to SQLite; results from earlier runs stay intact. Inside an open `EvaluationSession`, you can retry `session.publish(result)` after a transient storage error. Only `runner.run_development()` writes outputs directly during execution.

When two concurrent processes compute the same identity at once, each caller receives the validated DataFrames its own run computed. The first transaction to commit owns the saved rows in SQLite for future cache hits.

Local runs write to `.lyra/results.sqlite3` by default (override with `result_store_path`), and server deployments share one SQLite file configured in [Configure Lyra, resources, and storage](../../operate/configuration/#store-computation-results). Every run receives a fresh `job_id` even on an empty result or full cache hit, and saved jobs remain readable by ID across code and revision updates.

## Keep cached results current

Lyra keys cached values strictly by your declared revisions and resolved inputs; it never inspects Python bytecode, file timestamps, or package versions to detect changes. Use this table to decide which revision to bump whenever plugin behavior or data changes:

| What changed | What to bump |
| --- | --- |
| Metric logic, schemas, helpers, operation selector or mapper, or provider query and transform logic | `code_revision` (or rename the node ID) on the changed metric, operation, or provider |
| External source data, bundled fixtures, or collection membership | `Origin.revision` on the affected provider or metric (or use `revision=None` for unversioned live data to disable cross-evaluation reuse) |

Leaving a revision unchanged after a behavior or data change returns stale results silently. Suppose you change `city_street_maintenance` to flag streets at or below `condition_threshold` (`<=` instead of `<`), or change `street-1`’s length from 100&nbsp;m to 120&nbsp;m, without bumping `code_revision` or `Origin.revision`. On the next run for `street-1` at threshold 50, Lyra computes the identical key, hits SQLite, skips your updated function, and returns the old 100&nbsp;m workload.

Omitting `code_revision` is identical to passing `code_revision=None`, and nonblank string tokens compare verbatim (`"2"` and `"02"` are distinct). Recreate local runners and restart API and worker processes after updating plugin definitions so every process sharing a SQLite store honors the same identities. Read [Define location providers](../../plugins/location-providers/#define-revision-coverage) for provider revision rules.

## Distinguish discovery from computation identity

Editing a metric’s human-readable description changes what clients see during catalog discovery without invalidating cached computations or breaking queued jobs:

| Identity | Purpose |
| --- | --- |
| Discovery fingerprint | Tracks public catalog metadata, including descriptions |
| Computation identity | Determines cache reuse and worker plan compatibility |

Changing a selected canonical route or a node’s `code_revision` does change the computation identity. If a worker’s catalog produces a different plan than the [accepted plan](../lifecycle/#submission-captures-the-request) recorded by the API, the worker fails the job with `bound_plan` before opening resources.
