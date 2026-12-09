# Lyra

Lyra turns Python calculations, including spatial analyses, into reusable metrics. Plugins define calculations, inputs, outputs, and data access. Lyra validates those contracts and lets you run metrics in your own Python process or share them through a server with background jobs.

## Try it locally

You need Python 3.11 or later, uv, and a checkout of this repository. From the repository root, prepare and run a reference checkpoint in the standalone city example:

```bash
cd examples/city-plugin
uv sync
uv run python -m city_example 6
```

Pass any chapter number from `1` through `7` to run its reference checkpoint (`6` prints weighted block summaries, and `7` also writes the execution report to standard error). Then follow [Run your first metric locally](https://rodolfofigueroa.github.io/Lyra/latest/start/local/) using the same bundled city data, with no external services or credentials required. The [capability examples](examples/location-plugin/USAGE.md) cover provider revisions, canonical selection, GeoDataFrame tables, and execution reports.

For your own plugin, declare `lyra[sdk]` as a dependency and use `lyra[runtime]` to run it locally. Choose other extras in [Install Lyra for Python](https://rodolfofigueroa.github.io/Lyra/latest/start/installation/).

## Use a shared server

A Lyra server exposes a metric catalog and background jobs through three interfaces:

- The Python client
- An HTTP API
- Model Context Protocol (MCP) tools

With a server address and an agent key, follow [Run your first server job](https://rodolfofigueroa.github.io/Lyra/latest/quickstart/).

To operate your own server, start with [Deploy Lyra](https://rodolfofigueroa.github.io/Lyra/latest/operate/deployment/). Lyra uses Valkey for its job queue and SQLite for durable job history and cached results. Your plugins determine which external data sources you need, such as PostGIS or Earth Engine.

## Find a guide

The guides below track `main` and may include unreleased changes. For the latest release, open the [released documentation](https://rodolfofigueroa.github.io/Lyra/). Choose a guide for your task:

- [Use the HTTP API](https://rodolfofigueroa.github.io/Lyra/latest/use/rest-api/)
- [Use the Python client](https://rodolfofigueroa.github.io/Lyra/latest/use/python-client/)
- [Connect an AI assistant with MCP](https://rodolfofigueroa.github.io/Lyra/latest/use/mcp/)
- [Build a city plugin](https://rodolfofigueroa.github.io/Lyra/latest/plugins/tutorial/)
- [Monitor and administer a deployment](https://rodolfofigueroa.github.io/Lyra/latest/operate/monitoring/)
- [Find a contract](https://rodolfofigueroa.github.io/Lyra/latest/reference/)
- [Contribute to Lyra](CONTRIBUTING.md)

When a server is running, its live OpenAPI contract is also available at `/openapi.json`, `/docs`, and `/redoc`.
