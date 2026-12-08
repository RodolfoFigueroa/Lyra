"""Synchronous local execution of trusted plugin graphs."""

from __future__ import annotations

import logging
from contextlib import contextmanager, nullcontext
from copy import deepcopy
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from functools import partial
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Lock
from typing import TYPE_CHECKING, Any, Self, TypedDict, Unpack, overload
from weakref import WeakKeyDictionary

from lyra.contracts.config import (
    SessionConfig,
    normalize_distribution_name,
)
from lyra.contracts.errors import ExecutionPersistenceError
from lyra.contracts.jobs import JobCreateRequest, JobProgress
from lyra.contracts.references import new_job_id
from lyra.runtime.execution import (
    GraphExecutionError,
    GraphExecutor,
    NamedExecutionOutcome,
)
from lyra.runtime.persistence import persistence_boundary
from lyra.runtime.planning.catalog import compile_live_catalog
from lyra.runtime.planning.preparation import (
    PreparationError,
    prepare_execution,
    prepare_targets,
)
from lyra.runtime.provider_records import ProviderRecords
from lyra.runtime.publication import publish_evaluation, publish_named_evaluation
from lyra.runtime.report_collection import ReportCollection
from lyra.runtime.resources import SessionResources
from lyra.runtime.results import (
    EvaluationResult,
    NamedEvaluationResult,
    NamedRunResult,
    RunMetadata,
    RunResult,
)
from lyra.runtime.session_memo import MemoOwner, SessionMemo
from lyra.runtime.sqlite_store import SQLiteStore
from lyra.sdk.loading import load_installed_plugin_definition

if TYPE_CHECKING:
    from collections.abc import Callable, Generator, Mapping, Sequence
    from contextlib import AbstractContextManager
    from types import TracebackType

    from lyra.contracts.accepted import PreparedExecution
    from lyra.contracts.provenance import ExecutionProvenance
    from lyra.contracts.resources import ResourceConfig
    from lyra.data.interventions import Intervention
    from lyra.runtime.execution import ExecutionOutcome
    from lyra.runtime.planning.catalog import CompiledCatalog
    from lyra.sdk.context import RunContext
    from lyra.sdk.plugin import PluginDefinition
    from lyra.sdk.resources import BaseIO


class _SessionOptions(TypedDict, total=False):
    max_parallel_metrics: int
    session_cache_bytes: int


class _MetricBindings(TypedDict, total=False):
    inputs: Mapping[str, object] | None
    parameters: Mapping[str, object] | None


@dataclass(frozen=True)
class _LocalContext:
    job_id: str
    node: str
    logger: logging.LoggerAdapter
    temp_dir: Path

    def report_progress(
        self,
        *,
        stage: str,
        current: float,
        total: float | None = None,
        unit: str | None = None,
        message: str | None = None,
    ) -> None:
        """Validate progress and emit it through the node logger."""
        progress = JobProgress(
            timestamp=datetime.now(UTC),
            stage=stage,
            current=current,
            total=total,
            unit=unit,
            message=message,
        )
        self.logger.info("Progress: %s", progress.model_dump(mode="json"))


def _prepare(
    catalog: CompiledCatalog,
    target: Mapping[str, object],
    interventions: Sequence[Intervention] | None = None,
    *,
    allow_private: bool,
) -> PreparedExecution:
    try:
        request = JobCreateRequest.model_validate(
            {
                key: {} if key in {"inputs", "parameters"} and value is None else value
                for key, value in target.items()
            }
        )
    except (ValueError, TypeError) as exc:
        raise PreparationError(
            str(target.get("metric", "<request>")), "request", str(exc)
        ) from exc
    return prepare_execution(
        catalog,
        request,
        allow_private=allow_private,
        native_interventions=interventions,
    )


