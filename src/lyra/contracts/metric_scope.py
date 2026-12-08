"""Metric computation granularity and declared output ownership."""

from collections.abc import Mapping
from typing import Literal

from lyra.contracts.dependencies import (
    Dependency,
    LocationDependency,
    validate_bindings,
)

Granularity = Literal["full", "per_location"]
CachePolicy = Literal["off", "full", "per_location"]
OutputScope = Literal["location", "unpartitioned"]


def primary_input(inputs: Mapping[str, Dependency | LocationDependency]) -> str | None:
    """Return the sole declared owner after validating nested bindings.

    Raises:
        ValueError: If multiple owners or nested ownership overrides are declared.
    """
    owners = []
    for name, dependency in inputs.items():
        validate_bindings(dict(dependency.locations), "locations")
        if isinstance(dependency, LocationDependency) and dependency.primary:
            owners.append(name)
    if len(owners) > 1:
        msg = "Metrics permit only one primary location input"
        raise ValueError(msg)
    return owners[0] if owners else None


def validate_cache(cache: CachePolicy) -> None:
    """Validate the location operation cache policy.

    Raises:
        ValueError: If the policy is malformed.
    """
    if not isinstance(cache, str) or cache not in {"off", "full", "per_location"}:
        msg = "cache must be 'off', 'full', or 'per_location'"
        raise ValueError(msg)


def validate_granularity(granularity: Granularity, scope: OutputScope) -> None:
    """Validate the declared unit of independent computation.

    Raises:
        ValueError: If the unit is invalid or lacks a primary location input.
    """
    if not isinstance(granularity, str) or granularity not in {"full", "per_location"}:
        msg = "granularity must be 'full' or 'per_location'"
        raise ValueError(msg)
    if granularity == "per_location" and scope == "unpartitioned":
        msg = (
            "Unpartitioned metrics require a primary input for per_location granularity"
        )
        raise ValueError(msg)
