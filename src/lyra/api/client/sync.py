"""Synchronous consumer and administrator clients for the Lyra HTTP API."""

from __future__ import annotations

import time
from importlib import import_module
from typing import (
    TYPE_CHECKING,
    Generic,
    Self,
    TypeVar,
    Unpack,
    cast,
    overload,
)

from lyra.api.client import endpoints, submission
from lyra.api.client.httpx import SyncHTTPTransport
from lyra.api.client.polling import PollingState
from lyra.api.client.results import (
    accepted_metric,
    result_identity_errors,
    selected_description,
    successful_result,
    successful_status,
    verified_output_names,
)
from lyra.api.exceptions import (
    DownloadError,
    JobNotReadyError,
    ServiceUnavailableError,
)
from lyra.api.options import MetricOptions
from lyra.contracts.jobs import (
    AdminJobDetail,
    JobCreateResponse,
    JobLifecycleStatus,
    JobListResponse,
    JobProgress,
    JobStatusInfo,
    NamedJobCreateResponse,
    NamedJobResult,
    TableJobResult,
    TerminalJobResult,
)
from lyra.contracts.retrieval_paths import report_download_path

if TYPE_CHECKING:
    import os
    from collections.abc import Callable
    from pathlib import Path
    from types import TracebackType

    import geopandas as gpd
    import httpx
    import pandas as pd

    from lyra.api.options import JobTargets, RunOptions, ScenarioOptions
    from lyra.contracts.admin import InstalledPluginListResponse
    from lyra.contracts.data_types import DataTypesResponse
    from lyra.contracts.discovery import MetricInspection, MetricSummary
    from lyra.contracts.inspection import ResultInspection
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
    from lyra.contracts.results import NamedJobDescription, ResultDescription
    from lyra.contracts.types import JsonObject

_SuccessResultT_co = TypeVar(
    "_SuccessResultT_co", bound=TableJobResult | NamedJobResult, covariant=True
)
SuccessfulJobResult = TableJobResult | NamedJobResult

__all__ = [
    "AdminCatalogResource",
    "AdminJobsResource",
    "AdminPluginsResource",
    "AdminQueueResource",
    "AdminWorkersResource",
    "CatalogResource",
    "HealthResource",
    "JobHandle",
    "JobsResource",
    "LyraAdminClient",
    "LyraClient",
    "ReportsResource",
    "ResultsResource",
    "SuccessfulJobResult",
]


class JobHandle(Generic[_SuccessResultT_co]):
    """Observe a submitted job and retrieve its successful result synchronously.

    Instances are returned by `LyraClient.jobs.submit`; applications normally
    do not construct handles directly.

    Attributes:
        submission: The response returned when the job was submitted.

    """

    def __init__(
        self,
        client: SyncHTTPTransport,
        submission: JobCreateResponse | NamedJobCreateResponse,
    ) -> None:
        """Initialize a handle for an existing job submission."""
        self._client = client
        self.submission = submission

    @property
    def job_id(self) -> str:
        """The submitted job's identifier."""
        return self.submission.job_id

    @property
    def metric(self) -> str | None:
        """The name of the submitted metric."""
        return (
            self.submission.metric
            if isinstance(self.submission, JobCreateResponse)
            else None
        )

    @property
    def targets(self) -> dict[str, str] | None:
        """The accepted target names and their registered metrics for a named job."""
        return (
            self.submission.targets
            if isinstance(self.submission, NamedJobCreateResponse)
            else None
        )

    def status(self) -> JobStatusInfo:
        """Fetch the job's current lifecycle status.

        Returns:
            The latest status reported by the API.

        """
        return self._client.request(endpoints.get_job(self.job_id))

    def result(self) -> _SuccessResultT_co:
        """Fetch and return the job's successful terminal result.

        Returns:
            The complete named table result associated with the job.

        Failed jobs raise ``MetricRunError``.

        """
        result = self._client.request(endpoints.get_job_result(self.job_id))
        return cast("_SuccessResultT_co", successful_result(result))

    def wait(
        self,
        *,
        timeout: float | None = None,
        poll_interval: float = 5.0,
        on_progress: Callable[[JobProgress], None] | None = None,
    ) -> JobStatusInfo:
        """Wait for completion without fetching output data.

        Returns:
            Successful terminal status; failed jobs raise MetricRunError.

        The deadline is checked between operations; requests and cleanup may
        finish after it expires. Local timeout or cancellation does not cancel the
        remote job. Progress callbacks receive changed snapshots; callback
        failures propagate.
        """
        return self._wait(
            PollingState(self.job_id, timeout, poll_interval), on_progress
        )

    def _wait(
        self,
        state: PollingState,
        on_progress: Callable[[JobProgress], None] | None = None,
    ) -> JobStatusInfo:
        self._client.check_open()
        while True:
            state.remaining()
            try:
                snapshot = self._client.request(endpoints.get_job(self.job_id))
            except JobNotReadyError as exc:
                snapshot = exc.snapshot
            except (DownloadError, ServiceUnavailableError) as exc:
                time.sleep(state.retry_delay(exc))
                continue
            state.remaining()
            state.failures = 0
            if (
                state.changed(snapshot.progress)
                and on_progress is not None
                and snapshot.progress is not None
            ):
                on_progress(snapshot.progress)
            state.remaining()
            if snapshot.status in {"succeeded", "failed"}:
                return successful_status(snapshot)
            time.sleep(state.delay())


