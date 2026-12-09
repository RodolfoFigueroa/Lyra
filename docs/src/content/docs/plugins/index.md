---
title: Build plugins
description: Choose a guided plugin tutorial or an independent authoring task.
contentType: Landing
sidebar: { label: "Choose an authoring guide" }
---

A plugin exposes your Python calculations so people can discover and run them through Lyra. You declare typed inputs, output tables, and data providers, and connect metrics when one calculation reuses another’s table. Start with the guided city tutorial if you’re new to Lyra, or pick a standalone guide for your specific task.

## Build your first plugin

[Build a city plugin](./tutorial/) develops a street-maintenance plugin across seven runnable chapters. You’ll measure streets, classify maintenance need, route block selections to streets, and aggregate workload by block. The project bundles its sample data, calculation helpers, and tests so you can run every step without external services or credentials.

If you’re creating a new plugin repository instead of starting from the city example, use the [from-scratch package template](./packaging/#start-a-new-plugin-from-scratch).

## Choose a standalone authoring guide

Pick the guide that matches the change you need to make:

| Task | Guide |
| --- | --- |
| Write and register metrics, parameters, and descriptions | [Write and register metrics](./authoring/) |
| Describe and validate returned tables and units | [Declare output tables and units](./outputs/) |
| Connect metrics and forward parameters or locations | [Connect metrics and dependencies](./dependencies/) |
| Derive locations and configure canonical routing | [Derive and route locations](./location-operations/) |
| Resolve location IDs from a custom or managed source | [Define location providers](./location-providers/) |
| Share data clients, credentials, and runtime context | [Resources and runtime context](./resources/) |
| Access Google Earth Engine inside metrics | [Use Earth Engine in metrics](./earth-engine/) |
| Test metric functions and graphs without live services | [Test a plugin](./testing/) |
| Run a local API and worker against editable checkouts | [Run a local plugin server](./development/) |
| Start a new package, inspect definitions, and hand off | [Package and inspect a plugin](./packaging/) |
| Adapt an existing calculation with a coding agent | [Use agent-assisted authoring](./agent-assisted-authoring/) |

For shared concepts and vocabulary, read [How Lyra works](../concepts/how-lyra-works/). Look up exact rules and schemas in [Reference](../reference/). Operators [install and enable plugin packages](../operate/plugins/) separately from plugin authoring.
