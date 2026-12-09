---
title: Build a city plugin
description: Build and test a street maintenance plugin using bundled city data.
contentType: Landing
sidebar: { label: "Build a city plugin" }
---

Turn existing Python road calculations into a complete Lyra plugin across seven hands-on chapters. You’ll measure street lengths, flag roads in poor condition, route block selections to member streets, divide workload across blocks, and package the finished plugin. Everything runs offline with bundled city data, so you need no database, credentials, or server.

## Prepare the example project

Set up the standalone city example once before starting Chapter 1. You need Python 3.11 or later, uv, and a Lyra checkout. From the repository root, install the example environment:

```sh
cd examples/city-plugin
uv sync
```

The project supplies the bundled street dataset, plain pandas and GeoPandas calculations, output schemas, and reference checkpoints. Its Python definitions describe every accepted input and validated output table.

The project depends on `lyra[sdk]` to define the plugin and `lyra[runtime]` to run it locally, both pointing to your checkout. If you copy `examples/city-plugin` elsewhere, replace `/your_lyra_checkout_here` with your checkout’s absolute path and run this command from the new directory:

```sh
uv add --extra sdk /your_lyra_checkout_here
```

## Understand the city data

The bundled city contains three streets and three blocks in EPSG:32614, along with synthetic condition scores and block-allocation weights:

| Street | Length | Condition score | Membership |
| --- | --- | --- | --- |
| `street-1` | 100&nbsp;m | 20 | Entirely allocated to `block-1` |
| `street-2` | 200&nbsp;m | 80 | Half allocated to each of `block-1` and `block-2` |
| `street-3` | 300&nbsp;m | 40 | Entirely allocated to `block-2` |

Higher scores indicate better condition on this synthetic 0 to 100 scale. A street needs maintenance when its score falls strictly below the chosen threshold (default 50), contributing its full length to maintenance workload.

`block-empty` contains no streets and reports zero workload. The shared `street-2` lets you verify split allocations across blocks, while `block-empty` confirms that blocks without streets still appear in the summary.

## Follow the chapters

You build your plugin progressively in three files from the example directory: `city_example/tutorial.py` holds your metric functions, location operation, and `create_plugin()` factory; `run_tutorial.py` runs each chapter’s request; and `tests/test_tutorial.py` accumulates your pytest checks. Chapter 7 exports `create_plugin()` from the package entry point.

Run your scripts from `examples/city-plugin/` as you progress through the seven chapters:

| Chapter | Build | Run |
| --- | --- | --- |
| [1. Register and run a metric](./first-metric/) | Street lengths returned in a validated table | `uv run python run_tutorial.py` |
| [2. Select streets by ID](./select-streets/) | Street lengths loaded through a location provider | `uv run python run_tutorial.py` |
| [3. Add parameters and describe results](./parameters/) | A configurable street maintenance metric | `uv run python run_tutorial.py` |
| [4. Reuse metric outputs](./dependencies/) | Separate length and condition producers feeding maintenance | `uv run python run_tutorial.py` |
| [5. Accept block selections](./canonical/) | Canonical routing that turns block IDs into street results | `uv run python run_tutorial.py` |
| [6. Calculate workload by block](./blocks/) | Weighted block summaries from shared street results | `uv run python run_tutorial.py` |
| [7. Test and package the plugin](./test-and-package/) | Report and failure tests plus package export and inspection | `uv run pytest && uv run lyra-plugin describe city_street_maintenance` |

To compare your output against the supplied reference implementation, replace `chapter_number` with a number from 1 to 7 in `uv run python -m city_example chapter_number`. Chapter 3’s script demonstrates threshold 40, while checkpoint 3 uses the default threshold 50.

## Choose an independent guide

Use these guides when you’re ready to adapt a pattern to your own project:

- **[Build plugins](../)**: focused How-to guides for metrics, outputs, providers, operations, resources, testing, and packaging
- **[Run plugins locally](../../use/local-execution/)**: execute installed plugins, pass interventions, and manage sessions
- **[Deploy Lyra](../../operate/deployment/)**: package and run plugins on a shared server
