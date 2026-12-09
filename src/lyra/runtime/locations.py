"""Shared provider acquisition into existing execution and storage bindings."""

from collections.abc import Mapping, Sequence
from dataclasses import KW_ONLY, InitVar, dataclass, field
from functools import partial
from typing import TYPE_CHECKING, Any, cast

import geopandas as gpd
import ibis.expr.operations as ops
import ibis.expr.types as ir
import pandas as pd

from lyra.contracts.accepted import PreparedExecution
from lyra.contracts.errors import (
    LocationAcquisitionError,
    LocationProviderContractError,
    LocationSelectionError,
)
from lyra.contracts.locations import LocationContractReference, LocationSelection
from lyra.contracts.provider_scope import DatasetScope, RecordReferences
from lyra.contracts.resources import ResourceConfig
from lyra.data.intervention_records import decode_additions
from lyra.runtime.native_inputs import NativeLocationInput
from lyra.runtime.planning.provider_preparation import PreparedProviderInput
from lyra.runtime.planning.provider_registry import RegisteredProvider
from lyra.runtime.provider_acquisition import (
    CatalogChanges,
    acquire_provider_candidates,
    acquire_provider_input,
)
from lyra.runtime.provider_records import ProviderRecords
from lyra.runtime.resources import ResourceScope
from lyra.sdk.resources import BaseIO

if TYPE_CHECKING:
    import sqlalchemy as sa

    from lyra.contracts.interventions import AcceptedIntervention
    from lyra.runtime.report_collection import ReportCollection
    from lyra.runtime.session_memo import MemoOwner, SessionMemo
    from lyra.runtime.sqlite_store import SQLiteStore


@dataclass
class ProviderCapture:
    """Owned provider rows and complete predicate memberships in one evaluation."""

    records: dict[LocationContractReference, NativeLocationInput] = field(
        default_factory=dict, init=False
    )
    queries: dict[tuple[LocationContractReference, ops.Relation], tuple[str, ...]] = (
        field(default_factory=dict, init=False)
    )

    addition_keys: dict[str, Mapping[str, str]] = field(default_factory=dict)

    backing: list[tuple[str, LocationContractReference, str, bool]] = field(
        default_factory=list
    )

    def record_references(
        self,
        scope: DatasetScope,
        ids: Sequence[str],
        added: frozenset[str] = frozenset(),
    ) -> RecordReferences:
        """Return content addresses for selected records on the captured baseline."""
        keys = self.addition_keys.get(scope.provider_id, {})
        return RecordReferences(
            scope,
            added_ids=frozenset(location for location in added if location not in keys),
            addition_keys={
                location: keys[location] for location in ids if location in keys
            },
        )

    def retain(self, memo: "SessionMemo", owner: "MemoOwner", *, reuse: bool) -> None:
        """Replace working frames with references to individual captured records."""
        for contract, value in self.records.items():
            refs = self.record_references(
                contract.provider_scope, value.ids, value.added_ids
            )
            for index, (key, record) in enumerate(refs.by_key(value.ids).items()):
                reference = key if reuse and refs.base.versioned else owner.private(key)
                if reference not in owner.keys:
                    memo.put(
                        reference, value.frame.iloc[[index]].reset_index(drop=True)
                    )
                self.backing.append(
                    (
                        reference,
                        contract,
                        record.location_id,
                        record.location_id in value.added_ids,
                    )
                )
        self.records.clear()
        self.queries.clear()

    def publish(
        self,
        records: "ProviderRecords",
        providers: Mapping[str, RegisteredProvider],
        connection: "sa.Connection",
        memo: "SessionMemo | None" = None,
    ) -> None:
        """Write acquired records on the caller's publication connection."""
        for key, contract, location, added in self.backing:
            provider = providers[contract.provider_id]
            refs = RecordReferences(
                contract.provider_scope, frozenset({location}) if added else frozenset()
            )
            frame = memo.get(key, gpd.GeoDataFrame) if memo else None
            portable = self.record_references(
                contract.provider_scope, [location], refs.added_ids
            )
            if frame is None:
                frame = records.lookup(
                    provider,
                    [location],
                    required=True,
                    references=portable,
                    connection=connection,
                )
            else:
                records.publish(
                    provider, frame, references=portable, connection=connection
                )
            if added:
                records.publish(provider, frame, references=refs, connection=connection)
        for value in self.records.values():
            if value.added_ids:
                records.publish(
                    providers[value.contract.provider_id],
                    value.frame[value.frame.location_id.isin(value.added_ids)],
                    references=self.record_references(
                        value.contract.provider_scope,
                        tuple(value.added_ids),
                        value.added_ids,
                    ),
                    connection=connection,
                )
            records.publish(
                providers[value.contract.provider_id],
                value.frame,
                references=RecordReferences(
                    value.contract.provider_scope, value.added_ids
                ),
                connection=connection,
            )


