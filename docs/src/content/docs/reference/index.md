---
title: Find a contract
description: Look up exact Python, HTTP, configuration, command-line, and MCP interfaces.
contentType: Landing
sidebar: { label: "Find a contract" }
---

Use these reference pages to look up exact Lyra interfaces, rules, and wire schemas. For a guided first run, start with [Run your first metric locally](../start/local/) or [Run your first server job](../quickstart/).

## Choose a reference

Select the contract or surface you need to inspect:

| Reference | What it covers |
| --- | --- |
| [Python API overview](./python/) | Public Python modules, entry points, types, and docstrings |
| [HTTP API](./generated/http/) | Routes, authentication schemes, responses, and the OpenAPI download |
| [Configuration](./generated/configuration/) | `lyra.toml` fields, environment variables, defaults, and constraints |
| [Command line](./generated/cli/) | Full help for `lyra-plugin`, `lyra-admin`, and the server launchers |
| [Model Context Protocol (MCP) tools](./generated/mcp/) | Tool inputs, output union variants, annotations, and schema downloads |
| [Parameter and handler rules](./parameters/) | Supported parameter types, model settings, handler signatures, and naming rules |
| [Target selection rules](./target-selection/) | Ibis filter restrictions, selector/mapper signatures, and correspondence rules |
| [Output column units](./units/) | Pint unit declarations, JSON serialization, and `None` vs. `"dimensionless"` |
| [Native tables and GeoParquet exports](./location-artifacts/) | GeoDataFrame location tables, standalone readers, and GeoParquet export metadata |
| [MCP payload examples](./mcp-payloads/) | Canonical end-to-end MCP tool requests, responses, and errors |

Across the Python package, `lyra.sdk` defines plugin authoring interfaces, `lyra.runtime` executes plugins locally and reads SQLite stores, `lyra.api` provides synchronous and asynchronous server clients, and `lyra.utils` supplies date and Earth Engine helpers.

## Download machine-readable contracts

Fetch these versioned exports when tools or code generators consume Lyra schemas directly:

- [OpenAPI](../openapi.json): complete HTTP API contract
- [Configuration schema](../config.schema.json): JSON Schema for `lyra.toml`
- [MCP contracts](../mcp-tools.json): advertised MCP tool schemas and annotations
- [Documentation index](../llms.txt) and [complete guide text](../llms-full.txt): portable Markdown exports of this site
- [Python API text](../api/lyra/llms.txt), [symbol index](../api/lyra/symbols.json), and [object inventory](../api/lyra/objects.inv): machine-readable Python API indexes

Every generated Python API page also offers a Markdown download at the same documentation version.

## Where generated content comes from

HTTP, configuration, CLI, and MCP reference pages build directly from their source Pydantic models, FastAPI routes, and argparse definitions. Python API pages build from public module signatures, types, docstrings, and model fields.

Update the owning source contract to change generated reference output. Contributor setup and documentation build steps live in [Set up and verify changes](../contribute/development/) and [Write and validate documentation](../contribute/documentation/).
