"""Invocation diagnostics for one failed evaluation."""

from __future__ import annotations

from typing import TYPE_CHECKING

from lyra.contracts.errors import ExecutionPersistenceError

if TYPE_CHECKING:
    from lyra.contracts.provenance import ExecutionProvenance
    from lyra.runtime.report_collection import ReportCollection


class GraphExecutionError(RuntimeError):
    """A failed invocation with its root-to-node dependency path and cause."""

    def __init__(
        self,
        node: str,
        path: tuple[str, ...],
        cause: Exception,
        *,
        receiving_input: str | None = None,
        kind: str = "metric",
    ) -> None:
        """Record the failing node and traversal path for worker diagnostics."""
        self._entries: tuple[GraphExecutionError, ...] = ()
        self.job_id: str | None = None
        self.provenance: ExecutionProvenance | None = None
        self.kind = kind
        self.node = node
        self.path = path
        self.failed_use: str | None = None
        self.computations: frozenset[str] = frozenset()
        self.target_paths: dict[str, tuple[str, ...]] = {}
        self.receiving_input = receiving_input
        if isinstance(cause, ExecutionPersistenceError) and isinstance(
            cause.__cause__, Exception
        ):
            cause = cause.__cause__
        receiving = f", receiving input {receiving_input!r}" if receiving_input else ""
        super().__init__(
            f"Node {node!r} ({kind}), path {' -> '.join(path)}{receiving}: {cause}"
        )

    @property
    def entries(self) -> tuple[GraphExecutionError, ...]:
        """One diagnostic for each failed invocation in stable order."""
        return self._entries or (self,)

    @classmethod
    def raise_failures(cls, failures: list[GraphExecutionError]) -> None:
        """Propagate observed failures in deterministic order."""
        if failures:
            error = failures[0] if len(failures) == 1 else cls.concurrent(failures)
            raise error

    @classmethod
    def concurrent(cls, failures: list[GraphExecutionError]) -> GraphExecutionError:
        """Return the evaluation error with each invocation and its original cause."""
        entries = tuple(sorted(failures, key=cls._order))
        first = entries[0]
        combined = cls(
            first.node,
            first.path,
            first,
            kind=first.kind,
            receiving_input=first.receiving_input,
        )
        combined._entries = entries
        combined._summarize()
        return combined

    def describe_targets(
        self, report: ReportCollection, targets: dict[str, str]
    ) -> None:
        """Include named target routes in each invocation diagnostic."""
        for entry in self.entries:
            if not entry.target_paths and entry.failed_use is not None:
                entry.target_paths = report.target_paths(targets, entry.failed_use)
            if entry.target_paths:
                paths = ", ".join(
                    f"{name!r}: {' -> '.join(path)}"
                    for name, path in entry.target_paths.items()
                )
                entry.args = (f"{entry}; targets: {paths}",)
        if self._entries:
            self._entries = tuple(sorted(self._entries, key=self._order))
            first = self._entries[0]
            self.node, self.path = first.node, first.path
            self.kind, self.receiving_input = first.kind, first.receiving_input
            self._summarize()

    @staticmethod
    def _order(entry: GraphExecutionError) -> tuple:
        return tuple(entry.target_paths.items()), entry.path, str(entry)

    def _summarize(self) -> None:
        self.args = (
            "Concurrent metric failures: " + "; ".join(map(str, self._entries)),
        )
