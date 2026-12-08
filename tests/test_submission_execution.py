"""HTTP and MCP submissions execute live graphs with native result ownership."""

import asyncio
from copy import deepcopy
from pathlib import Path
from unittest.mock import Mock

import pandas as pd
import pytest

from lyra.contracts.jobs import JobEnvelope
from lyra.runtime.execution import GraphExecutionError
from lyra.runtime.local import LocalRunner
from lyra.server import worker
from tests.frame_assertions import assert_logical_equal
from tests.queue_helpers import read_retained
from tests.submission_execution_helpers import definitions, submit
from tests.worker_graph_integration_helpers import install_definitions, native_job

pytestmark = pytest.mark.usefixtures("worker_state")


@pytest.mark.parametrize("transport", ["http", "mcp"])
@pytest.mark.parametrize(
    "scenario",
    [
        ("measure", "target"),
        ("measure", "source"),
        ("derived", "source"),
        ("hybrid", "source"),
        ("receiving", "source"),
        ("receiving_primary", "source"),
    ],
)
@pytest.mark.parametrize("ids", [["a", "b"], []])
def test_submission_native_round_trip(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    transport: str,
    scenario: tuple[str, str],
    ids: list[str],
) -> None:
    name, provider = scenario
    events = []
    plugins = definitions(events)
    _, runtime = install_definitions(tmp_path, monkeypatch, plugins)
    worker.initialize_worker(config=runtime.config)
    worker.set_runner_temp_base(tmp_path / "scratch")
    inputs = {
        "source" if name in {"derived", "receiving_primary"} else "places": {
            "provider": provider,
            "ids": ids,
        }
    }
    runner = LocalRunner.from_definitions(plugins)
    local = runner.run(name, inputs=inputs, parameters=None)
    development = runner.run_development(name, inputs=inputs, parameters=None)
    assert local.metadata.model_dump(
        exclude={"job_id", "store_path"}
    ) == development.metadata.model_dump(exclude={"job_id", "store_path"})
    assert local.metadata.job_id != development.metadata.job_id
    if name == "receiving":
        assert local.tables["total"].total.tolist() == [3 * len(ids)]
        assert local.metadata.outputs["total"].owner_scope is None
    else:
        assert local.tables["rows"].value.tolist() == [3] * len(ids)
        assert local.metadata.outputs["rows"].owner_scope is not None
        assert local.metadata.outputs["rows"].owner_scope.provider_id == "target"
    runtime.jobs.enqueue = Mock()
    assert asyncio.run(
        submit(
            runtime,
            transport,
            {"metric": name, "inputs": inputs},
        )
    )
    assert not events or events[-1][0] == "close"
    envelope = JobEnvelope.model_validate_json(
        runtime.jobs.enqueue.call_args.args[0].model_dump_json()
    )
    assert envelope.accepted.plan.request.parameters == {
        "weights": [3],
        "optional": None,
    }
    assert set(runtime.catalog.compiled.graph.nodes) >= {"summary", name}
    assert "summary" not in runtime.catalog.get_loaded_metric_names()
    original = deepcopy(envelope.model_dump(mode="json"))
    for repeat in range(2):
        if repeat:
            asyncio.run(submit(runtime, transport, {"metric": name, "inputs": inputs}))
            envelope = runtime.jobs.enqueue.call_args.args[0]
            original = envelope.model_dump(mode="json")
        native = native_job(monkeypatch)
        native.id = envelope.job_id
        key = str(worker.run_metric_task(original)["job_id"])
        tables = read_retained(key).tables
        assert read_retained(key).metadata.outputs == local.metadata.outputs
        for output, frame in local.tables.items():
            pd.testing.assert_frame_equal(tables[output], frame.convert_dtypes())
            assert_logical_equal(development.tables[output], frame)
        assert original == envelope.model_dump(mode="json")
    if ids:
        assert_lifecycles(events, routed=provider == "source")
    else:
        assert events == []


def assert_lifecycles(events: list, *, routed: bool) -> None:
    opened = [resource for event, resource in events if event == "open"]
    assert len(opened) == 2
    assert len({id(resource) for resource in opened}) == 2
    assert all(not resource.open for resource in opened)
    for resource in opened:
        lifecycle = [event for event, instance in events if instance is resource]
        assert lifecycle[0] == "open"
        assert lifecycle[-1] == "close"
        assert lifecycle.count("close") == 1
        assert "measure" in lifecycle
        if routed:
            assert "source" in lifecycle
            assert "target" in lifecycle
            assert lifecycle.count("close:source") == 1
            assert lifecycle.count("close:target") == 1
            assert lifecycle.index("close:source") < lifecycle.index("close")
            assert lifecycle.index("close:target") < lifecycle.index("close")


