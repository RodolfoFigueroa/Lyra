"""Resolve declaration uses and identities before acquiring provider records."""

from __future__ import annotations

import json
from copy import deepcopy
from dataclasses import dataclass, field, replace
from functools import cached_property
from types import MappingProxyType
from typing import TYPE_CHECKING
from uuid import uuid4

from lyra.contracts.dependencies import Input
from lyra.contracts.locations import LocationContractReference
from lyra.contracts.provider_scope import DatasetScope, EffectiveScope, ProviderScope
from lyra.contracts.value_identity import (
    ComputationIdentity,
    value_key,
)
from lyra.runtime.lineage import Membership, Selection
from lyra.runtime.planning.graph import ResolvedDependency
from lyra.runtime.planning.parameters import (
    prepare_parameter_uses,
    receiving_key,
    route_key,
    use_key,
)

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping

    from lyra.contracts.accepted import AcceptedSource, PreparedExecution
    from lyra.contracts.interventions import AcceptedIntervention
    from lyra.contracts.metric_scope import Granularity
    from lyra.contracts.origins import Origin
    from lyra.contracts.plugins import NodeManifest
    from lyra.runtime.native_inputs import NativeLocationInput
    from lyra.runtime.planning.catalog import CompiledCatalog
    from lyra.runtime.planning.graph import (
        ResolvedLocationDependency,
    )


@dataclass(frozen=True)
class BoundLocation:
    """Provider identity and selection lineage, independent of acquired records."""

    provider: LocationContractReference
    ids: tuple[str, ...] | None
    upstream: BoundInvocation | None = None

    binding_path: str | None = None
    computations: tuple[tuple[str, str | None], ...] = ()
    pairs: tuple[tuple[str, str], ...] = ()
    source: BoundLocation | None = None
    lineage: object = field(default_factory=object, compare=False)
    supplied: NativeLocationInput | None = field(
        default=None, compare=False, repr=False
    )
    declared_identity: str | None = None
    addition_keys: Mapping[str, str] | None = field(default=None, repr=False)

    @property
    def storage_scope(self) -> DatasetScope:
        """Record owner for exact selections or catalog context for derived inputs."""
        scope = self.provider.provider_scope
        if self.addition_keys is not None and isinstance(scope, EffectiveScope):
            return scope.base
        return scope

    def __post_init__(self) -> None:
        """Own membership containers and capture a strictly checked identity."""
        if self.ids is not None:
            object.__setattr__(self, "ids", tuple(self.ids))
        object.__setattr__(
            self, "computations", tuple(tuple(item) for item in self.computations)
        )
        object.__setattr__(self, "pairs", tuple(tuple(item) for item in self.pairs))
        # Evaluate at the ownership boundary, before any caller can mutate inputs.
        _ = self.identity

    @cached_property
    def membership(self) -> Membership:
        """Correspondence lineage for this immutable snapshot."""
        return Membership(
            self.lineage,
            self.ids,
            self.pairs,
            self.computations,
            self.supplied.source
            if self.supplied is not None
            else self.source.membership
            if self.source is not None
            else None,
        )

    def _apply(self, selection: Selection) -> BoundLocation:
        if (
            selection.positions is None
            and selection.ids == self.ids
            and selection.computations == self.computations
        ):
            return self
        pairs = (
            self.pairs
            if selection.positions is None
            else tuple(self.pairs[i] for i in selection.positions)
        )
        return replace(
            self,
            ids=selection.ids,
            pairs=pairs,
            computations=selection.computations,
            declared_identity=None,
        )

    def select(self, ids: frozenset[str]) -> BoundLocation:
        """Return target owners with every incoming source pair."""
        return self._apply(self.membership.targets(ids))

    def related(self, primary: BoundLocation) -> BoundLocation | None:
        """Return related groups by following declared correspondence edges."""
        selection = self.membership.related(primary.membership)
        return self._apply(selection) if selection is not None else None

    @cached_property
    def identity(self) -> str:
        """Canonical unordered selection, or the operation discovering target IDs."""
        if self.declared_identity is not None:
            return self.declared_identity
        additions = (
            {
                key: self.addition_keys[key]
                for key in self.ids or ()
                if key in self.addition_keys
            }
            if self.addition_keys
            else {}
        )
        return value_key(
            {
                "provider": self.storage_scope.identity_payload,
                **({"added_records": additions} if additions else {}),
                "ids": sorted(set(self.ids)) if self.ids is not None else None,
                "upstream": [
                    {"computation": key, "group": group}
                    for key, group in sorted(
                        self.computations, key=lambda x: (x[0], x[1] or "")
                    )
                ]
                if self.computations
                else self.upstream.identity
                if self.upstream
                else None,
            }
        )


