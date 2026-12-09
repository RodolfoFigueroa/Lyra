---
title: Install Lyra for Python
description: Set up the city example or install Lyra extras in an existing Python project.
contentType: How-to
sidebar: { label: "Install Lyra for Python" }
---

Install the bundled city example to try Lyra immediately, or add specific extras to an existing Python project. Both paths require Python 3.11 or later, [uv](https://docs.astral.sh/uv/getting-started/installation/), and a Lyra repository checkout.

## Prepare the city example environment

Install the city example and its locked dependencies from the root of your Lyra checkout:

```sh
cd examples/city-plugin
uv sync
```

This command installs `lyra[sdk]` to define the city plugin and `lyra[runtime]` to execute it locally. Follow [Run your first metric locally](../local/) to execute a metric against the bundled street data.

If you’re contributing to Lyra itself, follow [Set up and verify changes](../../contribute/development/).

## Add Lyra to an existing project

Choose the Lyra extras that match your task and pass each one to `uv add` with `--extra`. Extras select optional dependency groups so you only install what your project uses:

| Extra | What it installs and enables |
| --- | --- |
| `lyra` | Core contract models, Pint unit validation, and date helpers |
| `lyra[client]` | HTTP client (`httpx`) to submit server jobs, download JSON results, and run `lyra-admin` |
| `lyra[client,tables]` | Client plus pandas, GeoPandas, and PyArrow to load downloaded Arrow tables as DataFrames |
| `lyra[client,data]` | Everything in `lyra[client,tables]` plus `pyogrio` for GeoParquet and geospatial file exports |
| `lyra[sdk]` | Everything in `lyra[data]` plus Pandera and Ibis to author and inspect plugins with `lyra-plugin` |
| `lyra[runtime]` | Everything in `lyra[sdk]` plus DuckDB, SQLAlchemy, and Psycopg to run plugins locally and cache results in SQLite |
| `lyra[server]` | Everything in `lyra[runtime]` plus FastAPI, Uvicorn, Redis Queue (RQ), and Model Context Protocol (MCP) server support |
| `lyra[earth-engine]` | Everything in `lyra[data]` plus the Earth Engine API to summarize imagery inside polygons |

Run these commands from your project directory. Replace `/your_lyra_checkout_here` with the absolute path to your Lyra checkout, keep the checkout at that path, and commit the updated `pyproject.toml` and `uv.lock`.

### Write and test a plugin

Add the SDK as a runtime dependency of your plugin package, alongside any other libraries your calculations import directly:

```sh
uv add --extra sdk /your_lyra_checkout_here
```

Add the local runtime as a development dependency so your test suite can execute your plugin in-process:

```sh
uv add --dev --extra runtime /your_lyra_checkout_here
```

### Connect to a server

Add the client extra to submit jobs, poll status, download JSON results, or run `lyra-admin`:

```sh
uv add --extra client /your_lyra_checkout_here
```

Add `tables` alongside `client` when you want pandas or GeoPandas DataFrames from `client.results.tables()`:

```sh
uv add --extra client --extra tables /your_lyra_checkout_here
```

Swap `--extra tables` for `--extra data` if you also export spatial results to GeoParquet or other geospatial file formats.

## Choose your next task

Follow [Run your first metric locally](../local/) to run a calculation in Python, or [Use the Python client](../../use/python-client/) to connect to a running server. To deploy a shared server, check the prerequisites in [Deploy Lyra](../../operate/deployment/#before-you-start).
