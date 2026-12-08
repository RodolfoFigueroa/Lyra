"""Internal endpoint definitions and transport-independent response validation."""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Generic, TypeVar, Unpack

from pydantic import TypeAdapter, ValidationError

from lyra.api.client.base import parse_retry_after, service_unavailable_error
from lyra.api.exceptions import DownloadError, JobNotReadyError, ServiceUnavailableError
from lyra.contracts.admin import InstalledPluginListResponse
from lyra.contracts.data_types import DataTypesResponse
from lyra.contracts.discovery import MetricInspection, MetricSummary
from lyra.contracts.inspection import ResultInspection
from lyra.contracts.job_paths import job_path
from lyra.contracts.jobs import (
    AdminJobDetail,
    JobCreateRequest,
    JobCreateResponse,
    JobLifecycleStatus,
    JobListResponse,
    JobStatusInfo,
    NamedJobCreateRequest,
    NamedJobCreateResponse,
    TerminalJobResult,
)
from lyra.contracts.observability import (
    AdminStatusResponse,
    CatalogSummaryResponse,
    ConfigSummaryResponse,
    LivenessResponse,
    QueueSummary,
    ReadinessResponse,
    WorkerDetail,
    WorkersResponse,
)
from lyra.contracts.reports import (
    ExecutionReport,
    ExecutionReportInspection,
    NamedExecutionReport,
)
from lyra.contracts.results import (
    NamedJobDescription,
    ResultDescription,
)
from lyra.contracts.retrieval_errors import decode_error
from lyra.contracts.retrieval_paths import (
    location_input_download_path,
    report_download_path,
    report_inspection_path,
    result_description_path,
    table_download_path,
)

if TYPE_CHECKING:
    from lyra.api.options import JobTargets, MetricOptions

_ResponseT = TypeVar("_ResponseT")


@dataclass(frozen=True)
class DownloadSpec:
    """An authenticated binary download and its expected media type."""

    path: str
    operation: str
    content_type: str


def get_table_download(
    job_id: str, output_name: str, *, target: str | None = None
) -> DownloadSpec:
    """Return the shared Arrow operation for native reads and saved files."""
    return DownloadSpec(
        table_download_path(job_id, output_name, target=target),
        "download table",
        "application/vnd.apache.arrow.stream",
    )


def get_location_input_download(
    job_id: str, input_name: str, *, target: str | None = None
) -> DownloadSpec:
    """Return the shared input Arrow operation for native reads and saved files."""
    return DownloadSpec(
        location_input_download_path(job_id, input_name, target=target),
        "download location input",
        "application/vnd.apache.arrow.stream",
    )


def validate_content_type(actual: str, expected: str | None, operation: str) -> None:
    """Validate a successful binary response before conversion or file writes.

    Raises:
        DownloadError: If the response has an unexpected media type.
    """
    if expected is not None and actual.partition(";")[0].strip().lower() != expected:
        message = f"Failed to {operation}: expected {expected}, received {actual!r}."
        raise DownloadError(message)


def result_download_path(job_id: str) -> str:
    """Return the validated result download path."""
    return f"{job_path(job_id)}/result/download"


@dataclass(frozen=True)
class RequestSpec(Generic[_ResponseT]):
    """A JSON operation, including its response contract."""

    method: str
    path: str
    operation: str
    adapter: TypeAdapter[_ResponseT]
    authenticated: bool = True
    accepted_statuses: tuple[int, ...] = (200,)
    params: dict[str, Any] | None = None
    json_body: dict[str, Any] | None = None
    require_json: bool = False
    pending_result: bool = False


def check_status(
    status: int,
    text: str,
    retry_after: str | None,
    *,
    operation: str,
    accepted_statuses: tuple[int, ...] = (200,),
) -> None:
    """Validate HTTP status, raising ServiceUnavailableError for structured 503s.

    Raises:
        DownloadError: If the status or error body is unexpected.
    """
    if status in accepted_statuses:
        return
    err = f"Failed to {operation}. HTTP {status}: {text}"
    try:
        payload = json.loads(text)
    except ValueError:
        payload = None
    if isinstance(payload, dict):
        domain_error = decode_error(payload.get("detail", payload), status=status)
        if domain_error is not None:
            raise domain_error
    unavailable = service_unavailable_error(payload, retry_after)
    if unavailable is not None:
        unavailable.retryable = unavailable.retryable and status in {
            429,
            500,
            502,
            503,
            504,
        }
        raise unavailable
    raise DownloadError(
        err,
        retryable=status in {429, 500, 502, 503, 504},
        retry_after_seconds=parse_retry_after(retry_after),
    )


