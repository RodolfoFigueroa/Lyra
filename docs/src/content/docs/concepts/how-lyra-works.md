---
title: How Lyra works
description: Understand metrics, location providers, dependency graphs, and how Lyra runs calculations locally or on a server.
contentType: Conceptual
sidebar: { label: "How Lyra works" }
---

Lyra turns Python calculations into typed metrics that you package in plugins and run through one shared runtime. You can execute those plugins directly in your Python process or serve them behind an API with background workers. Both modes load the same Python definitions, validate every input and output, and save completed results in SQLite.

## Follow the city running example

The conceptual guides refer to the bundled `lyra-city-example` plugin so concrete names stay consistent across pages. You don’t need to finish the tutorial first; this map summarizes the example’s four pieces:

- **`city_streets` and `city_blocks`**: location providers that resolve street and city-block records with geometries and attributes
- **`city_street_lengths` and `city_street_maintenance`**: metrics that measure street lengths and calculate how many meters of road need repair below a `condition_threshold`
- **`city_streets_for_blocks`**: a canonical location operation that maps each block ID to its member street IDs
- **`city_block_maintenance`**: a metric that uses `city_street_maintenance` and explicit allocation weights to summarize workload per block

## A metric declares a calculation

A metric pairs a Python metric function with explicit contracts for its inputs, parameters, and output tables. For example, `city_street_lengths` accepts selected streets and returns a table declaring each column’s type, unit, and row meaning.

A Pydantic parameter model defines scalar and structured parameters, such as `condition_threshold`. Spatial annotations declare which location providers supply the metric’s GeoDataFrame inputs. Your metric function owns the domain logic, geometry transforms, and calculations.

## Metrics supply tables to other metrics

Metrics form a directed dependency graph when one metric consumes another metric’s named output table. During execution, Lyra runs upstream producers first and passes their validated DataFrames to the downstream metric function’s local arguments.

Public metrics accept direct requests from callers. Private metrics (`private=True`) stay hidden from public discovery while supplying shared intermediate tables to other metrics. You can still execute a private metric directly during local development with `runner.run_development()`.

## Providers resolve IDs and operations derive locations

A [location provider](../../plugins/location-providers/) resolves record IDs from one dataset into a validated GeoDataFrame. Callers select regions by provider ID and record IDs, such as `{"provider": "city_streets", "ids": ["street-1"]}`.

A [location operation](../../plugins/location-operations/) maps source IDs to records in a fixed target provider, producing a correspondence (a source-to-target ID mapping). For example, `city_streets_for_blocks` maps block IDs to their street IDs so Lyra resolves the matching streets from `city_streets`. Marking an operation `canonical=True` lets a metric accept an alternate source provider automatically, converting block selections into the street records `city_street_maintenance` expects.

If a calculation needs derived geometries such as buffers, expose those records through a provider before an operation selects them. Read [Derive and route locations](../../plugins/location-operations/) for implementation examples.

## Plugins register Python definitions

A plugin is an installable Python package whose synchronous, parameterless factory returns a `PluginDefinition`. The definition registers its metrics, location operations, location providers, and other resources.

Each package exposes that factory as the `plugin` entry point in the `lyra.plugins` group. You enable installed distributions in `lyra.toml` for a server or pass their names to `LocalRunner(plugins=[...])` locally. Keep imports and factory registration free of external I/O so startup never contacts external services; Lyra opens resources only when a run needs them.

## Names identify different things

Distributions, nodes, outputs, local arguments, and columns each occupy a separate namespace. Keeping those roles distinct helps you wire dependencies and read results:

| Name | Example | Role |
| --- | --- | --- |
| Distribution | `lyra-city-example` | Installed Python package |
| Node | `city_street_maintenance` | Registered metric, location operation, or provider |
| Output | `maintenance` | Named DataFrame or GeoDataFrame returned by a metric |
| Dependency input | `lengths` | Local parameter receiving an upstream table |
| Column | `maintenance_length_m` | Named column inside an output table |

Node names must be unique across all enabled plugins. Output names are local to their producing metric, while dependency argument names and column names apply only within one metric or table.

## Run locally or on a server

Local execution and server execution share the same catalog compiler, request validator, dependency executor, and SQLite result store. Choose local runs for notebooks, scripts, and plugin tests, or deploy a server when remote HTTP or Model Context Protocol (MCP) clients submit background jobs through Valkey and Redis Queue (RQ).