class _ClientLifetime:
    _transport: SyncHTTPTransport

    def close(self) -> None:
        """Close the HTTP connection pool."""
        self._transport.close()

    def __enter__(self) -> Self:
        """Return this open client."""
        self._transport.check_open()
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        """Close the client on context exit."""
        self.close()


class HealthResource:
    """Synchronous liveness and readiness endpoints."""

    def __init__(self, transport: SyncHTTPTransport) -> None:
        """Bind health endpoints to an open synchronous transport."""
        self._transport = transport

    def liveness(self) -> LivenessResponse:
        """Return API process liveness metadata."""
        return self._transport.request(endpoints.get_liveness())

    def readiness(self) -> ReadinessResponse:
        """Return SQLite and Valkey readiness status."""
        return self._transport.request(endpoints.get_readiness())


class CatalogResource:
    """Synchronous metric and data-type discovery endpoints."""

    def __init__(self, transport: SyncHTTPTransport) -> None:
        """Bind catalog endpoints to an open synchronous transport."""
        self._transport = transport

    def data_types(self) -> DataTypesResponse:
        """Return the public location-selection JSON Schema."""
        return self._transport.request(endpoints.get_data_types())

    def metrics(
        self, *, query: str = "", offset: int = 0, limit: int = 50
    ) -> list[MetricSummary]:
        """List or search public metric summaries.

        Returns:
            Matching public metric summaries for the requested page.
        """
        return self._transport.request(
            endpoints.get_metrics(query=query, offset=offset, limit=limit)
        )

    def metric(self, name: str) -> MetricInspection:
        """Return the full contract for one registered public metric."""
        return self._transport.request(endpoints.get_metric(name))


class ReportsResource:
    """Synchronous durable execution-report retrieval and downloads."""

    def __init__(self, transport: SyncHTTPTransport) -> None:
        """Bind report endpoints to an open synchronous transport."""
        self._transport = transport

    def get(self, job_id: str) -> ExecutionReport | NamedExecutionReport:
        """Return the complete validated report from its JSON download."""
        return self._transport.request(endpoints.get_report(job_id))

    def inspect(self, job_id: str) -> ExecutionReportInspection:
        """Return the whole report or a bounded preview with a download URL."""
        return self._transport.request(endpoints.get_report_inspection(job_id))

    def download(self, job_id: str, path: str | os.PathLike[str]) -> None:
        """Stream complete JSON, replacing the destination only after success."""
        self._transport.download(
            report_download_path(job_id),
            path,
            operation="download report",
            atomic=True,
        )