@dataclass(frozen=True)
class BoundInvocation:
    """One owned computation use with immutable effective values and relationships."""

    node: str
    parameter_use_key: str
    effective_json: str
    locations: Mapping[str, BoundLocation]
    dependencies: Mapping[str, BoundInvocation]
    bindings: Mapping[str, BoundInvocation]
    origins: frozenset[Origin]
    primary_input: str | None
    identity: str
    descriptor: ComputationIdentity
    granularity: Granularity
    outputs: Mapping[str, str]

    report_token: object = field(default_factory=object, compare=False, repr=False)

    _key_descriptor: ComputationIdentity = field(init=False, compare=False, repr=False)
    original_key: str = field(init=False, compare=False, repr=False)
    _keys: dict[frozenset[str] | None, str] = field(
        default_factory=dict, init=False, compare=False, repr=False
    )

    def __post_init__(self) -> None:
        """Detach maps and capture descriptor values before memoizing demand keys."""
        for name in ("locations", "dependencies", "bindings", "outputs"):
            object.__setattr__(self, name, MappingProxyType(dict(getattr(self, name))))
        descriptor = deepcopy(self.descriptor)
        object.__setattr__(self, "_key_descriptor", descriptor)
        object.__setattr__(self, "original_key", descriptor.key)

    @property
    def target_contract(self) -> LocationContractReference:
        """Concrete target dataset of a location operation.

        Raises:
            ValueError: If the bound node has no operation target.
        """
        if self.descriptor.target is None:
            msg = "Invocation has no target provider"
            raise ValueError(msg)
        return LocationContractReference(provider_scope=self.descriptor.target)

    @property
    def per_location(self) -> bool:
        """Whether primary locations can be computed independently."""
        return self.granularity == "per_location"

    def computation_key(self, groups: frozenset[str] | None = None) -> str:
        """Return a canonical key using compact references to named inputs."""
        if groups in self._keys:
            return self._keys[groups]
        primary = self.locations.get(self.primary_input or "")
        selected_primary = (
            primary.select(groups)
            if self.per_location and primary is not None and groups is not None
            else None
        )
        inputs: dict = {}
        for name, value in self.locations.items():
            selected = (
                value.related(selected_primary)
                if selected_primary is not None
                else None
            )
            inputs[name] = (selected or value).identity
        for name, dependency in self.dependencies.items():
            producer_primary = dependency.locations.get(dependency.primary_input or "")
            selected = (
                producer_primary.related(selected_primary)
                if producer_primary is not None and selected_primary is not None
                else None
            )
            inputs[name] = dependency.demand(
                frozenset(selected.ids)
                if selected is not None and selected.ids is not None
                else None
            ).reference(self.outputs[name])
        key = self.key_for_inputs(inputs)
        self._keys[groups] = key
        return key

    def key_for_inputs(self, inputs: dict) -> str:
        """Return the canonical key for resolved inputs of this invocation."""
        return replace(
            self._key_descriptor,
            inputs=inputs,
            computation_scope="per_location" if self.per_location else "complete",
        ).key

    def parameter_values(self) -> dict:
        """Return detached complete values for a handler or inspection."""
        return json.loads(self.effective_json)

    def demand(self, groups: frozenset[str] | None = None) -> BoundDemand:
        """Return requested work separate from this use's original binding."""
        return BoundDemand(self, groups)


