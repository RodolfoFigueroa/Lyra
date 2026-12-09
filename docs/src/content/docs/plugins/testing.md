---
title: Test a plugin
description: Verify metric functions, Pandera contracts, and graph orchestration with local fixtures and fake resources.
contentType: How-to
sidebar: { label: "Test a plugin" }
---

Test your calculation and metric function against known values before packaging a plugin. Replace every external database, HTTP service, cloud client, or Valkey boundary with mocks, temporary files, or in-process fakes so tests run without live services. Run the examples below from `examples/city-plugin`.

## Test a metric function directly

Create `test_plugin.py` and build an in-memory `GeoDataFrame` fixture validated against the provider schema without initializing a provider:

```python title="test_plugin.py"
import pytest
from city_example import create_plugin
from city_example.checkpoints import direct_maintenance
from city_example.data import load_streets
from city_example.schemas import STREET_SCHEMA
from lyra.runtime.invocation import BoundPlugin


@pytest.fixture
def streets():
    return STREET_SCHEMA.validate(load_streets())
```

Wrap `create_plugin()` in `BoundPlugin` to prepare parameters and validate the returned table through the metric’s Pandera contract:

```python title="test_plugin.py" {2-6,9,16-17}
def test_table_metric(streets):
    binding = BoundPlugin(create_plugin())
    parameters = binding.prepare_parameters(
        "city_street_maintenance",
        {"condition_threshold": 50},
    )
    frame = direct_maintenance(streets=streets, parameters=parameters)
    frame.index = ["first", "second", "third"]
    outputs = binding.normalize_result("city_street_maintenance", frame)
    assert outputs["maintenance"].maintenance_length_m.tolist() == [100, 0, 300]
    assert outputs["maintenance"].location_id.tolist() == [
        "street-1",
        "street-2",
        "street-3",
    ]
    assert outputs["maintenance"].index.tolist() == [0, 1, 2]
    assert frame.index.tolist() == ["first", "second", "third"]
```

The final two assertions verify that `normalize_result()` resets the output to a zero-based `RangeIndex` without mutating the original frame. When adapting an existing Python workflow, also assert that the metric function’s outputs match the original function’s results.

## Test the complete graph

Create `test_graph.py` with a fake `LocationProvider` subclass that delegates `resolve()` to a mock and passes `result_store_path=tmp_path / "results.sqlite3"` to `LocalRunner.from_definitions()`:

```python title="test_graph.py"
from unittest.mock import Mock

import pytest
from city_example import create_plugin
from city_example.data import load_streets, streets_path
from city_example.provider import CityStreetProvider
from lyra.runtime.execution import GraphExecutionError
from lyra.runtime.local import LocalRunner
from lyra.sdk import ResourceConfig
```

Build a runner that swaps the bundled provider for a test double. Give each test its own SQLite store:

```python title="test_graph.py" {2-7,14-15}
def make_runner(source, tmp_path):
    class FakeCityProvider(CityStreetProvider):
        def setup(self):
            pass

        def resolve(self, ids):
            return source(ids)

    return LocalRunner.from_definitions(
        {"city": create_plugin()},
        resource_config={
            "city_streets": ResourceConfig(config={"path": streets_path()}),
        },
        result_store_path=tmp_path / "results.sqlite3",
        resource_overrides={"city_streets": FakeCityProvider},
    )
```

Passing `result_store_path=tmp_path / "results.sqlite3"` isolates each test in pytest’s temporary directory so tests never read or mutate `.lyra/results.sqlite3` in your working directory or leak cached results into later tests. `LocalRunner` still runs `setup()` and `close()` on `FakeCityProvider` and validates its returned `GeoDataFrame` against the provider schema.

Append a known-result graph test asserting the output values and the exact requested IDs:

```python title="test_graph.py" {16-18}
request = {
    "streets": {
        "provider": "city_streets",
        "ids": ["street-1"],
    }
}


def test_city_graph(tmp_path):
    source = Mock(return_value=load_streets().iloc[[0]])
    tables = (
        make_runner(source, tmp_path)
        .run("city_street_maintenance", inputs=request)
        .tables
    )
    assert tables["maintenance"].maintenance_length_m.tolist() == [100.0]
    source.assert_called_once()
    assert source.call_args.args[0] == ["street-1"]
```

Append an acquisition-failure test to verify that `GraphExecutionError` reports the failing node and dependency path:

```python title="test_graph.py" {3-7}
def test_city_source_failure(tmp_path):
    source = Mock(side_effect=ValueError("Fixture source is unavailable"))
    with pytest.raises(GraphExecutionError) as error:
        make_runner(source, tmp_path).run(
            "city_street_maintenance",
            inputs=request,
        )
    assert error.value.node == "city_street_maintenance"
    assert error.value.path == ("city_street_maintenance",)
```

Keep tests isolated from external services by overriding every provider or I/O resource with `resource_overrides`, using `tmp_path` for files and SQLite stores, and using in-process HTTP transports when testing API integrations.

## Test location resolution

Write in-memory fixture tests to verify that provider resolution satisfies these invariants:

- Duplicate requested IDs appear once in first-occurrence order
- Unknown IDs and wrong-provider IDs fail with `LocationProviderContractError` (from `lyra.contracts.errors`)
- Returned records satisfy the registered provider schema
- Acquired resources close after both success and failure
- Empty selections and empty location-operation results preserve declared columns, dtypes, and CRS

## Check the public result contract

Verify output names, identifier columns, units, empty-table dtypes, and spatial CRS on every metric. Also test JSON serialization for server consumers because full JSON results convert spatial outputs to WGS84 GeoJSON while Arrow IPC streams and `ResultStore` preserve the declared CRS; see [Read, download, and export results](../../use/results/).

## Generate valid tables with Hypothesis

Use `schema.strategy()` or `Model.to_schema().strategy()` with Hypothesis to test contract boundaries across generated tables (custom checks and geometry columns may require explicit strategies). Pair Hypothesis contract tests with known-value unit tests that verify your calculations, row correspondence, and invalid-input rejections.

## Verify the plugin

Run pytest and inspect the registered plugin before packaging:

```sh
uv run pytest
uv run lyra-plugin describe
```

Run both commands in CI, then follow [Package and inspect a plugin](../packaging/) to prepare the handoff.
