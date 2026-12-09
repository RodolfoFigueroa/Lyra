from collections import Counter
from collections.abc import Callable
from pathlib import Path
from threading import Barrier, Event
from typing import Annotated, Never

import geopandas as gpd
import pandas as pd
import pytest

from lyra.runtime.execution import GraphExecutionError
from lyra.runtime.local import LocalRunner
from lyra.sdk import (
    BaseIO,
    Dependency,
    Input,
    LocationDependency,
    Origin,
    PluginDefinition,
    Resource,
    location_operation,
    metric,
)
from lyra.sdk.resource_lifecycle import EvaluationCleanup, EvaluationScoped
from lyra.server import worker
from test_support.location_operations import Places
from tests.cache_helpers import SCHEMA
from tests.metric_execution_helpers import schema
from tests.provider_execution_helpers import provider_execution_definitions
from tests.queue_helpers import accepted_envelope
from tests.sqlite_helpers import Database, database
from tests.worker_graph_integration_helpers import install_definitions, native_job

__all__ = ["database"]


class ObservedError(ValueError):
    """Release the sibling when the coordinator collects this handler's error."""

    def __init__(self, name: str, observed: Event) -> None:
        super().__init__(name)
        self.observed = observed

    def __str__(self) -> str:
        self.observed.set()
        return super().__str__()


@metric(
    name="d",
    description="Join",
    inputs={name: Dependency("data", producer=name) for name in ("b", "c")},
    outputs={"data": SCHEMA},
)
def join(b: pd.DataFrame, c: pd.DataFrame) -> pd.DataFrame:
    pytest.fail(f"Dependent handler started with {len(b)} and {len(c)} rows")


@pytest.mark.parametrize("first", ["b", "c", "b_only"])
def test_named_failures_drain_before_cleanup(database: Database, first: str) -> None:
    started = Barrier(2)
    observed = Event()
    lifecycle = []

    class Handle(BaseIO, EvaluationScoped):
        def bind_evaluation(self, cleanup: EvaluationCleanup) -> None:
            cleanup.callback(self.resource_name, lambda: lifecycle.append("cleanup"))

    def fail(name: str) -> Never:
        started.wait(10)
        if name == first or (name == "b" and first == "b_only"):
            raise ObservedError(name, observed)
        assert observed.wait(10)
        raise ValueError(name)

    @metric(name="b", description="First branch", outputs={"data": SCHEMA})
    def b() -> pd.DataFrame:
        lifecycle.append("b")
        fail("b")

    @metric(name="c", description="Borrow handle", outputs={"data": SCHEMA})
    def c(handle: Annotated[Handle, Resource("handle")]) -> pd.DataFrame:
        assert isinstance(handle, Handle)
        lifecycle.append("borrow")
        try:
            if first == "b_only":
                started.wait(10)
                assert observed.wait(10)
                return pd.DataFrame({"value": [1]})
            fail("c")
        finally:
            lifecycle.append("release")

    @metric(name="e", description="Waiting target", outputs={"data": SCHEMA})
    def e() -> pd.DataFrame:
        pytest.fail("Waiting handler started")

    runner = LocalRunner.from_definitions(
        {"p": PluginDefinition(metrics=[b, c, join, e], resources={"handle": Handle})},
        max_parallel_metrics=2,
    )
    with runner.session() as session, pytest.raises(GraphExecutionError) as caught:
        session.evaluate(
            targets={
                "join": {"metric": "d"},
                "alias": {"metric": "c"},
                "waiting": {"metric": "e"},
            }
        )
    assert lifecycle[-1] == "cleanup"
    assert lifecycle.index("borrow") < lifecycle.index("release")
    assert sorted(lifecycle) == ["b", "borrow", "cleanup", "release"]
    assert not database.rows
    diagnostics = [
        (
            entry.node,
            list(entry.target_paths.items()),
            str(entry.__cause__),
            entry.receiving_input,
        )
        for entry in caught.value.entries
    ]
    expected = [("b", [("join", ("d", "b"))], "b", "inputs.b")]
    if first != "b_only":
        expected.insert(
            0, ("c", [("alias", ("c",)), ("join", ("d", "c"))], "c", "inputs.c")
        )
    assert diagnostics == expected


@pytest.mark.parametrize(
    ("reuse", "revision", "budget", "hits"),
    [
        ((True, True), "v1", 2**20, True),
        ((True, True), "v1", 0, True),
        ((False, True), "v1", 2**20, False),
        ((True, False), "v1", 2**20, False),
        ((True, True), None, 2**20, False),
    ],
)
def test_retry_after_running_sibling_succeeds(
    database: Database,
    revision: str | None,
    budget: int,
    reuse: tuple[bool, bool],
    *,
    hits: bool,
) -> None:
    calls = Counter()
    running = Event()
    observed = Event()

    @metric(
        name="a",
        description="Seed",
        outputs={"data": SCHEMA},
        origins=[Origin(id="source", revision=revision)],
    )
    def a() -> pd.DataFrame:
        calls["a"] += 1
        return pd.DataFrame({"value": [3]})

    inputs = {"seed": Dependency("data", producer="a")}

    @metric(name="b", description="Fail once", inputs=inputs, outputs={"data": SCHEMA})
    def b(seed: pd.DataFrame) -> pd.DataFrame:
        calls["b"] += 1
        if calls["b"] == 1:
            assert running.wait(10)
            msg = "failed once"
            raise ObservedError(msg, observed)
        return seed

    @metric(
        name="c", description="Finish late", inputs=inputs, outputs={"data": SCHEMA}
    )
    def c(seed: pd.DataFrame) -> pd.DataFrame:
        calls["c"] += 1
        running.set()
        assert observed.wait(10)
        return seed + 1

    @metric(
        name="d",
        description="Join",
        inputs={name: Dependency("data", producer=name) for name in ("b", "c")},
        outputs={"data": SCHEMA},
    )
    def d(b: pd.DataFrame, c: pd.DataFrame) -> pd.DataFrame:
        calls["d"] += 1
        return b + c

    runner = LocalRunner.from_definitions(
        {"p": PluginDefinition(metrics=[a, b, c, d])},
        max_parallel_metrics=2,
        session_cache_bytes=budget,
    )
    with runner.session() as session:
        with pytest.raises(GraphExecutionError, match="failed once"):
            session.evaluate("d", reuse=reuse[0])
        assert not database.rows
        assert calls == Counter("abc")
        assert session.evaluate("d", reuse=reuse[1]).tables["data"].value.item() == 7
        assert calls == Counter(a=1 if hits else 2, b=2, c=1 if hits else 2, d=1)