```mermaid
flowchart LR
  subgraph Local["Local execution"]
    LP["Your Python code"] --> LR["LocalRunner"]
    LR --> LSQL[("SQLite store")]
  end
  subgraph Server["Server execution"]
    C["Python, HTTP, or MCP client"] --> API["Lyra API"]
    API --> Q["Valkey and RQ queue"]
    Q --> W["Worker process"]
    W --> SSQL[("Shared SQLite store")]
    SSQL --> API
  end
```

In local mode, `LocalRunner` runs the dependency graph inside your Python process and returns DataFrames directly in a `RunResult`. It commits validated outputs and the execution report to your local SQLite store (`.lyra/results.sqlite3` by default).

### Server architecture

In server mode, the HTTP API and MCP server validate requests, resolve defaults, and enqueue background jobs in Valkey using RQ. Workers read from that queue, execute the full dependency graph, and commit outputs, descriptions, reports, and terminal job status to one shared SQLite store.

Completed jobs and results stay saved durably in SQLite and remain readable by job ID even if Valkey restarts. Only active RQ queue records and administrator tracebacks expire after `jobs.rq_retention_seconds`. For deployment details, read [Deploy Lyra](../../operate/deployment/).

## Load the catalog and execute a run

Both the API and workers import every enabled plugin at startup; an import failure stops startup before serving traffic. During catalog compilation, Lyra checks node names, dependencies, location contracts, and [canonical routes](../graphs/#convert-accepted-public-selections).

When you submit a metric or named targets, Lyra validates your selections and prepares resolved parameters (values after validation and defaults). It also captures requested [interventions](../../use/spatial-inputs/#prepare-changes-for-a-catalog) (temporary record additions or removals for one run). On a server, the API records that accepted computation plan on the queued job. Before opening resources, the worker re-prepares the request against its own catalog and fails with `bound_plan` if the two plans disagree.

During execution, one runner or worker resolves selected IDs, follows canonical routes, and runs dependencies in topological order. Dependencies run sequentially by default (`max_parallel_metrics = 1`), and independent ready metric functions can run concurrently in a thread pool when `max_parallel_metrics > 1`. Each metric function receives its resolved GeoDataFrames, upstream DataFrames, parameter model, runtime context, and declared resources.

## Isolate mutations across handlers and callers

Lyra protects shared execution state by passing detached copies of mutable data to every metric function and caller. Each metric function gets independent DataFrames and parameter models. Mutating a frame or nested field in place never alters another consumer or cache entry.

Return values follow the same rule. `RunResult`, `ResultStore`, client table readers, and `runner.inspect()` all return detached copies so edits in caller code never alter saved results in SQLite.

## Know each component’s responsibility

Use this map to locate which Lyra package or external service owns each capability:

| Component | Responsibility |
| --- | --- |
| `lyra.sdk` | Plugin definitions, decorators, resource base classes, and `lyra-plugin` |
| `lyra.contracts` | Shared schemas, request models, reports, errors, and configuration models |
| `lyra.data` | DataFrame and GeoDataFrame adapters, Arrow serialization, interventions, and GeoParquet exports |
| `lyra.runtime.planning` | Catalog compilation, canonical route selection, resolved parameters, and computation keys |
| `lyra.runtime` | Graph execution, session caches, resource lifecycles, and SQLite result storage |
| `lyra.api` | Synchronous and asynchronous Python clients and the `lyra-admin` CLI |
| `lyra.server` | FastAPI routes, authentication, MCP adapter, RQ queue integration, and worker runtime |
| `lyra.utils` | Date helpers, plus Earth Engine helpers with the `earth-engine` extra |
| SQLite | Durable cache, terminal job history, schemas, descriptions, and execution reports |
| Valkey and RQ | Server job dispatch, active job state, worker heartbeats, and temporary failure tracebacks |
| PostGIS | Optional plugin-owned spatial database queried by providers or resources |

## Understand access and trust boundaries

Public HTTP routes expose health checks, metric schemas, and the location-selection schema. Job submission, result downloads, and MCP tools require an agent key, while administrative routes require a separate administrator key.

Plugin code runs as trusted Python inside API and worker processes with the permissions of those processes. Metric contracts validate inputs and outputs; they don’t sandbox filesystem or network access, so operators control installed packages, secrets, mounts, and network policies. Every run opens its declared resources inside one [resource scope](../../plugins/resources/#manage-resource-clients-and-credentials) and closes them when the run or session finishes, including after errors.

The [discovery fingerprint](../caching-and-revisions/#distinguish-discovery-from-computation-identity) tracks public catalog metadata, and administrators can inspect enabled plugins with `lyra-admin catalog show`. Continue to [Dependency graphs and location routing](../graphs/) to see how Lyra schedules nodes and routes location selections.
