"""Named HTTP scenarios from authenticated submission through retained retrieval."""

import json
from pathlib import Path
from unittest.mock import Mock

import geopandas as gpd
import httpx
import pandas as pd
import pyarrow as pa
import pytest
from rq.job import Job
from starlette.applications import Starlette
from starlette.routing import Mount

from lyra.api import AsyncLyraClient, LyraClient, MetricRunError
from lyra.contracts.errors import ResultNotFoundError, TargetSelectionError
from lyra.data.interventions import Intervention
from lyra.runtime.execution import GraphExecutionError
from lyra.server import worker
from tests.named_job_helpers import anyio_backend, named_server, target
from tests.retrieval_client_helpers import NativeAPI, native_api
from tests.sqlite_helpers import database

__all__ = ["anyio_backend", "database", "named_server", "native_api"]
pytestmark = [pytest.mark.anyio, pytest.mark.usefixtures("database", "worker_state")]


@pytest.fixture
def scenario(named_server: tuple) -> tuple:
    app, enqueue, native, calls = named_server
    client = httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app),
        base_url="http://test",
        headers={
            "Authorization": f"Bearer {app.state.runtime.credentials.agent_api_key}"
        },
    )
    return client, enqueue, native, calls


async def test_named_lifecycle(
    scenario: tuple, monkeypatch: pytest.MonkeyPatch
) -> None:
    client, enqueue, native, calls = scenario
    targets = {
        "walk_15": target(15, "a"),
        " alias ": target(15, "a"),
        "walk_30": target(30, "b"),
    }
    names = dict.fromkeys(targets, "walk")
    async with client:
        for reuse in (True, False):
            response = await client.post(
                "/jobs",
                json={
                    "targets": targets,
                    "reuse": reuse,
                    "interventions": [
                        {
                            "id": "proposal",
                            "revision": "1",
                            "catalog": "places",
                            "remove": ["closed"],
                        }
                    ],
                },
            )
            assert response.status_code == 202, response.text
            ack = response.json()
            job = ack["job_id"]
            assert ack["targets"] == names
            enqueue.assert_called_once()
            native.id = job
            native.args = (enqueue.call_args.args[0].model_dump(mode="json"),)
            enqueue.reset_mock()
            assert (await client.get(f"/jobs/{job}")).json()["targets"] == names
            assert worker.run_metric_task(native.args[0]) == {"job_id": job}
        assert sorted(calls) == [15, 15, 30, 30]
        monkeypatch.setattr(
            Job, "fetch", Mock(side_effect=AssertionError("expired queue"))
        )
        status = (await client.get(f"/jobs/{job}")).json()
        assert status["status"] == "succeeded"
        assert status["targets"] == names
        await assert_retained_targets(client, job, targets)


async def assert_retained_targets(
    client: httpx.AsyncClient, job: str, targets: dict
) -> None:
    description = (await client.get(f"/results/{job}")).json()
    result = (await client.get(f"/jobs/{job}/result")).json()
    assert result["provenance"]["execution"]["succeeded"] is True
    inspection = (await client.get(f"/jobs/{job}/result/inspection")).json()
    report = (await client.get(f"/executions/{job}/report/download")).json()
    assert report["targets"]["walk_15"] == report["targets"][" alias "]
    assert (
        report["intervention_validations"][0]["scope"]["intervention"]["id"]
        == "proposal"
    )
    for name, spec in targets.items():
        cutoff = spec["parameters"]["cutoff"]
        ids = spec["inputs"]["blocks"]["ids"]
        assert description["targets"][name]["parameters"] == {"cutoff": cutoff}
        item = result["targets"][name]
        assert item["outputs"]["scores"][0]["value"] == cutoff
        assert "scores" in item["output_metadata"]
        assert (
            inspection["targets"][name]["outputs"]["scores"]["metadata"]["row_count"]
            == 1
        )
        await assert_arrow_selections(client, job, name, ids, cutoff)


