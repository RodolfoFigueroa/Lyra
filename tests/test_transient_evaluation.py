from copy import deepcopy
from pathlib import Path
from unittest.mock import Mock

import pytest

from lyra.data.interventions import Intervention
from lyra.runtime.execution import GraphExecutionError, GraphExecutor
from lyra.runtime.planning.preparation import prepare_execution
from lyra.runtime.results import EvaluationResult
from test_support.location_operations import Places
from tests.location_cache_graph import SELECTION, setup_graph
from tests.sqlite_helpers import Database, database

__all__ = ["database"]


def change() -> Intervention:
    return Intervention(catalog="cache_source", id="plan", revision="1", remove=["x"])


@pytest.mark.parametrize("populated", [True, False])
def test_transient_graph_leaves_store_untouched(
    tmp_path: Path,
    database: Database,
    monkeypatch: pytest.MonkeyPatch,
    *,
    populated: bool,
) -> None:
    membership = Mock(return_value={"x"})

    def existing_ids(_self: Places, ids: list[str]) -> set[str]:
        return membership(ids)

    monkeypatch.setattr(Places, "existing_ids", existing_ids)
    runner, _, _, events, _, broken = setup_graph(tmp_path)
    if populated:
        runner.run("root", inputs=SELECTION, interventions=[change()])
        events.clear()
    rows = deepcopy(database.rows)
    commits = database.commits
    with runner.session() as session:
        broken[0] = True
        with pytest.raises(GraphExecutionError) as caught:
            session.evaluate(
                "root", inputs=SELECTION, interventions=[change()], reuse=False
            )
        assert caught.value.node == "consume"
        assert events == ["make", "source", "a"]
        assert database.rows == rows
        broken[0] = False
        events.clear()
        membership.reset_mock()
        result = session.evaluate(
            "root",
            inputs=SELECTION,
            parameters={"label": "b"},
            interventions=[change()],
            reuse=False,
        )
        assert events == ["make", "source", "b"]
        membership.assert_called_once_with(["x"])
        assert result.report.intervention_validations[0].membership_lookup == "executed"
        providers = [node for node in result.report.nodes if node.kind == "provider"]
        assert providers
        assert all(node.outcome == "executed" for node in providers)
        assert result.report.job_id != caught.value.job_id
        events.clear()
        membership.reset_mock()
        again = session.evaluate(
            "root",
            inputs=SELECTION,
            parameters={"label": "b"},
            interventions=[change()],
        )
        assert events == (["b"] if populated else ["make", "source", "b"])
        assert membership.call_count == (0 if populated else 1)
        assert again.report.job_id != result.report.job_id
        result.tables["root"].loc[0, "value"] = 42
        assert again.tables["root"].value.tolist() == [1]
    assert result.report.request.parameters == {"label": "b"}
    assert result.tables["root"].value.tolist() == [42]
    assert database.rows == rows
    assert database.commits == commits
    assert not (tmp_path / "results.sqlite3").exists()
    with pytest.raises(RuntimeError, match="closed"):
        session.evaluate("root")


def test_result_owns_tables_and_report_apart_from_publication_evidence(
    tmp_path: Path, database: Database
) -> None:
    runner, _, _, _, seen, _ = setup_graph(tmp_path)
    plan = prepare_execution(runner.catalog, {"metric": "root", "inputs": SELECTION})
    executor = GraphExecutor(runner.catalog, Mock())
    fresh = executor.execute(plan, transient=True, reuse=False)
    other = executor.execute(plan, transient=True)
    assert fresh.completions == other.completions
    result = EvaluationResult.from_outcome(fresh)
    result.tables["root"].loc[0, "value"] = 50
    result.report.nodes.clear()
    seen[0].loc[:, "count"] = 77
    assert fresh.outputs["root"].value.tolist() == [1]
    assert fresh.report_state.complete().nodes
    assert fresh.capture is not None
    assert {batch.node for batch, _, _ in fresh.capture.metrics.values()} == {
        "root",
        "consume",
        "source",
    }
    assert [groups for _, groups in fresh.capture.operations.values()] == [
        {"0": ("0",)}
    ]
    captured = next(item for item in fresh.metric_inputs if item.node == "consume")
    assert captured.locations["location"].frame["count"].tolist() == [2]
    assert not database.rows


def test_named_targets_share_intervention_validation_and_inputs(
    tmp_path: Path, database: Database, monkeypatch: pytest.MonkeyPatch
) -> None:
    membership = Mock(return_value={"x"})

    def existing_ids(_self: Places, ids: list[str]) -> set[str]:
        return membership(ids)

    monkeypatch.setattr(Places, "existing_ids", existing_ids)
    runner, _, _, events, _, _ = setup_graph(tmp_path)
    target = {"metric": "root", "inputs": SELECTION}
    with runner.session() as session:
        result = session.evaluate(
            targets={"a": target, "b": target | {"parameters": {"label": "b"}}},
            interventions=[change()],
            reuse=False,
        )
    membership.assert_called_once_with(["x"])
    assert events == ["make", "source", "a", "b"]
    assert result.targets["a"].tables["root"].value.tolist() == [1]
    assert result.targets["b"].tables["root"].value.tolist() == [1]
    assert len(result.report.intervention_validations) == 1
    assert not database.rows