@dataclass(eq=False)
class LocationResolver:
    """Borrow a resource scope and retain authoritative captured declarations."""

    scope: ResourceScope
    _: KW_ONLY
    providers: Mapping[str, RegisteredProvider]
    provider_records: "ProviderRecords | None" = None
    report: "ReportCollection | None" = None
    memo: "SessionMemo | None" = None
    interventions: InitVar[Sequence["AcceptedIntervention"]] = ()
    captured: ProviderCapture = field(default_factory=ProviderCapture)
    _changes: dict[str, CatalogChanges] = field(init=False)

    def __post_init__(self, interventions: Sequence["AcceptedIntervention"]) -> None:
        """Bind validated request values without constructing resources."""
        self.captured.addition_keys = {
            change.catalog: change.record_keys for change in interventions
        }
        self._changes = {
            change.catalog: CatalogChanges(
                change,
                change.effective_scope(self.providers[change.catalog].scope),
                {cast("str", row["location_id"]): row for row in change.add},
                frozenset(change.remove),
            )
            for change in interventions
        }

    def select(
        self,
        provider_id: str,
        expression: ir.Table,
        *,
        use_id: str | None = None,
        contract: LocationContractReference | None = None,
    ) -> NativeLocationInput:
        """Acquire complete query membership even when individual records are held.

        Returns:
            Validated candidates with their concrete target scope.
        """
        registered = self.providers[provider_id]
        contract = contract or self.contract_for(registered).captured()
        key = (contract, expression.op())
        if key in self.captured.queries:
            order = self.captured.queries[key]
            return self._resolve_ids(
                PreparedProviderInput("candidates", frozenset(order), registered),
                list(order),
                use_id,
                object(),
                contract,
            )
        acquired = acquire_provider_candidates(
            registered, expression, self.scope, changes=self._changes.get(provider_id)
        )
        candidates = NativeLocationInput(
            acquired.frame, contract, added_ids=acquired.added_ids
        )
        self.retain(candidates)
        self._remember_records(registered, candidates.frame)
        self.captured.queries[key] = candidates.ids
        if self.report is not None:
            self.report.observe_provider(
                use_id,
                set(candidates.ids) - candidates.added_ids,
                executed=True,
                query=True,
            )
        return candidates

    def retain(self, value: NativeLocationInput) -> None:
        """Reuse execution-owned provider records without another acquisition."""
        provider_id = value.contract.provider_id
        registered = self.providers.get(provider_id)
        if (
            registered is None
            or registered.contract.reference != value.contract.declaration
        ):
            return
        retained = self.captured.records.get(value.contract)
        frame = value.frame.drop(
            columns="source_location_id", errors="ignore"
        ).drop_duplicates(subset=["location_id"])
        if retained is not None:
            frame = gpd.GeoDataFrame(
                pd.concat(
                    [retained.frame, frame[~frame.location_id.isin(retained.ids)]],
                    ignore_index=True,
                ),
                geometry="geometry",
                crs=frame.crs,
            )
        added = value.added_ids | retained.added_ids if retained else value.added_ids
        self.captured.records[value.contract] = NativeLocationInput(
            frame, value.contract, added_ids=added
        )

    def contract_for(self, provider: RegisteredProvider) -> LocationContractReference:
        """Return the effective contract for a registered provider."""
        change = self._changes.get(provider.scope.provider_id)
        reference = provider.contract.reference
        return (
            reference.model_copy(update={"provider_scope": change.scope})
            if change
            else reference
        )

    def check_removals(self, name: str, selection: LocationSelection) -> None:
        """Reject explicitly removed IDs, including in a skipped input.

        Raises:
            LocationSelectionError: If any selected ID is unavailable due to removal.
        """
        change = self._changes.get(selection.provider)
        if change and (removed := change.removals.intersection(selection.ids)):
            raise LocationSelectionError(
                name,
                "Requested IDs were removed from the effective dataset",
                sorted(removed),
            )

    def resolve_prepared(
        self,
        prepared: PreparedExecution,
        *,
        needed_ids: Mapping[str, Sequence[str]] | None = None,
    ) -> dict[str, NativeLocationInput]:
        """Return accepted source batches under their receiving names.

        Raises:
            LocationSelectionError: If captured scope differs from the live binding.
            LocationAcquisitionError: If provider setup or resolution fails.
            LocationProviderContractError: If returned records violate the schema.
        """
        scopes = prepared.required_scopes()
        for item in prepared.inputs:
            registered = self.providers.get(item.binding.source)
            if (
                registered is None
                or registered.scope
                != scopes[item.binding.source].contract.provider_scope
            ):
                raise LocationSelectionError(
                    item.name, "Prepared provider scope differs"
                )
        try:
            return self.resolve(prepared.request.inputs, needed_ids=needed_ids)
        except (
            LocationAcquisitionError,
            LocationSelectionError,
            LocationProviderContractError,
        ) as exc:
            exc.node = prepared.node
            raise

    def resolve(
        self,
        selections: Mapping[str, LocationSelection],
        *,
        needed_ids: Mapping[str, Sequence[str]] | None = None,
        use_ids: Mapping[str, str | None] | None = None,
        lineages: Mapping[str, object] | None = None,
        contracts: Mapping[str, LocationContractReference] | None = None,
    ) -> dict[str, NativeLocationInput]:
        """Validate bound selections and optional reduced demand before acquisition.

        Returns:
            Scoped runtime values containing every declared provider attribute.

        Raises:
            LocationSelectionError: If a selection or provider is invalid.
        """
        if needed_ids is not None and set(needed_ids) - set(selections):
            name = next(iter(set(needed_ids) - set(selections)))
            raise LocationSelectionError(name, "Unknown demanded input")
        prepared = []
        for name, raw in selections.items():
            try:
                selection = LocationSelection.model_validate(raw.model_dump())
                registered = self.providers[selection.provider]
            except (ValueError, TypeError, AttributeError, KeyError) as exc:
                raise LocationSelectionError(
                    name, "Invalid provider selection"
                ) from exc
            self.check_removals(name, selection)
            demanded = _demanded_selection(
                name,
                selection,
                needed_ids.get(name) if needed_ids is not None else None,
            )
            ordered = list(dict.fromkeys(demanded.ids))
            prepared.append(
                (PreparedProviderInput(name, frozenset(ordered), registered), ordered)
            )
        return {
            selection.name: self._resolve_ids(
                selection,
                ordered,
                use_ids.get(selection.name) if use_ids is not None else None,
                lineages[selection.name] if lineages is not None else object(),
                contracts[selection.name]
                if contracts
                else self.contract_for(selection.provider).captured(),
            )
            for selection, ordered in prepared
        }

    def _record_keys(
        self, provider: RegisteredProvider, ids: Sequence[str]
    ) -> dict[str, str]:
        if self.memo is None or not provider.scope.versioned:
            return {}
        references = self.captured.record_references(provider.scope, ids)
        return {
            record.location_id: key for key, record in references.by_key(ids).items()
        }

    def _remember_records(
        self, provider: RegisteredProvider, frame: gpd.GeoDataFrame
    ) -> None:
        if self.memo is None:
            return
        change = self._changes.get(provider.scope.provider_id)
        additions = change.accepted.record_keys if change else {}
        keys = self._record_keys(provider, frame.location_id.tolist())
        if keys:
            for position, location in enumerate(frame.location_id):
                self.memo.put(
                    keys[location],
                    frame.iloc[[position]].reset_index(drop=True),
                    shared=(provider,),
                    durable=partial(
                        _stored_record,
                        provider,
                        location,
                        additions.get(location),
                    ),
                )

    def _resolve_ids(
        self,
        selection: PreparedProviderInput,
        order: list[str],
        use_id: str | None,
        lineage: object,
        contract: LocationContractReference,
    ) -> NativeLocationInput:
        provider = selection.provider
        retained = self.captured.records.get(contract)
        if not order and retained is None:
            return NativeLocationInput(
                provider.schema.empty_frame(), contract, lineage=lineage
            )

        missing = selection.ids.difference(retained.ids) if retained else selection.ids
        held_additions = retained.added_ids if retained else frozenset()
        if self.report is not None:
            self.report.observe_provider(
                use_id, selection.ids - missing - held_additions, executed=False
            )

        if retained is None or missing:
            frames, added = self._missing_records(selection, missing, use_id)
            if retained is not None:
                frames.insert(0, retained.frame)
            frame = (
                pd.concat(frames, ignore_index=True) if len(frames) > 1 else frames[0]
            )
            retained = NativeLocationInput(
                frame, contract, added_ids=held_additions | added
            )
            self.captured.records[contract] = retained

        ordered = (
            retained.frame.set_index("location_id", drop=False)
            .loc[order]
            .reset_index(drop=True)
        )
        return NativeLocationInput(
            ordered, contract, added_ids=retained.added_ids, lineage=lineage
        )

    def _missing_records(
        self,
        selection: PreparedProviderInput,
        missing: frozenset[str],
        use_id: str | None,
    ) -> tuple[list[gpd.GeoDataFrame], frozenset[str]]:
        provider = selection.provider
        change = self._changes.get(provider.scope.provider_id)
        added = missing.intersection(change.additions) if change else frozenset()
        frames, hits = self._memo_records(provider, missing)
        if hits and self.report is not None:
            self.report.observe_provider(use_id, hits - added, executed=False)
        needed = missing - hits
        fresh = []
        if needed and self.provider_records is not None and provider.scope.versioned:
            cached = self.provider_records.lookup(
                provider,
                sorted(needed),
                references=self.captured.record_references(
                    provider.scope, tuple(needed)
                ),
            )
            if not cached.empty:
                fresh.append(cached)
                needed = needed.difference(cached.location_id)
                if self.report is not None:
                    self.report.observe_provider(
                        use_id, set(cached.location_id) - added, executed=False
                    )
        if base := needed - added:
            fresh.append(
                acquire_provider_input(
                    selection, self.scope, needed_ids=sorted(base)
                ).frame
            )
            if self.report is not None:
                self.report.observe_provider(use_id, base, executed=True)
        if change and (new_additions := needed & added):
            fresh.append(
                decode_additions(
                    [change.additions[key] for key in sorted(new_additions)],
                    provider.schema.metadata,
                )
            )
        for frame in fresh:
            self._remember_records(provider, frame)
        return frames + fresh, added

    def _memo_records(
        self, provider: RegisteredProvider, ids: frozenset[str]
    ) -> tuple[list[gpd.GeoDataFrame], set[str]]:
        frames = []
        hits = set()
        if self.memo is not None:
            for location, key in self._record_keys(provider, sorted(ids)).items():
                frame = self.memo.get(key, gpd.GeoDataFrame)
                if frame is not None:
                    frames.append(frame)
                    hits.add(location)
        return frames, hits