async def assert_arrow_selections(
    client: httpx.AsyncClient, job: str, name: str, ids: list[str], cutoff: int
) -> None:
    for route, query in [
        ("tables", {"output_name": "scores"}),
        ("location-inputs", {"input_name": "blocks"}),
    ]:
        url = f"/results/{job}/{route}/download"
        response = await client.get(url, params=query | {"target": name})
        assert response.headers["content-type"] == "application/vnd.apache.arrow.stream"
        rows = pa.ipc.open_stream(response.content).read_all().to_pydict()
        assert rows["location_id"] == ids
        if route == "tables":
            assert rows["value"] == [cutoff]
        assert (await client.get(url, params=query)).status_code == 422
        for missing in [
            query | {"target": "unknown"},
            dict.fromkeys(query, "missing") | {"target": name},
        ]:
            response = await client.get(url, params=missing)
            assert response.status_code == 404
            assert missing.items() <= response.json()["detail"].items()


async def test_selection_forms_and_failed_aliases(scenario: tuple) -> None:
    client, enqueue, native, _ = scenario
    spec = target(15, "a")
    async with client:
        for body in [
            spec,
            {"targets": {"only": spec}},
            {
                "targets": {
                    "finished": spec,
                    "bad": target(-1, "a"),
                    "alias": target(-1, "a"),
                }
            },
        ]:
            response = await client.post("/jobs", json=body)
            job = response.json()["job_id"]
            native.id = job
            payload = enqueue.call_args.args[0].model_dump(mode="json")
            if "bad" in body.get("targets", {}):
                with pytest.raises(GraphExecutionError):
                    worker.run_metric_task(payload)
                result = (await client.get(f"/jobs/{job}/result")).json()
                assert result["provenance"]["execution"]["succeeded"] is False
                assert result["error"]["node"] == "walk"
                assert result["error"]["target_paths"] == {
                    "bad": ["walk"],
                    "alias": ["walk"],
                }
                assert (await client.get(f"/results/{job}")).status_code == 404
                assert (
                    await client.get(f"/executions/{job}/report/download")
                ).status_code == 404
                continue
            worker.run_metric_task(payload)
            for route, query in [
                ("tables", {"output_name": "scores"}),
                ("location-inputs", {"input_name": "blocks"}),
            ]:
                url = f"/results/{job}/{route}/download"
                assert (await client.get(url, params=query)).status_code == (
                    422 if "targets" in body else 200
                )
                assert (
                    await client.get(url, params=query | {"target": "only"})
                ).status_code == (200 if "targets" in body else 422)


async def test_invalid_requests_queue_nothing(scenario: tuple) -> None:
    client, enqueue, _, _ = scenario
    spec = target(15, "a")
    async with client:
        for body in [
            {"targets": {}},
            {"targets": {"": spec}},
            {"targets": {"a": spec}, **spec},
            {"targets": {"a": spec | {"reuse": False}}},
            {"targets": {"a": spec | {"interventions": []}}},
        ]:
            assert (await client.post("/jobs", json=body)).status_code == 422
        duplicate = '{"targets":{"a":{"metric":"walk"},"a":{"metric":"walk"}}}'
        assert (
            await client.post(
                "/jobs", content=duplicate, headers={"content-type": "application/json"}
            )
        ).status_code == 422
        response = await client.post(
            "/jobs",
            json={
                "targets": {
                    "walk_15": spec,
                    "walk_30": spec | {"parameters": {"cutoff": "bad"}},
                }
            },
        )
        assert response.status_code == 422
        assert response.json()["detail"][0]["loc"] == [
            "targets",
            "walk_30",
            "parameters",
            "cutoff",
        ]
        enqueue.assert_not_called()


