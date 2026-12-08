import math
from pathlib import Path

import pandas as pd
import pytest

from test_support.parallel_diamond import GRID_SIDE, QUAD_SEGS, runner
from tests.sqlite_helpers import database

__all__ = ["database"]


@pytest.mark.usefixtures("database")
def test_cold_geometry_diamond_at_both_limits(tmp_path: Path) -> None:
    outputs = []
    for limit in (1, 2):
        with runner(tmp_path / str(limit), limit).session() as session:
            result = session.evaluate("rings")
            outputs.append(result.tables["area"])
            assert sorted(
                node.node_id
                for node in result.report.nodes
                if node.outcome == "executed"
            ) == ["inner", "outer", "rings", "sites"]

    pd.testing.assert_frame_equal(outputs[0], outputs[1], check_exact=True)
    # Each buffer is a regular polygon inscribed in its circle.
    sides = 4 * QUAD_SEGS
    unit_area = sides * math.sin(math.tau / sides) / 2
    assert outputs[0].area.item() == pytest.approx(
        GRID_SIDE**2 * (2**2 - 1) * unit_area
    )
