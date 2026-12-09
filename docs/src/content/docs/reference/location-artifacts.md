---
title: Native tables and GeoParquet exports
description: Look up GeoDataFrame location-table conventions, standalone Parquet readers, and metadata embedded in Lyra GeoParquet exports.
contentType: Reference
sidebar: { label: "Native tables and GeoParquet exports" }
---

Read standalone Parquet and GeoParquet files with pandas and GeoPandas. Managed GeoParquet exports created by Lyra also embed the originating `job_id` and table description in `frame.attrs["lyra"]` so you can trace any exported file back to its saved execution report.

## Native location tables

Location providers and metric functions pass `geopandas.GeoDataFrame` instances. Direct provider records contain `location_id` and `geometry`, and operation-derived correspondence inputs also include `source_location_id`. Read columns, geometry, and CRS directly from the `GeoDataFrame`.

Declare location inputs with `LocationDependency`. Each handler receives detached working frames while provider scopes and original selections stay in execution metadata. On local runs, read output tables from `result.tables[name]` and their descriptions from `result.metadata.outputs[name]`.

## Standalone file readers

Read nonspatial Parquet tables with pandas and spatial GeoParquet tables with GeoPandas:

```python
import geopandas as gpd
import pandas as pd

rows = pd.read_parquet("rows.parquet")
places = gpd.read_parquet("places.parquet")
```

For saved Lyra jobs, use [Read, download, and export results](../../use/results/), which returns DataFrames and GeoDataFrames alongside separate descriptions and reports.

## GeoParquet export metadata

When you open a [managed GeoParquet export](../../use/results/#export-spatial-tables-to-geoparquet) with GeoPandas, `frame.attrs["lyra"]` contains a JSON-compatible dictionary describing the exported table:

| Field | Meaning |
| --- | --- |
| `kind` | `"metric_output"` or `"location_input"` |
| `job_id` | Originating saved job ID |
| `output_name` or `input_name` | Selected table name, matching `kind` |
| `description` | Complete table description serialized with `model_dump(mode="json")`, including `null` fields |

### Selected descriptions

`description` records the table’s logical schema and applicable [provider scopes](#record-and-execution-identity):

| Selection | Description fields and scope roles |
| --- | --- |
| Metric output | `scope`, `table_schema`, and `owner_scope` (`None` for unpartitioned outputs) |
| Direct provider input | `kind="provider"`, `table_schema`, `provider_scope`, `source_scope=None`, and `availability="available"` |
| Correspondence input | `kind="correspondence"`, `table_schema`, `provider_scope`, `source_scope`, and `availability="available"` |

For correspondence inputs, `source_scope` identifies the immediate source provider and `provider_scope` identifies the target provider of the final operation, even across chained operations.

### Record and execution identity

Each provider scope preserves the dataset identity from the saved execution:

- Provider ID and `code_revision`
- Deduplicated `Origin` IDs and revisions (`revision=None` marks an unversioned external source)
- Provider and origin descriptions

A provider scope and `location_id` together identify one provider record. When a run applied interventions, read `base` for the baseline provider scope and `intervention` for the catalog, set ID, and revision; in a correspondence export, inspect `source_scope` and `provider_scope` independently because each side can reflect a different [effective dataset](../../concepts/caching-and-revisions/#identify-a-dataset-with-interventions) (dataset after interventions).

Structural columns identify rows within each table kind:

| Table kind | Structural columns |
| --- | --- |
| Direct provider input | `location_id` |
| Location-scoped metric output | `location_id` and `row_key`, unique within `owner_scope` and output name |
| Correspondence input | Immediate `source_location_id` and target `location_id` |
| Unpartitioned metric output | Declared columns only |

In a correspondence table, attributes and geometry belong to the target record, so a shared target can appear under multiple sources. The exported `job_id` always identifies the run that produced the export, including runs that reused cached computations.

### Preserved schema and store references

Managed GeoParquet exports write declared columns with `index=False`, keeping `geometry` as the active geometry column and recording CRS in both standard GeoParquet metadata and `description["table_schema"]`. `table_schema` preserves column types, nullability, descriptions, units, geometry name, and CRS, including for empty tables.

Pass `frame.attrs["lyra"]["job_id"]` back to the originating `ResultStore` or deployment (`client.results.describe()` and `client.reports.get()`) whenever you need the full execution report or companion outputs.
