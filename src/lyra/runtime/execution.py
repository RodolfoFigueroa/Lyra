"""In-process execution of a validated plugin graph."""

from __future__ import annotations

import logging
import traceback
from collections import UserDict
from contextlib import contextmanager
from copy import deepcopy
from dataclasses import dataclass, field, replace
from functools import partial
from hashlib import sha256
from typing import TYPE_CHECKING, Any, cast
from uuid import uuid4

import pandas as pd

from lyra.contracts.accepted import PreparedExecution
from lyra.contracts.errors import (
    LocationAcquisitionError,
    LocationProviderContractError,
    LocationSelectionError,
)
from lyra.contracts.locations import LocationSelection
from lyra.contracts.provenance import (
    ExecutionObservations,
    ExecutionProvenance,
    InvocationObservation,
    NativeInputSummary,
)
from lyra.contracts.references import new_job_id
from lyra.runtime.graph_errors import GraphExecutionError
from lyra.runtime.input_capture import (
    CapturedInputs,
    capture_inputs,
    publish_inputs,
    remember_inputs,
)
from lyra.runtime.intervention_validation import validate_interventions
from lyra.runtime.location_inputs import PublicationInputs
from lyra.runtime.locations import LocationResolver, ProviderCapture
from lyra.runtime.metric_scheduler import Completion, MetricScheduler
from lyra.runtime.metric_tables import MetricTables
from lyra.runtime.native_inputs import copy_frame
from lyra.runtime.operation_pairs import OperationPairs
from lyra.runtime.operations import (
    OperationResult,
    execute_operation,
    forward_pairs,
)
from lyra.runtime.persistence import persistence_boundary
from lyra.runtime.planning._execution_plan import (
    validate_execution_plan,
)
from lyra.runtime.planning.bindings import (
    BoundInvocation,
    BoundLocation,
    bind_execution,
    bind_resolved,
)
from lyra.runtime.planning.computation import (
    executable_contract,
)
from lyra.runtime.planning.parameters import (
    ParameterUseError,
    prepare_parameter_uses,
)
from lyra.runtime.planning.provider_registry import capture_provider
from lyra.runtime.provider_records import ProviderRecords
from lyra.runtime.publication import FinalSelection, verify_metric
from lyra.runtime.report_collection import ReportCollection
from lyra.runtime.resources import ResourceScope, SessionResources
from lyra.runtime.results import ExecutionMetadata, RunOutputMetadata
from lyra.runtime.sqlite_store import DamagedDataError, Header, SQLiteStore
from lyra.sdk.locations import LocationProvider
from lyra.sdk.storage_schema import empty_frame

if TYPE_CHECKING:
    from collections.abc import Callable, Generator, Mapping, Sequence

    import sqlalchemy as sa

    from lyra.contracts.interventions import AcceptedIntervention
    from lyra.contracts.locations import LocationContractReference
    from lyra.contracts.metric_scope import OutputScope
    from lyra.contracts.plugins import MetricManifest
    from lyra.contracts.provider_scope import DatasetScope
    from lyra.contracts.reports import ExecutionReport, NamedExecutionReport
    from lyra.contracts.resources import ResourceConfig
    from lyra.data.results import NativeOutputs
    from lyra.runtime.arguments import PreparedResolvedInvocation
    from lyra.runtime.native_inputs import NativeLocationInput
    from lyra.runtime.planning.bindings import BoundDemand
    from lyra.runtime.planning.catalog import CompiledCatalog
    from lyra.runtime.planning.graph import PluginGraph
    from lyra.runtime.planning.providers import SelectedLocationProvider
    from lyra.runtime.session_memo import MemoOwner, SessionMemo
    from lyra.sdk.context import RunContext
    from lyra.sdk.resources import BaseIO


logger = logging.getLogger(__name__)


class PlanValidationError(ValueError):
    """An execution plan cannot be honored by the live catalog."""


@contextmanager
def invocation_boundary(
    node: str,
    path: tuple[str, ...],
    *,
    kind: str = "metric",
    use_id: str | None = None,
    receiving_input: str | None = None,
) -> Generator[None]:
    """Attach graph context to failures at the originating invocation.

    Yields:
        Control to the node's execution.

    Raises:
        GraphExecutionError: If the invocation fails.
    """
    try:
        yield
    except GraphExecutionError:
        raise
    except Exception as exc:
        failure = GraphExecutionError(
            node,
            path,
            exc,
            kind=kind,
            receiving_input=receiving_input or getattr(exc, "input_name", None),
        )
        failure.failed_use = use_id
        raise failure from exc


def _clear_exception_frames(error: BaseException) -> None:
    """Release locals throughout retained exception chains, including cycles."""
    pending = [error]
    seen: set[int] = set()
    while pending:
        current = pending.pop()
        if id(current) in seen:
            continue
        seen.add(id(current))
        traceback.clear_frames(current.__traceback__)
        pending.extend(
            linked
            for linked in (current.__cause__, current.__context__)
            if linked is not None
        )
        if isinstance(current, GraphExecutionError):
            pending.extend(current.entries)
        if isinstance(current, BaseExceptionGroup):
            pending.extend(current.exceptions)


@dataclass(frozen=True)
class MetricCompletion:
    """Successful named-output work, including partitions that produced no rows."""

    invocation: str
    output: str
    scope: OutputScope
    provider_scope: LocationContractReference | None
    partitions: frozenset[str]
    node: str
    computations: tuple[tuple[str | None, str], ...]


@dataclass
class _MetricDecision:
    """Reusable output and pending publication selections for one demand."""

    retained: dict[str, NativeOutputs] = field(default_factory=dict)
    missing: dict[str | None, tuple[Header, tuple[str, ...]]] = field(
        default_factory=dict
    )

    def observe(
        self,
        completed: RunState,
        bound: BoundInvocation | None,
        key: str,
        path: tuple[str, ...],
    ) -> None:
        if not self.retained:
            return
        completed.report.observe_computation(bound, self.retained, executed=False)
        completed.observations.append(
            InvocationObservation(
                path[-1],
                sha256(key.encode()).hexdigest(),
                path,
                "partial_hit" if self.missing else "cache_hit",
            )
        )


@dataclass(frozen=True)
class MetricUnit:
    """One complete output unit and the inputs needed to publish a RAM hit."""

    header: Header
    partitions: tuple[str, ...]
    outputs: NativeOutputs
    inputs: CapturedInputs | None
    dependencies: tuple[tuple[Header, tuple[str, ...]], ...] = ()

    def restore(
        self,
        completed: RunState,
        capture: EvaluationCapture,
        memo: SessionMemo,
        tables: MetricTables | None,
        catalog: CompiledCatalog,
    ) -> bool:
        """Restore this computation and its dependencies into the current capture.

        Returns:
            Whether all required outputs were available for reuse.
        """
        key = self.header.value_key
        if key in capture.units:
            return True
        for header, parts in self.dependencies:
            if header.value_key in capture.units:
                continue
            dependency = memo.get(header.value_key, MetricUnit)
            if dependency is None:
                outputs = (
                    tables.lookup(header, expected_partitions=parts) if tables else None
                )
                if outputs is None:
                    return False
                dependency = MetricUnit(header, parts, outputs, None)
                dependency.save(memo, header.value_key, catalog)
            if not dependency.restore(completed, capture, memo, tables, catalog):
                return False
        capture.units[key] = self
        if self.inputs is None:
            capture.retained_metrics[key] = self.header, self.partitions
        else:
            completed.metric_inputs.append(self.inputs)
        return True

    def save(self, memo: SessionMemo, key: str, catalog: CompiledCatalog) -> None:
        """Admit one independent computation with its completeness check."""
        memo.put(
            key,
            self,
            shared=(catalog,),
            durable=partial(_stored_metric, catalog, self.header, self.partitions)
            if key == self.header.value_key
            else None,
        )