def decode_response(
    spec: RequestSpec[_ResponseT],
    text: str,
) -> _ResponseT:
    """Decode and validate a response body with operation context.

    Returns:
        The typed response.

    Raises:
        DownloadError: If JSON decoding or model validation fails.
    """
    try:
        return spec.adapter.validate_json(text)
    except ValidationError as exc:
        err = f"Failed to {spec.operation}: invalid JSON response."
        raise DownloadError(err) from exc


def raise_pending(text: str, *, operation: str) -> None:
    """Validate a pending result response and raise its typed observation.

    Raises:
        DownloadError: If the pending response is malformed or terminal.
        JobNotReadyError: For a valid active status snapshot.
    """
    message = f"Failed to {operation}: invalid JSON response."
    try:
        snapshot = JobStatusInfo.model_validate_json(text)
    except ValueError as exc:
        raise DownloadError(message) from exc
    if snapshot.status not in {"queued", "running"}:
        raise DownloadError(message)
    raise JobNotReadyError(snapshot)


def _validate_response(
    spec: RequestSpec[_ResponseT],
    status: int,
    text: str,
    content_type: str,
    retry_after: str | None,
) -> _ResponseT:
    """Apply the endpoint's status, content type, and response contract.

    Returns:
        The typed response.

    Raises:
        DownloadError: If a result response was not JSON.
    """
    if status == 202 and spec.pending_result:
        if "application/json" not in content_type:
            message = f"Failed to {spec.operation}: response was not JSON."
            raise DownloadError(message)
        raise_pending(text, operation=spec.operation)
    check_status(
        status,
        text,
        retry_after,
        operation=spec.operation,
        accepted_statuses=spec.accepted_statuses,
    )
    if spec.require_json and "application/json" not in content_type:
        err = f"Failed to {spec.operation}: response was not JSON."
        raise DownloadError(err)
    return decode_response(spec, text)


def validate_response(
    spec: RequestSpec[_ResponseT],
    status: int,
    text: str,
    content_type: str,
    retry_after: str | None,
) -> _ResponseT:
    """Validate a response and explain potentially accepted submissions.

    Returns:
        The typed response.

    Raises:
        DownloadError: If the transport response is unsuccessful or invalid.
        ServiceUnavailableError: If the server reports structured unavailability.
    """
    try:
        return _validate_response(spec, status, text, content_type, retry_after)
    except (DownloadError, ServiceUnavailableError) as exc:
        if (
            spec.method == "POST"
            and spec.path == "jobs"
            and (status >= 500 or status in {202, 408})
        ):
            exc.args = (
                (
                    f"{exc} The job may have been accepted; "
                    "another submission may duplicate it."
                ),
            )
        raise


def get_liveness() -> RequestSpec[LivenessResponse]:
    """Return the request specification to fetch liveness."""
    return RequestSpec(
        "GET",
        "live",
        "fetch liveness",
        TypeAdapter(LivenessResponse),
        authenticated=False,
    )


def get_readiness() -> RequestSpec[ReadinessResponse]:
    """Return the request specification to fetch readiness."""
    return RequestSpec(
        "GET",
        "ready",
        "fetch readiness",
        TypeAdapter(ReadinessResponse),
        authenticated=False,
        accepted_statuses=(200, 503),
    )


def create_job(
    metric: str | None,
    *,
    targets: JobTargets | None = None,
    **options: Unpack[MetricOptions],
) -> RequestSpec[JobCreateResponse | NamedJobCreateResponse]:
    """Return the validated request for either submission form."""
    payload = {key: value for key, value in options.items() if key != "interventions"}
    if targets is None:
        for key in ("inputs", "parameters"):
            if payload.get(key) is None:
                payload[key] = {}
        body = JobCreateRequest.model_validate({"metric": metric, **payload})
    else:
        if metric is not None:
            payload["metric"] = metric
        body = NamedJobCreateRequest.model_validate({"targets": targets, **payload})
    response: type[JobCreateResponse | NamedJobCreateResponse] = (
        JobCreateResponse if targets is None else NamedJobCreateResponse
    )
    return RequestSpec(
        "POST",
        "jobs",
        "create job",
        TypeAdapter(response),
        accepted_statuses=(202,),
        json_body=body.model_dump(exclude_unset=True),
    )


def get_job(job_id: str) -> RequestSpec[JobStatusInfo]:
    """Return the request specification to fetch job."""
    return RequestSpec("GET", job_path(job_id), "fetch job", TypeAdapter(JobStatusInfo))


def list_admin_jobs(
    *,
    limit: int = 50,
    status: JobLifecycleStatus,
    offset: int = 0,
) -> RequestSpec[JobListResponse]:
    """Return the request specification to list admin jobs."""
    params: dict[str, Any] = {"limit": limit}
    params.update(status=status, offset=offset)
    return RequestSpec(
        "GET",
        "admin/jobs",
        "list admin jobs",
        TypeAdapter(JobListResponse),
        params=params,
    )