class ResultsResource:
    """Synchronous job result inspection, table retrieval, and exports."""

    def __init__(self, transport: SyncHTTPTransport) -> None:
        """Bind result endpoints to an open synchronous transport."""
        self._transport = transport

    def describe(self, job_id: str) -> ResultDescription | NamedJobDescription:
        """Return the complete validated retained description in one request."""
        return self._transport.request(endpoints.get_result_description(job_id))

    def get(self, job_id: str) -> TerminalJobResult:
        """Return the complete terminal JSON result for a finished job."""
        return self._transport.request(endpoints.get_job_result(job_id))

    def table(
        self, job_id: str, output_name: str, *, target: str | None = None
    ) -> pd.DataFrame | gpd.GeoDataFrame:
        """Return an independent native frame from the retained Arrow stream.

        Nullable scalar types, geometry, and CRS come from retained Arrow
        metadata. The frame remains usable after client closure.
        """
        return self._native_table(
            endpoints.get_table_download(job_id, output_name, target=target)
        )

    def export_geoparquet(
        self,
        job_id: str,
        output_name: str,
        path: str | Path,
        *,
        target: str | None = None,
    ) -> None:
        """Export a retained spatial output to an atomically replaced local file."""
        frame = self.table(job_id, output_name, target=target)
        description = selected_description(job_id, self.describe(job_id), target)
        geoparquet = import_module("lyra.data.geoparquet")
        geoparquet.export_retained_geoparquet(
            frame, description, "metric_output", output_name, path
        )

    def export_location_input_geoparquet(
        self,
        job_id: str,
        input_name: str,
        path: str | Path,
        *,
        target: str | None = None,
    ) -> None:
        """Export a retained spatial input to an atomically replaced local file."""
        frame = self.location_input(job_id, input_name, target=target)
        description = selected_description(job_id, self.describe(job_id), target)
        geoparquet = import_module("lyra.data.geoparquet")
        geoparquet.export_retained_geoparquet(
            frame, description, "location_input", input_name, path
        )

    def _native_table(
        self, spec: endpoints.DownloadSpec
    ) -> pd.DataFrame | gpd.GeoDataFrame:
        content = self._transport.read_bytes(spec)
        from lyra.api.client._arrow import (  # ruff: ignore[import-outside-top-level] - optional private adapter
            decode_table,
        )

        return decode_table(content)

    def download_table(
        self,
        job_id: str,
        output_name: str,
        path: str | os.PathLike[str],
        *,
        target: str | None = None,
    ) -> None:
        """Atomically save unchanged IPC stream bytes, regardless of extension.

        The parent directory must exist. Failure or cancellation preserves any
        existing destination and removes the temporary file.
        """
        spec = endpoints.get_table_download(job_id, output_name, target=target)
        self._transport.download(
            spec.path,
            path,
            operation=spec.operation,
            atomic=True,
            content_type=spec.content_type,
        )

    def location_input(
        self, job_id: str, input_name: str, *, target: str | None = None
    ) -> gpd.GeoDataFrame:
        """Return an independent retained input with nullable types, geometry and CRS.

        Known empty inputs retain their schema. The complete logical selection
        remains usable after closing the client.
        """
        return cast(
            "gpd.GeoDataFrame",
            self._native_table(
                endpoints.get_location_input_download(job_id, input_name, target=target)
            ),
        )

    def download_location_input(
        self,
        job_id: str,
        input_name: str,
        destination: str | os.PathLike[str],
        *,
        target: str | None = None,
    ) -> None:
        """Atomically save the input as Arrow IPC and return None.

        The parent directory must exist. Failure or cancellation preserves the
        destination and removes the temporary file.
        """
        spec = endpoints.get_location_input_download(job_id, input_name, target=target)
        self._transport.download(
            spec.path,
            destination,
            operation=spec.operation,
            atomic=True,
            content_type=spec.content_type,
        )

    def tables(
        self, job_id: str, *, target: str | None = None
    ) -> dict[str, pd.DataFrame | gpd.GeoDataFrame]:
        """Fetch every named output as a native table.

        Returns:
            Tables keyed by their declared output names.
        """
        with result_identity_errors(job_id):
            status = self._transport.request(endpoints.get_job(job_id))
            metric = accepted_metric(job_id, status, target=target)
            description = selected_description(job_id, self.describe(job_id), target)
        names = verified_output_names(job_id, metric, description)
        return {name: self.table(job_id, name, target=target) for name in names}

    def inspect(self, job_id: str) -> ResultInspection:
        """Return bounded output summaries and previews for a job."""
        return self._transport.request(endpoints.get_result_inspection(job_id))

    def download(
        self,
        job_id: str,
        path: str | os.PathLike[str],
    ) -> None:
        """Download complete terminal JSON result bytes to a local file."""
        self._transport.download(
            endpoints.result_download_path(job_id),
            path,
            operation="download result",
            atomic=False,
        )