def _stored_metric(
    catalog: CompiledCatalog,
    header: Header,
    partitions: tuple[str, ...],
    store: SQLiteStore,
) -> bool:
    with store.lookup_connection(None) as connection:
        return connection is not None and verify_metric(
            MetricTables(store), connection, catalog, header, partitions
        )


def _stored_pairs(header: Header, ids: tuple[str, ...], store: SQLiteStore) -> bool:
    return OperationPairs(store).lookup(header, ids) is not None


@dataclass
class EvaluationCapture:
    """Completed work held by a transient result for subsequent publication."""

    operations: dict[str, tuple[Header, dict[str, tuple[str, ...]]]] = field(
        default_factory=dict
    )
    retained_metrics: dict[str, tuple[Header, tuple[str, ...]]] = field(
        default_factory=dict
    )
    units: dict[str, MetricUnit] = field(default_factory=dict)
    metric_refs: dict[str, tuple[Header, tuple[str, ...]]] = field(default_factory=dict)
    pair_refs: dict[str, tuple[Header, tuple[str, ...]]] = field(default_factory=dict)
    memo: SessionMemo | None = None
    owner: MemoOwner | None = None
    root_identity: str | None = None
    root: BoundInvocation | None = None

    def load_metric(self, reference: str) -> MetricUnit | None:
        """Return a result's RAM or spill backing for publication."""
        return self.memo.get(reference, MetricUnit) if self.memo else None


@dataclass(frozen=True)
class ExecutionOutcome:
    """Root tables, publication metadata, and execution observations."""

    outputs: NativeOutputs
    committed_report: ExecutionReport | None
    provenance: ExecutionProvenance
    metadata: ExecutionMetadata
    report_state: ReportCollection
    completions: tuple[MetricCompletion, ...] = ()
    provider_inputs: ProviderCapture = field(default_factory=ProviderCapture)
    metric_inputs: tuple[CapturedInputs, ...] = ()
    capture: EvaluationCapture | None = None

    def copy_outputs(self) -> NativeOutputs:
        """Return detached named tables for the caller."""
        return {name: copy_frame(frame) for name, frame in self.outputs.items()}

    @property
    def job_id(self) -> str:
        """Identifier of this run, including when retention is disabled."""
        return self.report_state.job_id


@dataclass(frozen=True)
class CompletedTarget:
    """A target's selected tables and the root needed to publish them."""

    outputs: NativeOutputs
    metadata: ExecutionMetadata
    root: BoundInvocation
    identity: str

    def copy_outputs(self) -> NativeOutputs:
        """Return detached named tables for the caller."""
        return {name: copy_frame(frame) for name, frame in self.outputs.items()}


@dataclass(frozen=True)
class NamedExecutionOutcome:
    """One captured evaluation with independently addressable roots."""

    targets: dict[str, CompletedTarget]
    report: NamedExecutionReport
    capture: EvaluationCapture
    provider_inputs: ProviderCapture
    completions: tuple[MetricCompletion, ...]


class RunState(UserDict[str, "NativeOutputs | NativeLocationInput | OperationResult"]):
    """Own completed outputs and successful preparation for one execution."""

    def __init__(
        self,
        report: ReportCollection | None = None,
        *,
        reuse: bool = True,
        capture: EvaluationCapture | None = None,
    ) -> None:
        """Start an empty run."""
        super().__init__()
        self.report = report if report is not None else ReportCollection(new_job_id())
        self.scheduler: MetricScheduler
        self.pending: dict[str, Completion[NativeOutputs]] = {}
        self.reuse = reuse
        self.capture = capture
        self.provider_inputs = ProviderCapture()
        self.resolver: LocationResolver | None = None
        self.observations: list[InvocationObservation] = []
        self.native_inputs: list[NativeInputSummary] = []
        self.committed_report: ExecutionReport | None = None
        self.root_identity: str | None = None
        self.memberships: dict[int, BoundLocation] = {}
        self.bound_root: BoundInvocation | None = None
        self.metric_inputs: list[CapturedInputs] = []
        self.input_selections: dict[str, tuple[str, ...]] = {}
        self.completions: dict[tuple[str, str], MetricCompletion] = {}

    def operation_groups(
        self,
        header: Header,
        ids: tuple[str, ...],
        pairs: OperationPairs | None,
        memo: SessionMemo | None,
    ) -> dict[str, tuple[str, ...]] | None:
        """Return complete groups from this evaluation or its lookup store."""
        key = header.value_key
        if self.capture is not None and key in self.capture.operations:
            return self.capture.operations[key][1]
        saved = memo.get(key, dict) if memo is not None else None
        if saved is None and pairs is not None:
            saved = pairs.lookup(header, ids)
            if saved is not None and memo is not None:
                memo.put(key, saved, durable=partial(_stored_pairs, header, ids))
        if self.capture is not None and saved is not None:
            self.capture.operations[key] = (header, saved)
        return saved

    def observe_partial_reuse(
        self, node: str, identity: str, path: tuple[str, ...], *, mixed: bool
    ) -> None:
        """Record retained work alongside misses, even if later execution fails."""
        if mixed:
            self.observations.append(
                InvocationObservation(
                    node, sha256(identity.encode()).hexdigest(), path, "partial_hit"
                )
            )

    def execution_observations(self, *, succeeded: bool) -> ExecutionObservations:
        """Return the input and invocation observations for this evaluation."""
        return ExecutionObservations(
            tuple(self.native_inputs), tuple(self.observations), succeeded
        )

    def clear(self) -> None:
        """Release every run-owned lookup."""
        super().clear()
        self.resolver = None
        self.capture = None
        self.provider_inputs = ProviderCapture()
        self.pending.clear()
        self.metric_inputs.clear()
        self.memberships.clear()
        self.input_selections.clear()
        self.completions.clear()
        self.bound_root = None
        self.report.release_bindings()


