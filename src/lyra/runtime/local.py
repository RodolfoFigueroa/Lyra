"""Synchronous local execution of trusted plugin graphs."""

from __future__ import annotations

import logging
from contextlib import contextmanager, nullcontext
from copy import deepcopy
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Lock
from typing import TYPE_CHECKING, Any, Protocol, Self
from weakref import WeakKeyDictionary

from lyra.contracts.config import (
    DEFAULT_SESSION_CACHE_BYTES,
    normalize_distribution_name,
)
from lyra.contracts.errors import ExecutionPersistenceError
from lyra.contracts.jobs import JobCreateRequest, JobProgress
from lyra.contracts.references import new_job_id
from lyra.runtime.execution import GraphExecutionError, GraphExecutor
from lyra.runtime.persistence import persistence_boundary
from lyra.runtime.planning.catalog import compile_live_catalog
from lyra.runtime.planning.preparation import PreparationError, prepare_execution
from lyra.runtime.provider_records import ProviderRecords
from lyra.runtime.publication import publish_evaluation
from lyra.runtime.report_collection import ReportCollection
from lyra.runtime.resources import SessionResources
from lyra.runtime.results import EvaluationResult, RunMetadata, RunResult
from lyra.runtime.session_memo import MemoOwner, SessionMemo
from lyra.runtime.sqlite_store import SQLiteStore
from lyra.sdk.loading import load_installed_plugin_definition

if TYPE_CHECKING:
    from collections.abc import Callable, Generator, Mapping, Sequence
    from types import TracebackType

    from lyra.contracts.accepted import PreparedExecution
    from lyra.contracts.provenance import ExecutionProvenance
    from lyra.contracts.resources import ResourceConfig
    from lyra.data.interventions import Intervention
    from lyra.runtime.execution import ExecutionOutcome
    from lyra.sdk.context import RunContext
    from lyra.sdk.plugin import PluginDefinition
    from lyra.sdk.resources import BaseIO