class JobsResource:
    """Synchronous job submission, execution, and status endpoints."""

    def __init__(self, transport: SyncHTTPTransport) -> None:
        """Bind job endpoints to an open synchronous transport."""
        self._transport = transport

    def get(self, job_id: str) -> JobStatusInfo:
        """Return the latest observed lifecycle status for a job."""
        return self._transport.request(endpoints.get_job(job_id))

    @overload
    def create(
        self,
        metric: str,
        *,
        inputs: JsonObject | None = None,
        parameters: JsonObject | None = None,
        **kwargs: Unpack[ScenarioOptions],
    ) -> JobCreateResponse: ...

    @overload
    def create(
        self,
        *,
        targets: JobTargets,
        **kwargs: Unpack[ScenarioOptions],
    ) -> NamedJobCreateResponse: ...

    def create(
        self,
        metric: str | None = None,
        *,
        targets: JobTargets | None = None,
        **kwargs: Unpack[MetricOptions],
    ) -> JobCreateResponse | NamedJobCreateResponse:
        """Submit a single-metric or named-targets job.

        Returns:
            Accepted job metadata including the assigned ``job_id``.
        """
        return self._create(metric, targets=targets, **kwargs)

    def _create(
        self,
        metric: str | None,
        *,
        targets: JobTargets | None,
        **kwargs: Unpack[MetricOptions],
    ) -> JobCreateResponse | NamedJobCreateResponse:
        request = endpoints.create_job(metric, targets=targets, **kwargs)
        changes = submission.capture(kwargs.get("interventions"))
        if changes:
            providers = {}
            for name in submission.discovery_metrics(request, changes):
                discovery = self._transport.request(endpoints.get_metric(name))
                providers.update(discovery.providers)
            request = submission.with_interventions(request, changes, providers)
        return self._transport.request(request)

    @overload
    def submit(
        self,
        metric: str,
        *,
        inputs: JsonObject | None = None,
        parameters: JsonObject | None = None,
        **kwargs: Unpack[ScenarioOptions],
    ) -> JobHandle[TableJobResult]: ...

    @overload
    def submit(
        self,
        *,
        targets: JobTargets,
        **kwargs: Unpack[ScenarioOptions],
    ) -> JobHandle[NamedJobResult]: ...

    def submit(
        self,
        metric: str | None = None,
        *,
        targets: JobTargets | None = None,
        **kwargs: Unpack[MetricOptions],
    ) -> JobHandle[SuccessfulJobResult]:
        """Submit a job for asynchronous execution on the server.

        Returns:
            A handle for observing job status and fetching results.
        """
        return JobHandle(
            self._transport, self._create(metric, targets=targets, **kwargs)
        )

    def _submit_and_wait(
        self,
        metric: str | None,
        kwargs: MetricOptions,
        options: RunOptions | None,
        *,
        targets: JobTargets | None,
    ) -> PollingState:
        if kwargs.keys() - MetricOptions.__optional_keys__:
            message = "Unsupported run options"
            raise TypeError(message)
        handle: JobHandle[SuccessfulJobResult] = JobHandle(
            self._transport, self._create(metric, targets=targets, **kwargs)
        )
        state = PollingState(
            handle.job_id,
            options.timeout if options else None,
            options.poll_interval if options else 5.0,
        )
        handle._wait(state)  # ruff: ignore[private-member-access] - shared client lifecycle
        return state

    @overload
    def run(
        self,
        metric: str,
        *,
        options: RunOptions | None = None,
        inputs: JsonObject | None = None,
        parameters: JsonObject | None = None,
        **kwargs: Unpack[ScenarioOptions],
    ) -> TableJobResult: ...

    @overload
    def run(
        self,
        *,
        targets: JobTargets,
        options: RunOptions | None = None,
        **kwargs: Unpack[ScenarioOptions],
    ) -> NamedJobResult: ...

    def run(
        self,
        metric: str | None = None,
        *,
        options: RunOptions | None = None,
        targets: JobTargets | None = None,
        **kwargs: Unpack[MetricOptions],
    ) -> SuccessfulJobResult:
        """Submit a job and wait for its successful terminal result.

        Returns:
            The validated table or named-target result for the completed job.
        """
        state = self._submit_and_wait(metric, kwargs, options, targets=targets)
        with state.final_transfer():
            result = self._transport.request(endpoints.get_job_result(state.job_id))
        return successful_result(result)

    def run_to_file(
        self,
        metric: str | None = None,
        *,
        path: str | os.PathLike[str],
        options: RunOptions | None = None,
        targets: JobTargets | None = None,
        **kwargs: Unpack[MetricOptions],
    ) -> None:
        """Submit a job, wait for completion, and download its JSON result to disk."""
        state = self._submit_and_wait(metric, kwargs, options, targets=targets)
        with state.final_transfer():
            self._transport.download(
                endpoints.result_download_path(state.job_id),
                path,
                operation="download result",
                atomic=False,
            )


