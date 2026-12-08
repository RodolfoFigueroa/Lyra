"""Benchmark workloads preserve storage sharing and complete mixed selections."""

import json
from pathlib import Path
from unittest.mock import Mock

import pytest

from lyra.contracts.metric_scope import Granularity
from lyra.runtime.local import LocalRunner
from lyra.runtime.result_store import ResultStore
from lyra.runtime.sqlite_schema import Registration
from test_support.retained_input_workloads import retained_inputs, retained_workload
from tests.geoparquet_integration_helpers import assert_both_clients, assert_exports
from tests.sqlite_helpers import Database, database

__all__ = ["database"]
pytestmark = pytest.mark.usefixtures("database")


@pytest.mark.parametrize("policy", ["full", "per_location"])
def test_shared_membership_and_dense_pairs(
    tmp_path: Path,
    database: Database,
    policy: Granularity,
    subtests: pytest.Subtests,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    work = retained_workload(derived=True, policy=policy, target_count=4)
    path = tmp_path / "results.sqlite"
    runner = LocalRunner.from_definitions(
        {"bench": work.plugin}, result_store_path=path
    )
    fresh = runner.run("root", inputs=retained_inputs(2, 3))
    work.calls.clear()
    mixed = runner.run("root", inputs=retained_inputs(3, 3))
    expected = {"s2"} if policy == "per_location" else {"s0", "s1", "s2"}
    assert [ids for name, ids in work.calls if name == "root"] == [frozenset(expected)]
    before = {name: len(rows) for name, rows in database.rows.items()}
    work.calls.clear()
    reused = runner.run("root", inputs=retained_inputs(3, 3))
    assert work.calls == []
    # Explicit storage requirements: repetitions share values and memberships;
    # only the per-execution final publication may grow.
    assert {
        name: len(rows)
        for name, rows in database.rows.items()
        if name != "final_results"
    } == {name: count for name, count in before.items() if name != "final_results"}
    selections = [
        json.loads(row["description"]) for row in database.rows["input_selections"]
    ]
    # Distinct memberships share the registered schema across partitions.
    provider_keys = {
        row["registration_key"] for row in database.rows["storage_registrations"]
    }
    for selection in selections:
        assert selection["registration_key"] in provider_keys
        assert "registration" not in selection
        assert "table_schema" not in selection["description"]
    shared = [selection for selection in selections if "r0" in selection["records"]]
    assert len(shared) == 1
    assert set(shared[0]["records"]) == {"r0", "r1", "r2"}
    registrations = [
        Registration.model_validate_json(row["description"])
        for row in database.rows["storage_registrations"]
    ]
    for registration in registrations:
        rows = database.rows["data_" + registration.table_key]
        if registration.kind == "provider":
            assert len(rows) == 10  # Three sources, three references and four targets.
        if registration.kind == "operation":
            assert all("geometry" not in row for row in rows)
    path.touch()
    with ResultStore.open(path) as reader:
        for result in (fresh, mixed, reused):
            assert_exports(reader, result.metadata.job_id, tmp_path)
        assert work.calls == []
        assert len({result.metadata.job_id for result in (fresh, mixed, reused)}) == 3
        pairs = reader.read_location_input(mixed.metadata.job_id, "targets")
        assert len(pairs) == 12
        assert set(zip(pairs.source_location_id, pairs.location_id, strict=True)) == {
            (f"s{i}", f"t{j}") for i in range(3) for j in range(4)
        }
        assert len(reader.read_location_input(mixed.metadata.job_id, "reference")) == 3

    assert_both_clients(
        path, [fresh, mixed, reused], monkeypatch, subtests, exports_only=True
    )
    assert work.calls == []


def test_changed_registration_preserves_captured_inputs(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "results.sqlite"
    original = retained_workload(derived=False)
    runner = LocalRunner.from_definitions(
        {"bench": original.plugin}, result_store_path=path
    )
    first = runner.run("root", inputs=retained_inputs(2, 3))
    changed = retained_workload(derived=False, revision="2")
    runner = LocalRunner.from_definitions(
        {"bench": changed.plugin}, result_store_path=path
    )
    second = runner.run("root", inputs=retained_inputs(2, 3))
    path.touch()
    monkeypatch.setattr(
        runner, "run", Mock(side_effect=AssertionError("No execution on read"))
    )
    with ResultStore.open(path) as reader:
        for result, revision in [(first, "1"), (second, "2")]:
            assert_exports(reader, result.metadata.job_id, tmp_path)
            description = reader.describe_result(result.metadata.job_id)
            assert (
                description.location_inputs["main"].provider_scope.code_revision
                == revision
            )
            assert set(
                reader.read_location_input(result.metadata.job_id, "main").location_id
            ) == {"s0", "s1"}