@dataclass
class GraphExecutor:
    """Execute graphs using registered implementations and job-scoped services.

    Plugins are keyed by the distribution names used to build the graph. The
    context factory supplies the current node's identity, preserving
    the caller's job association. It is called only for context-taking handlers.
    Each execute call owns a fresh lookup, including when this executor is reused.
    Required terminal values and cache-enabled metrics share relational storage.
    """

    catalog: CompiledCatalog
    context_factory: Callable[[str], RunContext]
    resource_config: Mapping[str, ResourceConfig] | None = None
    resource_overrides: Mapping[str, type[BaseIO[Any]]] | None = None

    memo: SessionMemo | None = field(default=None, kw_only=True)
    session_resources: SessionResources | None = field(default=None, kw_only=True)
    store: SQLiteStore | None = field(default=None, kw_only=True)
    provider_records: ProviderRecords | None = field(default=None, kw_only=True)

    max_parallel_metrics: int = field(default=1, kw_only=True)
    retain_result: bool = field(default=False, kw_only=True)

    def _memo_for(
        self, completed: RunState, bound: BoundInvocation | None
    ) -> SessionMemo | None:
        if (
            completed.reuse
            and bound is not None
            and all(origin.revision is not None for origin in bound.origins)
        ):
            return self.memo
        return None

    @property
    def graph(self) -> PluginGraph:
        """The captured execution graph."""
        return self.catalog.graph

    @property
    def providers(self) -> Mapping[str, SelectedLocationProvider]:
        """The captured provider declaration."""
        return self.catalog.providers

    def validate_plan(self, prepared: PreparedExecution) -> BoundInvocation:
        """Reject incompatible acceptance before acquiring any resource.

        Returns:
            The complete bound root and its dependency uses.
        """
        return self._bind_plan(prepared, self._resource_scope())

    def _resource_scope(self) -> ResourceScope:
        return ResourceScope(
            self.catalog.resources,
            self.resource_config,
            self.resource_overrides,
            session=self.session_resources,
            max_parallel_metrics=self.max_parallel_metrics,
        )

    def _bind_plan(
        self,
        prepared: PreparedExecution,
        scope: ResourceScope,
        *,
        evaluation_id: str | None = None,
    ) -> BoundInvocation:
        """Validate the plan and its effective resources before acquisition.

        Returns:
            The bound root validated against the supplied resource scope.

        """
        validate_execution_plan(
            self.graph,
            prepared.node,
            {item.name: item.binding.operations for item in prepared.inputs},
            self.catalog.dependency_routes,
        )
        bound = bind_execution(self.catalog, prepared, evaluation_id=evaluation_id)
        self._validate_root(prepared.node)
        self._validate_scopes(prepared)
        self._validate_providers(prepared, scope)
        return bound

    def _validate_scopes(self, prepared: PreparedExecution) -> None:
        """Check named selections and pinned scopes against live declarations.

        Raises:
            ValueError: If selections or scopes differ.
        """
        root = self.graph.nodes[prepared.node].node
        if root.kind != "metric" or {
            name: executable_contract(output)
            for name, output in prepared.outputs.items()
        } != {
            name: executable_contract(output) for name, output in root.outputs.items()
        }:
            message = "Output declarations differ from the live metric"
            raise ValueError(message)
        sources = self.catalog.accepted_sources[prepared.node]
        if {item.name for item in prepared.inputs} != sources.keys():
            message = "Input names differ from the live metric"
            raise ValueError(message)
        for item in prepared.inputs:
            source = item.binding.source
            if sources[item.name].get(source) != item.binding:
                message = (
                    f"Input {item.name!r}: selected route differs from live definitions"
                )
                raise ValueError(message)
        PreparedExecution.model_validate(prepared.model_dump())
        expected = self.catalog.revisions.plan(
            prepared.node,
            tuple(
                (item.binding.source, item.binding.operations)
                for item in prepared.inputs
            ),
            tuple(
                (route.source, route.operations)
                for route in prepared.dependency_routes.values()
            ),
        )
        if expected != prepared.revisions:
            message = (
                "Cannot honor pinned revision: scopes differ from live definitions"
            )
            raise ValueError(message)

    def _validate_providers(
        self, prepared: PreparedExecution, scope: ResourceScope
    ) -> None:
        """Verify the live schema and concrete resource class before acquisition.

        Raises:
            ValueError: If the registration or its implementation has changed.
        """
        for name in prepared.required_scopes():
            live = self.catalog.provider_registry.get(name)
            if live is None:
                msg = f"Required provider {name!r} is unavailable"
                raise ValueError(msg)
            expected = executable_contract(live.declaration)
            pinned = prepared.intervention_targets.get(name)
            if pinned is not None and executable_contract(pinned) != expected:
                msg = (
                    f"Intervention target {name!r} differs from its pinned declaration"
                )
                raise ValueError(msg)
            provider = scope.providers.get(live.resource)
            if (
                provider is None
                or not issubclass(provider, LocationProvider)
                or executable_contract(
                    capture_provider(live.resource, provider).declaration
                )
                != expected
            ):
                msg = f"Location provider implementation differs: {name!r}"
                raise ValueError(msg)

    _provenance: ExecutionProvenance | None = field(default=None, init=False)

    @property
    def provenance(self) -> ExecutionProvenance | None:
        """Detached metadata for the latest execution."""
        return deepcopy(self._provenance)

    def acquire_sources(
        self, prepared: PreparedExecution
    ) -> dict[str, NativeLocationInput]:
        """Acquire prepared sources with executor resource ownership and cleanup.

        Live declarations must match the accepted provider scopes before
        acquisition. This does not execute routes.

        Returns:
            Validated source batches keyed by receiving input.
        """
        prepared = prepared.model_copy(deep=True)
        scope = self._resource_scope()
        self._bind_plan(prepared, scope)
        with self._acquisition_scope(
            scope,
            prepared.request.interventions,
            RunState(),
        ) as resolver:
            return resolver.resolve_prepared(prepared)

    def execute(
        self,
        root: PreparedResolvedInvocation | PreparedExecution,
        *,
        report: ReportCollection | None = None,
        reuse: bool = True,
        transient: bool = False,
    ) -> ExecutionOutcome:
        """Run one prepared public metric and return all its native outputs.

        Returns:
            The requested metric's tables, metadata, and provenance.

        Preparation, execution, and result failures raise GraphExecutionError,
        chained to the underlying exception.
        """
        self._provenance = None
        root = (
            root.model_copy(deep=True) if isinstance(root, PreparedExecution) else root
        )
        completed = RunState(
            report,
            reuse=reuse,
            capture=EvaluationCapture() if transient else None,
        )
        succeeded = False
        failure: GraphExecutionError | None = None
        scope = None
        try:
            scope = self._preflight(root, completed)
            result, metadata = self._run_scoped(root, completed, scope)
            if self.retain_result and not transient:
                self._retain_result(metadata, completed)
        except Exception as exc:
            _clear_exception_frames(exc)
            if scope is not None and scope.cleanup_failed:
                raise
            if isinstance(exc, GraphExecutionError):
                failure = exc
                raise
            if isinstance(exc, ParameterUseError):
                failure = GraphExecutionError(
                    exc.cause.metric,
                    exc.path,
                    exc.cause,
                    receiving_input=exc.binding,
                    kind=exc.kind,
                )
                raise failure from exc.cause
            failure = GraphExecutionError(
                root.node,
                (root.node,),
                exc,
                receiving_input=exc.input_name
                if isinstance(
                    exc,
                    (
                        LocationAcquisitionError,
                        LocationProviderContractError,
                        LocationSelectionError,
                    ),
                )
                else None,
            )
            raise failure from exc
        else:
            provider_inputs = completed.provider_inputs
            metric_inputs = tuple(completed.metric_inputs)
            capture = completed.capture
            if (
                capture is not None
                and self.memo is not None
                and self.memo.owner is not None
            ):
                self._retain_capture(completed, capture, self.memo, self.memo.owner)
                metric_inputs = ()
            completions = tuple(completed.completions.values())
            succeeded = True
        finally:
            if failure is not None:
                failure.job_id = completed.report.job_id
            self._provenance = ExecutionProvenance(
                root if isinstance(root, PreparedExecution) else None,
                completed.execution_observations(succeeded=succeeded),
            )
            if failure is not None:
                failure.provenance = self.provenance
            # Discard the lookup even when a retained traceback outlives the job.
            completed.clear()
        return ExecutionOutcome(
            result,
            completed.committed_report,
            deepcopy(self._provenance),
            metadata,
            completed.report,
            completions,
            provider_inputs,
            metric_inputs,
            capture,
        )

    def execute_targets(
        self,
        plans: Mapping[str, PreparedExecution],
        report: ReportCollection,
        *,
        reuse: bool,
    ) -> NamedExecutionOutcome:
        """Run all prepared targets in one acquisition and computation scope.

        Returns:
            The finalized named outputs and shared publication evidence.

        Raises:
            GraphExecutionError: If any requested invocation fails.
            ValueError: If no target is supplied.
        """
        if not plans:
            msg = "Supply at least one target"
            raise ValueError(msg)
        capture = EvaluationCapture()
        completed = RunState(report, reuse=reuse, capture=capture)
        target_ids: dict[str, str] = {}
        self._provenance = None
        succeeded = False
        try:
            outcome = self._evaluate_targets(plans, completed, capture, target_ids)
        except GraphExecutionError as failure:
            failure.job_id = report.job_id
            failure.describe_targets(report, target_ids)
            _clear_exception_frames(failure)
            raise
        else:
            succeeded = True
            return outcome
        finally:
            self._provenance = ExecutionProvenance(
                None, completed.execution_observations(succeeded=succeeded)
            )
            completed.clear()

    def _evaluate_targets(
        self,
        plans: Mapping[str, PreparedExecution],
        completed: RunState,
        capture: EvaluationCapture,
        target_ids: dict[str, str],
    ) -> NamedExecutionOutcome:
        report = completed.report
        roots = {}
        first = next(iter(plans.values()))
        scope = self._resource_scope()
        for name, plan in plans.items():
            bound = self._bind_plan(plan, scope, evaluation_id=report.job_id)
            roots[name] = bound
            report.capture(bound, self.catalog, plan)
            target_ids[name] = report.use_id(bound)
        with self._acquisition_scope(
            scope, first.request.interventions, completed
        ) as resolver:
            completed.resolver = resolver
            _check_target_removals(resolver, plans)
            targets: dict[str, Completion[CompletedTarget]] = {}
            try:
                with completed.scheduler.evaluating(targets):
                    for name, bound in roots.items():
                        targets[name] = completed.scheduler.start(
                            self._run_bound_metric(bound, completed)
                        )
            except GraphExecutionError as error:
                _attribute_unscheduled(error, roots, targets, report, target_ids)
                raise
            results = {name: result.result() for name, result in targets.items()}
        report.finalize()
        if self.memo is not None and self.memo.owner is not None:
            self._retain_capture(completed, capture, self.memo, self.memo.owner)
        return NamedExecutionOutcome(
            results,
            report.complete_targets(
                target_ids, {name: plan.request for name, plan in plans.items()}
            ),
            capture,
            completed.provider_inputs,
            tuple(completed.completions.values()),
        )

    @staticmethod
    def _retain_capture(
        completed: RunState,
        capture: EvaluationCapture,
        memo: SessionMemo,
        owner: MemoOwner,
    ) -> None:
        """Transfer the evaluation's keys and discard its working batches."""
        capture.memo = memo
        capture.owner = owner
        for key, unit in capture.units.items():
            reference = key if key in owner.keys else owner.private(key)
            capture.metric_refs[reference] = unit.header, unit.partitions
        for key, (header, groups) in capture.operations.items():
            reference = key if key in owner.keys else owner.private(key)
            if reference != key:
                memo.put(reference, groups)
            capture.pair_refs[reference] = header, tuple(groups)
        completed.provider_inputs.retain(memo, owner, reuse=completed.reuse)
        capture.units.clear()
        capture.operations.clear()

    @contextmanager
    def _acquisition_scope(
        self,
        scope: ResourceScope,
        interventions: Sequence[AcceptedIntervention],
        completed: RunState,
    ) -> Generator[LocationResolver]:
        """Share validation resources with all subsequent acquisition.

        Yields:
            The shared location resolver after every intervention is valid.
        """
        store = self.provider_records.store if self.provider_records else self.store
        records = self.provider_records or (ProviderRecords(store) if store else None)
        with scope.activate():
            completed.scheduler = MetricScheduler(scope.pool)
            resolver = LocationResolver(
                scope,
                providers=self.catalog.provider_registry,
                interventions=interventions,
                captured=completed.provider_inputs,
                memo=self.memo if completed.reuse else None,
                provider_records=records if completed.reuse else None,
                report=completed.report,
            )
            if interventions:
                validate_interventions(
                    interventions,
                    resolver,
                    store if completed.reuse else None,
                    completed.report,
                )
            yield resolver

    def _run_scoped(
        self,
        root: PreparedResolvedInvocation | PreparedExecution,
        completed: RunState,
        scope: ResourceScope,
    ) -> tuple[NativeOutputs, ExecutionMetadata]:
        interventions = (
            root.request.interventions if isinstance(root, PreparedExecution) else ()
        )
        with self._acquisition_scope(
            scope,
            interventions,
            completed,
        ) as resolver:
            completed.resolver = resolver
            bound = completed.bound_root
            if bound is None:
                msg = "Preflight must bind the root before execution"
                raise RuntimeError(msg)
            groups = None
            if isinstance(root, PreparedExecution):
                for name, selection in root.request.inputs.items():
                    resolver.check_removals(name, selection)
            else:
                for value in (root.original_locations or root.locations).values():
                    resolver.retain(value)
                if (
                    root.original_locations is not None
                    and bound.primary_input is not None
                ):
                    groups = frozenset(root.locations[bound.primary_input].ids)
            with completed.scheduler.evaluating():
                target = completed.scheduler.start(
                    self._run_bound_metric(bound, completed, groups=groups)
                )
            result = target.result()
            completed.bound_root = result.root
            completed.root_identity = result.identity
            completed.report.finalize()
            if completed.capture is not None:
                completed.capture.root = completed.bound_root
                completed.capture.root_identity = completed.root_identity
            return result.outputs, result.metadata

    def _resolve_bound(
        self,
        bound: BoundInvocation,
        completed: RunState,
        path: tuple[str, ...] = (),
    ) -> BoundInvocation:
        """Return bindings with membership from complete correspondences."""
        path = path or (bound.node,)
        locations = {}
        names = list(bound.locations)
        if bound.per_location and bound.primary_input is not None:
            names.remove(bound.primary_input)
            names.insert(0, bound.primary_input)
        for name in names:
            primary = locations.get(bound.primary_input or "") or bound.locations.get(
                bound.primary_input or ""
            )
            if bound.per_location and primary is not None and primary.ids == ():
                return replace(bound, locations=dict(bound.locations) | locations)
            location = bound.locations[name]
            if location.supplied is not None or location.upstream is None:
                locations[name] = location
                continue
            membership_key = id(location)
            if membership_key not in completed.memberships:
                upstream = self._resolve_bound(
                    location.upstream,
                    completed,
                    (*path, location.upstream.node),
                )
                with invocation_boundary(
                    upstream.node,
                    (*path, upstream.node),
                    kind="location_operation",
                    use_id=completed.report.use_id(upstream),
                    receiving_input=location.binding_path,
                ):
                    groups = self._bound_correspondences(
                        upstream,
                        None,
                        completed,
                        path=(*path, upstream.node),
                    )
                source = next(iter(upstream.locations.values()))
                keys = upstream.demand().computation_keys or {}
                references = (
                    tuple((key, group) for group, key in keys.items())
                    if upstream.per_location
                    else tuple((keys[None], group) for group in groups)
                    or ((keys[None], None),)
                )
                completed.memberships[membership_key] = replace(
                    location,
                    upstream=upstream,
                    source=source,
                    ids=tuple(
                        sorted(
                            {
                                target
                                for targets in groups.values()
                                for target in targets
                            }
                        )
                    ),
                    pairs=tuple(
                        (source, target)
                        for source, targets in groups.items()
                        for target in targets
                    ),
                    computations=references,
                )
            locations[name] = completed.memberships[membership_key]
        primary = locations.get(bound.primary_input or "")
        if bound.per_location and primary is not None and primary.ids == ():
            return replace(bound, locations=locations)
        return replace(
            bound,
            locations=locations,
            dependencies={
                name: self._resolve_bound(
                    value,
                    completed,
                    (*path, value.node),
                )
                for name, value in bound.dependencies.items()
            },
        )

    def _bound_correspondences(
        self,
        bound: BoundInvocation,
        selected: frozenset[str] | None,
        completed: RunState,
        *,
        path: tuple[str, ...] = (),
    ) -> dict[str, tuple[str, ...]]:
        """Return complete mappings for identity or demanded execution.

        Raises:
            RuntimeError: If the source membership is unknown.
        """
        demand = bound.demand(selected if bound.per_location else None)
        source = next(iter(bound.locations.values()))
        if source.ids is None:
            msg = "Operation source membership must be resolved before lookup"
            raise RuntimeError(msg)
        keys = demand.computation_keys or {}
        store = self.provider_records.store if self.provider_records else self.store
        pairs = OperationPairs(store) if completed.reuse and store is not None else None
        groups = {}
        missing = {}
        if selected is not None and bound.per_location:
            complete = completed.get(bound.demand().identity)
            if isinstance(complete, OperationResult):
                completed.report.observe_memory_reuse(bound, keys.values())
                return {group: complete.groups[group] for group in selected}
        complete = completed.get(demand.identity)
        if isinstance(complete, OperationResult):
            completed.report.observe_memory_reuse(bound, keys.values())
            return dict(complete.groups)
        memo = self._memo_for(completed, bound)
        for group, key in keys.items():
            header = Header(
                value_key=key,
                node_id=bound.node,
                output_scope="location",
                owner_scope=source.storage_scope,
                target_scope=bound.descriptor.target,
            )
            ids = tuple(dict.fromkeys(source.ids)) if group is None else (group,)
            saved = completed.operation_groups(header, ids, pairs, memo)
            if saved is None:
                missing[group] = (header, ids)
            else:
                groups.update(saved)
        completed.report.observe_computation(
            bound,
            (key for group, key in keys.items() if group not in missing),
            executed=False,
        )
        completed.observe_partial_reuse(
            bound.node,
            demand.identity,
            (bound.node,),
            mixed=bool(missing) and len(missing) < len(keys),
        )
        if missing:
            invocation = self._materialize_bound_invocation(
                bound, set(missing), completed
            )
            result = self._operation(
                invocation,
                completed,
                path or (bound.node,),
                selections=tuple(missing.values()),
            )
            # Cached groups supply membership here. Acquire their records only
            # if a consumer subsequently materializes those targets.
            groups.update(result.groups)
        elif keys and (selected is not None or not any(groups.values())):
            completed.observations.append(
                InvocationObservation(
                    bound.node,
                    sha256(demand.identity.encode()).hexdigest(),
                    (bound.node,),
                    "cache_hit",
                )
            )
        return groups

    def _materialize_location(
        self, location: BoundLocation, completed: RunState, name: str
    ) -> NativeLocationInput:
        """Return selected records with correspondence provenance.

        Raises:
            RuntimeError: If the resolver or operation membership is unavailable.
        """
        resolver = completed.resolver
        if resolver is None:
            message = "Location acquisition requires a resolver"
            raise RuntimeError(message)
        if location.ids is None:
            message = "Location membership must be resolved before acquisition"
            raise RuntimeError(message)
        if location.supplied is not None:
            return location.supplied.for_membership(location.membership)
        if location.upstream is None:
            return resolver.resolve(
                {
                    name: LocationSelection(
                        provider=location.provider.provider_id,
                        ids=list(location.ids),
                    )
                },
                use_ids={name: completed.report.location_use_id(location)},
                lineages={name: location.lineage},
                contracts={name: location.provider},
            )[name]
        selected_sources = frozenset(source for source, _ in location.pairs)
        self._bound_correspondences(location.upstream, selected_sources, completed)
        targets = resolver.resolve(
            {
                name: LocationSelection(
                    provider=location.provider.provider_id, ids=list(location.ids)
                )
            },
            use_ids={name: completed.report.target_use_id(location.upstream)},
            contracts={name: location.provider},
        )[name]
        source = next(iter(location.upstream.locations.values()))
        return forward_pairs(
            location.membership,
            targets,
            source.provider,
            self.catalog.provider_registry[
                location.provider.provider_id
            ].schema.metadata,
        )

    async def _run_bound_metric(
        self,
        bound: BoundInvocation,
        completed: RunState,
        *,
        groups: frozenset[str] | None = None,
    ) -> CompletedTarget:
        """Execute known root partitions with acquisition driven by cache misses.

        Returns:
            Assembled outputs and metadata.

        Raises:
            TypeError: If the bound use is not a metric.
        """
        node = self.graph.nodes[bound.node].node
        if node.kind != "metric":
            message = "Bound metric scheduling requires a metric"
            raise TypeError(message)
        primary = bound.locations.get(bound.primary_input or "")
        if (
            bound.primary_input is not None
            and primary is not None
            and bound.per_location
            and groups is not None
            and not groups
        ):
            bound = replace(
                bound,
                locations=dict(bound.locations)
                | {bound.primary_input: primary.select(groups)},
            )
        with invocation_boundary(
            bound.node, (bound.node,), use_id=completed.report.use_id(bound)
        ):
            bound = self._resolve_bound(bound, completed)
            primary = bound.locations.get(bound.primary_input or "")
            demand = bound.demand(groups)
            pending = self._schedule_metric(demand, (bound.node,), completed)
            await pending
            outputs = pending.result()
        identity = demand.identity
        if node.granularity == "full" and groups is not None:
            outputs = {
                name: frame.loc[frame.location_id.isin(groups)].reset_index(drop=True)
                for name, frame in outputs.items()
            }
            for name in outputs:
                address = identity, name
                completed.completions[address] = replace(
                    completed.completions[address], partitions=groups
                )
        owner = primary.provider.provider_scope if primary else None
        metadata = ExecutionMetadata(
            metric_name=bound.node,
            parameters=bound.parameter_values(),
            outputs={
                name: RunOutputMetadata(
                    scope=node.scope,
                    table_schema=description.model_copy(deep=True),
                    owner_scope=deepcopy(owner),
                )
                for name, description in node.outputs.items()
            },
        )

        return CompletedTarget(outputs, metadata, bound, identity)

    def _schedule_metric(
        self,
        demand: BoundDemand,
        path: tuple[str, ...],
        completed: RunState,
        receiving_input: str | None = None,
    ) -> Completion[NativeOutputs]:
        # A partially overlapping batch must see all units captured by earlier
        # producers before deciding which of its own partitions are missing.
        keys = (demand.computation_keys or {}).values()
        waiting = {completed.pending[key] for key in keys if key in completed.pending}

        async def evaluate() -> NativeOutputs:
            with invocation_boundary(
                demand.invocation.node,
                path,
                use_id=completed.report.use_id(demand.invocation),
                receiving_input=receiving_input,
            ):
                for previous in waiting:
                    await previous
                return await self._bound_metric(
                    demand, path, completed, receiving_input
                )

        result = completed.scheduler.start(evaluate(), demand.invocation.node, waiting)
        if not result.done():
            for key in keys:
                completed.pending.setdefault(key, result)
        return result

    async def _bound_metric(
        self,
        demand: BoundDemand,
        path: tuple[str, ...],
        completed: RunState,
        receiving_input: str | None,
    ) -> NativeOutputs:
        """Schedule known metric partitions before materializing their inputs.

        Producer computation scope is independent of the consumer's selection.

        Returns:
            Complete outputs for the applicable computation demand.

        Raises:
            TypeError: If the bound use is not a metric.
            ValueError: If membership is unknown.
            GraphExecutionError: If computing a missing unit fails.
        """
        bound = demand.invocation
        key = demand.identity
        node = self.graph.nodes[bound.node].node
        if node.kind != "metric":
            message = "Bound metric scheduling requires a metric"
            raise TypeError(message)
        primary = bound.locations.get(bound.primary_input or "")
        keys = demand.computation_keys
        if keys is None:
            message = "Bound metric scheduling requires known membership"
            raise ValueError(message)
        if key in completed:
            completed.report.observe_memory_reuse(bound, keys.values())
            completed.observations.append(
                InvocationObservation(
                    bound.node, sha256(key.encode()).hexdigest(), path, "shared_reuse"
                )
            )
            return cast("NativeOutputs", completed[key])
        decision = self._lookup_metric(
            completed,
            bound,
            keys,
            primary.storage_scope if primary else None,
            primary.ids if primary else (),
        )
        decision.observe(completed, bound, key, path)
        fragments = list(decision.retained.values())
        if decision.missing:
            invocation = self._materialize_bound_invocation(
                bound, set(decision.missing), completed
            )
            if len(path) == 1:
                completed.native_inputs.extend(
                    NativeInputSummary(name, len(value.frame))
                    for name, value in invocation.locations.items()
                )
            try:
                with invocation_boundary(
                    bound.node,
                    path,
                    use_id=completed.report.use_id(bound),
                    receiving_input=receiving_input,
                ):
                    fragment = await self._compute_metric(
                        invocation,
                        path,
                        completed,
                        self.context_factory,
                        tuple(decision.missing.values()),
                    )
            except GraphExecutionError as failure:
                if failure.node == bound.node:
                    failure.computations = frozenset(
                        header.value_key for header, _ in decision.missing.values()
                    )
                raise
            fragments.append(fragment)
        outputs = self._assemble_metric(bound.node, fragments)
        completed[key] = outputs
        for name in node.outputs:
            completed.completions[key, name] = MetricCompletion(
                key,
                name,
                node.scope,
                primary.provider if primary else None,
                frozenset(group for group in keys if group is not None)
                if bound.per_location
                else frozenset(primary.ids or ())
                if primary
                else frozenset(),
                bound.node,
                tuple(keys.items()),
            )
        return outputs

    def _materialize_bound_invocation(
        self,
        bound: BoundInvocation,
        missing: set[str | None],
        completed: RunState,
    ) -> PreparedResolvedInvocation:
        """Acquire only the inputs needed by missing computations.

        Returns:
            Native arguments retaining their original bound identity.

        Raises:
            RuntimeError: If no resolver is active.
            LocationAcquisitionError: If provider acquisition fails.
            LocationSelectionError: If the selection is invalid.
            LocationProviderContractError: If returned records violate the contract.
        """
        if completed.resolver is None:
            message = "Bound invocation scheduling requires a resolver"
            raise RuntimeError(message)
        primary = (
            bound.locations.get(bound.primary_input or "")
            if bound.per_location
            else None
        )
        try:
            if primary is not None:
                primary = primary.select(
                    frozenset(group for group in missing if group is not None)
                )
            locations = {
                name: self._materialize_location(
                    (value.related(primary) or value) if primary is not None else value,
                    completed,
                    name,
                )
                for name, value in bound.locations.items()
            }
        except (
            LocationAcquisitionError,
            LocationSelectionError,
            LocationProviderContractError,
        ) as exc:
            exc.node = bound.node
            raise
        arguments: dict[str, object] = dict(locations)
        if self.graph.nodes[bound.node].node.parameters_schema is not None:
            arguments["parameters"] = bound.parameter_values()
        plugin = self.catalog.implementations[self.graph.nodes[bound.node].distribution]
        invocation = plugin.prepare_resolved_invocation(bound.node, arguments)
        return replace(
            invocation,
            parameters=invocation.inspect_parameters(),
            bound_use=bound,
            parameter_use_key=bound.parameter_use_key,
            bound_identity=True,
        )

    def _lookup_metric(
        self,
        completed: RunState,
        bound: BoundInvocation,
        keys: Mapping[str | None, str],
        owner: DatasetScope | None,
        primary_ids: tuple[str, ...] | None,
    ) -> _MetricDecision:
        """Look up each requested computation before acquiring inputs for misses.

        Returns:
            Detached retained frames and the selections to compute and publish.

        Raises:
            DamagedDataError: If stored outputs differ from the declared inventory.
        """
        node = cast("MetricManifest", self.graph.nodes[bound.node].node)
        memo = self._memo_for(completed, bound)
        capture = completed.capture
        store = self.provider_records.store if self.provider_records else self.store
        tables = MetricTables(store) if completed.reuse and store is not None else None
        decision = _MetricDecision()
        for group, key in keys.items():
            header = Header(
                value_key=key,
                node_id=node.name,
                output_scope=node.scope,
                owner_scope=owner,
            )
            partitions = (
                (group,) if group is not None else tuple(sorted(set(primary_ids or ())))
            )
            unit = capture.units.get(key) if capture is not None else None
            outputs = unit.outputs if unit is not None else None
            if outputs is None and memo is not None and capture is not None:
                unit = memo.get(key, MetricUnit)
                if unit is not None and unit.restore(
                    completed, capture, memo, tables, self.catalog
                ):
                    outputs = unit.outputs
            if outputs is None and tables is not None:
                outputs = tables.lookup(header, expected_partitions=partitions)
                if completed.capture is not None and outputs is not None:
                    completed.capture.retained_metrics[key] = (header, partitions)
                    unit = MetricUnit(header, partitions, outputs, None)
                    completed.capture.units[key] = unit
                    if memo is not None:
                        unit.save(memo, key, self.catalog)
            if outputs is None:
                decision.missing[group] = header, partitions
            elif outputs.keys() != node.outputs.keys():
                msg = "Retained metric output names differ from the declaration"
                raise DamagedDataError(msg)
            else:
                decision.retained[key] = outputs
        return decision

    def _assemble_metric(
        self, node: str, fragments: list[NativeOutputs]
    ) -> NativeOutputs:
        """Return a complete set of named outputs from validated fragments."""
        if not fragments:
            plugin = self.catalog.implementations[self.graph.nodes[node].distribution]
            return {
                name: empty_frame(schema)
                for name, schema in plugin.output_schemas(node).items()
            }
        if len(fragments) == 1:
            return fragments[0]
        return {
            name: pd.concat([value[name] for value in fragments], ignore_index=True)
            for name in fragments[0]
        }

    def _preflight(
        self, root: PreparedResolvedInvocation | PreparedExecution, completed: RunState
    ) -> ResourceScope:
        """Classify structural failures for worker diagnostics.

        Returns:
            The validated resource scope for the entire run.

        Raises:
            ParameterUseError: If effective parameters are invalid.
            GraphExecutionError: If the root is not executable.
            PlanValidationError: If the selected plan is invalid.
        """
        try:
            scope = self._validate_execution(root, completed)
            if completed.bound_root is not None:
                completed.report.capture(
                    completed.bound_root,
                    self.catalog,
                    root if isinstance(root, PreparedExecution) else None,
                )
        except (ParameterUseError, GraphExecutionError):
            raise
        except Exception as exc:
            raise PlanValidationError(str(exc)) from exc
        return scope

    def _validate_execution(
        self, root: PreparedResolvedInvocation | PreparedExecution, completed: RunState
    ) -> ResourceScope:
        if isinstance(root, PreparedExecution):
            scope = self._resource_scope()
            completed.bound_root = self._bind_plan(
                root, scope, evaluation_id=uuid4().hex
            )
            return scope

        self._validate_root(root.node)
        validate_execution_plan(
            self.graph, root.node, {}, self.catalog.dependency_routes
        )
        entry = self.graph.nodes[root.node]
        arguments: dict[str, object] = dict(root.locations)
        if entry.node.parameters_schema is not None:
            arguments["parameters"] = root.parameter_values()
        plugin = self.catalog.implementations[entry.distribution]
        plugin.prepare_resolved_invocation(root.node, arguments)
        parameters = prepare_parameter_uses(
            self.catalog,
            root.node,
            root.parameter_values(),
        )
        supplied = {}
        for name, native in (root.original_locations or root.locations).items():
            captured = native.contract.captured()
            value = (
                native
                if captured is native.contract
                else replace(native, contract=captured)
            )
            original = (
                root.bound_use.locations[name]
                if root.bound_use is not None
                else BoundLocation(value.contract, value.ids)
            )
            supplied[name] = replace(
                original,
                provider=value.contract,
                ids=value.ids,
                pairs=value.membership.pairs,
                lineage=value.lineage,
                computations=value.computations,
                supplied=value,
                # An empty native target without computation references carries
                # only the identity of its declared upstream operation.
                declared_identity=original.identity
                if original.upstream is not None
                and original.ids is None
                and not value.ids
                and not value.computations
                and original.provider == value.contract
                else None,
            )
        completed.bound_root = bind_resolved(
            self.catalog,
            root.node,
            supplied,
            parameters.uses,
            parameters.routes,
        )
        return self._resource_scope()

    def _validate_root(self, node: str) -> None:
        """Reject operation roots before acquiring execution resources.

        Raises:
            GraphExecutionError: If the root is an operation.
        """
        if self.graph.nodes[node].node.kind != "metric":
            cause = ValueError("Public execution roots must be metrics")
            raise GraphExecutionError(
                node,
                (node,),
                cause,
                kind=self.graph.nodes[node].node.kind,
            ) from cause

    def _retain_result(self, metadata: ExecutionMetadata, completed: RunState) -> None:
        with persistence_boundary(completed.report.job_id):
            self._publish_result(metadata, completed)

    def _publish_result(
        self,
        metadata: ExecutionMetadata,
        completed: RunState,
    ) -> None:
        store = self.provider_records.store if self.provider_records else self.store
        if store is None:
            message = "Result retention requires a configured store"
            raise ValueError(message)
        report = completed.report.complete()
        with store.transaction() as writer:

            def publish_job(connection: sa.Connection) -> None:
                completed.provider_inputs.publish(
                    ProviderRecords(store), self.catalog.provider_registry, connection
                )
                for validation in report.intervention_validations:
                    if (
                        validation.scope.base.versioned
                        and validation.membership_lookup == "executed"
                    ):
                        store.publish_intervention_validation(
                            validation.scope.validation_key, connection=connection
                        )

            projection = FinalSelection(
                metadata,
                report.request,
                completed.bound_root,
                {
                    name: completed.completions[completed.root_identity or "", name]
                    for name in metadata.outputs
                },
                completed.input_selections,
            ).write(PublicationInputs(store, writer), self.catalog, report, publish_job)
        metadata.location_inputs = projection.location_inputs
        completed.committed_report = report

    async def _compute_metric(
        self,
        invocation: PreparedResolvedInvocation,
        path: tuple[str, ...],
        completed: RunState,
        context_factory: Callable[[str], RunContext],
        selections: tuple[tuple[Header, tuple[str, ...]], ...],
    ) -> NativeOutputs:
        """Return the validated handler outputs after publishing the selected misses."""
        entry = self.graph.nodes[invocation.node]
        plugin = self.catalog.implementations[entry.distribution]
        key = invocation.identity
        store = self.provider_records.store if self.provider_records else self.store
        dependencies = await self._dependencies(invocation, path, completed)
        inputs = capture_inputs(invocation, selections)
        completed.metric_inputs.append(inputs)
        handler = partial(plugin.invoke, invocation, dependencies, context_factory)
        has_work = not plugin.has_no_primary_work(invocation)
        if has_work:
            started = InvocationObservation(
                invocation.node, sha256(key.encode()).hexdigest(), path, "started"
            )
            outputs = await completed.scheduler.invoke(
                handler, partial(completed.observations.append, started)
            )
        else:
            outputs = handler()
        if completed.capture is not None:
            memo = self._memo_for(completed, inputs.bound_use)
            for header, partitions in selections:
                unit = _capture_unit(
                    inputs, outputs, header, partitions, completed.capture
                )
                completed.capture.units[header.value_key] = unit
                if self.memo is not None and self.memo.owner is not None:
                    unit.save(
                        self.memo,
                        header.value_key
                        if memo
                        else self.memo.owner.private(header.value_key),
                        self.catalog,
                    )
        elif store is not None:
            with (
                persistence_boundary(completed.report.job_id),
                store.transaction() as writer,
            ):
                retained = PublicationInputs(store, writer)
                bindings = publish_inputs(retained, self.catalog, inputs)
                MetricTables(store, retained).publish(
                    selections,
                    outputs,
                    plugin.output_storage(invocation.node),
                    location_inputs=bindings,
                    connection=writer,
                )
            remember_inputs(inputs, bindings, completed.input_selections)
        if has_work:
            completed.report.observe_computation(
                invocation.bound_use,
                (header.value_key for header, _ in selections),
                executed=True,
            )
            completed.observations.append(
                InvocationObservation(
                    invocation.node,
                    sha256(key.encode()).hexdigest(),
                    path,
                    "completed",
                )
            )
        return outputs

    def _operation(
        self,
        invocation: PreparedResolvedInvocation,
        completed: RunState,
        path: tuple[str, ...],
        *,
        selections: tuple[tuple[Header, tuple[str, ...]], ...],
    ) -> OperationResult:
        """Return and memoize the newly computed mappings after successful publication.

        Raises:
            RuntimeError: If target acquisition has no active resolver.
        """
        key = invocation.identity
        memo = completed.get(key)
        if isinstance(memo, OperationResult):
            return memo
        entry = self.graph.nodes[invocation.node]
        if completed.resolver is None:
            msg = "Operation target acquisition requires the execution scope"
            raise RuntimeError(msg)
        observation_id = sha256(key.encode()).hexdigest()
        completed.observations.append(
            InvocationObservation(invocation.node, observation_id, path, "started")
        )
        result = execute_operation(
            self.catalog.implementations[entry.distribution],
            invocation,
            completed.resolver,
            target_use_id=completed.report.target_use_id(invocation.bound_use),
        )
        store = self.provider_records.store if self.provider_records else self.store
        if completed.capture is not None:
            for header, ids in selections:
                groups = {source: result.groups[source] for source in ids}
                completed.capture.operations[header.value_key] = (header, groups)
                memo = self._memo_for(completed, invocation.bound_use)
                if memo is not None:
                    memo.put(
                        header.value_key,
                        groups,
                        durable=partial(_stored_pairs, header, ids),
                    )
        elif store is not None:
            with persistence_boundary(completed.report.job_id):
                OperationPairs(store).publish(selections, dict(result.groups))
        if next(iter(invocation.locations.values())).ids:
            completed.report.observe_computation(
                invocation.bound_use,
                invocation.computation_keys.values(),
                executed=True,
            )
        completed.observations.append(
            InvocationObservation(invocation.node, observation_id, path, "completed")
        )
        completed[key] = result
        return result

    async def _dependencies(
        self,
        invocation: PreparedResolvedInvocation,
        path: tuple[str, ...],
        completed: RunState,
    ) -> dict[str, object]:
        pending = {}
        for name, edge in self.graph.dependencies[invocation.node].items():
            producer = edge.output.producer
            dependency_path = (*path, producer.node.name)
            bound = invocation.bound_use
            if bound is None:
                msg = "Dependency scheduling requires a bound invocation"
                raise RuntimeError(msg)
            dependency = bound.dependencies[name]
            primary = (
                bound.locations.get(bound.primary_input or "")
                if bound.per_location
                else None
            )
            if primary is not None:
                primary = primary.select(
                    frozenset(invocation.locations[bound.primary_input or ""].ids)
                )
            groups = _dependency_groups(dependency, primary)
            pending[name] = (
                self._schedule_metric(
                    dependency.demand(groups),
                    dependency_path,
                    completed,
                    f"inputs.{name}",
                ),
                edge.dependency.output,
                groups if not dependency.per_location else None,
            )
        dependencies: dict[str, object] = {}
        for name, (result, output, groups) in pending.items():
            await result
            table = result.result()[output]
            if groups is not None:
                table = table.loc[table.location_id.isin(groups)]
            dependencies[name] = table
        return dependencies


