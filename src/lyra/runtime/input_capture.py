"""Capture execution-owned location selections at the metric retention boundary."""

from dataclasses import dataclass, field, replace
from typing import TYPE_CHECKING
from uuid import UUID, uuid4

from lyra.contracts.outputs import forwarding_schema
from lyra.contracts.provider_scope import DatasetScope, RecordReferences
from lyra.contracts.results import LocationInputDescription
from lyra.runtime.lineage import Selection
from lyra.runtime.location_inputs import (
    InputBindings,
    InputSelection,
    LocationInputs,
    OperationSelection,
    PublicationInputs,
)
from lyra.runtime.provider_records import ProviderRecords, provider_registration
from lyra.runtime.sqlite_store import DamagedDataError

if TYPE_CHECKING:
    import sqlalchemy as sa

    from lyra.runtime.arguments import PreparedResolvedInvocation
    from lyra.runtime.native_inputs import NativeLocationInput
    from lyra.runtime.planning.bindings import BoundInvocation
    from lyra.runtime.planning.catalog import CompiledCatalog
    from lyra.runtime.sqlite_store import Header, SQLiteStore


@dataclass(frozen=True)
class CapturedInputs:
    """Owned named selections and their computation partitions for publication."""

    node: str
    bound_use: "BoundInvocation | None"
    locations: dict[str, "NativeLocationInput"]
    datasets: dict[str, DatasetScope]
    computations: tuple[tuple["Header", tuple[str, ...]], ...]
    batch_id: UUID = field(default_factory=uuid4)
    shared_names: frozenset[str] = frozenset()


def capture_inputs(
    invocation: "PreparedResolvedInvocation",
    computations: tuple[tuple["Header", tuple[str, ...]], ...],
) -> CapturedInputs:
    """Return the selected records, scopes and lineage without accessing storage."""
    return CapturedInputs(
        invocation.node,
        invocation.bound_use,
        {name: replace(value) for name, value in invocation.locations.items()},
        {
            name: invocation.location_contract(name).provider_scope.model_copy(
                deep=True
            )
            for name in invocation.locations
        },
        computations,
    )


def publish_inputs(
    retained: PublicationInputs,
    catalog: "CompiledCatalog",
    captured: CapturedInputs,
    *,
    shared_references: dict[str, tuple[str, ...]] | None = None,
) -> dict[str, InputBindings]:
    """Publish the captured input selections on the metric writer's connection.

    Returns:
        Input inventories keyed by metric computation.
    """
    computations = captured.computations
    primary_name = catalog.graph.nodes[captured.node].node.primary_input
    primary = captured.locations.get(primary_name or "")
    store, connection = retained.store, retained.writer
    shared: dict[str, tuple[str, ...]] = {}
    grouped: dict[str, dict[str, tuple[str, ...]]] = {}
    for name, value in captured.locations.items():
        if shared_references is not None and name in shared_references:
            shared[name] = shared_references[name]
            continue
        selection = _publish_records(store, connection, catalog, captured, name)

        if (
            primary is not None
            and primary.ids
            and _grouped_input(value, primary, captured.bound_use)
        ):
            for group in dict.fromkeys(
                group for _, partitions in computations for group in partitions
            ):
                membership = value.membership.related(
                    primary.membership, owners=frozenset({group})
                )
                grouped.setdefault(group, {})[name] = (
                    _capture(retained, connection, selection, value, membership),
                )
        else:
            shared[name] = (_capture(retained, connection, selection, value, None),)
            if shared_references is not None and name in captured.shared_names:
                shared_references[name] = shared[name]
    return {
        header.value_key: InputBindings(
            names=tuple(captured.locations),
            selections=shared,
            groups={group: grouped[group] for group in partitions if group in grouped},
        )
        for header, partitions in computations
    }


