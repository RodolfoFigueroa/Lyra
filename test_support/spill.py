"""Travel times for every ordered pair of stops on a fixed line."""

from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd
import pandera.pandas as pa

from lyra.runtime.local import LocalRunner
from lyra.sdk import Dependency, PluginDefinition, metric

STOPS = 1000
BUDGETS = {"ram": 128 * 1024**2, "spill": 1024**2}


@dataclass
class TravelTrace:
    invocations: int = 0


def runner(path: Path, budget: int, trace: TravelTrace) -> LocalRunner:
    stops = np.arange(STOPS, dtype=np.int64)
    routes = pa.DataFrameSchema(
        {
            name: pa.Column(int, description="Column", metadata={"unit": None})
            for name in ("origin", "destination", "minutes")
        },
        strict=True,
    )
    scalar = pa.DataFrameSchema(
        {"value": pa.Column(int, description="Column", metadata={"unit": None})},
        strict=True,
    )

    @metric(
        name="travel_times",
        description="One minute between stops",
        outputs={"routes": routes},
    )
    def travel_times() -> pd.DataFrame:
        trace.invocations += 1
        origin = np.repeat(stops, STOPS)
        destination = np.tile(stops, STOPS)
        return pd.DataFrame(
            {
                "origin": origin,
                "destination": destination,
                "minutes": np.abs(origin - destination),
            }
        )

    inputs = {"routes": Dependency("routes", producer="travel_times")}

    @metric(
        name="longest",
        description="Longest trip in minutes",
        inputs=inputs,
        outputs={"summary": scalar},
    )
    def longest(routes: pd.DataFrame) -> pd.DataFrame:
        return pd.DataFrame({"value": [routes.minutes.max()]})

    @metric(
        name="adjacent",
        description="Number of directed one-minute trips",
        inputs=inputs,
        outputs={"summary": scalar},
    )
    def adjacent(routes: pd.DataFrame) -> pd.DataFrame:
        return pd.DataFrame({"value": [(routes.minutes == 1).sum()]})

    return LocalRunner.from_definitions(
        {"transit": PluginDefinition(metrics=[travel_times, longest, adjacent])},
        result_store_path=path,
        session_cache_bytes=budget,
    )
