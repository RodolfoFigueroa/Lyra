"""Authenticated execution-report access independent of job lifetimes."""

from fastapi import APIRouter, Depends
from fastapi.responses import JSONResponse

from lyra.contracts.errors import ResultAccessError
from lyra.contracts.references import JobId
from lyra.contracts.reports import (
    ExecutionReport,
    ExecutionReportInspection,
    NamedExecutionReport,
)
from lyra.server.agent_auth import require_agent_key
from lyra.server.response_budget import http_json_response, http_response_budget
from lyra.server.results import inspect_report
from lyra.server.routes.retrieval_errors import (
    REPORT_RESPONSES,
    retrieval_error_response,
)
from lyra.server.runtime import ConfigDependency, ResultServiceDependency

router = APIRouter(tags=["Reports"], dependencies=[Depends(require_agent_key)])


@router.get(
    "/executions/{job_id}/report/inspection",
    response_model=ExecutionReportInspection,
    responses=REPORT_RESPONSES,
)
async def inspect_execution_report(
    job_id: JobId, results: ResultServiceDependency, config: ConfigDependency
) -> JSONResponse:
    """Return a complete report or a bounded authenticated download link."""
    try:
        report = await results.report(job_id)
    except ResultAccessError as error:
        return retrieval_error_response(error)
    return http_json_response(
        inspect_report(
            report,
            public_api_base_url=config.api.public_base_url,
            budget=http_response_budget(),
        )
    )


@router.get(
    "/executions/{job_id}/report/download",
    response_model=ExecutionReport | NamedExecutionReport,
    responses=REPORT_RESPONSES,
)
async def download_report(
    job_id: JobId, results: ResultServiceDependency
) -> JSONResponse:
    """Return complete report JSON from saved metadata without a size limit."""
    try:
        report = await results.report(job_id)
    except ResultAccessError as error:
        return retrieval_error_response(error)
    return http_json_response(report)