def _demanded_selection(
    name: str, selection: LocationSelection, needed: Sequence[str] | None
) -> LocationSelection:
    """Validate reduced demand without changing the original binding.

    Returns:
        A detached selection for the requested work.

    Raises:
        LocationSelectionError: If demand is invalid or exceeds the binding.
    """
    if needed is None:
        return selection
    try:
        demanded = LocationSelection(provider=selection.provider, ids=list(needed))
    except (ValueError, TypeError) as exc:
        raise LocationSelectionError(name, "Invalid needed IDs") from exc
    if not set(demanded.ids).issubset(selection.ids):
        raise LocationSelectionError(
            name, "Needed IDs must belong to the bound selection"
        )
    return demanded


def resolve_locations(
    selections: Mapping[str, LocationSelection],
    *,
    providers: Mapping[str, RegisteredProvider],
    resources: Mapping[str, type[BaseIO[Any]]],
    configuration: Mapping[str, ResourceConfig] | None = None,
    overrides: Mapping[str, type[BaseIO[Any]]] | None = None,
) -> dict[str, NativeLocationInput]:
    """Return resolved records while owning resource initialization and cleanup.

    Raises:
        LocationAcquisitionError: If cleanup fails after successful acquisition.
    """
    scope = ResourceScope(resources, configuration, overrides)
    resolver = LocationResolver(scope, providers=providers)
    result = None
    try:
        with scope.activate():
            result = resolver.resolve(selections)
    except Exception as exc:
        if result is None:
            raise
        message = "Location resource cleanup failed"
        raise LocationAcquisitionError(message) from exc
    return result


def _stored_record(
    provider: RegisteredProvider,
    location: str,
    content_key: str | None,
    store: "SQLiteStore",
) -> bool:
    refs = RecordReferences(
        provider.scope, addition_keys={location: content_key} if content_key else {}
    )
    return (
        not ProviderRecords(store).lookup(provider, [location], references=refs).empty
    )
