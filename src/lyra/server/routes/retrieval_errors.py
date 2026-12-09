"""HTTP adapter for the shared retained-resource domain errors."""

from typing import Any

from starlette.responses import JSONResponse

from lyra.contracts.errors import ResultAccessError
from lyra.contracts.retrieval_errors import (
    LocationInputUnavailableErrorPayload,
    ReportErrorPayload,
    ResultErrorPayload,
    error_payload,
    error_status,
)
from lyra.contracts.strict import StrictBaseModel
from lyra.server.response_budget import ResponseBudget


class ResultErrorResponse(StrictBaseModel):
    """HTTP error envelope wrapping a structured result retrieval error."""

    detail: ResultErrorPayload


class LocationInputUnavailableErrorResponse(StrictBaseModel):
    """HTTP error envelope wrapping an unavailable location-input error."""

    detail: LocationInputUnavailableErrorPayload


class ReportErrorResponse(StrictBaseModel):
    """HTTP error envelope wrapping a structured report retrieval error."""

    detail: ReportErrorPayload


_TARGET_VALIDATION_RESPONSE: dict[str, Any] = {
    "description": (
        "Validation error or invalid target selection (`invalid_target_selection`)."
    ),
    "content": {
        "application/json": {
            "schema": {
                "anyOf": [
                    {"$ref": "#/components/schemas/ResultErrorResponse"},
                    {"$ref": "#/components/schemas/HTTPValidationError"},
                ]
            }
        }
    },
}

RESULT_DESCRIPTION_RESPONSES: dict[int | str, dict[str, Any]] = {
    404: {
        "model": ResultErrorResponse,
        "description": "Result not found (`result_not_found`).",
    },
    500: {
        "model": ResultErrorResponse,
        "description": "Stored result metadata is damaged (`result_integrity_error`).",
    },
}

RESULT_TABLE_DOWNLOAD_RESPONSES: dict[int | str, dict[str, Any]] = {
    200: {
        "description": "Arrow IPC stream of the requested output table.",
        "content": {"application/vnd.apache.arrow.stream": {}},
    },
    404: {
        "model": ResultErrorResponse,
        "description": "Result, target, or output not found (`result_not_found`).",
    },
    422: _TARGET_VALIDATION_RESPONSE,
    500: {
        "model": ResultErrorResponse,
        "description": "Stored result data is damaged (`result_integrity_error`).",
    },
}

LOCATION_INPUT_DOWNLOAD_RESPONSES: dict[int | str, dict[str, Any]] = {
    200: {
        "description": "Arrow IPC stream of the requested location input.",
        "content": {"application/vnd.apache.arrow.stream": {}},
    },
    404: {
        "model": ResultErrorResponse,
        "description": (
            "Result, target, or location input not found (`result_not_found`)."
        ),
    },
    409: {
        "model": LocationInputUnavailableErrorResponse,
        "description": (
            "Location input was not materialized for this result "
            "(`location_input_unavailable`)."
        ),
    },
    422: _TARGET_VALIDATION_RESPONSE,
    500: {
        "model": ResultErrorResponse,
        "description": (
            "Stored location-input data is damaged (`result_integrity_error`)."
        ),
    },
}

REPORT_RESPONSES: dict[int | str, dict[str, Any]] = {
    404: {
        "model": ReportErrorResponse,
        "description": "Execution report not found (`report_not_found`).",
    },
    500: {
        "model": ReportErrorResponse,
        "description": (
            "Stored execution report is damaged (`report_integrity_error`)."
        ),
    },
}


def retrieval_error_response(error: ResultAccessError) -> JSONResponse:
    """Return a bounded structured error preserving requested-resource context."""
    payload = error_payload(error)
    response = JSONResponse(
        {"detail": payload.model_dump(mode="json")}, status_code=error_status(payload)
    )
    return ResponseBudget[JSONResponse](lambda value: len(value.body)).require_fits(
        response
    )
