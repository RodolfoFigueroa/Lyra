---
title: What is Lyra?
description: Run spatial calculations in Python or share them through a job API.
contentType: Landing
sidebar: { label: "What is Lyra?" }
---

Lyra turns a Python calculation into a reusable [metric](./concepts/how-lyra-works/#a-metric-declares-a-calculation) with validated inputs and typed output tables. You package metrics in a plugin, run them locally in Python, or expose them through a server API. Lyra validates requests, runs dependencies in order, and saves results in SQLite.

For example, a city maintenance report finds streets in poor condition and measures how many meters of road need repair. The bundled city plugin accepts street IDs and a condition threshold, then returns a maintenance table. A second metric divides that workload across city blocks.

You write the calculation logic and choose its data sources. Lyra handles input validation, dependency execution, and result storage behind one consistent interface.

## Run metrics locally

Run a metric directly in a Python script or notebook to get pandas or GeoPandas DataFrames in your current process. Local execution works without a server, making it the fastest way to learn Lyra, develop a plugin, or analyze data on your machine.

Follow [Run your first metric locally](./start/local/) to try the bundled city plugin with no database, credentials, or server.

## Share metrics through a server

A Lyra server publishes a catalog of registered metrics for remote callers. Clients discover a metric’s schema, submit a background job, check its status, and download its outputs without holding an HTTP connection open.

You can connect through the Python client, the HTTP API, or an AI assistant using the Model Context Protocol (MCP). Completed jobs, full JSON results, tables, descriptions, and reports stay saved durably in SQLite.

If you already have a server address and an agent key, follow [Run your first server job](./quickstart/).

## Compare local execution and a server

Use these differences to decide where your calculation and its data connections should live:

| Question | Local execution | Server job |
| --- | --- | --- |
| Where does the calculation run? | Your Python process | An operator-managed worker |
| What do you install? | `lyra[runtime]`, your plugin, and its dependencies | `lyra[client]` (`lyra[client,tables]` for DataFrames), or an HTTP or MCP client |
| How do you supply a region? | Select locations by provider ID and record IDs | Select locations by provider ID and record IDs |
| When do you receive the result? | When the Python call returns | After polling confirms the job succeeded |
| What do you receive? | Pandas or GeoPandas DataFrames in a `RunResult` | Full JSON results or pandas and GeoPandas DataFrames |
| Who manages source connections? | Your runner and plugin | The server deployment and plugin |
| How long can you access results? | Final results and reports stay saved in your SQLite store | Terminal status, full JSON results, tables, descriptions, and reports stay saved by job ID in the shared SQLite store |

A metric can require external data in either mode. Running locally doesn’t make remote databases or credentials available automatically, so try the bundled city example before connecting external sources.

## Find your path

Choose the section that matches your task:

| You want to… | Start here |
| --- | --- |
| Run an existing metric locally | [Run plugins locally](./use/local-execution/) |
| Run an existing metric on a server from Python | [Use the Python client](./use/python-client/) |
| Package your own calculation as a plugin | [Build a city plugin](./plugins/tutorial/) |
| Understand metrics, graphs, and caching | [How Lyra works](./concepts/how-lyra-works/) |
| Set up a shared service | [Deploy Lyra](./operate/deployment/) |
| Look up a field, method, or command | [Find a contract](./reference/) |
| Contribute to Lyra | [Set up and verify changes](./contribute/development/) |

## What you bring

To run the tutorials locally, install Python 3.11 or later and [uv](https://docs.astral.sh/uv/getting-started/installation/), then check out the Lyra repository. The city example bundles its own street and block data; your own plugins declare their dependencies, data sources, and credentials.

For operating a shared server deployment, follow [Deploy Lyra](./operate/deployment/) to configure the service, background job queue, and worker data access.