@pytest.mark.parametrize("limit", [1, 2])
@pytest.mark.parametrize("order", [("AB", "BC"), ("BC", "AB")])
def test_failed_shared_partition_in_different_bindings(
    limit: int, order: tuple[str, str]
) -> None:
    seen = []

    @metric(
        name="read",
        description="Read places",
        granularity="per_location",
        inputs={"places": LocationDependency(provider="source", primary=True)},
        outputs={"data": schema()},
    )
    def read(places: gpd.GeoDataFrame) -> pd.DataFrame:
        if set(places.location_id) == {"D"}:
            return pd.DataFrame({"location_id": ["D"], "row_key": "one", "value": 1})
        seen.append(sorted(places.location_id))
        msg = "Unavailable partition"
        raise ValueError(msg)

    runner = LocalRunner.from_definitions(
        {
            "providers": provider_execution_definitions([])["providers"],
            "metrics": PluginDefinition(metrics=[read]),
        },
        max_parallel_metrics=limit,
    )
    targets = {
        ids: {
            "metric": "read",
            "inputs": {"places": {"provider": "source", "ids": list(ids)}},
        }
        for ids in (*order, "D")
    }
    with runner.session() as session, pytest.raises(GraphExecutionError) as caught:
        session.evaluate(targets=targets)
    assert seen == [sorted(order[0])]
    assert caught.value.target_paths == {"AB": ("read",), "BC": ("read",)}


def test_worker_reports_both_invalid_results(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    started = Barrier(2)

    def branch(name: str) -> Callable[..., pd.DataFrame]:
        @metric(name=name, description="Invalid result", outputs={"data": SCHEMA})
        def invalid() -> pd.DataFrame:
            started.wait(10)
            return pd.DataFrame({"wrong": [1]})

        return invalid

    plugins = {"p": PluginDefinition(metrics=[branch("b"), branch("c"), join])}
    _, runtime = install_definitions(tmp_path, monkeypatch, plugins)
    runtime.config.worker.max_parallel_metrics = 2
    worker.initialize_worker(config=runtime.config)
    native = native_job(monkeypatch)
    envelope = accepted_envelope(job_id=native.id, metric="d", inputs={})
    with pytest.raises(GraphExecutionError):
        worker.run_metric_task(envelope.model_dump(mode="json"))
    entries = native.meta["failure"]["error"]["entries"]
    assert [entry["dependency_path"] for entry in entries] == [["d", "b"], ["d", "c"]]
    assert all(
        entry["type"] == "invalid_result" and entry["failures"] for entry in entries
    )


@pytest.mark.parametrize("sibling_fails", [True, False])
def test_concurrent_with_planning_failure(
    tmp_path: Path, *, sibling_fails: bool
) -> None:
    release = Event()
    calls = []

    @metric(name="other", description="Other", outputs={"rows": SCHEMA})
    def other() -> pd.DataFrame:
        calls.append("other")
        assert release.wait(5)
        if sibling_fails:
            msg = "other handler failed"
            raise ValueError(msg)
        return pd.DataFrame({"value": [2]})

    @location_operation(
        name="walk",
        description="Walk",
        inputs={"places": LocationDependency(provider=Places.id)},
        target_provider=Places.id,
    )
    def walk(places: gpd.GeoDataFrame) -> dict:
        assert not places.empty
        release.set()
        msg = "mapper failed"
        raise ValueError(msg)

    @metric(
        name="score",
        description="Score",
        inputs={
            "places": LocationDependency(provider=Places.id),
            "items": LocationDependency(operation="walk").bind(places=Input("places")),
        },
        outputs={"rows": SCHEMA},
    )
    def score(places: gpd.GeoDataFrame, items: gpd.GeoDataFrame) -> pd.DataFrame:
        assert items.empty
        assert places.empty
        return pd.DataFrame({"value": [1]})

    runner = LocalRunner.from_definitions(
        {
            "p": PluginDefinition(
                metrics=[score, other],
                location_operations=[walk],
                resources={"p": Places},
            )
        },
        max_parallel_metrics=2,
        result_store_path=tmp_path / "store",
    )
    with runner.session() as session:
        with pytest.raises(GraphExecutionError) as caught:
            session.evaluate(
                targets={
                    "first": {"metric": "other"},
                    "second": {
                        "metric": "score",
                        "inputs": {"places": {"provider": Places.id, "ids": ["a"]}},
                    },
                }
            )
        if sibling_fails:
            assert [
                (entry.node, entry.target_paths) for entry in caught.value.entries
            ] == [
                ("other", {"first": ("other",)}),
                ("walk", {"second": ("score", "walk")}),
            ]
        else:
            session.evaluate("other")
            assert calls == ["other"]
