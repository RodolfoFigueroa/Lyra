"""Resource acquisition, credential resolution and cleanup for one execution."""

from __future__ import annotations

import os
from contextlib import contextmanager
from contextvars import ContextVar
from graphlib import CycleError, TopologicalSorter
from pathlib import Path
from threading import RLock
from typing import TYPE_CHECKING, Any

from lyra.contracts.errors import ResourceConfigurationError
from lyra.contracts.resources import ResourceConfig, SecretReference
from lyra.runtime.metric_scheduler import MetricPool
from lyra.sdk.resource_lifecycle import EvaluationCleanup, EvaluationScoped
from lyra.sdk.resources import (
    BaseIO,
    Resource,
    bind_reporting_context,
    resource_dependencies,
    validate_resource_providers,
)

if TYPE_CHECKING:
    from collections.abc import Callable, Generator, Mapping

    from lyra.sdk.context import RunContext

_active_scope: ContextVar[ResourceScope | None] = ContextVar("io_scope", default=None)


def resolve_secret(reference: SecretReference) -> str:
    """Read a credential without exposing its value in diagnostics.

    Returns:
        The nonblank credential value.

    Raises:
        ResourceConfigurationError: If resource configuration is invalid.
    """
    try:
        value = (
            os.environ[reference.env]
            if reference.env is not None
            else Path(str(reference.file)).read_text(encoding="utf-8")
        )
    except (KeyError, OSError, ValueError):
        message = "Cannot resolve resource credential"
        raise ResourceConfigurationError(message) from None
    if not value.strip():
        message = "Empty resource credential"
        raise ResourceConfigurationError(message)
    return value.strip()


class SessionResources:
    """Own initialized instances until the session closes."""

    def __init__(self, max_parallel_metrics: int = 1) -> None:
        """Start with an empty acquisition registry."""
        self.pool = MetricPool(max_parallel_metrics)
        self.instances: dict[str, BaseIO[Any]] = {}
        self.lock = RLock()
        self.cleanup = EvaluationCleanup()
        self.failed_resource: str | None = None
        self.initializing: set[str] = set()

    @contextmanager
    def setup(self, name: str) -> Generator[None]:
        """Mark an instance unavailable until setup or binding finishes."""
        self.initializing.add(name)
        try:
            yield
        except BaseException:
            self.failed_resource = name
            raise
        finally:
            self.initializing.remove(name)

    def close(
        self,
        primary: BaseException | None = None,
        *,
        clear_memo: Callable[[], None] | None = None,
        evaluation: EvaluationCleanup | None = None,
    ) -> None:
        """Release all acquired resources in reverse order."""
        try:
            self.cleanup.callback("metric pool", self.pool.close)
            if clear_memo is not None:
                self.cleanup.callback("session memo", clear_memo)
            if evaluation is not None:
                evaluation.transfer_to(self.cleanup)
            self.cleanup.close(primary)
        finally:
            self.instances.clear()


