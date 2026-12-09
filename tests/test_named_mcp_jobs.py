"""Named scenarios submitted through MCP and reopened through their handoffs."""

import json
from collections.abc import AsyncIterator

import httpx
import pyarrow as pa
import pytest

from lyra.contracts.inspection import MAX_INSPECTION_BYTES
from lyra.runtime.execution import GraphExecutionError
from lyra.server import worker
from tests.mcp_helpers import mcp_headers, tool_call_payload
from tests.named_job_helpers import anyio_backend, named_server, target
from tests.sqlite_helpers import database

__all__ = ["anyio_backend", "database", "named_server"]
pytestmark = [pytest.mark.anyio, pytest.mark.usefixtures("database", "worker_state")]


@pytest.fixture
async def client(named_server: tuple) -> AsyncIterator[httpx.AsyncClient]:
    app = named_server[0]
    mcp = app.state.mcp_app
    async with (
        mcp.router.lifespan_context(mcp),
        httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://testserver"
        ) as http,
    ):
        yield http


async def call(client: httpx.AsyncClient, name: str, arguments: dict) -> dict:
    response = await client.post(
        "/mcp/", json=tool_call_payload(name, arguments), headers=mcp_headers()
    )
    response.raise_for_status()
    assert len(response.content) <= MAX_INSPECTION_BYTES
    return response.json()["result"]


async def success(client: httpx.AsyncClient, name: str, arguments: dict) -> dict:
    result = await call(client, name, arguments)
    assert not result["isError"], result
    return result["structuredContent"]


async def download(client: httpx.AsyncClient, url: str) -> httpx.Response:
    assert (await client.get(url)).status_code == 401
    response = await client.get(url, headers=mcp_headers())
    response.raise_for_status()
    return response


@pytest.mark.parametrize("named", [True, False], ids=["named", "single"])
async def test_retained_handoffs(
    client: httpx.AsyncClient, named_server: tuple, *, named: bool
) -> None:
    _, enqueue, native, calls = named_server
    targets = {
        "walk_15": target(15, "a"),
        " [] /&雪 ": target(15, "a"),
        "[]": target(30, "b"),
        "walk_30_alias": target(30, "b"),
    }
    if named:
        tool, args = "lyra_run_targets", {"targets": targets}
    else:
        tool, args = "lyra_run_metric", targets["walk_15"]
    interventions = [
        {"id": "proposal", "revision": "1", "catalog": "places", "remove": ["closed"]}
    ]
    for options in [{}, {"reuse": False}]:
        ack = await success(
            client, tool, args | options | {"interventions": interventions}
        )
        job = {"job_id": ack["job_id"]}
        assert ack == job | {"next_tool": "lyra_get_job_result"}
        enqueue.assert_called_once()
        envelope = enqueue.call_args.args[0]
        assert envelope.accepted.reuse is options.get("reuse", True)
        native.id = ack["job_id"]
        native.args = (envelope.model_dump(mode="json"),)
        enqueue.reset_mock()
        queued = (await success(client, ack["next_tool"], job))["result"]
        assert queued["status"] == "queued"
        if named:
            assert queued["targets"] == dict.fromkeys(targets, "walk")
        worker.run_metric_task(native.args[0])

    assert sorted(calls) == ([15, 15, 30, 30] if named else [15, 15])
    await assert_published(
        client, job, targets if named else {"walk_15": args}, named=named
    )


async def assert_published(
    client: httpx.AsyncClient, job: dict, targets: dict, *, named: bool
) -> None:
    inspection = (await success(client, "lyra_get_job_result", job))["result"]
    assert inspection["status"] == "succeeded"
    description = (await success(client, "lyra_describe_result", job))["result"][
        "description"
    ]
    report = (await success(client, "lyra_inspect_report", job))["result"]["report"]
    assert (
        report["intervention_validations"][0]["scope"]["intervention"]["id"]
        == "proposal"
    )
    handoff = await success(client, "lyra_download_result", job)
    complete = (await download(client, handoff["lyra_api"]["url"])).json()
    if named:
        assert report["targets"]["walk_15"] == report["targets"][" [] /&雪 "]
        outputs = [
            output
            for item in inspection["targets"].values()
            for output in item["outputs"].values()
        ]
        assert (
            sum(
                item["metadata"]["row_count"] - item["truncation"]["omitted_rows"]
                for item in outputs
            )
            <= 5
        )
        assert sum(len(item["metadata"]["summary"]) for item in outputs) <= 20
    for name, spec in targets.items():
        cutoff = spec["parameters"]["cutoff"]
        selected = {"target": name} if named else {}
        preview = inspection["targets"][name] if named else inspection
        metadata = description["targets"][name] if named else description
        result = complete["targets"][name] if named else complete
        scores = preview["outputs"]["scores"]
        assert scores["metadata"]["row_count"] == 1
        if scores["preview"]:
            assert scores["preview"][0]["value"] == cutoff
        else:
            assert scores["truncation"]["omitted_rows"] == 1
        assert metadata["parameters"]["cutoff"] == cutoff
        assert result["outputs"]["scores"][0]["value"] == cutoff
        await assert_arrow_handoffs(client, job | selected, spec)


