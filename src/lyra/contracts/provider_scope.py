"""Provider declarations and captured read identities for retained records."""

import json
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from types import MappingProxyType
from typing import Annotated, Self
from uuid import uuid4

from pydantic import ConfigDict, Field, field_serializer, model_validator
from typing_extensions import override

from lyra.contracts.origins import Origin
from lyra.contracts.revision_tokens import ImplementationRevision
from lyra.contracts.strict import StrictBaseModel
from lyra.contracts.value_identity import value_key

InterventionID = Annotated[str, Field(strict=True, min_length=1)]


class InterventionIdentity(StrictBaseModel):
    """Submitted intervention labels for one catalog."""

    model_config = ConfigDict(strict=True, frozen=True)
    catalog: InterventionID
    id: InterventionID
    revision: InterventionID


class ProviderScope(StrictBaseModel):
    """Identify a provider's fixed dataset independently of resource bindings.

    Origins are copied into an unordered immutable collection, deduplicated by
    external identity. Their descriptions remain available as metadata; equivalent
    descriptions need not be unique. Provider and origin descriptions are retained
    metadata and do not affect equality, hashing, or execution identity.
    None is a stable omitted code revision.
    """

    model_config = ConfigDict(strict=True, frozen=True)

    provider_id: Annotated[str, Field(min_length=1)]
    code_revision: ImplementationRevision | None = None
    origins: Annotated[frozenset[Origin], Field(strict=False)] = frozenset()
    description: str | None = None
    capture_id: str | None = Field(default=None, exclude_if=lambda value: value is None)

    @property
    def versioned(self) -> bool:
        """Whether every contributing origin identifies an immutable release."""
        return all(origin.revision is not None for origin in self.origins)

    def captured(self, capture_id: str | None = None) -> Self:
        """Return the concrete record scope for one external read."""
        if self.versioned or self.capture_id is not None:
            return self
        return self.model_copy(update={"capture_id": capture_id or uuid4().hex})

    @property
    def declaration(self) -> Self:
        """The author's scope independently of a particular read."""
        return self.model_copy(update={"capture_id": None}) if self.capture_id else self

    @override
    def __eq__(self, other: object) -> bool:
        """Return whether provider identities match, independent of descriptions."""
        if not isinstance(other, ProviderScope):
            return NotImplemented
        return (
            self.provider_id,
            self.code_revision,
            self.origins,
            self.capture_id,
        ) == (other.provider_id, other.code_revision, other.origins, other.capture_id)

    @override
    def __hash__(self) -> int:
        """Return a hash of the same identity fields used for equality."""
        return hash(
            (self.provider_id, self.code_revision, self.origins, self.capture_id)
        )

    @field_serializer("origins")
    @staticmethod
    def serialize_origins(origins: frozenset[Origin]) -> list[dict[str, str | None]]:
        """Return transport-safe origin records in deterministic order."""
        return sorted(
            (origin.model_dump() for origin in origins),
            key=lambda item: json.dumps(item, sort_keys=True),
        )

    @property
    def identity_payload(self) -> dict[str, object]:
        """Canonical declaration identity, independent of descriptions."""
        return {
            "provider_id": self.provider_id,
            "code_revision": self.code_revision,
            **({"capture_id": self.capture_id} if self.capture_id else {}),
            "origins": sorted(
                (
                    {"id": origin.id, "revision": origin.revision}
                    for origin in self.origins
                ),
                key=lambda item: json.dumps(item, sort_keys=True),
            ),
        }


