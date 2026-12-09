"""Verify the public examples using the bundled GeoParquet datasets."""

from pathlib import Path

import geopandas as gpd
import pytest
from city_example import create_plugin
from city_example.__main__ import resource_config, run_chapter, selection
from city_example.checkpoints import checkpoint
from shapely.geometry import LineString

from lyra.contracts.reports import ExecutionReport
from lyra.data.interventions import Intervention
from lyra.runtime.local import LocalRunner

pytestmark = pytest.mark.usefixtures("require_duckdb_spatial")


def make_runner(tmp_path: Path, chapter: int = 8) -> LocalRunner:
    return LocalRunner.from_definitions(
        {"city": checkpoint(chapter) if chapter < 6 else create_plugin()},
        resource_config=resource_config(chapter),
        result_store_path=tmp_path / "results.sqlite3",
    )


@pytest.mark.parametrize("chapter", range(1, 9))
def test_checkpoint(chapter: int, tmp_path: Path) -> None:
    """Every runnable chapter produces identified, validated tables."""
    tables = run_chapter(chapter, result_store_path=tmp_path / "results.sqlite3")
    assert all(not table.empty for table in tables.values())


def test_block_allocation(tmp_path: Path) -> None:
    """Allocate the crossing street once across its two blocks."""
    tables = (
        make_runner(tmp_path)
        .run(
            "city_block_maintenance",
            inputs={"blocks": selection("block", "block-1", "block-2", "block-empty")},
        )
        .tables
    )
    assert tables["summary"].to_dict("records") == [
        {
            "location_id": "block-1",
            "row_key": "summary",
            "allocated_length_m": 200.0,
            "maintenance_length_m": 100.0,
        },
        {
            "location_id": "block-2",
            "row_key": "summary",
            "allocated_length_m": 400.0,
            "maintenance_length_m": 300.0,
        },
        {
            "location_id": "block-empty",
            "row_key": "summary",
            "allocated_length_m": 0.0,
            "maintenance_length_m": 0.0,
        },
    ]


def test_threshold_boundary_and_order(tmp_path: Path) -> None:
    """Equality does not trigger maintenance, and selection order is retained."""
    table = (
        make_runner(tmp_path)
        .run(
            "city_street_maintenance",
            inputs={"streets": selection("street", "street-3", "street-1")},
            parameters={"condition_threshold": 40},
        )
        .tables["maintenance"]
    )
    assert table.location_id.tolist() == ["street-3", "street-1"]
    assert table.maintenance_length_m.tolist() == [0.0, 100.0]


def test_dependency_refactoring_preserves_calculation(tmp_path: Path) -> None:
    """The graph chapter preserves the direct adapter's result."""
    request = {"streets": selection("street", "street-3", "street-1")}
    direct = make_runner(tmp_path / "direct", chapter=3)
    graph = make_runner(tmp_path / "graph", chapter=4)
    assert (
        direct.run("city_street_maintenance", inputs=request)
        .tables["maintenance"]
        .equals(
            graph.run("city_street_maintenance", inputs=request).tables["maintenance"]
        )
    )


def test_per_location_caching_and_spatial_intervention(tmp_path: Path) -> None:
    """Overlapping block runs reuse cached locations and discover new streets."""
    runner = make_runner(tmp_path)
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

    def outcomes(report: ExecutionReport) -> dict[str, str]:
        return {node.node_id: node.outcome for node in report.nodes}

    assert outcomes(first.report)["city_block_maintenance"] == "executed"
    assert outcomes(second.report)["city_block_maintenance"] == "mixed"
    assert outcomes(second.report)["city_streets_for_blocks"] == "mixed"
    assert outcomes(second.report)["city_street_maintenance"] == "skipped"
    assert outcomes(third.report)["city_block_maintenance"] == "reused"
    assert outcomes(third.report)["city_streets_for_blocks"] == "reused"

    proposed = gpd.GeoDataFrame(
        {"location_id": ["street-new"], "condition_score": [10.0]},
        geometry=[LineString([(500025, 2100000), (500025, 2100050)])],
        crs="EPSG:32614",
    )
    intervention = Intervention(
        catalog="city_streets",
        id="new-lane",
        revision="1",
        add=proposed,
    )
    updated = runner.run(
        "city_block_maintenance",
        inputs={"blocks": selection("block", "block-1")},
        interventions=[intervention],
    ).tables["summary"]
    assert updated.to_dict("records") == [
        {
            "location_id": "block-1",
            "row_key": "summary",
            "allocated_length_m": 250.0,
            "maintenance_length_m": 150.0,
        }
    ]
