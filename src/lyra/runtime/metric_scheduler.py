"""Coordinate metric dependencies and session-owned worker threads."""

from __future__ import annotations

from collections import defaultdict, deque
from collections.abc import Callable, Coroutine, Generator
from concurrent.futures import FIRST_COMPLETED, Future, ThreadPoolExecutor, wait
from contextlib import contextmanager
from contextvars import copy_context
from functools import partial
from typing import TYPE_CHECKING, Any, TypeVar

if TYPE_CHECKING:
    from lyra.data.results import NativeOutputs

T = TypeVar("T")
Steps = Coroutine[Any, None, T]


class Completion(Future[T]):
    """An evaluation-thread result that coordinator work can wait for."""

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
        self._steps: set[Steps[Any]] = set()

    def start(self, steps: Steps[T]) -> Completion[T]:
        """Advance coordinator work until it needs an outstanding computation.

        Returns:
            A result completed on the evaluation thread.
        """
        result: Completion[T] = Completion()
        self._steps.add(steps)
        self._advance(steps, result)
        return result

    def _advance(self, steps: Steps[T], result: Completion[T]) -> None:
        try:
            dependency = steps.send(None)
        except StopIteration as done:
            self._steps.remove(steps)
            result.set_result(done.value)
            self._resume(result)
        else:
            self._waiters[dependency].append(partial(self._advance, steps, result))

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
    def evaluating(self) -> Generator[None]:
        """Plan the roots, finish their work, and drain workers before cleanup."""
        try:
            yield
            self._run()
        finally:
            if self._running:
                wait(self._running)
            for steps in self._steps:
                steps.close()
            self._steps.clear()
            self._slots.clear()
            self._waiters.clear()
            self._running.clear()

    def _run(self) -> None:
        while self._running:
            finished, _ = wait(self._running, return_when=FIRST_COMPLETED)
            for worker in finished:
                result = self._running.pop(worker)
                if (error := worker.exception()) is not None:
                    result.set_exception(error)
                else:
                    result.set_result(worker.result())
                self._resume(result)
            while self._slots and len(self._running) < self.pool.limit:
                slot = self._slots.popleft()
                slot.set_result(None)
                self._resume(slot)