@dataclass(frozen=True)
class BoundDemand:
    """Acquisition-free demand over an unchanged, complete producer binding.

    Unknown operation-derived membership stays symbolic until correspondences
    are available. It must never be treated as an empty selection.
    """

    invocation: BoundInvocation
    groups: frozenset[str] | None = None

    def __post_init__(self) -> None:
        """Reject requests outside known original membership.

        Raises:
            ValueError: If requested groups exceed the bound selection.
        """
        bound = self.invocation
        primary = bound.locations.get(bound.primary_input or "")
        if (
            self.groups is not None
            and primary is not None
            and primary.ids is not None
            and not self.groups.issubset(primary.ids)
        ):
            message = "Primary demand exceeds the original bound selection"
            raise ValueError(message)

    def computation_key(self, groups: frozenset[str] | None = None) -> str:
        """Return the invocation's memoized key for this selection."""
        return self.invocation.computation_key(groups)

    @property
    def computation_keys(self) -> dict[str | None, str] | None:
        """Applicable keys, or None while partition membership is unknown."""
        bound = self.invocation
        primary = (
            bound.locations[bound.primary_input or ""] if bound.per_location else None
        )
        if primary is not None and primary.ids is None:
            return None
        groups = (
            (self.groups if self.groups is not None else frozenset(primary.ids or ()))
            if bound.per_location and primary is not None
            else None
        )
        if groups is None:
            return {None: self.computation_key()}
        return {
            group: self.computation_key(frozenset({group})) for group in sorted(groups)
        }

    def reference(self, output: str) -> dict:
        """Return complete producer or independent partition references."""
        keys = self.computation_keys
        if keys is None:
            return {"computation": self.invocation.identity, "output": output}
        if not self.invocation.per_location:
            result = {"computation": keys[None], "output": output}
            if self.groups is not None and self.invocation.primary_input is not None:
                result["groups"] = sorted(self.groups)
            return result
        result = {"output": output, "partitions": keys}
        if not keys:
            result["empty_context"] = self.computation_key(frozenset())
        return result

    @property
    def identity(self) -> str:
        """Use the same logical computations for execution-local memoization."""
        keys = self.computation_keys
        if keys is None:
            return self.invocation.original_key
        if not self.invocation.per_location:
            return keys[None]
        return value_key(
            {"partitions": keys}
            if keys
            else {"empty": self.computation_key(frozenset())}
        )


def bind_execution(
    catalog: CompiledCatalog,
    prepared: PreparedExecution,
    *,
    evaluation_id: str | None = None,
) -> BoundInvocation:
    """Resolve the complete selected plan without providers, resources or handlers.

    Returns:
        The root use, retaining all dependency and operation uses.
    """
    return _Binder(catalog, evaluation_id=evaluation_id).bind(prepared)


def bind_resolved(
    catalog: CompiledCatalog,
    name: str,
    locations: Mapping[str, BoundLocation],
    parameters: dict[str, dict],
    routes: dict[str, AcceptedSource],
) -> BoundInvocation:
    """Return the same declared identity for already acquired native inputs."""
    return _Binder(catalog, parameters, routes, evaluation_id=uuid4().hex).visit(
        name, locations, "root"
    )


