"""Models for metric job submission, status, and results."""

import math
from copy import deepcopy
from datetime import datetime
from typing import (
    Annotated,
    Any,
    Literal,
    Self,
)

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    TypeAdapter,
    field_validator,
    model_validator,
)

from lyra.contracts.accepted import WorkerRequest
from lyra.contracts.interventions import InterventionSpec
from lyra.contracts.outputs import OutputMetadata
from lyra.contracts.plugins import PluginInfo
from lyra.contracts.provenance import ExecutionObservations
from lyra.contracts.references import JobId
from lyra.contracts.strict import StrictBaseModel
from lyra.contracts.types import JsonValue
from lyra.contracts.value_identity import check_json_value

JobLifecycleStatus = Literal[
    "queued",
    "running",
    "succeeded",
    "failed",
]
"""State of a job in Lyra's lifecycle state machine."""

TerminalJobStatus = Literal["succeeded", "failed"]
"""Lifecycle state that prevents any further job transitions."""

ResultKind = Literal["table", "targets", "failed"]
"""Discriminator identifying the shape of a terminal job result."""


class AcceptedJob(BaseModel):
    """Normalized execution request and its submission context."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    @field_validator("plan", "plugin", mode="before")
    @classmethod
    def capture_values(cls, value: object) -> object:
        """Return independent values captured at construction."""
        return deepcopy(value)

    reuse: bool = Field(default=True, strict=True)
    plan: WorkerRequest
    catalog_fingerprint: str = Field(min_length=1)
    plugin: PluginInfo
    created_at: datetime


class NamedAcceptedJob(StrictBaseModel):
    """Pinned execution plans for every caller-named target."""

    model_config = ConfigDict(frozen=True)
    targets: dict[Annotated[str, Field(min_length=1)], WorkerRequest] = Field(
        min_length=1
    )
    reuse: bool = Field(default=True, strict=True)
    catalog_fingerprint: str
    created_at: datetime

    @property
    def metrics(self) -> dict[str, str]:
        """Map caller names to registered metrics."""
        return {name: plan.metric for name, plan in self.targets.items()}


class JobRunProvenance(BaseModel):
    """Accepted state composed with observations from the current execution."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    @field_validator("accepted", "execution", mode="before")
    @classmethod
    def capture_values(cls, value: object) -> object:
        """Return independent values captured at construction."""
        return deepcopy(value)

    accepted: AcceptedJob | NamedAcceptedJob
    execution: ExecutionObservations | None = None

    @property
    def metric(self) -> str | None:
        """The registered metric for a single-metric job."""
        return (
            self.accepted.plan.metric
            if isinstance(self.accepted, AcceptedJob)
            else None
        )

    @property
    def targets(self) -> dict[str, str] | None:
        """The accepted name-to-metric mapping for a named job."""
        return (
            self.accepted.metrics
            if isinstance(self.accepted, NamedAcceptedJob)
            else None
        )