class AdminJobsResource:
    """Synchronous administrative job listing and diagnostics endpoints."""

    def __init__(self, transport: SyncHTTPTransport) -> None:
        """Bind administrative job endpoints to an open synchronous transport."""
        self._transport = transport

    def list(
        self,
        *,
        limit: int = 50,
        status: JobLifecycleStatus,
        offset: int = 0,
    ) -> JobListResponse:
        """List live or completed jobs matching the requested lifecycle status.

        Returns:
            One page of matching job status summaries.
        """
        return self._transport.request(
            endpoints.list_admin_jobs(limit=limit, status=status, offset=offset)
        )

    def get(self, job_id: str) -> AdminJobDetail:
        """Return administrative diagnostics for one job."""
        return self._transport.request(endpoints.get_admin_job(job_id))


class AdminPluginsResource:
    """Synchronous installed plugin inspection endpoints."""

    def __init__(self, transport: SyncHTTPTransport) -> None:
        """Bind administrative plugin endpoints to an open synchronous transport."""
        self._transport = transport

    def list(self) -> InstalledPluginListResponse:
        """Return configured installed plugins in configuration order."""
        return self._transport.request(endpoints.list_plugins())


class AdminCatalogResource:
    """Synchronous administrative catalog summary endpoints."""

    def __init__(self, transport: SyncHTTPTransport) -> None:
        """Bind administrative catalog endpoints to an open synchronous transport."""
        self._transport = transport

    def summary(self) -> CatalogSummaryResponse:
        """Return the loaded catalog fingerprint, metric names, and plugins."""
        return self._transport.request(endpoints.get_admin_catalog())


class AdminWorkersResource:
    """Synchronous RQ worker inspection endpoints."""

    def __init__(self, transport: SyncHTTPTransport) -> None:
        """Bind administrative worker endpoints to an open synchronous transport."""
        self._transport = transport

    def list(self) -> WorkersResponse:
        """Return workers registered on the deployment queue."""
        return self._transport.request(endpoints.get_admin_workers())

    def get(self, name: str) -> WorkerDetail:
        """Return heartbeat and current-job metadata for one worker."""
        return self._transport.request(endpoints.get_admin_worker(name))


class AdminQueueResource:
    """Synchronous deployment queue inspection endpoints."""

    def __init__(self, transport: SyncHTTPTransport) -> None:
        """Bind administrative queue endpoints to an open synchronous transport."""
        self._transport = transport

    def get(self) -> QueueSummary:
        """Return queue depth and active worker names."""
        return self._transport.request(endpoints.get_admin_queue())


