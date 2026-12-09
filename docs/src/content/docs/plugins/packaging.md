---
title: Package and inspect a plugin
description: Start a plugin package from scratch, wire its entry point, inspect registered definitions, and hand it off for deployment.
contentType: How-to
sidebar: { label: "Package and inspect a plugin" }
---

Package your plugin as a standard Python distribution with a `lyra.plugins` entry point so operators can install it in a deployment image and enable it in `lyra.toml`. Inspect the registered plugin offline with `lyra-plugin describe` and `lyra-plugin diagram` before handing the package off. For a guided walkthrough, start with [Build a city plugin](../tutorial/).

## Start a new plugin from scratch

Create a minimal package layout with your plugin module and tests:

```text
your-plugin/
  pyproject.toml
  your_plugin_package/
    __init__.py
    plugin.py
  tests/
    test_plugin.py
```

Add `pyproject.toml` using TOML, declaring `lyra[sdk]` plus every runtime package your plugin imports directly, `lyra[runtime]` and `pytest` for development, and the `lyra.plugins` entry point:

```toml {1-3,10,13,16-17}
[build-system]
requires = ["hatchling"]
build-backend = "hatchling.build"

[project]
name = "your-plugin-distribution"
version = "1.0.0"
requires-python = ">=3.11"
dependencies = [
    "lyra[sdk]",
]

[dependency-groups]
dev = ["lyra[runtime]", "pytest"]

[project.entry-points."lyra.plugins"]
plugin = "your_plugin_package.plugin:create_plugin"

[tool.hatch.build.targets.wheel]
packages = ["your_plugin_package"]
```

Implement a synchronous, zero-argument `create_plugin()` factory in `your_plugin_package/plugin.py` that returns a `PluginDefinition` registering all local metrics, location operations, and resources:

```python {4-9}
from lyra.sdk import PluginDefinition


def create_plugin() -> PluginDefinition:
    return PluginDefinition(
        metrics=[],
        location_operations=[],
        resources={},
    )
```

Decorating a function with `@metric` or `@location_operation` doesn’t register it automatically; list every node in `PluginDefinition(...)`. Keep module imports and `create_plugin()` free of client connections, file writes, and credential reads.

## Inspect an installed package and factory

In Python, call `load_installed_plugin_definition()` with the installed distribution name to load only that package’s entry-point factory:

```python {3}
from lyra.sdk.loading import load_installed_plugin_definition

plugin = load_installed_plugin_definition("your_plugin_distribution_here")
```

For an editable example checkout such as `examples/city-plugin` (whose `pyproject.toml` points to `city_example:create_plugin`), import the factory directly and inspect one metric without loading street data:

```python title="inspect_plugin.py"
from city_example import create_plugin

plugin = create_plugin()
print(plugin.describe("city_street_maintenance"))
```

The city plugin bundles `city_example/data/streets.parquet` and `city_example/data/blocks.parquet` and uses distribution name `lyra-city-example` when you [enable it in a deployment](../../operate/plugins/).

## Inspect definitions with the CLI

From your plugin directory, inspect registered nodes and export a detailed Mermaid dependency diagram with the `lyra-plugin` CLI:

```sh
uv run lyra-plugin describe
uv run lyra-plugin diagram --detailed --output graph.mmd
```

Pass a metric name such as `uv run lyra-plugin describe city_street_maintenance` to inspect one node, or pass `--include-project ../other-plugin` when your metrics depend on providers or producers in another checkout. Both commands load the entry-point factory without running metric functions or opening resources.

## Share the package with the deployment owner

Run your [metric and graph tests](../testing/) and verify named outputs, identifier columns, and public JSON serialization before handoff. Give your operator:

- The package source repository, tag, or build artifact and its pinned version
- Every required resource registration name, configuration setting, secret key, and data mount
- A sample request with expected results for post-deploy verification
- Any known calculation or coverage limits

Operators [install plugins in the deployment image](../../operate/plugins/) so both API and worker containers import the same enabled distributions and transitive dependency plugins. Because worker containers run plugin Python as trusted code, operators control which packages, secrets, mounts, and network routes workers receive. For startup or runtime issues, see [Troubleshoot a deployment](../../operate/troubleshooting/).