class WorkerEnvelope(BaseModel):
    """The authoritative accepted job stored in queue arguments."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    @field_validator("accepted", mode="before")
    @classmethod
    def capture_values(cls, value: object) -> object:
        """Return independent values captured at construction."""
        return deepcopy(value)

    job_id: JobId
    accepted: AcceptedJob | NamedAcceptedJob


class JobEnvelope(WorkerEnvelope):
    """Pinned single-metric queue request."""

    accepted: AcceptedJob


class JobProgress(StrictBaseModel):
    """Latest quantitative progress reported by a running metric."""

    timestamp: datetime = Field(description="UTC time of this progress update.")
    stage: str = Field(
        min_length=1,
        max_length=128,
        description="Stable name of the stage being measured.",
    )
    current: int | float = Field(
        ge=0,
        description="Non-negative amount completed in the current stage.",
    )
    total: int | float | None = Field(
        default=None,
        gt=0,
        description="Positive amount that completes the stage, when known.",
    )
    unit: str | None = Field(
        default=None,
        min_length=1,
        max_length=64,
        description="Human-readable unit for current and total values.",
    )
    message: str | None = Field(
        default=None,
        min_length=1,
        max_length=2048,
        description="Optional concise description of the progress update.",
    )

    @model_validator(mode="after")
    def validate_numbers(self) -> Self:
        """Validate that progress values are finite and internally consistent.

        Returns:
            The validated progress snapshot.

        Raises:
            ValueError: If a value is non-finite or current exceeds total.
        """
        for name, value in (("current", self.current), ("total", self.total)):
            if value is None:
                continue
            if isinstance(value, bool) or not math.isfinite(float(value)):
                msg = f"progress {name} must be a finite number"
                raise ValueError(msg)
        if self.total is not None and self.current > self.total:
            msg = "progress current must not exceed total"
            raise ValueError(msg)
        return self


class TargetJobOutputs(StrictBaseModel):
    """Complete named root outputs and their descriptive declarations."""

    outputs: dict[str, list[dict[str, JsonValue]] | dict[str, JsonValue]] = Field(
        min_length=1
    )
    output_metadata: dict[str, OutputMetadata] = Field(min_length=1)

    @model_validator(mode="after")
    def validate_outputs(self) -> Self:
        """Validate envelope shape without validating producer column schemas.

        Returns:
            The complete result.

        Raises:
            ValueError: If metadata keys or spatial output shapes are inconsistent.
        """
        if self.outputs.keys() != self.output_metadata.keys():
            msg = "output_metadata must describe exactly the named outputs"
            raise ValueError(msg)
        for value in self.outputs.values():
            if isinstance(value, dict) and (
                value.get("type") != "FeatureCollection"
                or not isinstance(value.get("features"), list)
            ):
                msg = "spatial outputs must be GeoJSON FeatureCollections"
                raise ValueError(msg)
        return self


class TableJobResult(TargetJobOutputs):
    """Complete outputs from a single metric."""

    kind: Literal["table"] = "table"
    job_id: JobId
    status: Literal["succeeded"] = "succeeded"
    provenance: JobRunProvenance | None = None


class NamedJobResult(StrictBaseModel):
    """Complete outputs and declarations grouped by caller name."""

    kind: Literal["targets"] = "targets"
    job_id: JobId
    status: Literal["succeeded"] = "succeeded"
    targets: dict[str, TargetJobOutputs]
    provenance: JobRunProvenance | None = None


class FailedJobResult(StrictBaseModel):
    """Terminal result for failed jobs."""

    kind: Literal["failed"] = Field(default="failed", description="Result kind.")
    job_id: JobId = Field(description="Job that produced the result.")
    status: Literal["failed"] = Field(
        default="failed",
        description="Terminal job status.",
    )
    error: dict[str, Any] = Field(description="Structured failure details.")
    provenance: JobRunProvenance | None = None


TerminalJobResult = Annotated[
    TableJobResult | NamedJobResult | FailedJobResult,
    Field(discriminator="kind"),
]
"""Typed terminal result of a job, discriminated by ``kind``."""

_TERMINAL_JOB_RESULT_ADAPTER: TypeAdapter[TerminalJobResult] = TypeAdapter(
    TerminalJobResult
)


def parse_job_result(payload: object) -> TerminalJobResult:
    """Parse a terminal job result payload into the discriminated result union.

    Returns:
        The validated terminal result matching the payload's result kind.
    """
    return _TERMINAL_JOB_RESULT_ADAPTER.validate_python(payload)


class ResultColumnSummary(StrictBaseModel):
    """Observed values; numeric bounds apply only to wholly numeric columns."""

    null_count: int = Field(ge=0)
    non_null_count: int = Field(ge=0)
    minimum: int | float | None = None
    maximum: int | float | None = None


class ResultOutputStatistics(StrictBaseModel):
    """Data-only statistics saved alongside immutable native tables."""

    row_count: int = Field(ge=0)
    spatial: bool
    crs: Literal["EPSG:4326"] | None = None
    geometry_types: list[str] = Field(default_factory=list)
    column_count: int = Field(ge=0)
    summary: dict[str, ResultColumnSummary] = Field(default_factory=dict)


class ResultOutputMetadata(ResultOutputStatistics):
    """Observed statistics with the job's accepted output declaration."""

    declaration: OutputMetadata


