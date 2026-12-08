"""Execution-owned native PostgreSQL access for resources and metrics."""

from __future__ import annotations

from contextlib import contextmanager
from importlib import import_module
from threading import RLock
from typing import TYPE_CHECKING, cast

from pydantic import Field

from lyra.contracts.resources import IOConfig
from lyra.sdk.resource_lifecycle import EvaluationCleanup, EvaluationScoped
from lyra.sdk.resources import BaseIO

if TYPE_CHECKING:
    from collections.abc import Generator, Mapping

    from ibis.backends.postgres import Backend


class PostgresConfig(IOConfig):
    """Connection settings; passwords belong in resource secret references."""

    host: str = Field(min_length=1, pattern=r"\S")
    port: int = Field(default=5432, ge=1, le=65535)
    database: str = Field(min_length=1, pattern=r"\S")
    user: str = Field(min_length=1, pattern=r"\S")


class PostgresIO(BaseIO[PostgresConfig], EvaluationScoped):
    """Own one lazily connected Ibis backend within an execution scope.

    Use borrow() for the whole operation, including result consumption.
    Nested calls on the same thread share the current connection.
    Metrics must declare origins for direct and delegated reads.
    """

    config_model = PostgresConfig
    secret_names = ("password",)

    def __init__(self, config: PostgresConfig, secrets: Mapping[str, str]) -> None:
        """Retain settings without loading the driver or connecting."""
        super().__init__(config, secrets)
        self._backend: Backend | None = None
        self._initialized = False
        self._lock = RLock()
        self._retired = False

    @contextmanager
    def borrow(self) -> Generator[Backend, None, None]:
        """Grant exclusive access until the caller has consumed its results.

        Yields:
            The initialized backend on this resource's connection.

        Raises:
            RuntimeError: If the backend is unavailable.
        """
        with self._lock:
            if self._backend is None or not self._initialized:
                message = "PostgresIO backend is not initialized"
                raise RuntimeError(message)
            try:
                yield self._backend
            except BaseException:
                # Keep the connection for outstanding staging cleanup. A failed
                # operation may have left a transaction or temporary object open.
                self._retired = True
                raise

    def bind_evaluation(self, cleanup: EvaluationCleanup) -> None:
        """Replace a retired connection before binding dependent resources."""
        if self._retired:
            self.setup()
            self._retired = False
        cleanup.callback(self.resource_name, self._finish_evaluation)

    def _finish_evaluation(self) -> None:
        if self._retired:
            self.close()

    def setup(self) -> None:
        """Connect lazily, retaining ownership even if initialization fails.

        Raises:
            RuntimeError: If this resource already owns a backend.
        """
        backend_type = cast(
            "type[Backend]", import_module("ibis.backends.postgres").Backend
        )

        if self._backend is not None:
            message = "PostgresIO already owns a backend"
            raise RuntimeError(message)
        # Ibis connect() constructs another backend internally. Retain the
        # configured instance first so failures after driver acquisition can be
        # cleaned up by ResourceScope, with its normal exception precedence.
        self._backend = backend_type(
            **self.config.model_dump(), password=self.secrets["password"]
        )
        self._backend.reconnect()
        self._initialized = True

    def close(self) -> None:
        """Attempt disconnection once, including after partial initialization."""
        with self._lock:
            backend, self._backend = self._backend, None
            self._initialized = False
            # A driver connection failure can occur before Ibis assigns con.
            if backend is not None and hasattr(backend, "con"):
                backend.disconnect()
