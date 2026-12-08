"""Canonical declared value identities, independent of execution and storage."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from typing import TYPE_CHECKING, Literal

from lyra.contracts.types import validate_json_value

if TYPE_CHECKING:
    from lyra.contracts.origins import Origin
    from lyra.contracts.provider_scope import DatasetScope


def check_json_value(value: object, path: str = "value") -> None:
    """Reject Python values that JSON encoding would coerce or cannot represent.

    Raises:
        ValueError: If a value is not a finite JSON primitive or container.
    """
    try:
        validate_json_value(value)
    except ValueError as exc:
        message = f"{path}: expected a finite JSON value with string object keys"
        raise ValueError(message) from exc


def same_json(left: object, right: object) -> bool:
    """Return whether finite JSON values have equal canonical representations."""
    return json.dumps(left, sort_keys=True, allow_nan=False) == json.dumps(
        right, sort_keys=True, allow_nan=False
    )


def value_key(payload: object) -> str:
    """Return the SHA-256 key of strictly supported compact JSON values."""
    check_json_value(payload, "identity")
    encoded = json.dumps(
        payload, sort_keys=True, separators=(",", ":"), allow_nan=False
    )
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


@dataclass(frozen=True)
class ComputationIdentity:
    """Complete effective bindings for one metric or operation computation."""

    kind: Literal["metric", "operation"]
    node_id: str
    code_revision: str | None
    output_scope: Literal["location", "unpartitioned"]
    parameters: dict
    inputs: dict
    primary_input: str | None = None
    origins: frozenset[Origin] = frozenset()
    target: DatasetScope | None = None
    computation_scope: Literal["complete", "per_location"] = "complete"

    capture_id: str | None = None

    @property
    def payload(self) -> dict:
        """A descriptor with unordered origins normalized."""
        result = {
            "kind": self.kind,
            "implementation": [self.node_id, self.code_revision],
            "output_scope": self.output_scope,
            "computation_scope": self.computation_scope,
            "parameters": self.parameters,
            "inputs": self.inputs,
        }
        if self.capture_id is not None:
            result["capture_id"] = self.capture_id
        if self.primary_input is not None:
            result["primary_input"] = self.primary_input
        if self.kind == "operation":
            result["target"] = self.target.identity_payload if self.target else None
        else:
            result["origins"] = sorted(
                (
                    {"id": origin.id, "revision": origin.revision}
                    for origin in self.origins
                ),
                key=lambda item: json.dumps(item, sort_keys=True),
            )
        return result

    @property
    def key(self) -> str:
        """The computation key itself is its stored-value key."""
        return value_key(self.payload)
