"""Managed success publishes complete execution pairs after durable values."""

import json
from pathlib import Path

import pandas as pd
import pytest
from sqlalchemy.exc import OperationalError
from sqlalchemy.sql.dml import Insert

from lyra.contracts.errors import ExecutionPersistenceError
from lyra.contracts.provider_scope import ProviderScope
from lyra.contracts.reports import ExecutionReport
from lyra.runtime.local import LocalRunner
from lyra.runtime.result_descriptions import ResultDescriptions
from lyra.runtime.results import ResultStore
from lyra.runtime.sqlite_store import DamagedDataError, SQLiteStore
from lyra.sdk import PluginDefinition, metric
from test_support.publication import publication_report, publish_result
from tests.provider_execution_helpers import RESULT
from tests.result_description_helpers import publish_values, retain_descriptions
from tests.sqlite_helpers import Database, database, schema_database

__all__ = ["database", "schema_database"]


@pytest.mark.parametrize("empty", [False, True])
@pytest.mark.parametrize("fault", [None, "value", "insert", "commit"])
def test_managed_atomic_success(
    database: Database, tmp_path: Path, fault: str | None, *, empty: bool
) -> None:
    calls = []

    @metric(
        name="total", description="Total", outputs={"total": RESULT}, granularity="full"
    )
    def total() -> pd.DataFrame:
        # Handlers must never execute under a storage publication transaction.
        assert not database.in_transaction
        calls.append(True)
        return pd.DataFrame({"total": pd.array([] if empty else [7], dtype="Int64")})

    path = tmp_path / "results.sqlite"
    runner = LocalRunner.from_definitions(
        {"p": PluginDefinition(metrics=[total])}, result_store_path=path
    )
    execute = database.execute

    def inject(statement: object, parameters: object = None) -> object:
        if isinstance(statement, Insert):
            if fault == "value" and statement.table.name == "stored_results":
                msg = "required value failure"
                raise RuntimeError(msg)
            if statement.table.name == "final_results":
                if fault == "insert":
                    msg = "pair insertion failure"
                    raise RuntimeError(msg)
                database.fail_commit = fault == "commit"
        return execute(statement, parameters)

    database.connection.execute.side_effect = inject
    if fault is not None:
        with pytest.raises(ExecutionPersistenceError) as caught:
            runner.run("total", inputs={})
        assert caught.value.job_id is not None
        assert isinstance(caught.value.__cause__, RuntimeError)
        assert not database.rows.get("final_results")
        assert bool(database.rows.get("stored_results")) == (fault != "value")
    database.connection.execute.side_effect = execute
    database.fail_commit = False
    first = runner.run("total", inputs={})
    second = runner.run("total", inputs={})
    rows = database.rows["final_results"]
    reports = [ExecutionReport.model_validate_json(row["report"]) for row in rows]
    assert len({report.job_id for report in reports}) == len(rows)
    assert first.metadata.job_id != second.metadata.job_id
    assert len(database.rows["stored_results"]) == 1
    assert len(calls) == (2 if fault == "value" else 1)
    assert second.report == reports[-1]
    second.report.nodes.clear()
    assert (
        ResultDescriptions(SQLiteStore(path)).read_report(second.metadata.job_id)
        == reports[-1]
    )
    assert reports[-1].nodes[0].outcome == "reused"
    for row, report in zip(rows, reports, strict=True):
        assert report.job_id == row["job_id"]
        description, tables = ResultDescriptions(SQLiteStore(path)).read(row["job_id"])
        assert description.metric_name == report.request.metric
        assert tables["total"].total.tolist() == ([] if empty else [7])
    if fault is not None:
        assert caught.value.job_id not in {r.job_id for r in reports}


def test_first_commit_becomes_visible_during_retained_lookup(
    schema_database: Database, tmp_path: Path
) -> None:
    path = tmp_path / "results.sqlite"
    with SQLiteStore(path) as store:
        job_id = publish_result(
            ResultDescriptions(store), publish_values(store, ("one",))
        )
    path.touch()
    committed = schema_database.rows
    schema_database.rows = {}
    execute = schema_database.connection.execute.side_effect

    def read_during_commit(statement: object, parameters: object = None) -> object:
        try:
            return execute(statement, parameters)
        except OperationalError:
            # The writer commits after this reader observes an empty schema.
            schema_database.rows = committed
            raise

    schema_database.connection.execute.side_effect = read_during_commit
    with ResultStore.open(path) as reader:
        result = reader.read_result(job_id)
    assert result.report.job_id == job_id
    assert result.tables["a"].location_id.tolist() == ["one"]


@pytest.mark.parametrize("damage", ["missing", "identity", "root"])
def test_pair_integrity_on_read(
    database: Database, tmp_path: Path, damage: str
) -> None:

    store = SQLiteStore(tmp_path / "results.sqlite")
    writer = ResultDescriptions(store)
    ref = publish_result(writer, publish_values(store, ()))
    row = database.rows["final_results"][0]
    if damage == "missing":
        del row["report"]
    else:
        report = json.loads(row["report"])
        if damage == "root":
            report["nodes"][0]["parameters"] = {"different": True}
        else:
            report["job_id"] = "a" * 32
        row["report"] = json.dumps(report)
    with pytest.raises(DamagedDataError):
        writer.read_complete(ref)


def test_execution_cannot_publish_two_results(
    database: Database, tmp_path: Path
) -> None:
    store = SQLiteStore(tmp_path / "results.sqlite")
    writer = ResultDescriptions(store)
    description = publish_values(store, ())
    first = publish_result(writer, description)
    retained = database.rows["final_results"][0]
    report = ExecutionReport.model_validate_json(retained["report"])
    with pytest.raises(ValueError, match="Duplicate"):
        writer.publish(description, report)
    assert len(database.rows["final_results"]) == 1
    assert writer.read(first)[0] == description


@pytest.mark.parametrize(
    "mismatch",
    [
        "parameters",
        "schema",
        "schema_type",
        "missing_input",
        "extra_input",
        "input_scope",
    ],
)
def test_mismatched_pair_is_not_published(
    database: Database, tmp_path: Path, mismatch: str
) -> None:
    store = SQLiteStore(tmp_path / "results.sqlite")
    writer = ResultDescriptions(store)
    description = publish_values(store, ()).model_copy(
        update={"location_inputs": retain_descriptions(store)}
    )
    first = publish_result(writer, description)
    report = publication_report(writer, description)
    root = report.nodes[0]
    changed = description.model_copy(deep=True)
    if mismatch == "parameters":
        changed.parameters["different"] = True
    elif mismatch == "schema":
        root.outputs["a"].table_schema.columns.clear()
    elif mismatch == "schema_type":
        options = root.outputs["a"].table_schema.columns[-1].checks[0].options
        assert options["ignore_na"] is True
        options["ignore_na"] = 1
    elif mismatch == "missing_input":
        del root.inputs["known_empty"]
    elif mismatch == "extra_input":
        root.inputs["other"] = root.inputs["blocks"]
    else:
        root.inputs["reference_blocks"] = root.inputs["reference_blocks"].model_copy(
            update={"provider_scope": ProviderScope(provider_id="other")}
        )
    with pytest.raises(DamagedDataError, match="disagree"):
        writer.publish(changed, report)
    assert len(database.rows["final_results"]) == 1
    assert writer.read(first)[0] == description