class TargetRequest(StrictBaseModel):
    """The registered metric and caller-supplied values for one target."""

    metric: str = Field(min_length=1, description="Metric name to execute.")
    inputs: dict[str, JsonValue] = Field(
        default_factory=dict, description="Named input selections."
    )
    parameters: dict[str, JsonValue] = Field(
        default_factory=dict, description="Calculation parameters."
    )

    @field_validator("metric", "inputs", "parameters", mode="before")
    @classmethod
    def validate_sections(cls, value: object) -> object:
        """Validate JSON sections before any coercion.

        Returns:
            The original JSON-compatible section for typed validation.
        """
        check_json_value(value)
        return value


class ScenarioOptions(StrictBaseModel):
    """Options shared by every target in the request."""

    reuse: bool = Field(
        default=True, strict=True, description="Reuse matching computations."
    )
    interventions: list[InterventionSpec] = Field(
        default_factory=list,
        description="Inline additions and removals by provider ID.",
    )

    @field_validator("interventions", mode="before")
    @classmethod
    def validate_interventions(cls, value: object) -> object:
        """Return JSON interventions for typed validation."""
        check_json_value(value)
        return value


class JobCreateRequest(TargetRequest, ScenarioOptions):
    """Single-metric request for REST or MCP."""


class NamedJobCreateRequest(ScenarioOptions):
    """One scenario shared by a nonempty mapping of named targets."""

    targets: dict[Annotated[str, Field(min_length=1)], TargetRequest] = Field(
        min_length=1
    )


class JobLinks(StrictBaseModel):
    """Convenience links returned with a newly queued job."""

    self: str = Field(min_length=1, description="URL for the job status resource.")
    result: str = Field(min_length=1, description="URL for the terminal job result.")


class JobCreateResponse(StrictBaseModel):
    """HTTP response returned after a job is accepted."""

    job_id: JobId = Field(description="Identifier assigned to the job.")
    metric: str = Field(min_length=1, description="Metric accepted for execution.")
    status: Literal["queued"] = Field(description="Initial lifecycle status.")
    links: JobLinks = Field(description="Related job API URLs.")


class NamedJobCreateResponse(StrictBaseModel):
    """Acknowledgement of one queued named job."""

    job_id: JobId
    targets: dict[str, str]
    status: Literal["queued"]
    links: JobLinks


class JobStatusInfo(StrictBaseModel):
    """Current status snapshot for a queued or completed job."""

    job_id: JobId = Field(description="Identifier assigned to the job.")
    status: JobLifecycleStatus = Field(description="Current lifecycle status.")
    updated_at: datetime = Field(description="Timestamp for the latest status update.")
    created_at: datetime = Field(description="Time the job was accepted.")
    started_at: datetime | None = Field(
        default=None, description="Time execution was claimed."
    )
    completed_at: datetime | None = Field(
        default=None, description="Time of the terminal lifecycle transition."
    )
    targets: dict[str, str] | None = Field(
        default=None, exclude_if=lambda value: value is None
    )
    metric: str | None = Field(
        default=None,
        min_length=1,
        description="Metric associated with the job when available.",
    )
    error: dict[str, Any] | None = Field(
        default=None,
        description="Structured failure details when the job failed.",
    )
    progress: JobProgress | None = Field(
        default=None,
        description="Most recently reported quantitative progress.",
    )


class JobListResponse(StrictBaseModel):
    """Admin response containing a page of matching live or terminal jobs."""

    jobs: list[JobStatusInfo] = Field(
        description="Matching active jobs in RQ order, or terminal jobs newest first."
    )


class AdminJobDetail(StrictBaseModel):
    """Native job diagnostics available only to administrators."""

    snapshot: JobStatusInfo
    queue: str
    worker_id: str | None = None
    failure_diagnostics: str | None = None