def get_admin_job(job_id: str) -> RequestSpec[AdminJobDetail]:
    """Return the request specification to fetch admin job."""
    return RequestSpec(
        "GET",
        f"admin/{job_path(job_id)}",
        "fetch admin job",
        TypeAdapter(AdminJobDetail),
    )


def list_plugins() -> RequestSpec[InstalledPluginListResponse]:
    """Return the request specification to list installed plugins."""
    return RequestSpec(
        "GET",
        "admin/plugins",
        "list installed plugins",
        TypeAdapter(InstalledPluginListResponse),
    )


def get_admin_status() -> RequestSpec[AdminStatusResponse]:
    """Return the request specification to fetch admin status."""
    return RequestSpec(
        "GET", "admin/status", "fetch admin status", TypeAdapter(AdminStatusResponse)
    )


def get_admin_config_summary() -> RequestSpec[ConfigSummaryResponse]:
    """Return the request specification to fetch admin config summary."""
    return RequestSpec(
        "GET",
        "admin/config-summary",
        "fetch admin config summary",
        TypeAdapter(ConfigSummaryResponse),
    )


def get_admin_catalog() -> RequestSpec[CatalogSummaryResponse]:
    """Return the request specification to fetch admin catalog."""
    return RequestSpec(
        "GET",
        "admin/catalog",
        "fetch admin catalog",
        TypeAdapter(CatalogSummaryResponse),
    )


def get_admin_workers() -> RequestSpec[WorkersResponse]:
    """Return the request specification to fetch admin workers."""
    return RequestSpec(
        "GET", "admin/workers", "fetch admin workers", TypeAdapter(WorkersResponse)
    )


def get_admin_worker(worker_name: str) -> RequestSpec[WorkerDetail]:
    """Return the request specification to fetch admin worker."""
    return RequestSpec(
        "GET",
        f"admin/workers/{worker_name}",
        "fetch admin worker",
        TypeAdapter(WorkerDetail),
    )


def get_admin_queue() -> RequestSpec[QueueSummary]:
    """Return the request specification to fetch admin queue."""
    return RequestSpec(
        "GET", "admin/queue", "fetch admin queue", TypeAdapter(QueueSummary)
    )


def get_job_result(job_id: str) -> RequestSpec[TerminalJobResult]:
    """Return the request specification to fetch job result."""
    return RequestSpec(
        "GET",
        f"{job_path(job_id)}/result",
        "fetch job result",
        TypeAdapter(TerminalJobResult),
        require_json=True,
        pending_result=True,
    )


def get_result_inspection(job_id: str) -> RequestSpec[ResultInspection]:
    """Return the request specification to fetch result inspection."""
    return RequestSpec(
        "GET",
        f"{job_path(job_id)}/result/inspection",
        "fetch result inspection",
        TypeAdapter(ResultInspection),
        accepted_statuses=(200, 202),
        require_json=True,
    )


def get_result_description(
    job_id: str,
) -> RequestSpec[ResultDescription | NamedJobDescription]:
    """Return the complete retained-description request."""
    return RequestSpec(
        "GET",
        result_description_path(job_id),
        "describe result",
        TypeAdapter(ResultDescription | NamedJobDescription),
        require_json=True,
    )


def get_data_types() -> RequestSpec[DataTypesResponse]:
    """Return the request specification to fetch data types."""
    return RequestSpec(
        "GET",
        "data-types",
        "fetch data types",
        TypeAdapter(DataTypesResponse),
        authenticated=False,
    )


def get_metrics(
    *, query: str = "", offset: int = 0, limit: int = 50
) -> RequestSpec[list[MetricSummary]]:
    """Return the request specification to fetch metrics."""
    return RequestSpec(
        "GET",
        "metrics",
        "fetch metrics",
        TypeAdapter(list[MetricSummary]),
        params={"query": query, "offset": offset, "limit": limit},
        authenticated=False,
    )


def get_metric(metric_name: str) -> RequestSpec[MetricInspection]:
    """Return the request specification to fetch metric."""
    return RequestSpec(
        "GET",
        f"metrics/{metric_name}",
        "fetch metric",
        TypeAdapter(MetricInspection),
        authenticated=False,
    )


def get_report(job_id: str) -> RequestSpec[ExecutionReport | NamedExecutionReport]:
    """Return the complete report download request with model validation."""
    return RequestSpec(
        "GET",
        report_download_path(job_id),
        "get report",
        TypeAdapter(ExecutionReport | NamedExecutionReport),
        require_json=True,
    )


def get_report_inspection(job_id: str) -> RequestSpec[ExecutionReportInspection]:
    """Return the bounded retained-report inspection request."""
    return RequestSpec(
        "GET",
        report_inspection_path(job_id),
        "inspect report",
        TypeAdapter(ExecutionReportInspection),
        require_json=True,
    )
