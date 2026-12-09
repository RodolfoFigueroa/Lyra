"""In-process worker, queue and catalog for named job transport tests."""

from datetime import UTC, datetime
from pathlib import Path
from unittest.mock import Mock

import geopandas as gpd
import pandas as pd
import pytest
from pydantic import Field
from rq.job import Job, JobStatus
from typing_extensions import override

from lyra.sdk import (
    LocationDependency,
    LocationProvider,
    MetricParameters,
    PluginDefinition,
    metric,
)
from lyra.server.main import create_app
from lyra.server.terminal_jobs import ServerJobStore
from tests.metric_execution_helpers import schema
from tests.provider_schema_helpers import declaration, frame
from tests.worker_graph_integration_helpers import install_definitions, native_job


class Cutoff(MetricParameters):
    cutoff: int = Field(description="Walk cutoff")


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


@pytest.fixture
def named_server(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> tuple:
    calls = []

    @metric(
        name="walk",
        code_revision="1",
        description="Walk scores",
        inputs={"blocks": LocationDependency(provider="places", primary=True)},
        outputs={"scores": schema(), "map": schema(spatial=True)},
    )
    def walk(blocks: gpd.GeoDataFrame, parameters: Cutoff) -> dict[str, pd.DataFrame]:
        calls.append(parameters.cutoff)
        if parameters.cutoff < 0:
            msg = "negative cutoff"
            raise ValueError(msg)
        scores = pd.DataFrame(
            {
                "location_id": blocks.location_id,
                "row_key": "one",
                "value": parameters.cutoff,
            }
        )

        return {
            "scores": scores,
            "map": gpd.GeoDataFrame(scores.copy(), geometry=blocks.geometry),
        }

    class Places(LocationProvider):
        id = "places"
        schema = declaration()

        @override
        def existing_ids(self, ids: list[str]) -> set[str]:
            return set(ids)

        @override
        def resolve(self, ids: list[str]) -> gpd.GeoDataFrame:
            return frame().loc[lambda rows: rows.location_id.isin(ids)]

    path = tmp_path / "store"
    path.touch()
    _, runtime = install_definitions(
        tmp_path,
        monkeypatch,
        {"walk": PluginDefinition(metrics=[walk], resources={"places": Places})},
        result_store_path=path,
    )
    assert isinstance(runtime.jobs, ServerJobStore)
    runtime.jobs.initialize()
    enqueue = Mock()
    monkeypatch.setattr(runtime.jobs, "enqueue", enqueue)
    native = native_job(monkeypatch)
    native.get_status = Mock(return_value=JobStatus.QUEUED)
    native.created_at = datetime.now(UTC)
    native.key = "rq:job"
    native.args = ()
    monkeypatch.setattr(Job, "fetch", Mock(return_value=native))
    monkeypatch.setattr(runtime.jobs.connection, "ttl", Mock(return_value=60))
    runtime.config.mcp.enabled = True
    app = create_app(runtime.config, credentials=runtime.credentials)
    app.state.runtime = runtime
    return app, enqueue, native, calls


def target(cutoff: int, block: str) -> dict:
    return {
        "metric": "walk",
        "inputs": {"blocks": {"provider": "places", "ids": [block]}},
        "parameters": {"cutoff": cutoff},
    }
