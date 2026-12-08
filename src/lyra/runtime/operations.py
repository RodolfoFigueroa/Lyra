"""Completed operation mappings and managed acquisition of authoritative targets."""

from collections.abc import Mapping
from dataclasses import dataclass
from types import MappingProxyType

import pandas as pd

from lyra.contracts.locations import LocationContractReference, LocationSelection
from lyra.contracts.outputs import OutputMetadata, forwarding_schema
from lyra.runtime.arguments import PreparedResolvedInvocation
from lyra.runtime.invocation import BoundPlugin
from lyra.runtime.lineage import Membership
from lyra.runtime.locations import LocationResolver
from lyra.runtime.native_inputs import NativeLocationInput


@dataclass(frozen=True)
class OperationResult:
    """Owned source groups, separate source scope, and unique target records."""

    groups: Mapping[str, tuple[str, ...]]
    source_scope: LocationContractReference
    targets: NativeLocationInput
    source: NativeLocationInput | None = None

    def __post_init__(self) -> None:
        """Detach mappings and scope from their producers."""
        object.__setattr__(self, "groups", MappingProxyType(dict(self.groups)))
        object.__setattr__(
            self, "source_scope", self.source_scope.model_copy(deep=True)
        )


def execute_operation(
    plugin: BoundPlugin,
    invocation: PreparedResolvedInvocation,
    resolver: LocationResolver,
    *,
    retained: Mapping[str, tuple[str, ...]] | None = None,
    target_use_id: str | None = None,
) -> OperationResult:
    """Invoke and acquire targets within the caller's execution resource scope.

    Returns:
        A successful operation's completed groups and authoritative targets.

    Raises:
        ValueError: If the invocation does not declare a fixed operation target.
    """
    node = plugin.node_manifest(invocation.node)
    if (
        node is None
        or node.kind != "location_operation"
        or node.target_provider is None
    ):
        message = "Operation invocation requires a fixed target provider"
        raise ValueError(message)
    source = next(iter(invocation.locations.values()))
    target = resolver.providers[node.target_provider]
    contract = (
        invocation.bound_use.target_contract
        if invocation.bound_use
        else resolver.contract_for(target).captured()
    )
    if node.has_target_selector and source.ids:
        expression = plugin.invoke_target_selector(invocation, target)
        if expression is None:
            message = "Nonempty operation sources require a selector expression"
            raise ValueError(message)
        if resolver.report is not None:
            resolver.report.observe_selector(invocation.bound_use)
        candidates = resolver.select(
            node.target_provider, expression, use_id=target_use_id, contract=contract
        )
        groups = plugin.invoke_operation(invocation, candidates)
    else:
        groups = plugin.invoke_operation(invocation)
    return acquire_operation_targets(
        {**(retained or {}), **groups},
        source,
        contract,
        resolver,
        use_id=target_use_id,
    )


def acquire_operation_targets(
    groups: Mapping[str, tuple[str, ...]],
    source: NativeLocationInput,
    contract: LocationContractReference,
    resolver: LocationResolver,
    *,
    use_id: str | None = None,
) -> OperationResult:
    """Acquire distinct targets through the run's exact-ID boundary.

    Returns:
        Completed groups and validated records, including empty target scope.
    """
    resolver.retain(source)
    ids = sorted({target for targets in groups.values() for target in targets})
    targets = resolver.resolve(
        {"targets": LocationSelection(provider=contract.provider_id, ids=ids)},
        use_ids={"targets": use_id},
        contracts={"targets": contract},
    )["targets"]
    return OperationResult(groups, source.contract, targets, source)


def forward_correspondences(
    result: OperationResult,
    target_description: OutputMetadata,
    *,
    computations: tuple[tuple[str, str | None], ...] = (),
) -> NativeLocationInput:
    """Return target records in the operation's immediate pair order."""
    pairs = tuple(
        (source, target) for source, ids in result.groups.items() for target in ids
    )
    membership = Membership(
        object(),
        result.targets.ids,
        pairs,
        computations,
        result.source.membership if result.source is not None else None,
    )
    return forward_pairs(
        membership, result.targets, result.source_scope, target_description
    )


def forward_pairs(
    membership: Membership,
    targets: NativeLocationInput,
    source_scope: LocationContractReference,
    description: OutputMetadata,
) -> NativeLocationInput:
    """Expand validated target records in the selected correspondence order.

    Returns:
        Target records retaining their immediate source relationship and computations.

    Raises:
        ValueError: If structural names collide or mapping pairs are invalid.
    """
    if {"source_location_id", "row_key"} & set(targets.frame.columns):
        message = "Target attributes collide with correspondence structural names"
        raise ValueError(message)
    pairs = membership.pairs
    if len(pairs) != len(set(pairs)) or any(
        not isinstance(source, str) or not isinstance(target, str)
        for source, target in pairs
    ):
        message = "Correspondence identities require unique non-null string pairs"
        raise ValueError(message)
    # Label selection preserves extension dtypes, geometry, and CRS even when empty.
    frame = (
        targets.frame.set_index("location_id", drop=False)
        .loc[[target for _, target in pairs]]
        .reset_index(drop=True)
    )
    frame.insert(
        0,
        "source_location_id",
        pd.Series([source for source, _ in pairs], dtype=object),
    )
    return NativeLocationInput(
        frame,
        targets.contract,
        source_scope=source_scope,
        added_ids=targets.added_ids,
        description=forwarding_schema(description),
        source=membership.source,
        lineage=membership.lineage,
        computations=membership.computations,
    )
