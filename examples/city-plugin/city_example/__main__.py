"""Run a tutorial checkpoint from the example project's environment."""

import argparse
import json
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import TYPE_CHECKING

import geopandas as gpd
from shapely.geometry import LineString

from city_example.checkpoints import checkpoint
from city_example.data import blocks_path, streets_path
from lyra.data.interventions import Intervention
from lyra.data.results import NativeOutputs
from lyra.runtime.local import LocalRunner
from lyra.sdk import ResourceConfig

if TYPE_CHECKING:
    from typing import TextIO

    from lyra.contracts.reports import ExecutionReport
    from lyra.runtime.results import RunResult


# docs:start cache_report
def print_outcomes(
    label: str,
    report: "ExecutionReport",
    stream: "TextIO",
) -> None:
    """Show which graph nodes and spatial operation stages ran."""
    print(f"=== {label} ===", file=stream)
    for node in report.nodes:
        print(node.node_id, node.outcome, file=stream)
        if node.operation is not None:
            op = node.operation
            print(
                "  selector:",
                op.selector,
                "query:",
                op.target_query,
                "mapping:",
                op.mapping,
                file=stream,
            )


# docs:end cache_report


# docs:start cache_proposal
def _run_proposal(runner: LocalRunner) -> "RunResult":
    """Evaluate a new street inside block-1.

    Returns:
        The block summary and report for the proposal.
    """
    proposed = gpd.GeoDataFrame(
        {"location_id": ["street-new"], "condition_score": [10.0]},
        geometry=[LineString([(500025, 2100000), (500025, 2100050)])],
        crs="EPSG:32614",
    )
    proposal = Intervention(
        catalog="city_streets", id="new-lane", revision="1", add=proposed
    )
    return runner.run(
        "city_block_maintenance",
        inputs={"blocks": {"provider": "city_blocks", "ids": ["block-1"]}},
        interventions=[proposal],
    )


# docs:end cache_proposal


# docs:start cache_runs
def run_caching_demo(runner: LocalRunner, *, stream: "TextIO") -> "RunResult":
    """Run the cache comparison and report the proposed street.

    Returns:
        The result of the overlapping block request.
    """
    pair = {
        "blocks": {"provider": "city_blocks", "ids": ["block-1", "block-2"]},
    }
    all_blocks = {
        "blocks": {
            "provider": "city_blocks",
            "ids": ["block-1", "block-2", "block-empty"],
        }
    }
    first = runner.run("city_block_maintenance", inputs=pair)
    print_outcomes("Run 1 (cold)", first.report, stream)
    second = runner.run("city_block_maintenance", inputs=all_blocks)
    print_outcomes("Run 2 (overlapping)", second.report, stream)
    third = runner.run("city_block_maintenance", inputs=all_blocks)
    print_outcomes("Run 3 (cached)", third.report, stream)
    scenario = _run_proposal(runner)
    proposal_rows = scenario.tables["summary"].to_dict("records")
    print("With proposal:", proposal_rows, file=stream)
    return second


# docs:end cache_runs


def resource_config(chapter: int) -> dict[str, ResourceConfig]:
    """Return explicit GeoParquet resource bindings needed through a chapter."""
    if chapter == 1:
        return {}
    config = {"city_streets": ResourceConfig(config={"path": streets_path()})}
    if chapter >= 5:
        config["city_blocks"] = ResourceConfig(config={"path": blocks_path()})
    return config


def run_chapter(
    chapter: int, *, result_store_path: Path | None = None
) -> NativeOutputs:
    """Execute the chapter's demonstrated request.

    Returns:
        Validated DataFrames for the checkpoint.
    """
    runner = LocalRunner.from_definitions(
        {"city": checkpoint(chapter)},
        resource_config=resource_config(chapter),
        result_store_path=result_store_path,
    )
    if chapter == 1:
        return runner.run("city_street_lengths", inputs={}).tables
    if chapter == 7:
        return run_caching_demo(runner, stream=sys.stderr).tables
    if chapter == 6:
        return runner.run(
            "city_block_maintenance",
            inputs={"blocks": selection("block", "block-1", "block-2", "block-empty")},
        ).tables
    unit, ids = (
        ("street", ["street-3", "street-1"])
        if chapter < 5
        else ("block", ["block-1", "block-2"])
    )
    metric_name = "city_street_lengths" if chapter == 2 else "city_street_maintenance"
    result = runner.run(metric_name, inputs={"streets": selection(unit, *ids)})
    if chapter == 8:
        sys.stderr.write(result.report.model_dump_json(indent=2) + "\n")
    return result.tables


def selection(unit: str, *ids: str) -> dict[str, object]:
    """Return an ID selection for the example's collection."""
    return {
        "provider": {"street": "city_streets", "block": "city_blocks"}[unit],
        "ids": list(ids),
    }


def main() -> None:
    """Print named table records for one runnable tutorial chapter."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("chapter", type=int, nargs="?", default=6, choices=range(1, 9))
    chapter = parser.parse_args().chapter
    if chapter == 7:
        with TemporaryDirectory() as scratch:
            tables = run_chapter(
                chapter, result_store_path=Path(scratch) / "results.sqlite3"
            )
    else:
        tables = run_chapter(chapter)
    sys.stdout.write(
        json.dumps(
            {name: table.to_dict("records") for name, table in tables.items()}, indent=2
        )
        + "\n"
    )


if __name__ == "__main__":
    main()
