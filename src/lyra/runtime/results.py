"""Caller-owned tables and descriptions from one local execution."""

from dataclasses import dataclass
from importlib import import_module
from pathlib import Path
from typing import TYPE_CHECKING, Self

from lyra.contracts.references import JobId
from lyra.contracts.reports import ExecutionReport, NamedExecutionReport
from lyra.contracts.reports import ReportOutput as RunOutputMetadata
from lyra.contracts.results import ExecutionMetadata, ResultDescription
from lyra.contracts.strict import StrictBaseModel

if TYPE_CHECKING:
    from lyra.data.results import NativeOutputs
    from lyra.runtime.execution import ExecutionOutcome, NamedExecutionOutcome
    from lyra.runtime.result_store import ResultStore


__all__ = [
    "EvaluationResult",
    "EvaluationTarget",
    "ExecutionMetadata",
    "NamedEvaluationResult",
    "NamedRunMetadata",
    "NamedRunResult",
    "ResultStore",
    "RunMetadata",
    "RunOutputMetadata",
    "RunResult",
]


class RunMetadata(ResultDescription):
    """Retained local execution metadata and its permanent store address."""

    store_path: Path


@dataclass(eq=False)
class EvaluationResult:
    """Caller-owned tables and report from one transient evaluation."""

    tables: "NativeOutputs"
    report: ExecutionReport

    @classmethod
    def from_outcome(cls, outcome: "ExecutionOutcome") -> Self:
        """Return caller-owned views of the completed evaluation evidence."""
        return cls(
            tables=outcome.copy_outputs(),
            report=outcome.report_state.complete().model_copy(deep=True),
        )


@dataclass
class EvaluationTarget:
    """Owned tables from a caller-named metric invocation."""

    tables: "NativeOutputs"


@dataclass(eq=False)
class NamedEvaluationResult:
    """Owned target tables and one finalized report for the named request."""

    targets: dict[str, EvaluationTarget]
    report: NamedExecutionReport

    @classmethod
    def from_outcome(cls, outcome: "NamedExecutionOutcome") -> Self:
        """Return independent tables for each name, including aliases."""
        return cls(
            {
                name: EvaluationTarget(target.copy_outputs())
                for name, target in outcome.targets.items()
            },
            outcome.report.model_copy(deep=True),
        )


class NamedRunMetadata(StrictBaseModel):
    """Store address and verified descriptions of the caller's targets."""

    job_id: JobId
    store_path: Path
    targets: dict[str, ResultDescription]


@dataclass
class NamedRunResult:
    """Committed named outputs and their common store address."""

    targets: dict[str, EvaluationTarget]
    report: NamedExecutionReport
    metadata: NamedRunMetadata


@dataclass
class RunResult:
    """Native named tables and metadata owned by the caller.

    Fields use ordinary access; callers can explicitly copy values when needed.
    """

    tables: "NativeOutputs"
    metadata: RunMetadata
    report: ExecutionReport


def __getattr__(name: str) -> object:
    """Load retained access only when requested, keeping metadata imports offline.

    Returns:
        The public ResultStore facade.

    Raises:
        AttributeError: If the requested name is not exported.
    """
    if name == "ResultStore":
        return import_module("lyra.runtime.result_store").ResultStore
    raise AttributeError(name)
