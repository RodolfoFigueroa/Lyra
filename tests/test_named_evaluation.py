from pathlib import Path

import pandas as pd
import pytest
from pydantic import Field

from lyra.runtime.execution import GraphExecutionError
from lyra.runtime.local import LocalRunner
from lyra.sdk import Dependency, Input, PluginDefinition, metric
from lyra.sdk.parameters import MetricParameters
from tests.cache_helpers import SCHEMA


class Cutoff(MetricParameters):
    cutoff: int = Field(15, description="Score cutoff")


class Limit(MetricParameters):
    limit: int = Field(15, description="Travel time limit")


def accessibility(
    path: Path, calls: list[tuple[str, int]], *, forward: bool, fail: bool = False
) -> LocalRunner:
    @metric(name="travel_times", description="Travel times", outputs={"times": SCHEMA})
    def travel_times(parameters: Limit) -> pd.DataFrame:
        calls.append(("travel", parameters.limit))
        if fail and parameters.limit == 15:
            msg = "Travel failed"
            raise ValueError(msg)
        return pd.DataFrame({"value": [parameters.limit]})

    @metric(
        name="accessibility",
        description="Accessibility score",
        inputs={
            "times": Dependency(
                "times",
                producer="travel_times",
                parameters={"limit": Input("parameters.cutoff")} if forward else {},
            )
        },
        outputs={"scores": SCHEMA},
    )
    def score(times: pd.DataFrame, parameters: Cutoff) -> pd.DataFrame:
        calls.append(("score", parameters.cutoff))
        return times + parameters.cutoff

    return LocalRunner.from_definitions(
        {"example": PluginDefinition(metrics=[travel_times, score])},
        result_store_path=path,
    )


@pytest.mark.parametrize("forward", [True, False])
def test_named_parameters_and_aliases(tmp_path: Path, *, forward: bool) -> None:
    calls = []
    runner = accessibility(tmp_path / "store", calls, forward=forward)
    default = {"metric": "accessibility"}
    with runner.session() as session:
        result = session.evaluate(
            targets={
                " alias ": default,
                "walk_15": default | {"parameters": {"cutoff": 15}},
                "walk_30": default | {"parameters": {"cutoff": 30}},
            },
            reuse=False,
        )
        single = session.evaluate(targets={"only": default}, reuse=False)
    assert single.targets["only"].tables["scores"].value.item() == 30
    assert result.report.targets.keys() == result.targets.keys()
    first = result.report.targets[" alias "]
    assert first == result.report.targets["walk_15"]
    second = result.report.targets["walk_30"]
    assert first != second
    nodes = {node.use_id: node for node in result.report.nodes}
    assert (
        nodes[first].inputs["times"].source_use_id
        != nodes[second].inputs["times"].source_use_id
    ) is forward
    assert calls == [
        ("travel", 15),
        ("score", 15),
        *([("travel", 30)] if forward else []),
        ("score", 30),
        ("travel", 15),
        ("score", 15),
    ]
    assert result.targets["walk_30"].tables["scores"].value.item() == (
        60 if forward else 45
    )
    result.targets[" alias "].tables["scores"].loc[0, "value"] = -1
    assert result.targets["walk_15"].tables["scores"].value.item() == 30
    assert not (tmp_path / "store").exists()


def test_shared_failure_paths_and_skipped_targets(tmp_path: Path) -> None:
    calls = []
    runner = accessibility(tmp_path / "store", calls, forward=True, fail=True)
    with runner.session() as session, pytest.raises(GraphExecutionError) as caught:
        session.evaluate(
            targets={
                "finished": {"metric": "travel_times", "parameters": {"limit": 7}},
                "walk": {"metric": "accessibility"},
                "skipped": {"metric": "accessibility", "parameters": {"cutoff": 30}},
                "direct": {"metric": "travel_times"},
            }
        )
    assert calls == [("travel", 7), ("travel", 15)]
    assert caught.value.target_paths == {
        "direct": ("travel_times",),
        "walk": ("accessibility", "travel_times"),
    }
    assert "Travel failed" in str(caught.value)
    assert not (tmp_path / "store").exists()


@pytest.mark.parametrize(
    "kwargs",
    [
        {},
        {"targets": {}},
        {"targets": {"": {"metric": "accessibility"}}},
        {"metric": "accessibility", "targets": {"a": {"metric": "travel_times"}}},
        {"inputs": {}, "targets": {"a": {"metric": "travel_times"}}},
        {"parameters": {}, "targets": {"a": {"metric": "travel_times"}}},
        {"targets": {"a": {"metric": "travel_times", "interventions": []}}},
        {"targets": {"a": {"metric": "travel_times", "reuse": False}}},
        {"targets": {"a": {"metric": "travel_times"}, "b": {"metric": "missing"}}},
    ],
)
def test_reject_invalid_request_before_handlers(tmp_path: Path, kwargs: dict) -> None:
    calls = []
    runner = accessibility(tmp_path / "store", calls, forward=False)
    with (
        runner.session() as session,
        pytest.raises(ValueError, match=r"(?i)target|metric|request"),
    ):
        session.evaluate(**kwargs)
    assert calls == []