class ResourceScope:
    """Bind session resources and their dependencies to one evaluation."""

    def __init__(
        self,
        providers: Mapping[str, type[BaseIO[Any]]],
        configuration: Mapping[str, ResourceConfig] | None = None,
        overrides: Mapping[str, type[BaseIO[Any]]] | None = None,
        *,
        session: SessionResources | None = None,
        max_parallel_metrics: int = 1,
    ) -> None:
        """Bind providers and deployment configuration without accessing services.

        Raises:
            ResourceConfigurationError: If resource configuration is invalid.
        """
        try:
            validate_resource_providers(providers)
            validate_resource_providers(overrides or {})
        except ValueError as exc:
            raise ResourceConfigurationError(str(exc)) from exc
        self.providers = dict(providers)
        for name, provider in (overrides or {}).items():
            if name in self.providers and not issubclass(
                provider, self.providers[name]
            ):
                message = f"Incompatible resource override: {name}"
                raise ResourceConfigurationError(message)
            self.providers[name] = provider
        self.dependencies = validate_resource_graph(self.providers)
        self.configuration = configuration or {}
        self._session = session or SessionResources(max_parallel_metrics)
        self.pool = self._session.pool
        self._owns_session = session is None
        self.instances = self._session.instances
        self.cleanup_failed = False
        self._evaluation_cleanup = EvaluationCleanup()
        self._ready: set[str] = set()
        self._active = False
        self._closed = False

    def get(self, name: str) -> BaseIO[Any]:
        """Initialize and return a named resource once.

        Returns:
            The session instance bound to this evaluation.

        Raises:
            ResourceConfigurationError: If configuration is invalid, initialization
                did not complete, or the scope is closing or closed.
        """
        with self._session.lock:
            if self._closed:
                message = "Resource scope is closing or closed"
                raise ResourceConfigurationError(message)
            if self._session.failed_resource or name in self._session.initializing:
                failed = self._session.failed_resource or name
                message = f"Resource {failed!r} did not complete initialization"
                raise ResourceConfigurationError(message)
            if name in self._ready:
                return self.instances[name]
            provider = self.providers.get(name)
            if provider is None:
                message = f"Resource {name!r} is not registered"
                raise ResourceConfigurationError(message)
            dependencies = {
                attribute: self.get(marker.name)
                for attribute, (_, marker) in self.dependencies[name].items()
            }
            instance = self.instances.get(name)
            if instance is None:
                instance = self._initialize(name, provider, dependencies)
            if isinstance(instance, EvaluationScoped):
                with self._session.setup(name):
                    instance.bind_evaluation(self._evaluation_cleanup)
            self._ready.add(name)
            return instance

    def _initialize(
        self,
        name: str,
        provider: type[BaseIO[Any]],
        dependencies: Mapping[str, BaseIO[Any]],
    ) -> BaseIO[Any]:
        settings = self.configuration.get(name, ResourceConfig())
        try:
            config = provider.config_model.model_validate(settings.config)
            secrets = {
                key: resolve_secret(settings.secrets[key])
                for key in provider.secret_names
            }
        except (ValueError, KeyError, ResourceConfigurationError):
            message = f"Invalid configuration or credentials for resource {name!r}"
            raise ResourceConfigurationError(message) from None
        with self._session.setup(name):
            instance = provider(config, secrets)
            self.instances[name] = instance
            self._session.cleanup.callback(name, instance.close)
            instance.resource_name = name
            for attribute, dependency in dependencies.items():
                setattr(instance, attribute, dependency)
            instance.setup()
        return instance

    @contextmanager
    def activate(self) -> Generator[None, None, None]:
        """Activate this scope and attempt all cleanup on exit.

        Raises:
            ResourceConfigurationError: If already active or closed.
        """
        if self._active or self._closed:
            message = "Resource scope is already active or closed"
            raise ResourceConfigurationError(message)
        self._active = True
        token = _active_scope.set(self)
        primary = None
        try:
            yield
        except BaseException as exc:
            primary = exc
            raise
        finally:
            self._closed = True
            try:
                if self._owns_session:
                    self._session.close(primary, evaluation=self._evaluation_cleanup)
                else:
                    self._evaluation_cleanup.close(primary)
            except BaseException:
                self.cleanup_failed = True
                raise
            finally:
                _active_scope.reset(token)


@contextmanager
def resource_invocation(context: RunContext) -> Generator[ResourceScope, None, None]:
    """Bind node attribution within the active resource scope.

    Yields:
        The active resource scope.

    Raises:
        ResourceConfigurationError: If resource configuration is invalid.
    """
    scope = _active_scope.get()
    if scope is None:
        message = "Resource invocation requires an execution scope"
        raise ResourceConfigurationError(message)
    with bind_reporting_context(context):
        yield scope


def collect_resources(
    registrations: Mapping[str, Mapping[str, type[BaseIO[Any]]]],
) -> dict[str, type[BaseIO[Any]]]:
    """Merge identical named declarations and reject conflicting providers.

    Returns:
        The combined registry of resource classes.

    Raises:
        ResourceConfigurationError: If resource configuration is invalid.
    """
    providers: dict[str, type[BaseIO[Any]]] = {}
    for resources in registrations.values():
        for name, provider in resources.items():
            if name in providers and providers[name] is not provider:
                message = f"Conflicting resource declarations: {name}"
                raise ResourceConfigurationError(message)
            providers[name] = provider
    validate_resource_graph(providers)
    return providers


def validate_resource_graph(
    providers: Mapping[str, type[BaseIO[Any]]],
) -> dict[str, dict[str, tuple[type[BaseIO[Any]], Resource]]]:
    """Validate every registered dependency without constructing resources.

    Returns:
        Effective attribute requirements for each registration.

    Raises:
        ResourceConfigurationError: If declarations, bindings or cycles are invalid.
    """
    try:
        validate_resource_providers(providers)
        requirements = {
            name: resource_dependencies(provider)
            for name, provider in providers.items()
        }
    except ValueError as exc:
        raise ResourceConfigurationError(str(exc)) from exc
    graph: dict[str, set[str]] = {}
    for name, attributes in requirements.items():
        graph[name] = set()
        for attribute, (expected, marker) in attributes.items():
            registered = providers.get(marker.name)
            if registered is None or not issubclass(registered, expected):
                message = (
                    f"Resource {name!r}.{attribute}: "
                    f"Missing or incompatible resource: {marker.name}"
                )
                raise ResourceConfigurationError(message)
            graph[name].add(marker.name)
    try:
        TopologicalSorter(graph).prepare()
    except CycleError as exc:
        message = f"Resource dependency cycle: {exc.args[1]}"
        raise ResourceConfigurationError(message) from exc
    return requirements
