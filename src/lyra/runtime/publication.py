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
    NamedResultDescription,
    ResultDescription,
    ResultOutput,
    _ResultPublication,
)
from lyra.runtime.results import (
    NamedEvaluationResult,
    NamedRunMetadata,
    NamedRunResult,
    RunMetadata,
    RunResult,
)
from lyra.runtime.sqlite_schema import Registration
from lyra.runtime.sqlite_store import DamagedDataError

if TYPE_CHECKING:
    from collections.abc import Callable

    import sqlalchemy as sa

    from lyra.contracts.accepted import SubmittedRequest
    from lyra.contracts.reports import ExecutionReport, NamedExecutionReport
    from lyra.contracts.results import ExecutionMetadata
    from lyra.contracts.results import ResultDescription as PublicDescription
    from lyra.runtime.execution import (
        EvaluationCapture,
        ExecutionOutcome,
        MetricCompletion,
        NamedExecutionOutcome,
    )
    from lyra.runtime.planning.bindings import BoundInvocation
    from lyra.runtime.planning.catalog import CompiledCatalog
    from lyra.runtime.sqlite_store import Header, SQLiteStore


@dataclass
class FinalSelection:
    """Root selections and observations needed to retain a completed result."""

    metadata: ExecutionMetadata
    request: SubmittedRequest
    root: BoundInvocation | None
    completions: dict[str, MetricCompletion]
    matching: dict[str, tuple[str, ...]]

    def write(
        self,
        store: SQLiteStore,
        connection: sa.Connection,
        catalog: CompiledCatalog,
        report: ExecutionReport,
        on_publish: Callable[[sa.Connection], None] | None = None,
    ) -> PublicDescription:
        """Return verified metadata for the published report and selections."""
        description, registrations = self.prepare(store, connection, catalog)
        return _ResultPublication(store).publish_metadata(
            description, report, registrations, on_publish, connection=connection
        )

    def prepare(
        self, store: SQLiteStore, connection: sa.Connection, catalog: CompiledCatalog
    ) -> tuple[ResultDescription, tuple[Registration, ...]]:
        """Return retained selections and registrations for this root."""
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
                v.catalog: v.content_key for v in self.request.interventions
            },
            intervention_labels={
                v.catalog: v.identity for v in self.request.interventions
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

        return description, registrations


def publish_evaluation(
    store: SQLiteStore, catalog: CompiledCatalog, outcome: ExecutionOutcome
) -> RunResult:
    """Commit the selected computation batches and return independent caller views.

    Returns:
        The committed result and its durable address.
    """
    report = outcome.report_state.complete()
    projection = commit_evaluation(store, catalog, outcome, report)
    return RunResult(
        outcome.copy_outputs(),
        RunMetadata.model_validate(
            projection.model_dump() | {"store_path": store.path}
        ),
        report.model_copy(deep=True),
    )


def commit_evaluation(
    store: SQLiteStore,
    catalog: CompiledCatalog,
    outcome: ExecutionOutcome,
    report: ExecutionReport,
    on_publish: Callable[[sa.Connection], None] | None = None,
) -> PublicDescription:
    """Return verified metadata after committing the evaluation and terminal callback.

    Raises:
        ValueError: If the outcome lacks transient evaluation evidence.
    """
    capture = outcome.capture
    if capture is None or capture.root is None or capture.memo is None:
        msg = "Missing evaluation evidence"
        raise ValueError(msg)
    with store.transaction() as connection:
        matching = _publish_backing(store, connection, catalog, outcome, report)
        return FinalSelection(
            outcome.metadata,
            report.request,
            capture.root,
            {
                item.output: item
                for item in outcome.completions
                if item.invocation == capture.root_identity
            },
            matching,
        ).write(store, connection, catalog, report, on_publish)


def publish_named_evaluation(
    store: SQLiteStore, catalog: CompiledCatalog, outcome: NamedExecutionOutcome
) -> NamedRunResult:
    """Return the committed named targets after retaining their shared backing."""
    projections = commit_named_evaluation(store, catalog, outcome)
    report = outcome.report
    saved = NamedEvaluationResult.from_outcome(outcome)
    return NamedRunResult(
        saved.targets,
        saved.report,
        NamedRunMetadata(
            job_id=report.job_id,
            store_path=store.path,
            targets={
                name: projections[root].model_copy(deep=True)
                for name, root in report.targets.items()
            },
        ),
    )


def commit_named_evaluation(
    store: SQLiteStore,
    catalog: CompiledCatalog,
    outcome: NamedExecutionOutcome,
    on_publish: Callable[[sa.Connection], None] | None = None,
) -> dict[str, PublicDescription]:
    """Return root descriptions after committing the report and terminal record."""
    report = outcome.report
    roots: dict[str, ResultDescription] = {}
    projections = {}
    nodes = {node.use_id: node for node in report.nodes}
    completions: dict[str, dict[str, MetricCompletion]] = {}
    for item in outcome.completions:
        completions.setdefault(item.invocation, {})[item.output] = item
    writer = _ResultPublication(store)
    with store.transaction() as connection:
        matching = _publish_backing(store, connection, catalog, outcome, report)
        for name, target in outcome.targets.items():
            root_id = report.targets[name]
            if root_id in roots:
                continue
            selection = FinalSelection(
                target.metadata,
                report.requests[name],
                target.root,
                completions[target.identity],
                matching,
            )
            description, registrations = selection.prepare(store, connection, catalog)
            projections[root_id] = writer.verify_target(
                connection, description, nodes[root_id], report.job_id, registrations
            )
            roots[root_id] = description
        connection.execute(
            store.layout.final_results.insert(),
            {
                "job_id": report.job_id,
                "report": report.model_dump_json(),
                "description": NamedResultDescription(
                    targets=report.targets, roots=roots
                ).model_dump_json(),
            },
        )
        if on_publish is not None:
            on_publish(connection)
    return projections


def _publish_backing(
    store: SQLiteStore,
    connection: sa.Connection,
    catalog: CompiledCatalog,
    outcome: ExecutionOutcome | NamedExecutionOutcome,
    report: ExecutionReport | NamedExecutionReport,
) -> dict[str, tuple[str, ...]]:
    capture = outcome.capture
    if capture is None or capture.memo is None:
        msg = "Missing evaluation evidence"
        raise ValueError(msg)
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
    return _publish_metrics(store, connection, catalog, capture)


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