@dataclass
class _Binder:
    catalog: CompiledCatalog
    uses: dict[str, dict] = field(default_factory=dict)
    routes: dict[str, AcceptedSource] = field(default_factory=dict)
    interventions: dict[str, AcceptedIntervention] = field(default_factory=dict)

    evaluation_id: str | None = None

    def effective_reference(
        self, reference: LocationContractReference
    ) -> LocationContractReference:
        base = reference.provider_scope
        if isinstance(base, ProviderScope) and (
            change := self.interventions.get(base.provider_id)
        ):
            return reference.model_copy(
                update={"provider_scope": change.effective_scope(base)}
            )
        return reference

    def routed(
        self, value: BoundLocation, target: LocationContractReference, key: str
    ) -> BoundLocation:
        route = self.routes[key]
        if (route.source, route.target) != (
            value.provider.provider_id,
            target.provider_id,
        ):
            message = f"Receiving route differs from bound providers: {key}"
            raise ValueError(message)
        for index, operation in enumerate(route.operations):
            value = self.operation_result(operation, value, route_key(key, index))
        return value

    def operation_result(
        self, name: str, source: BoundLocation, key: str
    ) -> BoundLocation:
        node = self.catalog.graph.nodes[name].node
        if node.kind != "location_operation":
            message = f"Expected operation {name!r}"
            raise ValueError(message)
        source_name = next(iter(node.location_inputs))
        invocation = self.visit(name, {source_name: source}, key)
        return BoundLocation(
            invocation.target_contract,
            None,
            invocation,
            source=source,
        )

    def visit(
        self, name: str, supplied: Mapping[str, BoundLocation], scope: str
    ) -> BoundInvocation:
        node = self.catalog.graph.nodes[name].node
        effective = self.uses[scope]
        locations = dict(supplied)
        active: set[str] = set()
        bindings: dict[str, BoundInvocation] = {}

        def resolve(key: str) -> BoundLocation:
            if key in locations:
                return locations[key]
            if key in active or key not in node.location_inputs:
                message = f"Missing or cyclic location binding {name!r}.{key}"
                raise ValueError(message)
            active.add(key)
            path = f"inputs.{key}"
            edge = self.catalog.graph.location_dependencies[name].get(path)
            if edge is None:
                message = f"Missing location binding {name!r}.{key}"
                raise ValueError(message)
            invocation = self.edge_use((name, scope), resolve, bindings, edge, path)
            operation = edge.producer.node
            if operation.kind != "location_operation":
                message = "Location binding requires an operation"
                raise ValueError(message)
            locations[key] = BoundLocation(
                invocation.target_contract,
                None,
                invocation,
                binding_path=path,
                source=next(iter(invocation.locations.values())),
            )
            active.remove(key)
            return locations[key]

        for key in node.location_inputs:
            resolve(key)
        dependencies = {
            key: self.edge_use((name, scope), resolve, bindings, edge, f"inputs.{key}")
            for key, edge in self.catalog.graph.dependencies[name].items()
        }
        granularity = node.granularity
        descriptor = ComputationIdentity(
            kind="metric" if node.kind == "metric" else "operation",
            node_id=name,
            code_revision=node.code_revision,
            output_scope=node.scope if node.kind == "metric" else "location",
            parameters=effective,
            primary_input=node.primary_input,
            computation_scope="per_location"
            if granularity == "per_location"
            else "complete",
            inputs={key: value.identity for key, value in locations.items()}
            | {
                key: {"computation": value.identity, "output": node.inputs[key].output}
                for key, value in dependencies.items()
            },
            origins=frozenset(node.origins) if node.kind == "metric" else frozenset(),
            target=self.effective_reference(
                node.output_contract.reference
            ).provider_scope
            if node.kind == "location_operation"
            else None,
        )
        supplied_origins = (
            origin
            for location in locations.values()
            if location.supplied is not None
            for origin in location.provider.provider_scope.origins
        )
        if self.evaluation_id and any(
            origin.revision is None
            for origin in (*descriptor.origins, *supplied_origins)
        ):
            descriptor = replace(descriptor, capture_id=self.evaluation_id)
        if (
            self.evaluation_id
            and descriptor.target is not None
            and any(origin.revision is None for origin in descriptor.target.origins)
        ):
            captured = descriptor.target.captured(
                value_key([self.evaluation_id, descriptor.key])
            )
            descriptor = replace(descriptor, target=captured)
        invocation = BoundInvocation(
            name,
            scope,
            json.dumps(effective, sort_keys=True, allow_nan=False),
            MappingProxyType(locations),
            MappingProxyType(dependencies),
            MappingProxyType(bindings),
            _origins(node, locations, dependencies),
            node.primary_input,
            descriptor.key,
            descriptor,
            granularity,
            MappingProxyType({key: node.inputs[key].output for key in dependencies}),
        )
        return replace(invocation, identity=invocation.demand().identity)

    def edge_use(
        self,
        owner: tuple[str, str],
        resolve: Callable[[str], BoundLocation],
        bindings: dict[str, BoundInvocation],
        edge: ResolvedDependency | ResolvedLocationDependency,
        path: str,
    ) -> BoundInvocation:
        name, scope = owner
        producer = (
            edge.output.producer
            if isinstance(edge, ResolvedDependency)
            else edge.producer
        ).node
        arguments = {}
        for receiving, declaration in producer.location_inputs.items():
            if declaration.dependency and declaration.dependency.operation:
                continue
            binding = edge.dependency.locations.get(receiving, Input(receiving))
            if isinstance(binding, Input):
                value = resolve(binding.path)
            else:
                nested_path = f"{path}.locations.{receiving}"
                nested = self.catalog.graph.location_dependencies[name][nested_path]
                invocation = self.edge_use(
                    owner, resolve, bindings, nested, nested_path
                )
                operation = nested.producer.node
                if operation.kind != "location_operation":
                    message = "Location binding requires an operation"
                    raise ValueError(message)
                value = BoundLocation(
                    invocation.target_contract,
                    None,
                    invocation,
                    binding_path=nested_path,
                    source=next(iter(invocation.locations.values())),
                )
            arguments[receiving] = self.routed(
                value,
                declaration.contract.reference,
                receiving_key(scope, path, receiving),
            )
        invocation = self.visit(producer.name, arguments, use_key(scope, path))
        bindings[path] = invocation
        return invocation

    def bind(self, prepared: PreparedExecution) -> BoundInvocation:
        parameters = prepare_parameter_uses(
            self.catalog,
            prepared.node,
            prepared.request.parameters,
            prepared.inputs,
            normalized_uses=prepared.parameter_uses,
        )
        self.uses, self.routes = parameters.uses, parameters.routes
        if self.routes != prepared.dependency_routes:
            message = "Selected dependency routes differ from accepted plan"
            raise ValueError(message)
        try:
            identity = self.catalog.computation.plan(
                prepared.node,
                prepared.inputs,
                prepared.dependency_routes,
                parameters.uses,
            )
        except KeyError as exc:
            msg = "Accepted computation is unavailable"
            raise ValueError(msg) from exc
        if identity != prepared.computation_identity:
            msg = "Computation identity differs from accepted plan"
            raise ValueError(msg)
        self.interventions = {
            change.catalog: change for change in prepared.request.interventions
        }
        supplied = {}
        for item in prepared.inputs:
            reference = self.effective_reference(
                self.catalog.revisions.contracts[item.binding.source].contract
            )
            if self.evaluation_id:
                reference = reference.captured()
            change = self.interventions.get(reference.provider_id)
            scope = reference.provider_scope
            value = BoundLocation(
                reference,
                item.ids,
                addition_keys=change.record_keys
                if change is not None
                and isinstance(scope, EffectiveScope)
                and scope.base.versioned
                else None,
            )
            for index, operation in enumerate(item.binding.operations):
                value = self.operation_result(
                    operation, value, route_key(item.name, index)
                )
            supplied[item.name] = value
        return self.visit(prepared.node, supplied, "root")


def _origins(
    node: NodeManifest,
    locations: Mapping[str, BoundLocation],
    dependencies: Mapping[str, BoundInvocation],
) -> frozenset[Origin]:
    origins = set(node.origins) if node.kind == "metric" else set()
    for value in locations.values():
        origins.update(value.provider.provider_scope.origins)
        if value.upstream is not None:
            origins.update(value.upstream.origins)
    for dependency in dependencies.values():
        origins.update(dependency.origins)
    if node.kind == "location_operation" and node.output_contract.provider_scope:
        origins.update(node.output_contract.provider_scope.origins)
    return frozenset(origins)