class LocalRunner:
    """Run installed or in-memory plugins without application services.

    Factories are loaded and the graph is validated once at construction. Each
    run has fresh execution state. Each run initializes and closes its I/O resources.
    """

    def __init__(
        self,
        plugins: Sequence[str],
        *,
        resource_config: Mapping[str, ResourceConfig] | None = None,
        resource_overrides: Mapping[str, type[BaseIO[Any]]] | None = None,
        result_store_path: Path | None = None,
        **session_options: Unpack[_SessionOptions],
    ) -> None:
        """Load explicitly selected installed plugin definitions.

        Raises:
            ValueError: If plugin names repeat or the graph is invalid.
        """
        plugins_by_name = {}
        for name in plugins:
            distribution = normalize_distribution_name(name)
            if distribution in plugins_by_name:
                msg = f"Duplicate plugin distribution: {distribution!r}"
                raise ValueError(msg)
            plugins_by_name[distribution] = load_installed_plugin_definition(
                distribution
            )
        self._initialize(
            plugins_by_name,
            resource_config,
            resource_overrides,
            result_store_path,
            SessionConfig(**session_options),
        )

    @classmethod
    def from_definitions(
        cls,
        plugins: Mapping[str, PluginDefinition],
        *,
        resource_config: Mapping[str, ResourceConfig] | None = None,
        resource_overrides: Mapping[str, type[BaseIO[Any]]] | None = None,
        result_store_path: Path | None = None,
        **session_options: Unpack[_SessionOptions],
    ) -> Self:
        """Build a runner directly from definitions, without installed metadata.

        Returns:
            A runner whose plugin ownership keys are the supplied mapping keys.

        Raises:
            ValueError: If a plugin ownership key is blank or the graph is invalid.
        """
        plugins_by_name = {}
        for name, definition in plugins.items():
            if not name.strip():
                msg = "Supply at least one plugin with nonblank ownership keys."
                raise ValueError(msg)
            plugins_by_name[name] = definition
        runner = cls.__new__(cls)
        cls._initialize(
            runner,
            plugins_by_name,
            resource_config,
            resource_overrides,
            result_store_path,
            SessionConfig(**session_options),
        )
        return runner

    def _initialize(
        self,
        plugins: Mapping[str, PluginDefinition],
        resource_config: Mapping[str, ResourceConfig] | None,
        resource_overrides: Mapping[str, type[BaseIO[Any]]] | None,
        result_store_path: Path | None,
        settings: SessionConfig,
    ) -> None:
        if not plugins:
            msg = "Supply at least one plugin with nonblank ownership keys."
            raise ValueError(msg)
        self._settings = settings
        self._provenance: ExecutionProvenance | None = None
        self._store_path = (
            result_store_path
            if result_store_path is not None
            else Path(".lyra/results.sqlite3")
        ).resolve()
        self.catalog = compile_live_catalog(plugins)
        self.providers = self.catalog.providers
        self._graph = self.catalog.graph
        self._resource_config = resource_config
        self._resource_overrides = resource_overrides

    def inspect(self) -> ExecutionProvenance | None:
        """Return the latest run's observations and accepted bound metadata."""
        return deepcopy(self._provenance)

    def session(self) -> EvaluationSession:
        """Return a new session using this runner's catalog and configuration."""
        resources = SessionResources(self._settings.max_parallel_metrics)
        memo = SessionMemo(self._settings.session_cache_bytes)

        def publish(
            outcome: ExecutionOutcome | NamedExecutionOutcome,
        ) -> RunResult | NamedRunResult:
            if isinstance(outcome, NamedExecutionOutcome):
                self._provenance = None
                with (
                    persistence_boundary(outcome.report.job_id),
                    SQLiteStore(self._store_path) as store,
                ):
                    return publish_named_evaluation(store, self.catalog, outcome)
            try:
                with (
                    persistence_boundary(outcome.job_id),
                    SQLiteStore(self._store_path) as store,
                ):
                    saved = publish_evaluation(store, self.catalog, outcome)
            except ExecutionPersistenceError:
                self._provenance = replace(
                    outcome.provenance,
                    execution=replace(outcome.provenance.execution, succeeded=False),
                )
                raise
            self._provenance = outcome.provenance
            return saved

        scope = partial(
            self._execution_scope,
            transient=True,
            resources=resources,
            memo=memo,
        )
        return EvaluationSession(self.catalog, scope, publish, resources, memo)

    def run_development(
        self,
        metric: str,
        *,
        inputs: Mapping[str, object] | None = None,
        parameters: Mapping[str, object] | None = None,
        interventions: Sequence[Intervention] | None = None,
    ) -> RunResult:
        """Execute a metric, including private roots, using named ID selections.

        Required result/report storage failures propagate ExecutionPersistenceError.

        Returns:
            Native tables, detached metadata, and the eager complete report.
        """
        self._provenance = None
        invocation = _prepare(
            self.catalog,
            {"metric": metric, "inputs": inputs, "parameters": parameters},
            interventions,
            allow_private=True,
        )
        return self._run(invocation, reuse=True)

    @overload
    def run(
        self,
        metric: str,
        *,
        inputs: Mapping[str, object] | None = None,
        parameters: Mapping[str, object] | None = None,
        interventions: Sequence[Intervention] | None = None,
        reuse: bool = True,
    ) -> RunResult: ...

    @overload
    def run(
        self,
        *,
        targets: Mapping[str, Mapping[str, object]],
        interventions: Sequence[Intervention] | None = None,
        reuse: bool = True,
    ) -> NamedRunResult: ...

    def run(
        self,
        metric: str | None = None,
        *,
        targets: Mapping[str, Mapping[str, object]] | None = None,
        interventions: Sequence[Intervention] | None = None,
        reuse: bool = True,
        **bindings: Unpack[_MetricBindings],
    ) -> RunResult | NamedRunResult:
        """Execute a public metric using JSON selections and parameter values.

        Omitted mappings and Python None use empty mappings. Provider resolution
        and handlers share one resource scope, closed before returning.
        Required result/report storage failures propagate ExecutionPersistenceError.

        Returns:
            Native frames, detached metadata, and the eager complete report,
            after required values and final result/report publication are durable.

        Raises:
            GraphExecutionError: If metric evaluation fails.
            ValueError: If the request forms are mixed or missing.
        """
        self._provenance = None
        if targets is not None and (metric is not None or bindings):
            msg = "Supply metric, inputs and parameters inside each named target"
            raise ValueError(msg)
        with self.session() as session:
            if metric is not None:
                evaluate = partial(
                    session.evaluate,
                    metric,
                    **bindings,
                    interventions=interventions,
                    reuse=reuse,
                )
            elif targets is not None:
                evaluate = partial(
                    session.evaluate,
                    targets=targets,
                    interventions=interventions,
                    reuse=reuse,
                )
            else:
                msg = "Supply a metric or named targets"
                raise ValueError(msg)
            try:
                result = evaluate()
            except GraphExecutionError as error:
                self._provenance = error.provenance
                raise
            return session.publish(result)

    def _run(self, invocation: PreparedExecution, *, reuse: bool) -> RunResult:
        with self._execution_scope(transient=False, resources=None, memo=None) as (
            executor,
            report,
        ):
            outcome = executor.execute(invocation, report=report, reuse=reuse)
        if outcome.committed_report is None:
            msg = "Local execution requires a committed report"
            raise RuntimeError(msg)
        metadata = RunMetadata.model_validate(
            outcome.metadata.model_dump()
            | {"store_path": self._store_path, "job_id": outcome.job_id}
        )
        return RunResult(
            tables=outcome.copy_outputs(),
            metadata=metadata,
            report=outcome.committed_report.model_copy(deep=True),
        )

    @contextmanager
    def _execution_scope(
        self,
        *,
        transient: bool,
        resources: SessionResources | None,
        memo: SessionMemo | None,
    ) -> Generator[tuple[GraphExecutor, ReportCollection]]:
        """Yield the executor and report for one local job.

        Raises:
            GraphExecutionError: If evaluation fails.
        """
        job_id = new_job_id()
        with TemporaryDirectory(prefix="lyra-local-") as directory:

            def context_factory(node: str) -> RunContext:
                return _LocalContext(
                    job_id,
                    node,
                    logging.LoggerAdapter(
                        logging.getLogger(f"lyra.local.{node}"),
                        {"job_id": job_id, "node": node},
                    ),
                    Path(directory),
                )

            report = ReportCollection(job_id)
            with persistence_boundary(job_id):
                store = SQLiteStore(self._store_path, read_only=transient)
            with store, memo.evaluating(MemoOwner(), store) if memo else nullcontext():
                executor = GraphExecutor(
                    self.catalog,
                    context_factory,
                    self._resource_config,
                    self._resource_overrides,
                    session_resources=resources,
                    memo=memo,
                    max_parallel_metrics=self._settings.max_parallel_metrics,
                    provider_records=ProviderRecords(store),
                    retain_result=not transient,
                )
                try:
                    yield executor, report
                except GraphExecutionError as error:
                    cause = error.__cause__
                    while isinstance(cause, GraphExecutionError):
                        cause = cause.__cause__
                    if isinstance(cause, ExecutionPersistenceError):
                        raise cause from cause.__cause__
                    raise
                finally:
                    if not transient:
                        self._provenance = executor.provenance