def _grouped_input(
    value: "NativeLocationInput",
    primary: "NativeLocationInput",
    bound: "BoundInvocation | None",
) -> bool:
    """Return whether owner groups preserve every row of this captured input."""
    related = value.membership.related(primary.membership)
    if related is None:
        return False
    if bound is not None and bound.per_location:
        return True
    complete_pairs = related.positions is None or len(related.positions) == len(
        value.frame
    )
    return complete_pairs and set(related.acquired_ids) == set(value.ids)


def _publish_records(
    store: "SQLiteStore",
    connection: "sa.Connection",
    catalog: "CompiledCatalog",
    captured: CapturedInputs,
    name: str,
) -> InputSelection:
    """Publish the records under their immutable owners.

    Returns:
        The complete input selection before partitioning.

    Raises:
        DamagedDataError: If forwarding metadata is absent.
    """
    value = captured.locations[name]
    binding = captured.bound_use.locations[name] if captured.bound_use else None
    dataset = (
        binding.storage_scope
        if binding and binding.addition_keys is not None
        else captured.datasets[name]
    )
    addition_keys = (
        {key: binding.addition_keys[key] for key in value.added_ids}
        if binding and binding.addition_keys is not None
        else {}
    )
    references = (
        RecordReferences(dataset, addition_keys=addition_keys)
        if binding and binding.addition_keys is not None
        else RecordReferences(value.contract.provider_scope, value.added_ids)
    )
    provider = catalog.provider_registry[value.contract.provider_id]
    ProviderRecords(store).publish(
        provider,
        value.frame.drop(
            columns=["source_location_id"], errors="ignore"
        ).drop_duplicates("location_id"),
        connection=connection,
        references=references,
    )
    registration = provider_registration(provider)
    description = LocationInputDescription(
        kind="provider",
        provider_scope=dataset,
        table_schema=provider.schema.metadata,
        availability="available",
    )

    if value.source_scope is not None:
        store.register(connection, (registration,))
        if value.description is None:
            msg = "Missing forwarding description"
            raise DamagedDataError(msg)
        description = LocationInputDescription(
            kind="correspondence",
            provider_scope=dataset,
            source_scope=binding.source.storage_scope
            if binding and binding.source
            else value.source_scope.provider_scope,
            table_schema=value.description,
            availability="available",
        )
        registration = registration.forwarded
    return InputSelection(
        description=description,
        registration=registration,
        records=value.ids if addition_keys else (),
        addition_keys=addition_keys,
    )


def _capture(
    retained: LocationInputs,
    connection: "sa.Connection",
    selection: InputSelection,
    value: "NativeLocationInput",
    membership: Selection | None,
) -> str:
    """Return a durable reference to the selected immediate records or pairs."""
    targets = tuple(
        sorted(value.ids if membership is None else membership.acquired_ids)
    )
    if value.source_scope is None:
        return retained.publish(
            selection.model_copy(
                update={
                    "records": targets,
                    "added_ids": tuple(
                        sorted(
                            value.added_ids.intersection(targets)
                            - selection.addition_keys.keys()
                        )
                    ),
                    "addition_keys": {
                        key: selection.addition_keys[key]
                        for key in targets
                        if key in selection.addition_keys
                    },
                }
            ),
            connection=connection,
        )
    pairs = value.membership.pairs
    positions = None if membership is None else membership.positions
    selected_sources = (
        {source for source, _ in pairs}
        if positions is None
        else {pairs[i][0] for i in positions}
    )
    computations = value.computations if membership is None else membership.computations
    return retained.publish(
        selection.model_copy(
            update={
                "operations": _operation_selections(
                    retained.store, connection, computations, selected_sources, targets
                ),
                "added_ids": tuple(sorted(value.added_ids.intersection(targets))),
            }
        ),
        connection=connection,
    )


