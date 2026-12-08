"""Publication owns one transaction for typed values and their references."""

import sqlite3
from copy import deepcopy
from pathlib import Path
from unittest.mock import MagicMock, Mock

import pytest
import sqlalchemy as sa
from sqlalchemy.exc import OperationalError

from lyra.contracts.results import LocationInputDescription
from lyra.runtime.location_inputs import InputBindings, InputSelection, LocationInputs
from lyra.runtime.metric_tables import MetricTables
from lyra.runtime.operation_pairs import OperationPairs
from lyra.runtime.planning.provider_registry import RegisteredProvider
from lyra.runtime.provider_records import ProviderRecords, provider_registration
from lyra.runtime.result_descriptions import (
    ComputationSelection,
    ResultDescription,
    ResultDescriptions,
)
from lyra.runtime.sqlite_store import DamagedDataError, Header, SQLiteStore
from lyra.sdk.storage_schema import empty_frame
from test_support.publication import publication_report
from tests.acquisition_helpers import acquisition_fixture
from tests.metric_execution_helpers import schema
from tests.provider_schema_helpers import frame
from tests.result_description_helpers import publish_values
from tests.sqlite_helpers import Database, database, schema_database

__all__ = ["database", "schema_database"]


def prior_result(
    store: SQLiteStore, provider: RegisteredProvider
) -> tuple[ResultDescription, InputSelection]:
    records = ProviderRecords(store)
    values = provider.schema.validate(frame())
    records.publish(provider, values.iloc[:1])
    selection = InputSelection(
        registration=provider_registration(provider),
        description=LocationInputDescription(
            kind="provider",
            provider_scope=provider.scope,
            table_schema=provider.schema.metadata,
            availability="available",
        ),
        records=("a",),
    )
    inputs = LocationInputs(store)
    prior_key = inputs.publish(selection)
    prior = publish_values(store, ("prior",)).model_copy(
        update={
            "location_inputs": InputBindings(
                names=("places",), selections={"places": (prior_key,)}
            )
        }
    )
    return prior, selection


def write_inputs(
    store: SQLiteStore,
    connection: sa.Connection,
    provider: RegisteredProvider,
    selection: InputSelection,
) -> InputBindings:
    records = ProviderRecords(store)
    values = provider.schema.validate(frame())
    inputs = LocationInputs(store)
    pair = Header(
        value_key="pairs",
        node_id="operation",
        output_scope="location",
        owner_scope=provider.scope,
        target_scope=provider.scope,
    )
    records.publish(provider, values.iloc[1:], connection=connection)
    assert set(
        records.lookup(
            provider, ["a", "b"], required=True, connection=connection
        ).location_id
    ) == {"a", "b"}
    pairs = OperationPairs(store)
    pairs.publish(((pair, ("a", "b")),), {"a": ("b",)}, connection=connection)
    assert pairs.lookup(pair, ("a", "b"), connection=connection) == {
        "a": ("b",),
        "b": (),
    }
    store.publish_intervention_validation("validated", connection=connection)
    assert store.has_intervention_validation("validated", connection=connection)
    key = inputs.publish(
        selection.model_copy(update={"records": ("a", "b")}),
        connection=connection,
    )
    return InputBindings(names=("places",), selections={"places": (key,)})


def write_metric(
    store: SQLiteStore,
    connection: sa.Connection,
    prior: ResultDescription,
    bindings: InputBindings,
) -> ResultDescription:
    tables = MetricTables(store)
    metrics = tuple(
        store.layout.descriptions[v.registration_key] for v in prior.outputs.values()
    )
    metric = Header(
        value_key="new",
        node_id="metric",
        output_scope="location",
        owner_scope=prior.outputs["a"].owner_scope,
    )
    tables.publish(
        ((metric, ("empty",)),),
        {r.output_name: empty_frame(schema()) for r in metrics},
        {r.output_name: r.storage_description() for r in metrics},
        location_inputs={metric.value_key: bindings},
        connection=connection,
    )
    assert tables.verify(connection, metric, ("empty",), metrics) == bindings
    new = ComputationSelection(value_key=metric.value_key, groups=("empty",))
    return prior.model_copy(
        update={
            "location_inputs": InputBindings(),
            "input_computations": (new,),
            "outputs": {
                name: v.model_copy(update={"computations": (*v.computations, new)})
                for name, v in prior.outputs.items()
            },
        }
    )


@pytest.mark.parametrize("fail", [False, True])
def test_typed_publication(
    schema_database: Database,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    *,
    fail: bool,
) -> None:
    path = tmp_path / "values"
    store = SQLiteStore(path)
    prepared, _ = acquisition_fixture(Mock())
    provider = prepared.provider
    prior, selection = prior_result(store, provider)
    writer = ResultDescriptions(store)
    report = publication_report(writer, prior)
    prior_id = writer.publish(prior, publication_report(writer, prior))
    before = deepcopy(schema_database.rows)

    def publish() -> None:
        with store.transaction() as connection, monkeypatch.context() as patch:
            patch.setattr(
                schema_database.engine.connect,
                "side_effect",
                AssertionError("second connection"),
            )
            bindings = write_inputs(store, connection, provider, selection)
            selected = write_metric(store, connection, prior, bindings)
            if fail:
                report.nodes[0].outputs["a"].table_schema.columns.clear()
            writer.publish(selected, report, connection=connection)

    if fail:
        with pytest.raises(DamagedDataError, match="report disagree"):
            publish()
        assert schema_database.rows == before
    else:
        publish()
    with SQLiteStore(path, read_only=True) as reader:
        results = ResultDescriptions(reader)
        assert results.read(prior_id)[1]["a"].location_id.tolist() == ["prior"]
        assert reader.has_intervention_validation("validated") == (not fail)
        if not fail:
            assert results.read(report.job_id)[1]["b"].empty
            assert results.input_bindings(report.job_id).names == ("places",)


def test_absent_store_lookups(
    database: Database, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "absent" / "values.sqlite"
    missing = sqlite3.OperationalError("unable to open database file")
    missing.sqlite_errorcode = sqlite3.SQLITE_CANTOPEN
    reader = MagicMock()
    reader.connect.side_effect = OperationalError(None, None, missing)

    def engine(url: sa.URL, **_options: object) -> MagicMock:
        return reader if url.query.get("mode") == "ro" else database.engine

    monkeypatch.setattr(sa, "create_engine", engine)
    with SQLiteStore(path) as store:
        prepared, _ = acquisition_fixture(Mock())
        provider = prepared.provider
        metric = Header(
            value_key="metric", node_id="metric", output_scope="unpartitioned"
        )
        pair = Header(
            value_key="pairs",
            node_id="operation",
            output_scope="location",
            owner_scope=provider.scope,
            target_scope=provider.scope,
        )
        assert MetricTables(store).lookup(metric) is None
        assert OperationPairs(store).lookup(pair, ("a",)) is None
        assert ProviderRecords(store).lookup(provider, ["a"]).empty
        assert not store.has_intervention_validation("validation")
        with pytest.raises(DamagedDataError):
            MetricTables(store).lookup(metric, required=True)
    database.engine.connect.assert_not_called()
    assert not path.parent.exists()