async def assert_arrow_handoffs(
    client: httpx.AsyncClient, selection: dict, spec: dict
) -> None:
    for tool, selector in [
        ("lyra_download_table", {"output_name": "scores"}),
        ("lyra_download_location_input", {"input_name": "blocks"}),
    ]:
        link = await success(client, tool, selection | selector)
        assert link == selection | selector | {"download_url": link["download_url"]}
        url = httpx.URL(link["download_url"])
        assert dict(url.params) == {
            k: v for k, v in (selection | selector).items() if k != "job_id"
        }
        stream = await download(client, link["download_url"])
        assert stream.headers["content-type"] == "application/vnd.apache.arrow.stream"
        rows = pa.ipc.open_stream(stream.content).read_all().to_pydict()
        assert rows["location_id"] == spec["inputs"]["blocks"]["ids"]
        if "output_name" in selector:
            assert rows["value"] == [spec["parameters"]["cutoff"]]


async def test_named_selection_errors(
    client: httpx.AsyncClient, named_server: tuple
) -> None:
    _, enqueue, native, _ = named_server
    ack = await success(
        client, "lyra_run_targets", {"targets": {"only": target(15, "a")}}
    )
    job = {"job_id": ack["job_id"]}
    native.id = ack["job_id"]
    worker.run_metric_task(enqueue.call_args.args[0].model_dump(mode="json"))
    for tool, selector in [
        ("lyra_download_table", {"output_name": "scores"}),
        ("lyra_download_location_input", {"input_name": "blocks"}),
    ]:
        for query, code in [
            (selector, "invalid_target_selection"),
            (selector | {"target": "unknown"}, "result_not_found"),
            (
                dict.fromkeys(selector, "missing") | {"target": "only"},
                "result_not_found",
            ),
        ]:
            result = await call(client, tool, job | query)
            assert result["isError"]
            detail = result["structuredContent"]["error"]
            assert (job | query | {"code": code}).items() <= detail.items()


async def test_invalid_submissions(
    client: httpx.AsyncClient, named_server: tuple
) -> None:
    spec = target(15, "a")
    for arguments in [
        {},
        {"targets": {}},
        {"targets": {"": spec}},
        {"metric": "walk", "targets": {"only": spec}},
    ]:
        assert (await call(client, "lyra_run_targets", arguments))["isError"]
    for invalid in [
        {"parameters": {"cutoff": "bad"}},
        {"metric": "unknown"},
        {"interventions": []},
        {"reuse": False},
    ]:
        result = await call(
            client,
            "lyra_run_targets",
            {"targets": {"valid": spec, "walk_30": spec | invalid}},
        )
        assert result["isError"]
        assert "walk_30" in result["content"][0]["text"]
        if "parameters" in invalid:
            assert result["structuredContent"]["error"]["details"][0]["loc"] == [
                "targets",
                "walk_30",
                "parameters",
                "cutoff",
            ]
    # Send raw JSON because constructing a dict would erase the duplicate.
    body = json.dumps(
        tool_call_payload("lyra_run_targets", {"targets": {"walk_30": spec}})
    )
    entry = f'"walk_30": {json.dumps(spec)}'
    duplicate = await client.post(
        "/mcp/",
        headers=mcp_headers() | {"Content-Type": "application/json"},
        content=body.replace(entry, f"{entry}, {entry}"),
    )
    error = duplicate.json()["result"]
    assert error["isError"]
    assert "walk_30" in error["content"][0]["text"]
    named_server[1].assert_not_called()


@pytest.mark.parametrize("removed", [False, True])
async def test_failed_named_inspection(
    client: httpx.AsyncClient, named_server: tuple, *, removed: bool
) -> None:
    _, enqueue, native, _ = named_server
    ack = await success(
        client,
        "lyra_run_targets",
        (
            {
                "targets": {"west": target(15, "a"), "east": target(30, "b")},
                "interventions": [
                    {
                        "id": "close",
                        "revision": "1",
                        "catalog": "places",
                        "remove": ["b"],
                    }
                ],
            }
            if removed
            else {"targets": dict.fromkeys(["bad", "alias"], target(-1, "a"))}
        ),
    )
    native.id = ack["job_id"]
    with pytest.raises(GraphExecutionError):
        worker.run_metric_task(enqueue.call_args.args[0].model_dump(mode="json"))
    failed = (await success(client, "lyra_get_job_result", {"job_id": ack["job_id"]}))[
        "result"
    ]
    assert failed["status"] == "failed"
    assert failed["error"]["target_paths"] == (
        {"east": ["walk"]} if removed else {"bad": ["walk"], "alias": ["walk"]}
    )


async def test_large_target_preserves_inspection_budget(
    client: httpx.AsyncClient, named_server: tuple
) -> None:
    _, enqueue, native, _ = named_server
    name = "x" * (MAX_INSPECTION_BYTES // 2)
    ack = await success(
        client, "lyra_run_targets", {"targets": {name: target(15, "a")}}
    )
    job = {"job_id": ack["job_id"]}
    native.id = ack["job_id"]
    worker.run_metric_task(enqueue.call_args.args[0].model_dump(mode="json"))
    result = await call(client, "lyra_get_job_result", job)
    assert result["isError"]
    assert result["structuredContent"]["error"]["code"] == "result_response_too_large"
    for tool in ["lyra_describe_result", "lyra_inspect_report"]:
        preview = (await success(client, tool, job))["result"]
        assert preview["kind"] == "preview"
        full = (await download(client, preview["download_url"])).json()
        assert name in full["targets"]
    for tool, selector in [
        ("lyra_download_table", {"output_name": "scores"}),
        ("lyra_download_location_input", {"input_name": "blocks"}),
    ]:
        result = await call(client, tool, job | {"target": name} | selector)
        assert result["isError"]