@pytest.mark.parametrize("development", [False, True])
@pytest.mark.parametrize("name", ["derived", "hybrid"])
def test_local_failure_releases_resources_before_retry(
    *, development: bool, name: str
) -> None:
    events = []
    runner = LocalRunner.from_definitions(definitions(events, fail=True))
    run = runner.run_development if development else runner.run
    inputs = {
        "source" if name == "derived" else "places": {
            "provider": "source",
            "ids": ["a", "b"],
        }
    }
    original = deepcopy(inputs)
    instances = []
    for attempt in range(2):
        events.clear()
        with pytest.raises(GraphExecutionError, match="measurement failed"):
            run(name, inputs=inputs)
        opened = [resource for event, resource in events if event == "open"]
        assert len(opened) == 1
        instances.extend(opened)
        assert not opened[0].open
        assert events[-1] == ("close", opened[0])
        for event in (
            "target",
            "measure",
            "close:target",
            "close",
        ):
            assert events.count((event, opened[0])) == 1
        source_reads = int(not development or attempt == 0 or name == "derived")
        assert events.count(("source", opened[0])) == source_reads
        assert events.count(("close:source", opened[0])) == source_reads
        assert inputs == original
    assert instances[0] is not instances[1]


@pytest.mark.parametrize("transport", ["http", "mcp"])
@pytest.mark.parametrize(
    "change",
    [
        "missing",
        "unknown",
        "derived",
        "null_inputs",
        "null_parameters",
        "route",
        "private",
    ],
)
def test_invalid_submission_never_acquires(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    transport: str,
    change: str,
) -> None:
    events = []
    _, runtime = install_definitions(tmp_path, monkeypatch, definitions(events))
    runtime.jobs.enqueue = Mock()
    request = {
        "metric": "derived",
        "inputs": {"source": {"provider": "source", "ids": ["a"]}},
    }
    if change == "missing":
        request.pop("inputs")
    elif change in {"unknown", "derived"}:
        request["inputs"]["places" if change == "derived" else "unknown"] = {
            "provider": "target",
            "ids": [],
        }
    elif change.startswith("null_"):
        request[change.removeprefix("null_")] = None
    elif change == "route":
        request["inputs"]["source"]["provider"] = "target"
    else:
        request["metric"] = "summary"
    assert not asyncio.run(submit(runtime, transport, request))
    runtime.jobs.enqueue.assert_not_called()
    assert events == []


@pytest.mark.parametrize("mismatch", [False, True])
def test_worker_failure_lifecycle(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    *,
    mismatch: bool,
) -> None:
    events = []
    _, runtime = install_definitions(
        tmp_path, monkeypatch, definitions(events, fail=True)
    )
    worker.initialize_worker(config=runtime.config)
    worker.set_runner_temp_base(tmp_path / "scratch")
    runtime.jobs.enqueue = Mock()
    assert asyncio.run(
        submit(
            runtime,
            "http",
            {
                "metric": "hybrid",
                "inputs": {"places": {"provider": "source", "ids": ["a"]}},
            },
        )
    )
    envelope = runtime.jobs.enqueue.call_args.args[0]
    payload = envelope.model_dump(mode="json")
    native = native_job(monkeypatch)
    native.id = envelope.job_id
    if mismatch:
        payload["accepted"]["plan"]["computation_identity"] = "changed"
    with pytest.raises(worker.BoundPlanError if mismatch else GraphExecutionError):
        worker.run_metric_task(payload)
    error = native.meta["failure"]["error"]
    if mismatch:
        assert events == []
        assert error["type"] == "bound_plan"
    else:
        assert error["node"] == "measure"
        assert error["dependency_path"] == ["hybrid", "measure"]
        assert events[-1][0] == "close"
        assert not events[-1][1].open


def test_http_publication_supplies_a_later_python_metric(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    events = []
    plugins = definitions(events)
    _, runtime = install_definitions(tmp_path, monkeypatch, plugins)
    runtime.jobs.enqueue = Mock()
    inputs = {"places": {"provider": "source", "ids": ["a", "b"]}}
    for reuse in (True, False):
        assert asyncio.run(
            submit(
                runtime, "http", {"metric": "hybrid", "inputs": inputs, "reuse": reuse}
            )
        )
        envelope = runtime.jobs.enqueue.call_args.args[0]
        native_job(monkeypatch, job_id=envelope.job_id)
        events.clear()
        assert worker.run_metric_task(envelope.model_dump(mode="json")) == {
            "job_id": envelope.job_id
        }
        assert [name for name, _ in events].count("measure") == 1
        assert read_retained(envelope.job_id).tables["flags"].value.tolist() == [2, 2]

    runner = LocalRunner.from_definitions(
        plugins, result_store_path=runtime.config.result_store_path
    )
    events.clear()
    reused = runner.run("receiving", inputs=inputs)
    assert reused.report.root_node.outcome == "executed"
    assert any(
        node.node_id == "measure" and node.outcome == "reused"
        for node in reused.report.nodes
    )
    assert "measure" not in [name for name, _ in events]
    fresh = runner.run("receiving", inputs=inputs, reuse=False)
    assert [name for name, _ in events].count("measure") == 1
    assert_logical_equal(reused.tables["total"], fresh.tables["total"])
