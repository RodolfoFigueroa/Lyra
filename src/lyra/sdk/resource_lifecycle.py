"""Run owned cleanup callbacks in reverse order and retain error attribution."""

import logging
from abc import ABC, abstractmethod
from collections.abc import Callable
from types import TracebackType
from typing import Self


class EvaluationCleanup:
    """Collect cleanup callbacks for one lifetime."""

    def __init__(self) -> None:
        """Start without any owned objects."""
        self._callbacks: list[tuple[str, Callable[[], None]]] = []

    def callback(self, name: str, release: Callable[[], None]) -> None:
        """Record how to release an acquired object."""
        self._callbacks.append((name, release))

    def transfer_to(self, owner: "EvaluationCleanup") -> None:
        """Move pending releases into the enclosing lifetime in acquisition order."""
        for name, release in self._callbacks:
            owner.callback(name, release)
        self._callbacks.clear()

    def __enter__(self) -> Self:
        """Return the registry for this lifetime."""
        return self

    def __exit__(
        self,
        _kind: type[BaseException] | None,
        primary: BaseException | None,
        _traceback: TracebackType | None,
    ) -> None:
        """Release the objects owned by this context."""
        self.close(primary)

    def close(self, primary: BaseException | None = None) -> None:
        """Attempt every release and annotate any primary error.

        Raises:
            BaseExceptionGroup: When multiple releases fail without a primary error.
        """
        errors = []
        while self._callbacks:
            name, release = self._callbacks.pop()
            try:
                release()
            except BaseException as exc:
                logging.getLogger(__name__).debug(
                    "Cleanup failed for %s", name, exc_info=True
                )
                if primary is not None:
                    primary.add_note(f"Cleanup of {name} failed: {exc!r}")
                else:
                    exc.add_note(f"During cleanup of {name}")
                    errors.append(exc)
        if len(errors) == 1:
            raise errors[0]
        if errors:
            message = "Resource cleanup failed"
            raise BaseExceptionGroup(message, errors)


class EvaluationScoped(ABC):
    """Internal resource hook for binding evaluation-owned state."""

    @abstractmethod
    def bind_evaluation(self, cleanup: EvaluationCleanup) -> None:
        """Bind this evaluation and register its release before returning."""
