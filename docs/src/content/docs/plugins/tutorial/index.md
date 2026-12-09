---
title: Build a city plugin
description: Build, cache, and test a street maintenance plugin using GeoParquet city data and Ibis spatial selection.
contentType: Landing
sidebar: { label: "Build a city plugin" }
---

Build a Lyra plugin that measures street lengths and reports maintenance workload by block. Along the way, you’ll see how Lyra reuses results and handles a proposed street. You’ll run the eight chapters locally with bundled data.

## Prepare the example project

Set up the standalone city example once before starting Chapter 1. You need Python 3.11 or later, uv, and a Lyra checkout. From the repository root, install the example environment and DuckDB’s `spatial` extension:

```sh
cd examples/city-plugin
uv sync
uv run python -c "import duckdb; duckdb.sql('INSTALL spatial')"
```

DuckDB caches the `spatial` extension locally after that one-time install so later runs and tests execute without network access. The project supplies bundled GeoParquet fixtures, plain pandas and GeoPandas calculations, Pandera output schemas, and reference checkpoints.

The project depends on `lyra[sdk]` to define the plugin and `lyra[runtime]` to run it locally, both pointing to your checkout. If you copy `examples/city-plugin` elsewhere, replace `your_lyra_checkout_here` with your checkout’s absolute path and run this command from the new directory:

```sh
uv add --extra sdk /your_lyra_checkout_here
```

## Understand the city data

The bundled GeoParquet fixtures (`city_example/data/streets.parquet` and `city_example/data/blocks.parquet`) contain three streets and three rectangular blocks in `EPSG:32614`:

| Street | Length | Condition score | Geometry |
| --- | --- | --- | --- |
| `street-1` | 100&nbsp;m | 20 | Inside `block-1` |
| `street-2` | 200&nbsp;m | 80 | Crosses `block-1` (100&nbsp;m) and `block-2` (100&nbsp;m) |
| `street-3` | 300&nbsp;m | 40 | Inside `block-2` |

Higher scores indicate better condition on this synthetic 0 to 100 scale. A street needs maintenance when its score falls strictly below the chosen threshold (default 50), contributing its full length to maintenance workload.

`block-empty` intersects no streets and reports zero workload. Because `street-2` crosses the boundary between `block-1` and `block-2`, geometric intersection splits its length evenly across both blocks regardless of which other blocks appear in a request.

## Follow the chapters

Build your plugin in `city_example/tutorial.py` under `examples/city-plugin/`. Use `run_tutorial.py` to try each chapter’s request. Chapter 8 adds tests and exports your factory from the package entry point.

For Chapters 1–7, run this command from `examples/city-plugin/`:

```sh
uv run python run_tutorial.py
```

Chapter 8 gives you the commands to test and inspect the finished plugin.

| Chapter | What you’ll build |
| --- | --- |
| [1. Register and run a metric](./first-metric/) | Street lengths returned in a validated table |
| [2. Select streets by ID](./select-streets/) | Managed GeoParquet provider, explicit config, and location ownership |
| [3. Add parameters and describe results](./parameters/) | A configurable street maintenance metric |
| [4. Reuse metric outputs](./dependencies/) | Separate length and condition producers feeding maintenance |
| [5. Select streets spatially with Ibis](./canonical/) | Canonical spatial routing from blocks to intersecting streets |
| [6. Calculate workload by block](./blocks/) | Geometric overlap shares and per-block workload summaries |
| [7. Cache results per location](./caching/) | Overlapping cache reuse reports and spatial interventions |
| [8. Test and package the plugin](./test-and-package/) | Pytest checks, package export, inspection, and handoff |

To compare your output against the supplied reference implementation, replace `chapter_number` with a number from 1 to 8 in `uv run python -m city_example chapter_number`. Chapter 3’s script demonstrates threshold 40, while checkpoint 3 uses the default threshold 50.

## Choose an independent guide

Use these guides when you’re ready to adapt a pattern to your own project:

- **[Build plugins](../)**: focused How-to guides for metrics, outputs, providers, operations, resources, testing, and packaging
- **[Run plugins locally](../../use/local-execution/)**: execute installed plugins, pass interventions, and manage sessions
- **[Deploy Lyra](../../operate/deployment/)**: package and run plugins on a shared server
