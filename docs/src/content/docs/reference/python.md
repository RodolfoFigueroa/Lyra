---
title: Python API overview
description: Find public Python entry points for plugin authoring, local execution, server clients, configuration, and helpers.
contentType: Landing
sidebar: { label: "Python API overview" }
---

Use this index to locate the public Python objects referenced across Lyra’s guides. Each link opens the scoped generated API page with exact signatures, types, and docstrings; browse all public modules from the [module index](../../api/lyra/).

## Plugin authoring

Use `lyra.sdk` and `lyra.contracts` to declare metrics, location operations, providers, outputs, and resources:

| Task | Public objects | Generated reference |
| --- | --- | --- |
| Declare metrics, operations, and plugins | `metric`, `location_operation`, `PluginDefinition` | [Plugin contracts](../../api/lyra/sdk/plugin/) |
| Define parameter models | `MetricParameters` | [Parameters](../../api/lyra/sdk/parameters/) |
| Access per-node logger, scratch dir, and progress | `RunContext` | [Runtime context](../../api/lyra/sdk/context/) |
| Bind table and location dependencies | `Dependency`, `LocationDependency`, `Input` | [Dependencies](../../api/lyra/sdk/dependencies/) and [`Input` in SDK](../../api/lyra/sdk/#lyra.sdk.Input) |
| Define custom providers and external origins | `LocationProvider`, `Origin` | [Locations](../../api/lyra/sdk/locations/) and [Origins](../../api/lyra/contracts/origins/) |
| Read managed Parquet and PostGIS datasets | `ParquetLocationProvider`, `PostGISLocationProvider` | [Parquet provider](../../api/lyra/sdk/parquet/) and [PostGIS provider](../../api/lyra/sdk/postgis/) |
| Share PostgreSQL or custom input/output (I/O) resources | `PostgresIO`, `BaseIO`, `Resource` | [PostgreSQL resource](../../api/lyra/sdk/postgres/) and [Resources](../../api/lyra/sdk/resources/) |
| Declare resource settings and secret references | `IOConfig`, `ResourceConfig`, `SecretReference` | [Resource contracts](../../api/lyra/contracts/resources/) |
| Work with resolved spatial inputs | `geopandas.GeoDataFrame` | [Native tables and GeoParquet exports](../location-artifacts/#native-location-tables) |

## Local execution, sessions, and results

Use `lyra.runtime`, `lyra.data`, and `lyra.contracts` to run plugins in-process, manage evaluation sessions, reopen SQLite stores, and handle execution or lookup errors:

| Task | Public objects | Generated reference |
| --- | --- | --- |
| Prepare resolved inputs and validate outputs in tests | `BoundPlugin` | [Runtime invocation](../../api/lyra/runtime/invocation/) |
| Run plugins locally and manage multi-evaluation sessions | `LocalRunner`, `EvaluationSession` | [Local execution](../../api/lyra/runtime/local/) |
| Read single-metric and named-target run or evaluation values | `RunResult`, `RunMetadata`, `EvaluationResult`, `NamedEvaluationResult`, `NamedRunResult` | [Runtime results](../../api/lyra/runtime/results/) |
| Reopen saved SQLite stores read-only | `ResultStore` (`describe()` with alias `describe_result()`, `describe_job()`, `read_*()`) | [Read-only result store](../../api/lyra/runtime/result_store/) |
| Inspect saved single-metric and named-job metadata | `ResultDescription`, `NamedJobDescription` | [Result contracts](../../api/lyra/contracts/results/) |
| Inspect saved single-metric and named execution reports | `ExecutionReport`, `NamedExecutionReport`, `ReportNode`, `OperationReport`, `DataBinding`, `ParameterBinding` | [Report contracts](../../api/lyra/contracts/reports/) |
| Handle graph execution and parallel branch failures | `GraphExecutionError` (`.entries`, `.target_paths`) | [Graph errors](../../api/lyra/runtime/graph_errors/) |
| Handle commit and result-lookup failures | `ExecutionPersistenceError`, `ResultAccessError`, `ResultNotFoundError`, `TargetSelectionError`, `ResultIntegrityError`, `LocationInputUnavailableError`, `ReportNotFoundError`, `ReportIntegrityError` | [Contract errors](../../api/lyra/contracts/errors/) |
| Add or remove provider records for one run | `Intervention` | [Interventions](../../api/lyra/data/interventions/) |

## Server clients, jobs, and configuration

Use `lyra.api` and `lyra.contracts` to submit remote jobs, administer deployments, and validate server or session configuration:

| Task | Public objects | Generated reference |
| --- | --- | --- |
| Submit jobs and fetch results synchronously | `LyraClient`, `JobHandle`, `HealthResource`, `CatalogResource`, `JobsResource`, `ResultsResource` (`tables()` with alias `client.result_tables()`), `ReportsResource` | [Synchronous client](../../api/lyra/api/client/sync/) |
| Submit jobs and fetch results asynchronously | `AsyncLyraClient`, `AsyncJobHandle`, `AsyncHealthResource`, `AsyncCatalogResource`, `AsyncJobsResource`, `AsyncResultsResource`, `AsyncReportsResource` | [Asynchronous client](../../api/lyra/api/client/async_/) |
| Monitor and administer a server from Python | `LyraAdminClient`, `AdminJobsResource`, `AdminPluginsResource`, `AdminCatalogResource`, `AdminWorkersResource`, `AdminQueueResource` (and `Async*` equivalents) | [Synchronous client](../../api/lyra/api/client/sync/) and [Asynchronous client](../../api/lyra/api/client/async_/) |
| Configure submission options and named targets | `RunOptions`, `JobTargets`, `MetricOptions`, `ScenarioOptions` | [Client options](../../api/lyra/api/options/) |
| Handle client transport and job errors | `MetricRunError`, `JobNotReadyError`, `DownloadError`, `ServiceUnavailableError` | [Client exceptions](../../api/lyra/api/exceptions/) |
| Inspect job submission and terminal result models | `JobCreateRequest`, `NamedJobCreateRequest`, `NamedJobResult` | [Job contracts](../../api/lyra/contracts/jobs/) |
| Validate server, worker, and session configuration | `LyraConfig`, `WorkerConfig`, `SessionConfig` | [Configuration contracts](../../api/lyra/contracts/config/) |

## Calculation helpers

Use `lyra.utils` for reusable date-range and Google Earth Engine helpers:

| Task | Public modules and functions | Generated reference |
| --- | --- | --- |
| Build date and seasonal ranges | `lyra.utils.date` (`get_date_range`, `get_season_date_range`) | [Date utilities](../../api/lyra/utils/date/) |
| Convert GeoDataFrames and reduce Earth Engine images | `lyra.utils.ee` (`compute_gdf`, `convert_gdf_to_ee`, `convert_polygon_to_ee`, `reduce_ee_image_over_gdf`) | [Earth Engine utilities](../../api/lyra/utils/ee/) |

When writing a plugin, also review [Parameter and handler rules](../parameters/) and [Output column units](../units/).