def test_python_named_jobs(
    named_server: tuple,
    native_api: NativeAPI,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    app, enqueue, native, _ = named_server
    public = Starlette(routes=[Mount("/public/api", app)])
    read = native_api.resolve
    with native_api.serve(public, monkeypatch), native_api.connect() as client:
        targets = {"walk_15": target(15, "a"), "walk_30": target(30, "b")}
        for requested in [targets, {"walk_15": targets["walk_15"]}]:
            handle = read(client.jobs.submit(targets=requested, reuse=False))
            job = handle.job_id
            native.id = job
            envelope = enqueue.call_args.args[0]
            assert envelope.accepted.reuse is False
            native.args = (envelope.model_dump(mode="json"),)
            assert (
                read(handle.status()).targets
                == handle.targets
                == dict.fromkeys(requested, "walk")
            )
            worker.run_metric_task(native.args[0])
            assert read(handle.wait()).status == "succeeded"
            result = read(handle.result())
            assert result.targets.keys() == requested.keys()
            assert read(client.results.inspect(job)).status == "succeeded"
            assert read(client.reports.get(job)).job_id == job
            result_file = tmp_path / "result.json"
            read(client.results.download(job, result_file))
            assert (
                json.loads(result_file.read_bytes())["targets"].keys()
                == requested.keys()
            )
            assert_client_tables(client, native_api, job, requested, tmp_path)
            with pytest.raises(TargetSelectionError):
                read(client.results.table(job, "scores"))
            with pytest.raises(ResultNotFoundError) as error:
                read(client.results.table(job, "scores", target="unknown"))
            assert error.value.target == "unknown"

        single = read(
            client.jobs.create(
                "walk", inputs=targets["walk_15"]["inputs"], parameters={"cutoff": 15}
            )
        )
        native.id = single.job_id
        worker.run_metric_task(enqueue.call_args.args[0].model_dump(mode="json"))
        assert read(client.results.table(single.job_id, "scores")).value.tolist() == [
            15
        ]

        bad = read(
            client.jobs.submit(targets=dict.fromkeys(["one", "two"], target(-1, "a")))
        )
        native.id = bad.job_id
        with pytest.raises(GraphExecutionError):
            worker.run_metric_task(enqueue.call_args.args[0].model_dump(mode="json"))
        with pytest.raises(MetricRunError) as failure:
            read(bad.result())
        assert failure.value.error["target_paths"] == {"one": ["walk"], "two": ["walk"]}

        removed = read(
            client.jobs.submit(
                targets=targets,
                interventions=[
                    Intervention(
                        id="close", revision="1", catalog="places", remove=["b"]
                    )
                ],
            )
        )
        native.id = removed.job_id
        with pytest.raises(GraphExecutionError):
            worker.run_metric_task(enqueue.call_args.args[0].model_dump(mode="json"))
        with pytest.raises(MetricRunError) as failure:
            read(removed.result())
        assert failure.value.error["target_paths"] == {"walk_30": ["walk"]}


def assert_client_tables(
    client: LyraClient | AsyncLyraClient,
    api: NativeAPI,
    job: str,
    requested: dict,
    tmp_path: Path,
) -> None:
    read = api.resolve
    for name, spec in requested.items():
        tables = read(client.result_tables(job, target=name))
        assert tables.keys() == {"scores", "map"}
        assert tables["scores"].value.tolist() == [spec["parameters"]["cutoff"]]
        blocks = read(client.results.location_input(job, "blocks", target=name))
        assert blocks.location_id.tolist() == spec["inputs"]["blocks"]["ids"]
        assert blocks.crs.to_epsg() == 4326
        arrow = tmp_path / "scores.arrow"
        read(client.results.download_table(job, "scores", arrow, target=name))
        assert (
            pa.ipc.open_stream(arrow).read_all()["value"].to_pylist()
            == tables["scores"].value.tolist()
        )
        parquet = tmp_path / "blocks.parquet"
        read(
            client.results.export_location_input_geoparquet(
                job, "blocks", parquet, target=name
            )
        )
        assert (
            gpd.read_parquet(parquet).location_id.tolist()
            == blocks.location_id.tolist()
        )
        read(client.results.download_location_input(job, "blocks", arrow, target=name))
        assert (
            pa.ipc.open_stream(arrow).read_all()["location_id"].to_pylist()
            == blocks.location_id.tolist()
        )
        read(client.results.export_geoparquet(job, "map", parquet, target=name))
        pd.testing.assert_frame_equal(gpd.read_parquet(parquet), tables["map"])


async def test_removed_named_input(scenario: tuple) -> None:
    client, enqueue, native, calls = scenario
    async with client:
        response = await client.post(
            "/jobs",
            json={
                "targets": {"west": target(15, "a"), "east": target(30, "b")},
                "interventions": [
                    {
                        "id": "close",
                        "revision": "1",
                        "catalog": "places",
                        "remove": ["b"],
                    }
                ],
            },
        )
        assert response.status_code == 202
        native.id = response.json()["job_id"]
        with pytest.raises(GraphExecutionError):
            worker.run_metric_task(enqueue.call_args.args[0].model_dump(mode="json"))
        failed = (await client.get(f"/jobs/{native.id}/result")).json()["error"]
        assert failed["target_paths"] == {"east": ["walk"]}
        assert failed["path"] == "blocks"
        assert failed["ids"] == ["b"]
        assert (await client.get(f"/results/{native.id}")).status_code == 404
        assert calls == []
