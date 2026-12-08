"""Shared bounded HTTP and MCP result inspection contracts."""

import json
from datetime import datetime
from typing import Any, Literal

from pydantic import Field

from lyra.contracts.jobs import (
    JobId,
    JobProgress,
    ResultOutputMetadata,
)
from lyra.contracts.plugins import PluginInfo
from lyra.contracts.strict import StrictBaseModel


class TruncationOutput(StrictBaseModel):
    """Record all omissions from a bounded inspection."""

    omitted_rows: int = Field(default=0, ge=0)
    omitted_columns: int = Field(default=0, ge=0)
    shortened_strings: int = Field(default=0, ge=0)
    omitted_sections: list[str] = Field(default_factory=list)


class CompactProvenance(StrictBaseModel):
    """Retain run identity without geometry or full output declarations."""

    metric: str
    catalog_fingerprint: str
    plugin: PluginInfo
    created_at: datetime
    input: dict[str, Any] | None = None


class ActiveResultOutput(StrictBaseModel):
    """Report the actual retained active state."""

    job_id: JobId
    status: Literal["queued", "running"]
    created_at: datetime
    updated_at: datetime
    started_at: datetime | None = None
    metric: str | None = None
    progress: JobProgress | None = None
    targets: dict[str, str] | None = Field(
        default=None, exclude_if=lambda value: value is None
    )
    poll_after_seconds: Literal[2] = 2
    truncation: TruncationOutput = Field(default_factory=TruncationOutput)


class ResultOutputInspection(StrictBaseModel):
    """One named public table with explicitly bounded preview data."""

    metadata: ResultOutputMetadata | None
    preview: list[dict[str, Any]] | dict[str, Any] | None
    truncation: TruncationOutput = Field(default_factory=TruncationOutput)


class TargetInspection(StrictBaseModel):
    """Inspect the declared outputs of one target."""

    metric: str
    outputs: dict[str, ResultOutputInspection]


class TerminalResultOutput(StrictBaseModel):
    """A compact terminal observation with complete-result access."""

    job_id: JobId
    status: Literal["succeeded", "failed"]
    targets: dict[str, TargetInspection] | None = Field(
        default=None, exclude_if=lambda value: value is None
    )
    result_kind: Literal["table", "failed", "targets"]
    metric: str | None = None
    completed_at: datetime | None = None
    download: str
    provenance: CompactProvenance | None = None
    outputs: dict[str, ResultOutputInspection] = Field(default_factory=dict)
    error: dict[str, Any] | None = None
    truncation: TruncationOutput = Field(default_factory=TruncationOutput)


ResultInspection = ActiveResultOutput | TerminalResultOutput


MAX_INSPECTION_BYTES = 64 * 1024


def json_size(payload: object) -> int:
    """Return the compact UTF-8 JSON size."""
    return len(json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode())


def trim_inspection(payload: dict[str, Any]) -> bool:
    """Omit the next optional inspection section, preserving output identifiers.

    Returns:
        Whether an optional section was removed.
    """
    truncation = payload["truncation"]
    omitted = truncation["omitted_sections"]
    outputs = list(payload.get("outputs", {}).values())
    if payload.get("result_kind") == "targets":
        for target in payload["targets"].values():
            outputs.extend(target["outputs"].values())
    for output in reversed(outputs):
        if output["preview"] is not None:
            preview = output["preview"]
            rows = preview if isinstance(preview, list) else preview["features"]
            output["truncation"]["omitted_rows"] += len(rows)
            output["truncation"]["omitted_sections"].append("preview")
            output["preview"] = None
            return True
        if output["metadata"] is not None:
            output["metadata"] = None
            output["truncation"]["omitted_sections"].append("metadata")
            return True
    provenance = payload.get("provenance")
    if provenance and provenance.get("input") is not None:
        provenance["input"] = None
        omitted.append("provenance.input")
        return True
    if payload.get("error") is not None:
        payload["error"] = None
        omitted.append("error")
        return True
    return False