def _check_target_removals(
    resolver: LocationResolver, plans: Mapping[str, PreparedExecution]
) -> None:
    """Validate explicit selections and attribute rejected IDs to their targets."""
    failures = {}
    for name, plan in sorted(plans.items()):
        for input_name, selection in plan.request.inputs.items():
            try:
                resolver.check_removals(input_name, selection)
            except LocationSelectionError as exc:
                key = (plan.node, input_name, selection.provider, exc.ids)
                if key not in failures:
                    failure = GraphExecutionError(
                        plan.node, (plan.node,), exc, receiving_input=input_name
                    )
                    failure.__cause__ = exc
                    failures[key] = failure
                failures[key].target_paths[name] = (plan.node,)
    GraphExecutionError.raise_failures(list(failures.values()))


def _attribute_unscheduled(
    error: GraphExecutionError,
    roots: Mapping[str, BoundInvocation],
    started: Mapping[str, Completion[CompletedTarget]],
    report: ReportCollection,
    target_ids: dict[str, str],
) -> None:
    """Complete named failure attribution when a coordinator fails during dispatch."""
    pending_roots = {name: target_ids[name] for name in roots.keys() - started.keys()}
    for failure in error.entries:
        if failure.failed_use is not None:
            paths = report.target_paths(pending_roots, failure.failed_use)
            failure.target_paths.update(paths)
        if failure.computations:
            for name in pending_roots:
                route = _failed_demand_path(roots[name].demand(), failure)
                if route is not None:
                    failure.target_paths[name] = route
        failure.target_paths = dict(sorted(failure.target_paths.items()))


