import logging
from concurrent.futures import ThreadPoolExecutor
from threading import Event
from typing import Annotated
from unittest.mock import Mock

import pandas as pd
import pytest
from pydantic import Field
from typing_extensions import override

from lyra.runtime.execution import GraphExecutionError
from lyra.runtime.local import LocalRunner
from lyra.runtime.resources import ResourceScope
from lyra.sdk import BaseIO, PluginDefinition, Resource, metric
from lyra.sdk.parameters import MetricParameters
from lyra.sdk.resource_lifecycle import EvaluationCleanup, EvaluationScoped
from test_support.table_fixtures import value_frame, value_schema


def test_simultaneous_first_users_share_finished_setup() -> None:
    entered, release, competing = Event(), Event(), Event()
    setup = Mock()

    class Reader(BaseIO):
        @override
        def setup(self) -> None:
            setup()
            entered.set()
            assert release.wait(5)
            self.ready = True

    scope = ResourceScope({"reader": Reader})

    def read() -> BaseIO:
        competing.set()
        reader = scope.get("reader")
        assert isinstance(reader, Reader)
        assert reader.ready
        return reader

    with scope.activate(), ThreadPoolExecutor(2) as pool:
        first = pool.submit(scope.get, "reader")
        assert entered.wait(5)
        second = pool.submit(read)
        try:
            assert competing.wait(5)
            assert not second.done()
        finally:
            release.set()
        assert first.result() is second.result()
        setup.assert_called_once()


def test_active_evaluation_includes_cleanup() -> None:
    executing, cleaning, finish_handler, finish_cleanup = (Event() for _ in range(4))
    setup, close = Mock(), Mock()

    def finish_binding() -> None:
        cleaning.set()
        assert finish_cleanup.wait(10)

    class Reader(BaseIO, EvaluationScoped):
        @override
        def setup(self) -> None:
            setup()

        def bind_evaluation(self, cleanup: EvaluationCleanup) -> None:
            cleanup.callback(self.resource_name, finish_binding)

        @override
        def close(self) -> None:
            close()

    @metric(
        name="read",
        description="Read",
        code_revision="1",
        outputs={"data": value_schema()},
    )
    def read(reader: Annotated[Reader, Resource("reader")]) -> pd.DataFrame:
        assert isinstance(reader, Reader)
        executing.set()
        assert finish_handler.wait(10)
        return value_frame()

    runner = LocalRunner.from_definitions(
        {"p": PluginDefinition(metrics=[read], resources={"reader": Reader})}
    )
    with runner.session() as session, ThreadPoolExecutor(1) as pool:
        first = pool.submit(session.evaluate, "read", reuse=False)
        try:
            assert executing.wait(10)
            with pytest.raises(RuntimeError, match="active"):
                session.evaluate("read")
            finish_handler.set()
            assert cleaning.wait(10)
            with pytest.raises(RuntimeError, match="active"):
                session.evaluate("read")
        finally:
            finish_handler.set()
            finish_cleanup.set()
        first.result()
        session.evaluate("read", reuse=False)
        setup.assert_called_once()
        close.assert_not_called()
    close.assert_called_once()


def test_dependency_is_bound_to_each_evaluation(
    caplog: pytest.LogCaptureFixture,
) -> None:
    setups = []

    class Records(BaseIO, EvaluationScoped):
        rows: pd.DataFrame | None = None

        def setup(self) -> None:
            setups.append(self)

        def bind_evaluation(self, cleanup: EvaluationCleanup) -> None:
            assert self.rows is None
            self.rows = value_frame()
            cleanup.callback(self.resource_name, self.release_rows)

        def release_rows(self) -> None:
            self.rows = None

        def append(self, count: int) -> pd.DataFrame:
            with self.operation("append"):
                assert self.rows is not None
                self.rows = pd.concat(
                    [self.rows, value_frame(count)], ignore_index=True
                )
                return self.rows

    class Reader(BaseIO):
        records: Annotated[Records, Resource("records")]

    class Selection(MetricParameters):
        count: int = Field(description="Number of records")

    @metric(
        name="read",
        description="Read",
        code_revision="1",
        outputs={"data": value_schema()},
    )
    def read(
        reader: Annotated[Reader, Resource("reader")], parameters: Selection
    ) -> pd.DataFrame:
        return reader.records.append(parameters.count)

    runner = LocalRunner.from_definitions(
        {
            "p": PluginDefinition(
                metrics=[read], resources={"reader": Reader, "records": Records}
            )
        }
    )
    caplog.set_level(logging.INFO)
    with runner.session() as session:
        first = session.evaluate("read", parameters={"count": 2}, reuse=False)
        second = session.evaluate("read", parameters={"count": 3}, reuse=False)
        assert len(setups) == 1
    with runner.session() as fresh:
        expected = fresh.evaluate("read", parameters={"count": 3}, reuse=False)
    assert first.tables["data"].value.tolist() == [0, 1]
    assert expected.tables["data"].value.tolist() == [0, 1, 2]
    pd.testing.assert_frame_equal(second.tables["data"], expected.tables["data"])
    assert [
        (fields["node"], fields["job_id"])
        for record in caplog.records
        if isinstance(fields := getattr(record, "structured_fields", None), dict)
        and fields.get("operation") == "append"
    ] == [("read", result.report.job_id) for result in (first, second, expected)]


def test_failed_setup_closes_session_and_preserves_attribution() -> None:
    primary = ValueError("setup failed after opening")
    failures = [primary]
    closed = []

    class Earlier(BaseIO):
        @override
        def close(self) -> None:
            closed.append(self.resource_name)

    class Broken(BaseIO):
        earlier: Annotated[Earlier, Resource("earlier")]

        @override
        def setup(self) -> None:
            self.open = True
            if failures:
                raise failures.pop()

        @override
        def close(self) -> None:
            assert self.open
            closed.append(self.resource_name)
            if len(closed) == 1:
                message = "close failed"
                raise OSError(message)

    @metric(
        name="read",
        description="Read",
        code_revision="1",
        outputs={"data": value_schema()},
    )
    def read(reader: Annotated[Broken, Resource("reader")]) -> pd.DataFrame:
        assert reader.open
        return value_frame()

    runner = LocalRunner.from_definitions(
        {
            "p": PluginDefinition(
                metrics=[read], resources={"reader": Broken, "earlier": Earlier}
            )
        }
    )
    with runner.session() as session:
        with pytest.raises(GraphExecutionError) as caught:
            session.evaluate("read", reuse=False)
        assert caught.value.__cause__ is primary
        assert caught.value.node == "read"
        assert caught.value.__notes__ == [
            "Cleanup of reader failed: OSError('close failed')"
        ]
        assert closed == ["reader", "earlier"]
        with pytest.raises(RuntimeError, match="closed"):
            session.evaluate("read")
    with runner.session() as fresh:
        fresh.evaluate("read", reuse=False)
    assert closed == ["reader", "earlier"] * 2
