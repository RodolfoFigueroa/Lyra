import ast
import json
import sys
from pathlib import Path

import geopandas as gpd
import pytest
from city_example import create_plugin
from city_example.__main__ import main, resource_config, run_chapter, selection
from city_example.checkpoints import checkpoint
from city_example.data import CITY_REVISION, load_streets
from city_example.provider import CityBlockProvider, CityStreetProvider
from shapely.geometry import LineString

from lyra.contracts.errors import LocationProviderContractError
from lyra.data.interventions import Intervention
from lyra.runtime.execution import GraphExecutionError
from lyra.runtime.local import LocalRunner
from lyra.runtime.planning.preparation import PreparationError
from lyra.sdk.plugin_cli import render_manifest


def _runner(tmp_path: Path, chapter: int = 8) -> LocalRunner:
    return LocalRunner.from_definitions(
        {"city": checkpoint(chapter) if chapter < 6 else create_plugin()},
        resource_config=resource_config(chapter),
        result_store_path=tmp_path / "results.sqlite3",
    )


@pytest.mark.usefixtures("require_duckdb_spatial")
@pytest.mark.parametrize("chapter", range(1, 9))
def test_city_checkpoints(chapter: int, tmp_path: Path) -> None:
    tables = run_chapter(chapter, result_store_path=tmp_path / "results.sqlite3")
    assert all(not frame.empty for frame in tables.values())


@pytest.mark.usefixtures("require_duckdb_spatial")
def test_city_cache_checkpoint_starts_fresh_on_each_invocation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(sys, "argv", ["city_example", "7"])

    for _ in range(2):
        main()
        output = capsys.readouterr()
        summary = json.loads(output.out)["summary"]
        assert [row["location_id"] for row in summary] == [
            "block-1",
            "block-2",
            "block-empty",
        ]

        lines = output.err.splitlines()
        for node in ("city_block_maintenance", "city_streets_for_blocks"):
            assert [
                line.removeprefix(f"{node} ")
                for line in lines
                if line.startswith(f"{node} ")
            ] == ["executed", "mixed", "reused"]
        assert "  selector: skipped query: skipped mapping: skipped" in lines
        proposal = ast.literal_eval(lines[-1].removeprefix("With proposal: "))
        assert proposal == [
            {
                "location_id": "block-1",
                "row_key": "summary",
                "allocated_length_m": 250.0,
                "maintenance_length_m": 150.0,
            }
        ]

    assert not (tmp_path / ".lyra").exists()