class LyraClient(_ClientLifetime):
    """Access Lyra's consumer API with synchronous requests.

    The client groups endpoints into resource namespaces. Use :attr:`catalog` to
    discover metrics, :attr:`jobs` to submit, run, and observe jobs with
    dictionary arguments, and :attr:`results` to retrieve their outputs.

    Use a context manager or call ``close()`` to release the HTTP connection pool.

    Args:
        host: API hostname, optionally including a base path, but without a URL
            scheme.
        timeout: HTTPX connection, read, write, and pool timeouts. A number
            sets all four; None disables HTTP timeouts. Polling deadlines are separate.
        headers: Additional headers included with every request.
        agent_api_key: Bearer token for agent-protected job endpoints. Public
            catalog, lookup, and health endpoints do not require it.
        secure: Use HTTPS when true and HTTP when false.

    Attributes:
        health: Liveness and readiness endpoints.
        catalog: Metric and data-type discovery endpoints.
        jobs: Job submission, execution, and status endpoints.
        reports: Durable execution-report inspection and downloads.
        results: Job result inspection and download endpoints.

    Example:
        >>> with LyraClient("lyra.example.com", agent_api_key="...") as client:
        ...     metrics = client.catalog.metrics()

    """

    def __init__(
        self,
        host: str,
        timeout: float | httpx.Timeout | None = 30.0,
        headers: dict[str, str] | None = None,
        *,
        agent_api_key: str | None = None,
        secure: bool = True,
    ) -> None:
        """Initialize a synchronous consumer client and its endpoint resources."""
        transport = SyncHTTPTransport(
            host,
            timeout,
            headers,
            api_key=agent_api_key,
            secure=secure,
        )
        self._transport = transport
        self.health: HealthResource = HealthResource(transport)
        """Liveness and readiness endpoints."""
        self.catalog: CatalogResource = CatalogResource(transport)
        """Metric and data-type discovery endpoints."""
        self.jobs: JobsResource = JobsResource(transport)
        """Job submission, execution, and status endpoints."""
        self.reports: ReportsResource = ReportsResource(transport)
        """Durable execution-report retrieval and atomic JSON downloads."""
        self.results: ResultsResource = ResultsResource(transport)
        """Job result inspection and download endpoints."""

    def result_tables(
        self, job_id: str, *, target: str | None = None
    ) -> dict[str, pd.DataFrame | gpd.GeoDataFrame]:
        """Fetch named tables by job ID.

        Each frame retains the logical types, geometry, and CRS of its Arrow stream.
        Returned tables use fresh positional indices.
        Failed jobs raise MetricRunError; unavailable or malformed results raise
        the same errors as other result retrieval operations.

        Returns:
            Every output keyed by its declared name, including empty tables.
        """
        return self.results.tables(job_id, target=target)


class LyraAdminClient(_ClientLifetime):
    """Access Lyra's administrator API with synchronous requests.

    Administrator credentials are intentionally isolated from `LyraClient`.
    This client exposes operational state and mutation endpoints, plus the public
    health checks, but does not expose consumer metric execution.

    Use a context manager or call ``close()`` to release the HTTP connection pool.

    Args:
        host: API hostname, optionally including a base path, but without a URL
            scheme.
        timeout: HTTPX connection, read, write, and pool timeouts. A number
            sets all four; None disables HTTP timeouts. Polling deadlines are separate.
        headers: Additional headers included with every request.
        admin_api_key: Bearer token for administrator endpoints.
        secure: Use HTTPS when true and HTTP when false.

    Attributes:
        health: Liveness and readiness endpoints.
        jobs: Administrative job listing and diagnostics endpoints.
        plugins: Installed plugin inspection endpoints.
        catalog: Administrative catalog summary endpoints.
        workers: Worker inspection endpoints.
        queue: Queue inspection endpoints.

    Example:
        >>> with LyraAdminClient("lyra.example.com", admin_api_key="...") as admin:
        ...     status = admin.status()

    """

    def __init__(
        self,
        host: str,
        timeout: float | httpx.Timeout | None = 30.0,
        headers: dict[str, str] | None = None,
        *,
        admin_api_key: str | None = None,
        secure: bool = True,
    ) -> None:
        """Initialize a synchronous administrator client and its resources."""
        transport = SyncHTTPTransport(
            host,
            timeout,
            headers,
            api_key=admin_api_key,
            secure=secure,
        )
        self._transport = transport
        self.health: HealthResource = HealthResource(transport)
        """Liveness and readiness endpoints."""
        self.jobs: AdminJobsResource = AdminJobsResource(transport)
        """Administrative job listing and diagnostics endpoints."""
        self.plugins: AdminPluginsResource = AdminPluginsResource(transport)
        """Installed plugin inspection endpoints."""
        self.catalog: AdminCatalogResource = AdminCatalogResource(transport)
        """Administrative catalog summary endpoints."""
        self.workers: AdminWorkersResource = AdminWorkersResource(transport)
        """Worker inspection endpoints."""
        self.queue: AdminQueueResource = AdminQueueResource(transport)
        """Queue inspection endpoints."""

    def status(self) -> AdminStatusResponse:
        """Fetch a summary of the running Lyra service.

        Returns:
            API, storage, catalog, queue, and worker configuration status.

        """
        return self._transport.request(endpoints.get_admin_status())

    def config_summary(self) -> ConfigSummaryResponse:
        """Fetch the effective non-secret service configuration.

        Returns:
            API host and port, queue name, worker settings, and job retention period.

        """
        return self._transport.request(endpoints.get_admin_config_summary())
