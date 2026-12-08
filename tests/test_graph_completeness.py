"""Cross-layer graph audit using only in-process transports and fake storage."""

import asyncio
from pathlib import Path
from unittest.mock import Mock

import geopandas as gpd
import pandas as pd
import pandera.pandas as pa
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pandera.engines.geopandas_engine import Geometry
from pydantic import Field
from shapely.geometry import Point
from starlette.applications import Starlette
from starlette.routing import Mount

from lyra.contracts.config import JobsConfig
from lyra.contracts.dependencies import Input
from lyra.contracts.inspection import TerminalResultOutput
from lyra.contracts.jobs import JobCreateRequest, JobRunProvenance
from lyra.sdk.dependencies import Dependency
from lyra.sdk.parameters import MetricParameters
from lyra.sdk.plugin import metric
from lyra.server import job_store, job_submission, worker
from lyra.server.agent_auth import require_agent_key
from lyra.server.results import ResultService
from lyra.server.routes.jobs import router
from lyra.server.routes.results import router as results_router
from lyra.server.runtime import get_jobs, get_results
from tests.job_id_helpers import TEST_JOB_ID
from tests.queue_helpers import run_and_read
from tests.retained_job_helpers import retain
from tests.retrieval_client_helpers import NativeAPI, native_api
from tests.sqlite_helpers import database
from tests.worker_graph_integration_helpers import install, native_job

__all__ = ["database", "native_api"]
pytestmark = pytest.mark.usefixtures("worker_state", "database")

TABLE = pa.DataFrameSchema(
    {"producer_id": pa.Column(str, description="Source ID", metadata={"unit": None})},
    strict=True,
)
SPATIAL = pa.DataFrameSchema(
    {
        "producer_id": pa.Column(str, description="Source ID", metadata={"unit": None}),
        "geometry": pa.Column(
            Geometry(crs=6372),
            checks=pa.Check(lambda s: s.is_valid, name="valid_geometry"),
            description="Geometry",
            metadata={"unit": None},
        ),
    },
    strict=True,
)


class RootParameters(MetricParameters):
    year: int | None = Field(default=2024, description="Requested year")


class SourceParameters(RootParameters):
    count: int = Field(default=2, description="Producer default")


@pytest.mark.parametrize("empty", [False, True])
def test_worker_graph_to_public_consumers(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    native_api: NativeAPI,
    *,
    empty: bool,
) -> None:
    calls: list[tuple[int | None, int]] = []
    native_tables: list[gpd.GeoDataFrame] = []

    @metric(
        granularity="full",
        code_revision="1",
        name="source",
        description="Fixed region source",
        outputs={"places": SPATIAL, "counts": TABLE},
    )
    def source(parameters: SourceParameters) -> dict[str, pd.DataFrame]:
        calls.append((parameters.year, parameters.count))
        plain = pd.DataFrame({"producer_id": ["parcel-z", "parcel-a"]}, index=[42, 42])
        spatial = gpd.GeoDataFrame(
            plain, geometry=[Point(-99, 19), Point(-98, 20)], crs=4326
        ).to_crs(6372)
        if empty:
            plain, spatial = plain.iloc[:0], spatial.iloc[:0]
        native_tables.append(spatial)
        return {"places": spatial, "counts": plain}

    @metric(
        granularity="full",
        code_revision="1",
        name="upstream",
        description="Transform native geometry",
        inputs={
            "data": Dependency(
                "places",
                parameters={"year": Input("parameters.year")},
                producer="source",
            )
        },
        outputs={"transformed": SPATIAL},
    )
    def upstream(
        parameters: RootParameters, data: gpd.GeoDataFrame
    ) -> gpd.GeoDataFrame:
        assert parameters.year is None
        pd.testing.assert_frame_equal(data, native_tables[-1].reset_index(drop=True))
        assert data.crs == "EPSG:6372"
        assert data.index.tolist() == ([] if empty else [0, 1])
        copied = data.copy()
        copied.geometry = copied.geometry.translate(xoff=100)
        return copied

    @metric(
        granularity="full",
        code_revision="1",
        name="branch",
        description="Consume transformed geometry as a table",
        inputs={"data": Dependency("transformed", producer="upstream")},
        outputs={"branch_table": SPATIAL},
    )
    def branch(parameters: RootParameters, data: gpd.GeoDataFrame) -> gpd.GeoDataFrame:
        assert parameters.year is None
        if not empty:
            assert data.geometry.iloc[0].x == pytest.approx(
                native_tables[-1].geometry.iloc[0].x + 100
            )
        return data

    @metric(
        granularity="full",
        code_revision="1",
        name="root",
        description="Mixed fixed-region result",
        inputs={
            "data": Dependency(
                "branch_table", parameters={"year": None}, producer="branch"
            ),
            "same": Dependency(
                "transformed", parameters={"year": None}, producer="upstream"
            ),
            "plain": Dependency("counts", parameters={"year": None}, producer="source"),
            "different": Dependency("counts", producer="source"),
        },
        outputs={"parcels": SPATIAL, "summary": TABLE},
    )
    def root(
        parameters: RootParameters,
        data: gpd.GeoDataFrame,
        same: gpd.GeoDataFrame,
        plain: pd.DataFrame,
        different: pd.DataFrame,
    ) -> dict[str, pd.DataFrame]:
        assert parameters.year == 2024
        pd.testing.assert_frame_equal(data, same)
        assert plain is not different
        return {"parcels": data, "summary": plain}

    _plugins, runtime = install(tmp_path, monkeypatch, [root, upstream, branch, source])
    enqueue = Mock()
    monkeypatch.setattr(runtime.jobs, "enqueue", enqueue)
    payload = {}
    for job_id in ("0" * 32, TEST_JOB_ID):
        native = native_job(monkeypatch)
        native.id = job_id
        asyncio.run(
            job_submission.submit_job(
                JobCreateRequest(metric="root", inputs={}),
                catalog=runtime.catalog,
                jobs=runtime.jobs,
                job_id_factory=lambda job_id=job_id: job_id,
            )
        )
        (envelope,) = enqueue.call_args.args
        native.args = (envelope.model_dump(mode="json"),)
        payload = run_and_read(worker.run_metric_task, envelope.model_dump(mode="json"))
        payload["provenance"] = JobRunProvenance(
            accepted=envelope.accepted, execution=native.meta["execution"]
        ).model_dump(mode="json")
    assert calls == [(None, 2), (2024, 2)]
    assert enqueue.call_count == 2
    assert all(table.crs == "EPSG:6372" for table in native_tables)

    verify_public_consumers(monkeypatch, native_api, payload, empty=empty)