def test_city_data_does_not_depend_on_working_directory(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    assert load_streets().location_id.tolist() == [
        "street-1",
        "street-2",
        "street-3",
    ]
    assert run_chapter(1, result_store_path=tmp_path / "results.sqlite3")[
        "lengths"
    ].length_m.tolist() == [100.0, 200.0, 300.0]


@pytest.mark.usefixtures("require_duckdb_spatial")
def test_city_selected_checkpoint_preserves_deduplicated_order(tmp_path: Path) -> None:
    table = (
        _runner(tmp_path, chapter=2)
        .run(
            "city_street_lengths",
            inputs={"streets": selection("street", "street-3", "street-1", "street-3")},
        )
        .tables["lengths"]
    )
    assert table.to_dict("records") == [
        {"location_id": "street-3", "row_key": "street", "length_m": 300.0},
        {"location_id": "street-1", "row_key": "street", "length_m": 100.0},
    ]


@pytest.mark.usefixtures("require_duckdb_spatial")
def test_city_direct_and_dependency_results_match(tmp_path: Path) -> None:
    request = {
        "streets": selection("street", "street-3", "street-1"),
        "parameters": {"condition_threshold": 40},
    }
    direct = _runner(tmp_path / "direct", chapter=3)
    graph = _runner(tmp_path / "graph", chapter=4)
    expected = direct.run(
        "city_street_maintenance",
        inputs={k: v for k, v in request.items() if k != "parameters"},
        parameters=request.get("parameters"),
    ).tables["maintenance"]
    actual = graph.run(
        "city_street_maintenance",
        inputs={k: v for k, v in request.items() if k != "parameters"},
        parameters=request.get("parameters"),
    ).tables["maintenance"]
    assert actual.equals(expected)
    assert actual.maintenance_length_m.tolist() == [0.0, 100.0]


@pytest.mark.usefixtures("require_duckdb_spatial")
def test_city_blocks_allocate_crossing_street_and_keep_empty_block(
    tmp_path: Path,
) -> None:
    runner = _runner(tmp_path)
    table = runner.run(
        "city_block_maintenance",
        inputs={"blocks": selection("block", "block-2", "block-empty", "block-1")},
        parameters={"condition_threshold": 90},
    ).tables["summary"]
    assert table.location_id.tolist() == ["block-2", "block-empty", "block-1"]
    assert table.allocated_length_m.tolist() == [400.0, 0.0, 200.0]
    assert table.maintenance_length_m.tolist() == [400.0, 0.0, 200.0]
    empty = runner.run(
        "city_block_maintenance",
        inputs={"blocks": selection("block", "block-empty")},
    ).tables["summary"]
    assert empty.to_dict("records") == [
        {
            "location_id": "block-empty",
            "row_key": "summary",
            "allocated_length_m": 0.0,
            "maintenance_length_m": 0.0,
        }
    ]


@pytest.mark.usefixtures("require_duckdb_spatial")
def test_city_canonical_selection_is_union_without_aggregation(tmp_path: Path) -> None:
    runner = _runner(tmp_path)
    table = runner.run(
        "city_street_maintenance",
        inputs={"streets": selection("block", "block-1", "block-2")},
    ).tables["maintenance"]
    assert table.location_id.tolist() == ["street-1", "street-2", "street-3"]
    assert table.maintenance_length_m.tolist() == [100.0, 0.0, 300.0]
    empty = runner.run(
        "city_street_maintenance", inputs={"streets": selection("block", "block-empty")}
    ).tables["maintenance"]
    assert empty.empty
    assert empty.columns.tolist() == table.columns.tolist()
    assert empty.dtypes.equals(table.dtypes)


@pytest.mark.usefixtures("require_duckdb_spatial")
def test_city_per_location_caching_and_spatial_intervention(tmp_path: Path) -> None:
    runner = _runner(tmp_path)
    first = runner.run(
        "city_block_maintenance",
        inputs={"blocks": selection("block", "block-1", "block-2")},
    )
    second = runner.run(
        "city_block_maintenance",
        inputs={"blocks": selection("block", "block-1", "block-2", "block-empty")},
    )
    third = runner.run(
        "city_block_maintenance",
        inputs={"blocks": selection("block", "block-1", "block-2", "block-empty")},
    )
    first_outcomes = {node.node_id: node.outcome for node in first.report.nodes}
    second_outcomes = {node.node_id: node.outcome for node in second.report.nodes}
    third_outcomes = {node.node_id: node.outcome for node in third.report.nodes}
    assert first_outcomes["city_block_maintenance"] == "executed"
    assert second_outcomes["city_block_maintenance"] == "mixed"
    assert second_outcomes["city_streets_for_blocks"] == "mixed"
    assert second_outcomes["city_street_maintenance"] == "skipped"
    assert third_outcomes["city_block_maintenance"] == "reused"
    assert third_outcomes["city_streets_for_blocks"] == "reused"

    proposed = gpd.GeoDataFrame(
        {"location_id": ["street-new"], "condition_score": [10.0]},
        geometry=[LineString([(500025, 2100000), (500025, 2100050)])],
        crs="EPSG:32614",
    )
    scenario = runner.run(
        "city_block_maintenance",
        inputs={"blocks": selection("block", "block-1")},
        interventions=[
            Intervention(
                catalog="city_streets", id="new-lane", revision="1", add=proposed
            )
        ],
    ).tables["summary"]
    assert scenario.to_dict("records") == [
        {
            "location_id": "block-1",
            "row_key": "summary",
            "allocated_length_m": 250.0,
            "maintenance_length_m": 150.0,
        }
    ]


def test_city_rejects_invalid_threshold_before_acquisition(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def forbidden_setup(_self: CityStreetProvider) -> None:
        pytest.fail("Preparation must reject this request before acquisition")

    monkeypatch.setattr(CityStreetProvider, "setup", forbidden_setup)
    runner = _runner(tmp_path)
    with pytest.raises(PreparationError):
        runner.run(
            "city_street_maintenance",
            inputs={"streets": selection("street", "street-1")},
            parameters={"condition_threshold": 101},
        )


@pytest.mark.usefixtures("require_duckdb_spatial")
def test_city_unknown_id_fails_with_resolution_context(tmp_path: Path) -> None:
    runner = _runner(tmp_path)
    with pytest.raises(GraphExecutionError) as error:
        runner.run(
            "city_street_lengths", inputs={"streets": selection("street", "missing")}
        )
    assert isinstance(error.value.__cause__, LocationProviderContractError)


def test_city_manifest_does_not_acquire_data(monkeypatch: pytest.MonkeyPatch) -> None:
    def forbidden_setup(_self: CityStreetProvider) -> None:
        pytest.fail("Manifest generation must not acquire resources")

    monkeypatch.setattr(CityStreetProvider, "setup", forbidden_setup)
    project = Path(__file__).parents[1] / "examples/city-plugin"
    assert render_manifest(project)


def test_city_providers_declare_the_bundled_revision() -> None:
    for provider in (CityStreetProvider, CityBlockProvider):
        assert {origin.revision for origin in provider.origins} == {CITY_REVISION}