class EvaluationSession:
    """Evaluate public metrics against one runner's configuration."""

    def __init__(
        self,
        catalog: CompiledCatalog,
        scope: Callable[
            [], AbstractContextManager[tuple[GraphExecutor, ReportCollection]]
        ],
        publish: Callable[
            [ExecutionOutcome | NamedExecutionOutcome], RunResult | NamedRunResult
        ],
        resources: SessionResources,
        memo: SessionMemo,
    ) -> None:
        """Open the session."""
        self._memo = memo
        self._resources = resources
        self._lock = Lock()
        self._publish = publish
        self._outcomes: WeakKeyDictionary[
            EvaluationResult | NamedEvaluationResult,
            ExecutionOutcome | NamedExecutionOutcome,
        ] = WeakKeyDictionary()
        self._catalog = catalog
        self._scope = scope
        self._closed = False

    def __enter__(self) -> Self:
        """Return this session."""
        return self

    def __exit__(
        self,
        _kind: type[BaseException] | None,
        primary: BaseException | None,
        _traceback: TracebackType | None,
    ) -> None:
        """Close the session on context exit."""
        self._close(primary)

    def close(self) -> None:
        """End this session's evaluation lifetime."""
        self._close(None)

    def _close(self, primary: BaseException | None) -> None:
        with self._exclusive():
            self._closed = True
            self._outcomes.clear()
            self._memo.clear()
            self._resources.close(primary)

    @contextmanager
    def _exclusive(self) -> Generator[None]:
        if not self._lock.acquire(blocking=False):
            msg = "Evaluation session is active"
            raise RuntimeError(msg)
        try:
            yield
        finally:
            self._lock.release()

    @overload
    def evaluate(
        self,
        metric: str,
        *,
        inputs: Mapping[str, object] | None = None,
        parameters: Mapping[str, object] | None = None,
        interventions: Sequence[Intervention] | None = None,
        reuse: bool = True,
    ) -> EvaluationResult: ...

    @overload
    def evaluate(
        self,
        *,
        targets: Mapping[str, Mapping[str, object]],
        interventions: Sequence[Intervention] | None = None,
        reuse: bool = True,
    ) -> NamedEvaluationResult: ...

    def evaluate(
        self,
        metric: str | None = None,
        *,
        targets: Mapping[str, Mapping[str, object]] | None = None,
        interventions: Sequence[Intervention] | None = None,
        reuse: bool = True,
        **bindings: Unpack[_MetricBindings],
    ) -> EvaluationResult | NamedEvaluationResult:
        """Evaluate a public metric or a nonempty mapping of named targets.

        Returns:
            Caller-owned tables and the finalized report.

        Raises:
            ValueError: If request forms are mixed or missing.
        """
        with self._evaluating():
            if targets is not None:
                if metric is not None or bindings:
                    msg = (
                        "Supply metric, inputs and parameters inside each named target"
                    )
                    raise ValueError(msg)
                return self._named(targets, interventions, reuse=reuse)
            if metric is None:
                msg = "Supply a metric or named targets"
                raise ValueError(msg)
            invocation = _prepare(
                self._catalog,
                {"metric": metric, **bindings},
                interventions=interventions,
                allow_private=False,
            )
            with self._scope() as (executor, report):
                outcome = executor.execute(
                    invocation, report=report, reuse=reuse, transient=True
                )
            result = EvaluationResult.from_outcome(outcome)
            self._outcomes[result] = outcome
            return result

    @contextmanager
    def _evaluating(self) -> Generator[None]:
        with self._exclusive():
            if self._closed:
                msg = "Evaluation session is closed"
                raise RuntimeError(msg)
            primary = None
            try:
                yield
            except BaseException as exc:
                primary = exc
                raise
            finally:
                if self._resources.failed_resource is not None:
                    self._closed = True
                    self._outcomes.clear()
                    self._memo.clear()
                    self._resources.close(primary)

    def _named(
        self,
        targets: Mapping[str, Mapping[str, object]],
        interventions: Sequence[Intervention] | None,
        *,
        reuse: bool,
    ) -> NamedEvaluationResult:
        plans = prepare_targets(self._catalog, targets, interventions)
        with self._scope() as (executor, report):
            outcome = executor.execute_targets(plans, report, reuse=reuse)
        result = NamedEvaluationResult.from_outcome(outcome)
        self._outcomes[result] = outcome
        return result

    @overload
    def publish(self, result: EvaluationResult) -> RunResult: ...

    @overload
    def publish(self, result: NamedEvaluationResult) -> NamedRunResult: ...

    def publish(
        self, result: EvaluationResult | NamedEvaluationResult
    ) -> RunResult | NamedRunResult:
        """Commit one evaluation and return its retained result.

        Returns:
            Detached outputs, metadata and report after commit.

        Raises:
            RuntimeError: If the session is closed or active.
            ValueError: If another session evaluated the result.
        """
        with self._exclusive():
            if self._closed:
                msg = "Evaluation session is closed"
                raise RuntimeError(msg)
            outcome = self._outcomes.get(result)
            if outcome is None:
                msg = "Result belongs to a different evaluation session"
                raise ValueError(msg)
            return self._publish(outcome)
