"""Coordinate metric dependencies and session-owned worker threads."""

from __future__ import annotations

from collections import defaultdict, deque
from collections.abc import Callable, Coroutine, Generator, Iterable, Mapping
from concurrent.futures import FIRST_COMPLETED, Future, ThreadPoolExecutor, wait
from contextlib import contextmanager
from contextvars import copy_context
from functools import cache, partial
from typing import TYPE_CHECKING, Any, TypeVar

from lyra.runtime.graph_errors import GraphExecutionError

if TYPE_CHECKING:
    from lyra.data.results import NativeOutputs

T = TypeVar("T")
Steps = Coroutine[Any, None, T]


class Completion(Future[T]):
    """An evaluation-thread result that coordinator work can wait for."""

    def __init__(self, node: str | None = None) -> None:
        """Track outstanding producers for named-target failure attribution."""
        super().__init__()
        self.node = node
        self.sources: list[Completion[Any]] = []

    def __await__(self) -> Generator[Completion[T], None, None]:
        """Suspend the coordinator step until the result is available.

        Yields:
            This completion when its producer still has work.
        """
        if not self.done():
            yield self


class MetricPool:
    """Own the lazily created handler pool for a session."""

    def __init__(self, limit: int = 1) -> None:
        """Set the maximum number of concurrent metric invocations.

        Raises:
            ValueError: If the limit is not a positive integer.
        """
        if type(limit) is not int or limit < 1:
            msg = "max_parallel_metrics must be a positive integer"
            raise ValueError(msg)
        self.limit = limit
        self._executor: ThreadPoolExecutor | None = None

    def submit(self, handler: Callable[[], NativeOutputs]) -> Future[NativeOutputs]:
        """Submit a prepared invocation with the active resource scope.

        Returns:
            The pending handler output.
        """
        if self._executor is None:
            self._executor = ThreadPoolExecutor(max_workers=self.limit)
        context = copy_context()
        return self._executor.submit(lambda: context.run(handler))

    def close(self) -> None:
        """Join the session's worker threads."""
        if self._executor is not None:
            self._executor.shutdown()
            self._executor = None


class MetricScheduler:
    """Drive suspended coordinator steps as dependencies and handlers finish."""

    def __init__(self, pool: MetricPool) -> None:
        """Create an evaluation-local queue."""
        self.pool = pool
        self._slots: deque[Completion[None]] = deque()
        self._running: dict[Future[NativeOutputs], Completion[NativeOutputs]] = {}
        self._waiters: defaultdict[Future[Any], list[Callable[[], None]]] = defaultdict(
            list
        )
        self._targets: Mapping[str, Completion[Any]] | None = None
        self._current: Completion[Any] | None = None
        self._stopped = False
        self._steps: set[Steps[Any]] = set()

    def start(
        self,
        steps: Steps[T],
        node: str | None = None,
        shared: Iterable[Completion[Any]] = (),
    ) -> Completion[T]:
        """Advance coordinator work until it needs an outstanding computation.

        Returns:
            A result completed on the evaluation thread.
        """
        result: Completion[T] = Completion(node)
        if self._targets is not None:
            result.sources.extend(shared)
            if self._current is not None:
                self._current.sources.append(result)
        self._steps.add(steps)
        self._advance(steps, result)
        return result

    def _advance(self, steps: Steps[T], result: Completion[T]) -> None:
        parent, self._current = self._current, result
        try:
            dependency = steps.send(None)
        except StopIteration as done:
            self._steps.remove(steps)
            result.sources.clear()
            result.set_result(done.value)
            if not self._stopped:
                self._resume(result)
        except GraphExecutionError as failure:
            result.set_exception(failure)
            raise
        else:
            self._waiters[dependency].append(partial(self._advance, steps, result))
        finally:
            self._current = parent

    def _resume(self, result: Future[Any]) -> None:
        for resume in self._waiters.pop(result, ()):
            resume()

    async def invoke(
        self, handler: Callable[[], NativeOutputs], on_start: Callable[[], None]
    ) -> NativeOutputs:
        """Run one handler when a slot opens.

        Returns:
            The validated handler outputs.
        """
        if self.pool.limit == 1:
            on_start()
            return handler()
        if self._slots or len(self._running) >= self.pool.limit:
            slot: Completion[None] = Completion()
            self._slots.append(slot)
            await slot
        result: Completion[NativeOutputs] = Completion()
        self._running[self.pool.submit(handler)] = result
        on_start()
        await result
        return result.result()

    @contextmanager
    def evaluating(
        self, targets: Mapping[str, Completion[Any]] | None = None
    ) -> Generator[None]:
        """Plan the roots, finish their work, and drain workers before cleanup."""
        self._targets = targets
        try:
            failures = []
            try:
                yield
            except GraphExecutionError as failure:
                failures.append(failure)
                self._stopped = True
            self._run(failures)
        finally:
            if self._running:
                wait(self._running)
            for steps in self._steps:
                steps.close()
            self._targets = None
            self._steps.clear()
            self._slots.clear()
            self._waiters.clear()
            self._running.clear()

    def _run(self, failures: list[GraphExecutionError]) -> None:
        while self._running:
            finished, _ = wait(self._running, return_when=FIRST_COMPLETED)
            if any(worker.exception() is not None for worker in finished):
                self._stopped = True
            # Inspect the whole batch before a successful producer can wake a
            # dependent. Draining still resumes each worker's own coordinator
            # step so validated units go through normal cache admission.
            for worker in finished:
                result = self._running.pop(worker)
                if (error := worker.exception()) is not None:
                    result.set_exception(error)
                else:
                    result.set_result(worker.result())
                try:
                    self._resume(result)
                except GraphExecutionError as failure:
                    self._stopped = True
                    failures.append(failure)
            self._open_slots(failures)
        if self._targets:
            self._attribute_failures(failures, self._targets)
        GraphExecutionError.raise_failures(failures)

    def _open_slots(self, failures: list[GraphExecutionError]) -> None:
        while (
            not self._stopped and self._slots and len(self._running) < self.pool.limit
        ):
            slot = self._slots.popleft()
            slot.set_result(None)
            try:
                self._resume(slot)
            except GraphExecutionError as failure:
                failures.append(failure)
                self._stopped = True

    @staticmethod
    def _attribute_failures(
        failures: list[GraphExecutionError], targets: Mapping[str, Completion[Any]]
    ) -> None:
        @cache
        def path(
            result: Completion[Any], failure: GraphExecutionError
        ) -> tuple[str, ...] | None:
            if result.done():
                return (
                    (result.node,)
                    if result.node and result.exception() is failure
                    else None
                )
            suffix = min(
                (
                    route
                    for source in result.sources
                    if (route := path(source, failure))
                ),
                default=None,
            )
            # Overlapping demands wait on another batch of the same producer.
            if suffix is None or result.node is None or result.node == suffix[0]:
                return suffix
            return (result.node, *suffix)

        for failure in failures:
            failure.target_paths = {
                name: route
                for name in sorted(targets)
                if (route := path(targets[name], failure)) is not None
            }
