"""Fixed planar point grid and independent inner and outer buffer calculations."""

from collections.abc import Callable
from pathlib import Path

import numpy as np
import pandas as pd
import pandera.pandas as pa
import shapely

from lyra.runtime.local import LocalRunner
from lyra.sdk import Dependency, PluginDefinition, metric

GRID_SIDE = 128
QUAD_SEGS = 16


def runner(path: Path, max_parallel_metrics: int) -> LocalRunner:
    indices = np.arange(GRID_SIDE**2)
    grid = pd.DataFrame({"x": indices % GRID_SIDE, "y": indices // GRID_SIDE})
    coords = pa.DataFrameSchema(
        {
            "x": pa.Column(int, description="Column", metadata={"unit": None}),
            "y": pa.Column(int, description="Column", metadata={"unit": None}),
        },
        strict=True,
    )
    area = pa.DataFrameSchema(
        {"area": pa.Column(float, description="Column", metadata={"unit": None})},
        strict=True,
    )

    @metric(name="sites", description="Planar point grid", outputs={"coords": coords})
    def sites() -> pd.DataFrame:
        return grid

    def branch(name: str, radius: float) -> Callable[..., pd.DataFrame]:
        @metric(
            name=name,
            description="Sum of site buffer areas",
            inputs={"coords": Dependency("coords", producer="sites")},
            outputs={"area": area},
        )
        def buffer_area(coords: pd.DataFrame) -> pd.DataFrame:
            points = shapely.points(coords.x, coords.y)
            buffers = shapely.buffer(points, radius, quad_segs=QUAD_SEGS)
            return pd.DataFrame({"area": [shapely.area(buffers).sum()]})

        return buffer_area

    @metric(
        name="rings",
        description="Sum of site annulus areas",
        inputs={name: Dependency("area", producer=name) for name in ("inner", "outer")},
        outputs={"area": area},
    )
    def rings(inner: pd.DataFrame, outer: pd.DataFrame) -> pd.DataFrame:
        return outer - inner

    return LocalRunner.from_definitions(
        {
            "buffers": PluginDefinition(
                metrics=[sites, branch("inner", 1), branch("outer", 2), rings]
            )
        },
        result_store_path=path,
        max_parallel_metrics=max_parallel_metrics,
    )