def verify_public_consumers(
    monkeypatch: pytest.MonkeyPatch,
    native_api: NativeAPI,
    payload: dict,
    *,
    empty: bool,
) -> None:
    app = FastAPI()
    app.include_router(router)
    app.include_router(results_router)
    store = job_store.JobStore(Mock(ttl=Mock(return_value=60)), JobsConfig())

    path = worker.require_worker_config().result_store_path
    path.touch()
    reference = {"job_id": TEST_JOB_ID, "provenance": payload["provenance"]}
    retain(path, monkeypatch, reference, jobs=store)
    service = ResultService(store, path)
    app.dependency_overrides[get_results] = lambda: service
    app.dependency_overrides[get_jobs] = lambda: store
    app.dependency_overrides[require_agent_key] = lambda: None
    with TestClient(app) as http:
        response = http.get(f"/jobs/{TEST_JOB_ID}/result")
        assert response.status_code == 200
        assert response.json() == payload
        assert http.get(f"/jobs/{TEST_JOB_ID}/result/download").json() == payload
        descriptor = http.get(f"/jobs/{TEST_JOB_ID}/result/inspection").json()
    observation = service.read_observation(TEST_JOB_ID)
    assert observation is not None
    inspection = service.inspect(observation)
    assert isinstance(inspection, TerminalResultOutput)
    assert set(inspection.outputs) == {"parcels", "summary"}
    for name, output in inspection.outputs.items():
        assert output.metadata is not None
        assert output.metadata.row_count == (0 if empty else 2)
        assert (
            output.metadata.model_dump(mode="json")
            == descriptor["outputs"][name]["metadata"]
        )
        assert output.preview == payload["outputs"][name]
    public = Starlette(routes=[Mount("/public/api", app)])
    with native_api.serve(public, monkeypatch), native_api.connect() as client:
        tables = native_api.resolve(client.results.tables(TEST_JOB_ID))
    assert set(tables) == {"parcels", "summary"}
    assert isinstance(tables["parcels"], gpd.GeoDataFrame)
    assert tables["parcels"].crs == "EPSG:6372"
    assert tables["parcels"].geometry.name == "geometry"
    for table in tables.values():
        assert table.index.tolist() == ([] if empty else [0, 1])
        assert table.producer_id.tolist() == ([] if empty else ["parcel-z", "parcel-a"])
        assert "id" not in table.columns
