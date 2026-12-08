"""Publish a caller-selected trial, including its reusable dependencies."""

from copy import deepcopy
from pathlib import Path
from unittest.mock import MagicMock, Mock

import pandas as pd
import pytest

from lyra.contracts.errors import ExecutionPersistenceError, ReportNotFoundError
from lyra.runtime.local import LocalRunner
from lyra.runtime.results import ResultStore
from lyra.runtime.sqlite_store import DamagedDataError
from lyra.sdk import Dependency, Input, PluginDefinition, metric
from tests.cache_helpers import SCHEMA
from tests.report_parameter_helpers import LeafParameters
from tests.sqlite_helpers import Database, database, fail_insert

__all__ = ["database"]


def trial_runner(path: Path, calls: list[int]) -> LocalRunner:
    @metric(name="distance", description="Distance", outputs={"rows": SCHEMA})
    def distance(parameters: LeafParameters) -> pd.DataFrame:
        calls.append(parameters.distance)
        return pd.DataFrame({"value": [parameters.distance]})

    @metric(
        name="trial",
        description="Trial",
        outputs={"rows": SCHEMA},
        inputs={
            "rows": Dependency(
                "rows",
                producer="distance",
                parameters={"distance": Input("parameters.distance")},
            )
        },
    )
    def trial(rows: pd.DataFrame, parameters: LeafParameters) -> pd.DataFrame:
        assert rows.value.item() == parameters.distance
        return rows

    @metric(
        name="combined",
        description="Combine distances",
        outputs={"rows": SCHEMA},
        inputs={
            "first": Dependency(
                "rows", producer="distance", parameters={"distance": 1}
            ),
            "second": Dependency(
                "rows", producer="distance", parameters={"distance": 2}
            ),
        },
    )
    def combined(first: pd.DataFrame, second: pd.DataFrame) -> pd.DataFrame:
        return first + second

    return LocalRunner.from_definitions(
        {"test": PluginDefinition(metrics=[distance, trial, combined])},
        result_store_path=path,
    )


def test_publish_selected_trial_after_rollback(
    tmp_path: Path, database: Database, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "results.sqlite"
    calls: list[int] = []
    runner = trial_runner(path, calls)
    prior = runner.run("distance")
    path.touch()  # ResultStore checks that the fake's database file exists.
    before = deepcopy(database.rows)
    commits = database.commits
    with runner.session() as session:
        other = session.evaluate("trial", parameters={"distance": 2})
        selected = session.evaluate("trial", parameters={"distance": 1}, reuse=False)
        job_id = selected.report.job_id
        selected.tables["rows"].loc[0, "value"] = 42
        selected.report.nodes.clear()
        with runner.session() as foreign, pytest.raises(ValueError, match="session"):
            foreign.publish(selected)

        with monkeypatch.context() as patch:
            fail_insert(database, patch, "final_results", OSError("report write"))
            with pytest.raises(ExecutionPersistenceError) as failure:
                session.publish(selected)
            assert failure.value.job_id == job_id
        assert database.rows == before
        assert database.commits == commits
        with ResultStore.open(path) as reader:
            assert (
                reader.read_result(prior.metadata.job_id).tables["rows"].value.item()
                == 5
            )
            with pytest.raises(ReportNotFoundError):
                reader.read_report(job_id)
        with runner.session() as reader_session:
            calls.clear()
            reader_session.evaluate("distance", parameters={"distance": 1})
            assert calls == [1]

        saved = session.publish(selected)
        assert saved.metadata.store_path == path
        assert saved.tables["rows"].value.item() == 1
        assert saved.report.nodes
        assert database.commits == commits + 1

    with pytest.raises(RuntimeError, match="closed"):
        session.publish(selected)
    with ResultStore.open(path) as reader:
        restored = reader.read_result(job_id)
        assert restored.tables["rows"].value.item() == 1
        assert restored.report == saved.report
        with pytest.raises(ReportNotFoundError):
            reader.read_report(other.report.job_id)
    calls.clear()
    with runner.session() as fresh:
        result = fresh.evaluate("combined")
        assert calls == [2]
        assert fresh.publish(result).tables["rows"].value.item() == 3


def test_run_forwards_request_and_returns_publication(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    runner = trial_runner(tmp_path / "store", [])
    session = Mock()
    context = MagicMock()
    context.__enter__.return_value = session
    monkeypatch.setattr(runner, "session", lambda: context)
    inputs = {"places": {"ids": ["a"]}}
    parameters = {"distance": 1}
    assert (
        runner.run(
            "trial", inputs=inputs, parameters=parameters, interventions=[], reuse=False
        )
        is session.publish.return_value
    )
    session.evaluate.assert_called_once_with(
        "trial", inputs=inputs, parameters=parameters, interventions=[], reuse=False
    )
    session.publish.assert_called_once_with(session.evaluate.return_value)
    context.__exit__.assert_called_once_with(None, None, None)


def test_publication_rechecks_retained_dependency(
    tmp_path: Path, database: Database
) -> None:
    runner = trial_runner(tmp_path / "store", [])
    runner.run("distance", parameters={"distance": 1})
    with runner.session() as session:
        selected = session.evaluate("combined")
        # Simulate damage to a previously complete dependency after evaluation.
        database.rows["stored_results"].clear()
        before = deepcopy(database.rows)
        with pytest.raises(
            ExecutionPersistenceError, match=selected.report.job_id
        ) as error:
            session.publish(selected)
        assert isinstance(error.value.__cause__, DamagedDataError)
        assert database.rows == before
