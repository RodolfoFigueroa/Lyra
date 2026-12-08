"""Publish a selected evaluation on one caller-owned connection."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from lyra.runtime.input_capture import (
    capture_skipped_inputs,
    publish_inputs,
    remember_inputs,
)
from lyra.runtime.location_inputs import InputBindings
from lyra.runtime.metric_tables import MetricTables
from lyra.runtime.operation_pairs import OperationPairs
from lyra.runtime.provider_records import ProviderRecords
from lyra.runtime.result_descriptions import (
    ComputationSelection,
    ResultDescription,
    ResultOutput,
    _ResultPublication,
)
from lyra.runtime.results import RunMetadata, RunResult
from lyra.runtime.sqlite_schema import Registration
from lyra.runtime.sqlite_store import DamagedDataError

if TYPE_CHECKING:
    from collections.abc import Callable

    import sqlalchemy as sa

    from lyra.contracts.reports import ExecutionReport
    from lyra.contracts.results import ExecutionMetadata
    from lyra.contracts.results import ResultDescription as PublicDescription
    from lyra.runtime.execution import (
        EvaluationCapture,
        ExecutionOutcome,
        MetricCompletion,
    )
    from lyra.runtime.planning.bindings import BoundInvocation
    from lyra.runtime.planning.catalog import CompiledCatalog
    from lyra.runtime.sqlite_store import Header, SQLiteStore


@dataclass
class FinalSelection:
    """Root selections and observations needed to retain a completed result."""

    metadata: ExecutionMetadata
    report: ExecutionReport
    root: BoundInvocation | None
    completions: dict[str, MetricCompletion]
    matching: dict[str, tuple[str, ...]]

    def write(
        self,
        store: SQLiteStore,
        connection: sa.Connection,
        catalog: CompiledCatalog,
        on_publish: Callable[[sa.Connection], None] | None = None,
    ) -> PublicDescription:
        """Return verified metadata for the published report and selections."""
        entry = catalog.graph.nodes[self.metadata.metric_name]
        plugin = catalog.implementations[entry.distribution]
        registrations = tuple(
            Registration.from_description(
                self.metadata.metric_name, name, layout, output_scope=entry.node.scope
            )
            for name, layout in plugin.output_storage(self.metadata.metric_name).items()
        )
        outputs = {}
        primary = (
            self.root.locations.get(self.root.primary_input or "")
            if self.root
            else None
        )
        for registration in registrations:
            completion = self.completions[registration.output_name]
            outputs[registration.output_name] = ResultOutput(
                registration_key=registration.key,
                owner_scope=self.metadata.outputs[registration.output_name].owner_scope,
                exact_owner=primary is not None and primary.addition_keys is not None,
                computations=tuple(
                    ComputationSelection(
                        value_key=key,
                        groups=(group,)
                        if group is not None
                        else tuple(sorted(completion.partitions))
                        if completion.scope == "location"
                        else None,
                    )
                    for group, key in completion.computations
                ),
            )
        description = ResultDescription(
            intervention_keys={
                v.catalog: v.content_key for v in self.report.request.interventions
            },
            intervention_labels={
                v.catalog: v.identity for v in self.report.request.interventions
            },
            metric_name=self.metadata.metric_name,
            code_revision=entry.node.code_revision,
            parameters=self.metadata.parameters,
            output_names=tuple(sorted(self.metadata.outputs)),
            outputs=outputs,
            input_computations=next(iter(outputs.values())).computations,
            location_inputs=capture_skipped_inputs(
                store,
                catalog,
                self.root,
                self.matching,
                connection=connection,
            )
            if not next(iter(outputs.values())).computations and self.root is not None
            else InputBindings(),
        )

        return _ResultPublication(store).publish_metadata(
            description, self.report, registrations, on_publish, connection=connection
        )


def publish_evaluation(
    store: SQLiteStore, catalog: CompiledCatalog, outcome: ExecutionOutcome
) -> RunResult:
    """Commit the selected computation batches and return independent caller views.

    Returns:
        The committed result and its durable address.

    Raises:
        ValueError: If the outcome lacks transient evaluation evidence.
    """
    capture = outcome.capture
    if capture is None or capture.root is None or capture.memo is None:
        msg = "Missing evaluation evidence"
        raise ValueError(msg)
    report = outcome.report_state.complete()
    with store.transaction() as connection:
        outcome.provider_inputs.publish(
            ProviderRecords(store), catalog.provider_registry, connection, capture.memo
        )
        for validation in report.intervention_validations:
            if validation.scope.base.versioned:
                store.publish_intervention_validation(
                    validation.scope.validation_key, connection=connection
                )
        pairs = OperationPairs(store)
        for key, (header, ids) in capture.pair_refs.items():
            groups = capture.memo.get(key, dict)
            if groups is None:
                pairs.lookup(header, ids, required=True, connection=connection)
            else:
                pairs.publish(((header, ids),), groups, connection=connection)
        matching = _publish_metrics(store, connection, catalog, capture)
        projection = FinalSelection(
            outcome.metadata,
            report,
            capture.root,
            {
                item.output: item
                for item in outcome.completions
                if item.invocation == capture.root_identity
            },
            matching,
        ).write(store, connection, catalog)
    return RunResult(
        outcome.copy_outputs(),
        RunMetadata.model_validate(
            projection.model_dump() | {"store_path": store.path}
        ),
        report.model_copy(deep=True),
    )


def _publish_metrics(
    store: SQLiteStore,
    connection: sa.Connection,
    catalog: CompiledCatalog,
    capture: EvaluationCapture,
) -> dict[str, tuple[str, ...]]:
    tables = MetricTables(store)
    retained = dict(capture.retained_metrics)
    matching: dict[str, tuple[str, ...]] = {}
    for key, (header, partitions) in capture.metric_refs.items():
        unit = capture.load_metric(key)
        if unit is None or unit.inputs is None:
            retained[header.value_key] = header, partitions
            continue
        batch = unit.inputs
        bindings = publish_inputs(store, connection, catalog, batch)
        plugin = catalog.implementations[catalog.graph.nodes[batch.node].distribution]
        tables.publish(
            batch.computations,
            unit.outputs,
            plugin.output_storage(batch.node),
            location_inputs=bindings,
            connection=connection,
        )
        remember_inputs(batch, bindings, matching)
    for header, partitions in retained.values():
        if not verify_metric(tables, connection, catalog, header, partitions):
            msg = f"Missing retained computation {header.value_key}"
            raise DamagedDataError(msg)
    return matching


def verify_metric(
    tables: MetricTables,
    connection: sa.Connection,
    catalog: CompiledCatalog,
    header: Header,
    partitions: tuple[str, ...],
) -> bool:
    """Return whether the complete metric and its input bindings are durable."""
    entry = catalog.graph.nodes[header.node_id]
    plugin = catalog.implementations[entry.distribution]
    registrations = tuple(
        Registration.from_description(
            header.node_id, name, layout, output_scope=header.output_scope
        )
        for name, layout in plugin.output_storage(header.node_id).items()
    )
    return tables.verify(connection, header, partitions, registrations) is not None