class EffectiveScope(StrictBaseModel):
    """A request's view of an unchanged base declaration."""

    model_config = ConfigDict(strict=True, frozen=True)

    base: ProviderScope
    intervention: InterventionIdentity
    content_key: Annotated[str, Field(min_length=1)] | None = Field(
        default=None, exclude_if=lambda value: value is None
    )

    @property
    def _change_identity(self) -> str | InterventionIdentity:
        # Historical retained scopes were addressed by their submitted identity.
        return self.content_key if self.content_key is not None else self.intervention

    @override
    def __eq__(self, other: object) -> bool:
        """Return whether the effective datasets match independently of their labels."""
        if not isinstance(other, EffectiveScope):
            return NotImplemented
        return (self.base, self._change_identity) == (
            other.base,
            other._change_identity,
        )

    @override
    def __hash__(self) -> int:
        """Return a hash of the effective dataset fields used for equality."""
        return hash((self.base, self._change_identity))

    @model_validator(mode="after")
    def validate_catalog(self) -> Self:
        """Return a scope qualified by a set targeting the same catalog.

        Raises:
            ValueError: If the set belongs to another provider.
        """
        if self.intervention.catalog != self.base.provider_id:
            msg = "Intervention catalog differs from the base provider"
            raise ValueError(msg)
        return self

    def captured(self, capture_id: str | None = None) -> Self:
        """Return the intervention applied to the captured base records."""
        base = self.base.captured(capture_id)
        return self if base is self.base else self.model_copy(update={"base": base})

    @property
    def validation_key(self) -> str:
        """Address of the persisted complete membership check."""
        return value_key(self.identity_payload)

    @property
    def provider_id(self) -> str:
        """Public ID of the underlying registered provider."""
        return self.base.provider_id

    @property
    def origins(self) -> frozenset[Origin]:
        """Declared external origins of the base records."""
        return self.base.origins

    @property
    def code_revision(self) -> ImplementationRevision | None:
        """Declared implementation revision of the base provider."""
        return self.base.code_revision

    @property
    def description(self) -> str | None:
        """Captured descriptive metadata of the base provider."""
        return self.base.description

    @property
    def identity_payload(self) -> dict[str, object]:
        """Canonical identity of the base dataset and applicable changes."""
        return {
            "base": self.base.identity_payload,
            "intervention": self.content_key or self.intervention.model_dump(),
        }


DatasetScope = ProviderScope | EffectiveScope


class RecordIdentity(StrictBaseModel):
    """Identify one immutable base or added record by its owning scope."""

    model_config = ConfigDict(strict=True, frozen=True)

    scope: DatasetScope
    location_id: Annotated[str, Field(min_length=1)]
    content_key: Annotated[str, Field(min_length=1)] | None = None

    @property
    def identity_payload(self) -> dict[str, object]:
        """The record descriptor without acquisition metadata."""
        return {
            "kind": "record",
            **(
                {"content_key": self.content_key}
                if self.content_key is not None
                else {}
            ),
            "scope": self.scope.identity_payload,
            "location_id": self.location_id,
        }

    @property
    def key(self) -> str:
        """The immutable record's SHA-256 value key."""
        return value_key(self.identity_payload)


@dataclass(frozen=True)
class RecordReferences:
    """Dataset scope and the added IDs needed to address a selection's records."""

    scope: DatasetScope
    added_ids: frozenset[str] = frozenset()
    addition_keys: Mapping[str, str] = field(default_factory=dict)

    def __post_init__(self) -> None:
        """Capture added membership independently of its producer.

        Raises:
            ValueError: If additions lack an intervention identity.
        """
        if self.added_ids and not isinstance(self.scope, EffectiveScope):
            msg = "Added record references require an effective scope"
            raise ValueError(msg)
        object.__setattr__(self, "added_ids", frozenset(self.added_ids))
        object.__setattr__(
            self, "addition_keys", MappingProxyType(dict(self.addition_keys))
        )

    @property
    def base(self) -> ProviderScope:
        """Declaration under which the typed record schema was registered."""
        return self.scope.base if isinstance(self.scope, EffectiveScope) else self.scope

    def by_key(self, ids: Iterable[str]) -> dict[str, RecordIdentity]:
        """Address each selected ID under its immutable record owner.

        Returns:
            Qualified references suitable for a grouped read or publication.
        """
        base = self.base
        result = {}
        for location in dict.fromkeys(ids):
            reference = RecordIdentity(
                scope=self.scope if location in self.added_ids else base,
                location_id=location,
                content_key=self.addition_keys.get(location),
            )
            result[reference.key] = reference
        return result
