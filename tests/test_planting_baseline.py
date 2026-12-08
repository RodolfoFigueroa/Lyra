import tempfile
from pathlib import Path

import pandas as pd
import pytest
from geopandas.testing import assert_geodataframe_equal

from test_support.planting import PlantingTrace, plans, runner
from tests.sqlite_helpers import database

__all__ = ["database"]


@pytest.mark.usefixtures("database")
@pytest.mark.parametrize("size", [100, 1000])
def test_planting_reuse(
    size: int, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path))
    trace = PlantingTrace()
    local = runner(tmp_path / "results", trace)
    original, swap = plans(size)
    with local.session() as session:
        cold = original.evaluate(session)
        assert sorted(
            tree for batch in trace.canopy_batches for tree in batch
        ) == sorted(f"tree-{i}" for i in range(size))
        assert len(trace.shade_inputs) == 1
        trace.canopy_batches.clear()
        trace.shade_inputs.clear()
        repeat = original.evaluate(session)
        assert not trace.canopy_batches
        assert not trace.shade_inputs
        pd.testing.assert_frame_equal(repeat.tables["area"], cold.tables["area"])
        changed = swap.evaluate(session)
        # Both plans must fit in session RAM for this benchmark.
        assert not list(tmp_path.glob("lyra-spill-*"))
        assert trace.canopy_batches == [[f"tree-{size}"]]
        assert len(trace.shade_inputs) == 1
        crowns = (
            trace.shade_inputs.pop().sort_values("location_id").reset_index(drop=True)
        )
        assert set(crowns.location_id) == {f"tree-{i}" for i in range(1, size + 1)}
        area = changed.tables["area"].square_metres.item()
        assert area == pytest.approx(crowns.geometry.union_all().area)
        assert (
            cold.tables["area"].square_metres.item() < area < crowns.geometry.area.sum()
        )

    with local.session() as fresh:
        reference = swap.evaluate(fresh, reuse=False)
        assert_geodataframe_equal(
            crowns,
            trace.shade_inputs.pop().sort_values("location_id").reset_index(drop=True),
        )
        pd.testing.assert_frame_equal(changed.tables["area"], reference.tables["area"])
