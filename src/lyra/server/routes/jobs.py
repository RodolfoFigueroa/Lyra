"""HTTP endpoints for submitting and inspecting metric jobs."""

import asyncio

from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.responses import JSONResponse

from lyra.contracts.inspection import (
    MAX_INSPECTION_BYTES,
    ActiveResultOutput,
    TerminalResultOutput,
    json_size,
    trim_inspection,
)
from lyra.contracts.jobs import (
    JobCreateRequest,
    JobCreateResponse,
    JobId,
    JobStatusInfo,
    NamedJobCreateRequest,
    NamedJobCreateResponse,
    TerminalJobResult,
)
from lyra.server.agent_auth import require_agent_key
from lyra.server.job_store import (
    InvalidJobResultError,
    JobObservation,
    JobStore,
    is_terminal_status,
)
from lyra.server.job_submission import (
    MetricPayloadValidationError,
    SubmissionUnavailableError,
    UnknownMetricError,
    submit_job,
    submit_named_job,
    validate_named_job_json,
)
from lyra.server.registry import Catalog
from lyra.server.results import ResultService
from lyra.server.routes.job_errors import (
    JOB_LOOKUP_RESPONSES,
    InvalidJobResultHTTPError,
)
from lyra.server.runtime import (
    CatalogDependency,
    JobStoreDependency,
    ResultServiceDependency,
)

router = APIRouter(tags=["Jobs"], dependencies=[Depends(require_agent_key)])


async def _get_observed_job_status(
    job_id: JobId,
    jobs: JobStore,
) -> JobStatusInfo | None:
    try:
        snapshot = await jobs.get_job_status_async(job_id)
    except InvalidJobResultError as exc:
        raise InvalidJobResultHTTPError from exc
    if snapshot is None:
        return None
    return snapshot


async def create_job(
    request: JobCreateRequest | NamedJobCreateRequest,
    *,
    catalog: Catalog,
    jobs: JobStore,
) -> JobCreateResponse | NamedJobCreateResponse:
    """Submit a validated job request and translate domain failures to HTTP errors.

    Returns:
        Independently queued job metadata.

    Raises:
        HTTPException: If the request, metric, capacity, or backing service prevents
            submission.
    """
    try:
        if isinstance(request, NamedJobCreateRequest):
            return await submit_named_job(request, catalog=catalog, jobs=jobs)
        return await submit_job(
            request,
            catalog=catalog,
            jobs=jobs,
        )
    except UnknownMetricError as exc:
        raise HTTPException(
            status_code=404,
            detail=str(exc),
        ) from exc
    except MetricPayloadValidationError as exc:
        raise HTTPException(status_code=422, detail=exc.errors) from exc
    except SubmissionUnavailableError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@router.post(
    "/jobs",
    status_code=status.HTTP_202_ACCEPTED,
    responses={
        404: {"description": "Unknown metric."},
        503: {"description": "Job submission or Valkey is unavailable."},
    },
)
async def create_job_route(
    request: JobCreateRequest | NamedJobCreateRequest,
    raw: Request,
    catalog: CatalogDependency,
    jobs: JobStoreDependency,
) -> JobCreateResponse | NamedJobCreateResponse:
    """Handle authenticated HTTP job submission.

    Returns:
        Independently queued job metadata.

    Raises:
        HTTPException: If fields are duplicated in a named submission.
    """
    if isinstance(request, NamedJobCreateRequest):
        try:
            validate_named_job_json(await raw.body())
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
    return await create_job(request, catalog=catalog, jobs=jobs)


@router.get("/jobs/{job_id}", responses=JOB_LOOKUP_RESPONSES)
async def get_job(job_id: JobId, jobs: JobStoreDependency) -> JobStatusInfo:
    """Return the latest observed status for a job.

    Returns:
        The current lifecycle, progress, and error metadata.

    Raises:
        HTTPException: If a required store is unavailable or the job was not found.
    """
    snapshot = await _get_observed_job_status(job_id, jobs)
    if snapshot is None:
        raise HTTPException(status_code=404, detail="Job not found")
    return snapshot


async def _result_observation(job_id: JobId, jobs: ResultService) -> JobObservation:
    try:
        observation = await jobs.observe_job(job_id)
    except InvalidJobResultError as exc:
        raise InvalidJobResultHTTPError from exc
    if observation is None:
        raise HTTPException(status_code=404, detail="Job not found")
    return observation


def _pending(observation: JobObservation) -> JSONResponse | None:
    if not is_terminal_status(observation.snapshot.status):
        return JSONResponse(
            status_code=202, content=observation.snapshot.model_dump(mode="json")
        )
    return None


@router.get(
    "/jobs/{job_id}/result",
    response_model=TerminalJobResult,
    responses={
        **JOB_LOOKUP_RESPONSES,
        202: {"model": JobStatusInfo, "description": "Job is queued or running."},
    },
)
async def get_job_result(
    job_id: JobId, results: ResultServiceDependency
) -> JSONResponse:
    """Return a complete terminal result or the current pending status.

    Raises:
        InvalidJobResultHTTPError: If the retained result is invalid.
    """
    observation = await _result_observation(job_id, results)
    pending = _pending(observation)
    if pending is not None:
        return pending
    try:
        result = await results.result(observation)
    except InvalidJobResultError as exc:
        raise InvalidJobResultHTTPError from exc
    return JSONResponse(content=result.model_dump(mode="json"))


@router.get(
    "/jobs/{job_id}/result/inspection",
    response_model=TerminalResultOutput,
    responses={
        **JOB_LOOKUP_RESPONSES,
        202: {
            "model": ActiveResultOutput,
            "description": "Job is queued or running.",
        },
        500: {
            **JOB_LOOKUP_RESPONSES[500],
            "description": (
                "A required stored job relationship is invalid or mandatory "
                "inspection fields exceed the response byte limit."
            ),
        },
    },
)
async def inspect_job_result(
    job_id: JobId, results: ResultServiceDependency
) -> JSONResponse:
    """Return saved summaries and previews within the inspection byte budget.

    Raises:
        InvalidJobResultHTTPError: If the retained result is invalid.
        HTTPException: If mandatory inspection fields exceed the byte limit.
    """
    observation = await _result_observation(job_id, results)
    try:
        inspection = await asyncio.to_thread(results.inspect, observation)
    except InvalidJobResultError as error:
        raise InvalidJobResultHTTPError from error
    payload = inspection.model_dump(mode="json")
    while json_size(payload) > MAX_INSPECTION_BYTES and trim_inspection(payload):
        pass
    if json_size(payload) > MAX_INSPECTION_BYTES:
        raise HTTPException(
            status_code=500, detail={"code": "result_response_too_large"}
        )
    return JSONResponse(
        content=payload,
        status_code=200 if is_terminal_status(observation.snapshot.status) else 202,
    )


@router.get(
    "/jobs/{job_id}/result/download",
    response_model=TerminalJobResult,
    responses={
        **JOB_LOOKUP_RESPONSES,
        202: {"model": JobStatusInfo, "description": "Job is queued or running."},
    },
)
async def download_job_result(
    job_id: JobId, results: ResultServiceDependency
) -> JSONResponse:
    """Return the full result with an attachment header when complete."""
    response = await get_job_result(job_id, results)
    if response.status_code == 200:
        response.headers["Content-Disposition"] = 'attachment; filename="result.json"'
    return response