def _failed_demand_path(
    demand: BoundDemand, failure: GraphExecutionError
) -> tuple[str, ...] | None:
    """Return a route to a known failed unit without resolving new memberships."""
    bound = demand.invocation
    if bound.node == failure.node:
        keys = demand.computation_keys or {}
        return (
            (bound.node,) if failure.computations.intersection(keys.values()) else None
        )
    primary = (
        bound.locations.get(bound.primary_input or "") if bound.per_location else None
    )
    if primary is not None:
        if primary.ids == () or primary.ids is None:
            return None
        if demand.groups is not None:
            primary = primary.select(demand.groups)
    for child in bound.dependencies.values():
        groups = _dependency_groups(child, primary)
        suffix = _failed_demand_path(child.demand(groups), failure)
        if suffix:
            return (bound.node, *suffix)
    return None


def _dependency_groups(
    dependency: BoundInvocation, primary: BoundLocation | None
) -> frozenset[str] | None:
    """Return the producer groups selected by the consumer's primary binding."""
    producer = dependency.locations.get(dependency.primary_input or "")
    selection = producer.related(primary) if producer and primary else None
    return frozenset(selection.ids) if selection and selection.ids is not None else None


def _capture_unit(
    inputs: CapturedInputs,
    outputs: NativeOutputs,
    header: Header,
    partitions: tuple[str, ...],
    capture: EvaluationCapture,
) -> MetricUnit:
    """Capture the complete logical unit exposed to subsequent consumers.

    Returns:
        The named outputs, input selections and dependencies for this unit.

    Raises:
        RuntimeError: If the producing invocation has no binding.
    """
    bound = inputs.bound_use
    if bound is None:
        msg = "Metric unit capture requires a bound invocation"
        raise RuntimeError(msg)
    group = partitions[0] if bound.per_location else None
    locations = inputs.locations
    shared_names = set()
    primary_name = bound.primary_input or ""
    primary = bound.locations.get(primary_name) if bound.per_location else None
    if group is not None:
        selected = frozenset({group})
        owner = locations[primary_name].select_ids(selected)
        locations = {}
        for name, value in inputs.locations.items():
            related = value.related_selection(owner)
            if related is None:
                shared_names.add(name)
            locations[name] = related or value
        outputs = {
            name: frame.loc[frame.location_id == group].reset_index(drop=True)
            for name, frame in outputs.items()
        }
        primary = primary.select(selected) if primary is not None else None
    captured = replace(
        inputs,
        computations=((header, partitions),),
        locations=locations,
        shared_names=frozenset(shared_names),
    )
    dependencies = {}
    for dependency in bound.dependencies.values():
        groups = _dependency_groups(dependency, primary)
        for key in (dependency.demand(groups).computation_keys or {}).values():
            unit = capture.units[key]
            dependencies[key] = unit.header, unit.partitions
    return MetricUnit(
        header, partitions, outputs, captured, tuple(dependencies.values())
    )