def _operation_selections(
    store: "SQLiteStore",
    connection: "sa.Connection",
    computations: tuple[tuple[str, str | None], ...],
    selected_sources: set[str],
    targets: tuple[str, ...],
) -> tuple[OperationSelection, ...]:
    references = {}
    for key, source in computations:
        references.setdefault(key, []).append(source)
    operations = []
    for key, sources in references.items():
        header = store.header(connection, key, required=True)
        counts = header.output_rows["pairs"] if header.output_rows else {}
        if not isinstance(counts, dict):
            msg = "Missing operation completion"
            raise DamagedDataError(msg)
        operations.append(
            OperationSelection(
                header=header,
                sources=(
                    tuple(source for source in counts if source in selected_sources)
                    if None in sources and header.output_rows
                    else tuple(source for source in sources if source is not None)
                ),
                targets=targets,
            )
        )
    return tuple(operations)


def capture_skipped_inputs(
    store: "SQLiteStore",
    catalog: "CompiledCatalog",
    bound: "BoundInvocation",
    matching: dict[str, tuple[str, ...]],
    *,
    connection: "sa.Connection | None" = None,
) -> InputBindings:
    """Retain declaration-only inputs when no metric computation was produced.

    Returns:
        Durable known-empty or explicitly unavailable selections.
    """
    with store.schema_transaction(connection) as writer:
        return _capture_skipped_inputs(store, writer, catalog, bound, matching)


def _capture_skipped_inputs(
    store: "SQLiteStore",
    connection: "sa.Connection",
    catalog: "CompiledCatalog",
    bound: "BoundInvocation",
    matching: dict[str, tuple[str, ...]],
) -> InputBindings:
    retained = LocationInputs(store)
    references = {}
    for name, value in bound.locations.items():
        if value.identity in matching:
            references[name] = matching[value.identity]
            continue
        provider = catalog.provider_registry[value.provider.provider_id]
        registration = provider_registration(provider)
        schema = provider.schema.metadata.model_copy(deep=True)
        source = value.source
        if source is None and value.upstream is not None:
            source = next(iter(value.upstream.locations.values()))
        source_scope = (
            source.storage_scope
            if source is not None
            else value.supplied.source_scope.provider_scope
            if value.supplied is not None and value.supplied.source_scope is not None
            else None
        )
        derived = source_scope is not None
        if derived:
            store.register(connection, (registration,))
            registration = registration.forwarded
            schema = forwarding_schema(schema)
        operations = []
        if value.computations:
            for key, group in value.computations:
                header = store.header(connection, key, required=True)
                counts = header.output_rows["pairs"] if header.output_rows else {}
                operations.append(
                    OperationSelection(
                        header=header,
                        sources=(group,)
                        if group is not None
                        else tuple(counts)
                        if isinstance(counts, dict)
                        else (),
                        targets=value.ids,
                    )
                )
        # None is unresolved. A resolved empty membership can have no operation
        # computations when there were zero source partitions.
        available = value.ids == ()
        description = LocationInputDescription(
            kind="correspondence" if derived else "provider",
            provider_scope=value.storage_scope,
            source_scope=source_scope,
            table_schema=schema,
            availability="available" if available else "not_materialized",
        )
        references[name] = (
            retained.publish(
                InputSelection(
                    description=description,
                    registration=registration,
                    operations=tuple(operations) if available else (),
                ),
                connection=connection,
            ),
        )
    return InputBindings(names=tuple(references), selections=references)


def remember_inputs(
    invocation: "PreparedResolvedInvocation | CapturedInputs",
    captured: dict[str, InputBindings],
    matching: dict[str, tuple[str, ...]],
    *,
    already_matched: frozenset[str] = frozenset(),
) -> None:
    """Remember only complete execution-owned bindings for skipped consumers."""
    if invocation.bound_use is None:
        return
    for name, binding in invocation.bound_use.locations.items():
        if (
            name in already_matched
            or binding.ids is None
            or set(binding.ids) != set(invocation.locations[name].ids)
        ):
            continue
        native = invocation.locations[name]
        if native.source_scope is not None and set(binding.pairs) != set(
            native.frame[["source_location_id", "location_id"]].itertuples(
                index=False, name=None
            )
        ):
            continue
        references = tuple(
            dict.fromkeys(
                reference
                for inventory in captured.values()
                for reference in inventory.selected().selections.get(name, ())
            )
        )
        if references:
            matching[binding.identity] = references
