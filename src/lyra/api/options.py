"""Connection and request options for Lyra API clients."""

from __future__ import annotations

import math
from collections.abc import Mapping
from dataclasses import dataclass
from typing import TYPE_CHECKING

from typing_extensions import TypedDict

if TYPE_CHECKING:
    from collections.abc import Sequence

    from lyra.contracts.types import JsonObject
    from lyra.data.interventions import Intervention


JobTargets = Mapping[str, Mapping[str, object]]
"""Named metric requests with their input selections and parameters."""


@dataclass(frozen=True, slots=True)
class RunOptions:
    """Options that affect submission and waiting for a metric run."""

    timeout: float | None = None
    poll_interval: float = 5.0

    def __post_init__(self) -> None:
        """Reject invalid polling cadence before submitting a run.

        Raises:
            ValueError: If the polling interval is nonpositive or non-finite.
        """
        if not math.isfinite(self.poll_interval) or self.poll_interval <= 0:
            msg = "poll_interval must be positive and finite"
            raise ValueError(msg)


class RunRequestOptions(TypedDict, total=False):
    """Keyword options for submitting, waiting, and saving a result."""

    options: RunOptions | None


class _SharedOptions(TypedDict, total=False):
    """Request-wide options for either submission form."""

    reuse: bool
    interventions: Sequence[Intervention] | None


class MetricOptions(_SharedOptions, total=False):
    """Input selections and parameters for a single registered metric."""

    inputs: JsonObject | None
    parameters: JsonObject | None


class ScenarioOptions(_SharedOptions, closed=True):
    """Shared options accepted with a named mapping."""
