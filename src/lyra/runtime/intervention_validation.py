"""Complete intervention checks against the original provider datasets."""

from __future__ import annotations

from functools import partial
from typing import TYPE_CHECKING

from lyra.contracts.errors import LocationSelectionError
from lyra.contracts.reports import InterventionValidation
from lyra.runtime.persistence import persistence_boundary
from lyra.runtime.provider_acquisition import acquire_provider_membership

if TYPE_CHECKING:
    from collections.abc import Sequence

    from lyra.contracts.interventions import AcceptedIntervention
    from lyra.runtime.locations import LocationResolver
    from lyra.runtime.report_collection import ReportCollection
    from lyra.runtime.sqlite_store import SQLiteStore


def validate_interventions(
    interventions: Sequence[AcceptedIntervention],
    resolver: LocationResolver,
    store: SQLiteStore | None,
    report: ReportCollection,
) -> None:
    """Establish complete membership for every set before the graph can run.

    Raises:
        LocationSelectionError: If an addition exists or a removal is missing.
    """
    memo = resolver.memo
    for change in interventions:
        provider = resolver.providers[change.catalog]
        scope = change.effective_scope(provider.scope)
        key = scope.validation_key
        with persistence_boundary(report.job_id):
            validated = provider.scope.versioned and (
                (memo is not None and memo.get(key, bool) is True)
                or (store is not None and store.has_intervention_validation(key))
            )
        if validated:
            if memo is not None:
                memo.put(key, value=True, durable=partial(_stored_validation, key))
            report.intervention_validations.append(
                InterventionValidation(scope=scope, membership_lookup="skipped")
            )
            continue

        added = change.added_ids
        removed = set(change.remove)
        existing = acquire_provider_membership(
            provider, sorted(added | removed), resolver.scope
        )
        if collisions := added & existing:
            raise LocationSelectionError(
                change.catalog,
                "Added IDs already exist in the base dataset",
                sorted(collisions),
            )
        if missing := removed - existing:
            raise LocationSelectionError(
                change.catalog,
                "Removed IDs are missing from the base dataset",
                sorted(missing),
            )
        if memo is not None and provider.scope.versioned:
            memo.put(key, value=True, durable=partial(_stored_validation, key))
        report.intervention_validations.append(
            InterventionValidation(scope=scope, membership_lookup="executed")
        )


def _stored_validation(key: str, store: SQLiteStore) -> bool:
    return store.has_intervention_validation(key)
