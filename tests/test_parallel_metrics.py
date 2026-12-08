from collections import Counter
from collections.abc import Callable
from pathlib import Path
from threading import Event, Lock, Thread, current_thread

import geopandas as gpd
import pandas as pd
import pytest

from lyra.contracts.config import WorkerConfig
from lyra.runtime import local, metric_scheduler
from lyra.runtime.local import LocalRunner
from lyra.sdk import Dependency, LocationDependency, PluginDefinition, metric
from lyra.sdk.context import RunContext
from lyra.server import worker
from tests.cache_helpers import SCHEMA
from tests.metric_execution_helpers import schema
from tests.provider_execution_helpers import provider_execution_definitions
from tests.queue_helpers import accepted_envelope, run_and_read
from tests.worker_graph_integration_helpers import install_definitions, native_job


@pytest.mark.parametrize("value", [0, -1, True, 1.5, "2"])
def test_limits_are_positive_integers(value: int) -> None:
    with pytest.raises(ValueError, match="max_parallel_metrics"):
        WorkerConfig.model_validate({"max_parallel_metrics": value})
    with pytest.raises(ValueError, match="max_parallel_metrics"):
        LocalRunner.from_definitions({}, max_parallel_metrics=value)


def test_diamond_and_session_thread_lifetime(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls: list[tuple[str, str, Thread]] = []
    overlap = False
    started = {name: Event() for name in ("b", "c")}
    finished = {name: Event() for name in started}

    def record(context: RunContext) -> None:
        calls.append((context.node, context.job_id, current_thread()))

    @metric(name="a", description="Seed", outputs={"data": SCHEMA})
    def a(context: RunContext) -> pd.DataFrame:
        record(context)
        return pd.DataFrame({"value": [2]})

    def branch(name: str) -> Callable[..., pd.DataFrame]:
        @metric(
            name=name,
            description="Branch",
            inputs={"data": Dependency("data", producer="a")},
            outputs={"data": SCHEMA},
        )
        def compute(data: pd.DataFrame, context: RunContext) -> pd.DataFrame:
            record(context)
            started[name].set()
            if overlap:
                other = "c" if name == "b" else "b"
                assert started[other].wait(10)
            finished[name].set()
            return data + 1

        return compute

    @metric(
        name="d",
        description="Join",
        inputs={name: Dependency("data", producer=name) for name in started},
        outputs={"data": SCHEMA},
    )
    def d(b: pd.DataFrame, c: pd.DataFrame, context: RunContext) -> pd.DataFrame:
        record(context)
        assert all(event.is_set() for event in finished.values())
        return b + c

    plugins = {"example": PluginDefinition(metrics=[a, branch("b"), branch("c"), d])}
    path = tmp_path / "store"
    with LocalRunner.from_definitions(
        plugins, result_store_path=path
    ).session() as session:
        expected = session.evaluate("d").tables["data"]
    assert WorkerConfig().max_parallel_metrics == 1
    assert {thread for _, _, thread in calls} == {current_thread()}

    monkeypatch.setattr(local, "load_installed_plugin_definition", plugins.__getitem__)
    runner = LocalRunner(["example"], result_store_path=path, max_parallel_metrics=2)
    overlap = True
    batches = []
    with runner.session() as session:
        for reuse in (False, True):
            calls.clear()
            for event in (*started.values(), *finished.values()):
                event.clear()
            result = session.evaluate("d", reuse=reuse)
            pd.testing.assert_frame_equal(result.tables["data"], expected)
            assert Counter(node for node, _, _ in calls) == Counter("abcd")
            assert {job for _, job, _ in calls} == {result.report.job_id}
            batches.append((result.report.job_id, {thread for _, _, thread in calls}))
        assert batches[0][0] != batches[1][0]
        threads = batches[0][1]
        assert threads == batches[1][1]
        assert len(threads) == 2
        assert current_thread() not in threads
        calls.clear()
        session.publish(session.evaluate("d"))
        assert not calls
    assert all(not thread.is_alive() for thread in threads)

    assert_new_session_cache_hit(monkeypatch, path, runner, expected)
    assert not calls


def assert_new_session_cache_hit(
    monkeypatch: pytest.MonkeyPatch,
    path: Path,
    runner: LocalRunner,
    expected: pd.DataFrame,
) -> None:
    # An entirely cached request in a new session must not even allocate a pool.
    def unexpected_pool(**_kwargs: object) -> None:
        pytest.fail("Allocated workers for a complete root hit")

    path.touch()
    monkeypatch.setattr(metric_scheduler, "ThreadPoolExecutor", unexpected_pool)
    with runner.session() as session:
        assert session.evaluate("d").tables["data"].to_dict() == expected.to_dict()


@pytest.mark.parametrize("deployed", [False, True])
def test_three_ready_batches_share_two_slots(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, *, deployed: bool
) -> None:
    started = []
    finished = []
    lock = Lock()
    second = Event()
    third = Event()
    ids = [str(i) for i in range(100)]
    places_input = LocationDependency(provider="source", primary=True)

    def branch(name: str) -> Callable[..., pd.DataFrame]:
        @metric(
            name=name,
            description="Measure places",
            granularity="per_location",
            inputs={"places": places_input},
            outputs={"data": schema()},
        )
        def measure(places: gpd.GeoDataFrame) -> pd.DataFrame:
            assert set(places.location_id) == set(ids)
            with lock:
                started.append(name)
                position = len(started)
                if position == 2:
                    second.set()
                if position == 3:
                    assert finished
                    third.set()
            if position == 1:
                assert second.wait(10)
            elif position == 2:
                assert third.wait(10)
            with lock:
                finished.append(name)
            return pd.DataFrame(
                {"location_id": places.location_id, "row_key": "one", "value": 1}
            )

        return measure

    names = ("one", "two", "three")

    @metric(
        name="total",
        description="Join all measurements",
        inputs={
            "places": places_input,
            **{name: Dependency("data", producer=name) for name in names},
        },
        outputs={"data": schema()},
    )
    def total(
        places: gpd.GeoDataFrame,
        one: pd.DataFrame,
        two: pd.DataFrame,
        three: pd.DataFrame,
    ) -> pd.DataFrame:
        assert len(places) == len(two) == len(three) == len(ids)
        return one

    plugins = {
        "providers": provider_execution_definitions([])["providers"],
        "metrics": PluginDefinition(metrics=[*(branch(name) for name in names), total]),
    }
    inputs = {"places": {"provider": "source", "ids": ids}}
    if deployed:
        run_deployed_batches(tmp_path, monkeypatch, plugins, inputs)
    else:
        runner = LocalRunner.from_definitions(
            plugins, result_store_path=tmp_path / "store", max_parallel_metrics=2
        )
        with runner.session() as session:
            targets = {name: {"metric": name, "inputs": inputs} for name in names}
            results = session.evaluate(targets=targets)
            assert all(
                len(result.tables["data"]) == 100 for result in results.targets.values()
            )
    assert sorted(started) == sorted(finished) == sorted(names)


def run_deployed_batches(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    plugins: dict[str, PluginDefinition],
    inputs: dict,
) -> None:
    _, runtime = install_definitions(tmp_path, monkeypatch, plugins)
    runtime.config.worker.max_parallel_metrics = 2
    worker.initialize_worker(config=runtime.config)
    native = native_job(monkeypatch)
    envelope = accepted_envelope(job_id=native.id, metric="total", inputs=inputs)
    result = run_and_read(worker.run_metric_task, envelope.model_dump(mode="json"))
    assert len(result["outputs"]["data"]) == 100
