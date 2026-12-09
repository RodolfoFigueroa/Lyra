"""Job validation, preparation, and submission workflows."""

from __future__ import annotations

import asyncio
import json
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any

from redis.exceptions import RedisError

from lyra.contracts.accepted import WorkerRequest
from lyra.contracts.job_paths import job_path
from lyra.contracts.jobs import (
    AcceptedJob,
    JobCreateRequest,
    JobCreateResponse,
    JobEnvelope,
    JobLinks,
    NamedAcceptedJob,
    NamedJobCreateRequest,
    NamedJobCreateResponse,
    WorkerEnvelope,
)
from lyra.contracts.references import new_job_id
from lyra.runtime.planning.preparation import (
    PreparationError,
    TargetPreparationError,
    prepare_execution,
    prepare_targets,
)

if TYPE_CHECKING:
    from collections.abc import Callable

    from lyra.contracts.accepted import PreparedExecution
    from lyra.server.job_store import JobStore
    from lyra.server.registry import Catalog


class MetricPayloadValidationError(Exception):
    """Report structured validation failures for a metric request payload."""

    def __init__(self, errors: list[dict[str, Any]]) -> None:
        """Initialize the exception with API-compatible validation errors."""
        self.errors = errors
        super().__init__("metric payload validation failed")


class UnknownMetricError(Exception):
    """Indicate that a submission names no metric in the active catalog."""

    def __init__(self, metric: str, *, target: str | None = None) -> None:
        """Initialize the error with the unknown metric name."""
        self.metric = metric
        context = f" for target {target!r}" if target is not None else ""
        super().__init__(f"Unknown metric{context}: {metric}")


class SubmissionUnavailableError(Exception):
    """Indicate that submission cannot proceed because Valkey is unavailable."""

    def __init__(self) -> None:
        """Initialize the standard temporary-unavailability error."""
        super().__init__(
            "Submission could not be confirmed. "
            "The job may have been accepted; "
            "another submission may duplicate it."
        )


def job_links(job_id: str) -> JobLinks:
    """Build relative API links for a job and its event and result resources.

    Returns:
        The canonical link set rooted at the job resource.
    """
    base = f"/{job_path(job_id)}"
    return JobLinks(self=base, result=f"{base}/result")


def _build_submission_record(
    catalog: Catalog,
    plan: PreparedExecution,
    *,
    job_id: str,
    reuse: bool,
) -> JobEnvelope:
    entry = catalog.compiled.graph.nodes[plan.node]
    return JobEnvelope(
        job_id=job_id,
        accepted=AcceptedJob(
            reuse=reuse,
            plan=WorkerRequest.from_plan(plan),
            catalog_fingerprint=catalog.discovery.fingerprint,
            plugin=catalog.compiled.manifests[entry.distribution].plugin,
            created_at=datetime.now(UTC),
        ),
    )


async def submit_job(
    request: JobCreateRequest,
    *,
    catalog: Catalog,
    jobs: JobStore,
    job_id_factory: Callable[[], str] | None = None,
) -> JobCreateResponse:
    """Validate request structure before independently enqueueing one job.

    Returns:
        The accepted job identifier and public links.

    Raises:
        MetricPayloadValidationError: If shared preparation rejects the request.
        UnknownMetricError: If the metric is absent from the installed catalog.
    """
    compiled = catalog.compiled
    if request.metric not in compiled.graph.nodes:
        raise UnknownMetricError(request.metric)
    try:
        plan = prepare_execution(compiled, request)
    except PreparationError as exc:
        raise MetricPayloadValidationError(
            [{"loc": [], "msg": str(exc), "type": "value_error"}]
        ) from exc
    factory = job_id_factory or new_job_id
    job_id = factory()
    envelope = _build_submission_record(
        catalog, plan, job_id=job_id, reuse=request.reuse
    )
    await _enqueue(jobs, envelope)
    return JobCreateResponse(
        job_id=job_id, metric=request.metric, status="queued", links=job_links(job_id)
    )


async def _enqueue(jobs: JobStore, envelope: WorkerEnvelope) -> None:
    try:
        await asyncio.to_thread(jobs.enqueue, envelope)
    except RedisError as exc:
        raise SubmissionUnavailableError from exc


def validate_named_job_json(body: bytes) -> None:
    """Reject repeated fields before using a decoded named submission."""

    def unique_fields(pairs: list[tuple[str, object]]) -> dict[str, object]:
        fields = {}
        for key, value in pairs:
            if key in fields:
                msg = f"Duplicate field {key!r}"
                raise ValueError(msg)
            fields[key] = value
        return fields

    json.loads(body, object_pairs_hook=unique_fields)


async def submit_named_job(
    request: NamedJobCreateRequest, *, catalog: Catalog, jobs: JobStore
) -> NamedJobCreateResponse:
    """Prepare every target before enqueueing their shared scenario.

    Returns:
        The accepted job identifier and exact target names.

    Raises:
        UnknownMetricError: If a registered metric is missing.
        MetricPayloadValidationError: If preparation rejects any target.
    """
    for name, target in request.targets.items():
        if target.metric not in catalog.compiled.graph.nodes:
            raise UnknownMetricError(target.metric, target=name)
    try:
        plans = prepare_targets(
            catalog.compiled,
            {name: target.model_dump() for name, target in request.targets.items()},
            submitted_interventions=request.interventions,
        )
    except ValueError as exc:
        loc = (
            exc.location
            if isinstance(exc, TargetPreparationError)
            else ["interventions"]
        )
        raise MetricPayloadValidationError(
            [{"loc": loc, "msg": str(exc), "type": "value_error"}]
        ) from exc
    accepted = NamedAcceptedJob(
        targets={name: WorkerRequest.from_plan(plan) for name, plan in plans.items()},
        reuse=request.reuse,
        catalog_fingerprint=catalog.discovery.fingerprint,
        created_at=datetime.now(UTC),
    )
    job_id = new_job_id()
    await _enqueue(jobs, WorkerEnvelope(job_id=job_id, accepted=accepted))
    return NamedJobCreateResponse(
        job_id=job_id,
        targets=accepted.metrics,
        status="queued",
        links=job_links(job_id),
    )