class _Evaluate(Protocol):
    def __call__(
        self,
        metric: str,
        inputs: Mapping[str, object] | None,
        parameters: Mapping[str, object] | None,
        interventions: Sequence[Intervention] | None,
        *,
        reuse: bool,
    ) -> ExecutionOutcome: ...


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
        session_cache_bytes: int = DEFAULT_SESSION_CACHE_BYTES,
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
            session_cache_bytes,
        )

    @classmethod
    def from_definitions(
        cls,
        plugins: Mapping[str, PluginDefinition],
        *,
        resource_config: Mapping[str, ResourceConfig] | None = None,
        resource_overrides: Mapping[str, type[BaseIO[Any]]] | None = None,
        result_store_path: Path | None = None,
        session_cache_bytes: int = DEFAULT_SESSION_CACHE_BYTES,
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
            session_cache_bytes,
        )
        return runner

    def _initialize(
        self,
        plugins: Mapping[str, PluginDefinition],
        resource_config: Mapping[str, ResourceConfig] | None,
        resource_overrides: Mapping[str, type[BaseIO[Any]]] | None,
        result_store_path: Path | None,
        session_cache_bytes: int,
    ) -> None:
        if not plugins:
            msg = "Supply at least one plugin with nonblank ownership keys."
            raise ValueError(msg)
        if type(session_cache_bytes) is not int or session_cache_bytes < 0:
            msg = "session_cache_bytes must be a nonnegative integer"
            raise ValueError(msg)
        self._session_cache_bytes = session_cache_bytes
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
        resources = SessionResources()
        memo = SessionMemo(self._session_cache_bytes)

        def evaluate(
            metric: str,
            inputs: Mapping[str, object] | None,
            parameters: Mapping[str, object] | None,
            interventions: Sequence[Intervention] | None,
            *,
            reuse: bool,
        ) -> ExecutionOutcome:
            invocation = self._prepare(
                metric, inputs, parameters, interventions, allow_private=False
            )
            return self._execute(
                invocation,
                reuse=reuse,
                transient=True,
                resources=resources,
                memo=memo,
            )

        def publish(outcome: ExecutionOutcome) -> RunResult:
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

        return EvaluationSession(evaluate, publish, resources, memo)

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
        invocation = self._prepare(
            metric, inputs, parameters, interventions, allow_private=True
        )
        return self._run(invocation, reuse=True)

    def run(
        self,
        metric: str,
        *,
        inputs: Mapping[str, object] | None = None,
        parameters: Mapping[str, object] | None = None,
        interventions: Sequence[Intervention] | None = None,
        reuse: bool = True,
    ) -> RunResult:
        """Execute a public metric using JSON selections and parameter values.

        Omitted mappings and Python None use empty mappings. Provider resolution
        and handlers share one resource scope, closed before returning.
        Required result/report storage failures propagate ExecutionPersistenceError.

        Returns:
            Native frames, detached metadata, and the eager complete report,
            after required values and final result/report publication are durable.

        Raises:
            GraphExecutionError: If metric evaluation fails.
        """
        self._provenance = None
        with self.session() as session:
            try:
                result = session.evaluate(
                    metric,
                    inputs=inputs,
                    parameters=parameters,
                    interventions=interventions,
                    reuse=reuse,
                )
            except GraphExecutionError as error:
                self._provenance = error.provenance
                raise
            return session.publish(result)

    def _run(self, invocation: PreparedExecution, *, reuse: bool) -> RunResult:
        outcome = self._execute(invocation, reuse=reuse, transient=False)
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

    def _prepare(
        self,
        metric: str,
        inputs: Mapping[str, object] | None,
        parameters: Mapping[str, object] | None,
        interventions: Sequence[Intervention] | None,
        *,
        allow_private: bool,
    ) -> PreparedExecution:
        try:
            request = JobCreateRequest.model_validate(
                {
                    "metric": metric,
                    "inputs": {} if inputs is None else inputs,
                    "parameters": {} if parameters is None else parameters,
                }
            )
        except (ValueError, TypeError) as exc:
            raise PreparationError(metric, "request", str(exc)) from exc
        return prepare_execution(
            self.catalog,
            request,
            allow_private=allow_private,
            native_interventions=interventions,
        )

    def _execute(
        self,
        invocation: PreparedExecution,
        *,
        reuse: bool,
        transient: bool,
        resources: SessionResources | None = None,
        memo: SessionMemo | None = None,
    ) -> ExecutionOutcome:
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
                    provider_records=ProviderRecords(store),
                    retain_result=not transient,
                )
                return self._execute_graph(
                    invocation, executor, report, reuse=reuse, transient=transient
                )

    def _execute_graph(
        self,
        invocation: PreparedExecution,
        executor: GraphExecutor,
        report: ReportCollection,
        *,
        reuse: bool,
        transient: bool,
    ) -> ExecutionOutcome:
        try:
            return executor.execute(
                invocation, report=report, reuse=reuse, transient=transient
            )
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
        evaluate: _Evaluate,
        publish: Callable[[ExecutionOutcome], RunResult],
        resources: SessionResources,
        memo: SessionMemo,
    ) -> None:
        """Open the session."""
        self._memo = memo
        self._resources = resources
        self._lock = Lock()
        self._publish = publish
        self._outcomes: WeakKeyDictionary[EvaluationResult, ExecutionOutcome] = (
            WeakKeyDictionary()
        )
        self._evaluate = evaluate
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

    def evaluate(
        self,
        metric: str,
        *,
        inputs: Mapping[str, object] | None = None,
        parameters: Mapping[str, object] | None = None,
        interventions: Sequence[Intervention] | None = None,
        reuse: bool = True,
    ) -> EvaluationResult:
        """Evaluate a public metric and capture its outputs and publication evidence.

        Returns:
            Owned named tables and the finalized report.

        Raises:
            RuntimeError: If the session is active or closed.
        """
        with self._exclusive():
            if self._closed:
                msg = "Evaluation session is closed"
                raise RuntimeError(msg)
            primary = None
            try:
                outcome = self._evaluate(
                    metric, inputs, parameters, interventions, reuse=reuse
                )
            except BaseException as exc:
                primary = exc
                raise
            else:
                result = EvaluationResult.from_outcome(outcome)
                # The caller-held result owns its native root snapshot, including
                # the exact output of a computation that raced another publisher.
                self._outcomes[result] = outcome
                return result
            finally:
                if self._resources.failed_resource is not None:
                    self._closed = True
                    self._outcomes.clear()
                    self._memo.clear()
                    self._resources.close(primary)

    def publish(self, result: EvaluationResult) -> RunResult:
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
