"""Catalog-only request preparation, with no execution or acquisition."""

from collections.abc import Mapping, Sequence
from copy import deepcopy

from lyra.contracts.accepted import (
    ExecutionRequest,
    PreparedExecution,
    PreparedInput,
    SubmittedRequest,
)
from lyra.contracts.errors import MetricInputError
from lyra.contracts.interventions import AcceptedIntervention, InterventionSpec
from lyra.contracts.jobs import JobCreateRequest
from lyra.contracts.providers import ProviderDeclaration
from lyra.runtime.planning._execution_plan import validate_execution_plan
from lyra.runtime.planning.catalog import CompiledCatalog
from lyra.runtime.planning.parameters import ParameterUseError, prepare_parameter_uses
from lyra.runtime.planning.provider_preparation import validate_provider_selections
from lyra.sdk.interventions import Intervention, accept_interventions


class PreparationError(MetricInputError):
    """Invalid public request, rejected before execution side effects."""


def prepare_execution(
    catalog: CompiledCatalog,
    request: ExecutionRequest | JobCreateRequest | Mapping[str, object],
    *,
    allow_private: bool = False,
    native_interventions: Sequence[Intervention] | None = None,
    normalized_uses: Mapping[str, dict] | None = None,
) -> PreparedExecution:
    """Validate and pin a request using the live catalog.

    Public roots are required unless development execution allows private metrics.

    Returns:
        An independent binding retaining unresolved IDs for execution.

    Raises:
        PreparationError: If identity, selections, or parameters are invalid.
    """
    raw = (
        request.model_dump(exclude={"reuse"})
        if isinstance(request, ExecutionRequest | JobCreateRequest)
        else dict(request)
    )
    metric = str(raw.get("metric", "<request>"))
    try:
        parsed = ExecutionRequest.model_validate(deepcopy(raw))
        return _prepare(
            catalog,
            parsed,
            allow_private=allow_private,
            scenario=_capture_interventions(
                catalog, parsed.interventions, native_interventions
            ),
            normalized_uses=normalized_uses,
        )
    except (ValueError, TypeError) as exc:
        raise PreparationError(metric, "request", str(exc)) from exc


class TargetPreparationError(PreparationError):
    """A preparation error located within a caller-named request."""

    def __init__(self, metric: str, name: str, error: ValueError | TypeError) -> None:
        """Preserve the exact name as a single location segment."""
        self.location = ["targets", name]
        if isinstance(error, ParameterUseError):
            self.location.extend(error.cause.path.split("."))
        super().__init__(metric, f"target {name!r}", str(error))


def prepare_targets(
    catalog: CompiledCatalog,
    targets: Mapping[str, Mapping[str, object]],
    interventions: Sequence[Intervention] | None = None,
    *,
    submitted_interventions: Sequence[InterventionSpec] = (),
) -> dict[str, PreparedExecution]:
    """Bind each public target to the same accepted interventions.

    Returns:
        All validated plans before the executor acquires resources.

    Raises:
        ValueError: If names or target specifications are invalid.
        TargetPreparationError: If a target cannot be prepared.
    """
    if not isinstance(targets, Mapping) or not targets:
        msg = "Supply a nonempty targets mapping"
        raise ValueError(msg)
    scenario = _capture_interventions(catalog, submitted_interventions, interventions)
    plans = {}
    for name, spec in targets.items():
        if not isinstance(name, str) or not name:
            msg = "Target names must be nonempty strings"
            raise ValueError(msg)
        if not isinstance(spec, Mapping) or spec.keys() - {
            "metric",
            "inputs",
            "parameters",
        }:
            msg = f"Target {name!r} accepts only metric, inputs and parameters"
            raise ValueError(msg)
        try:
            request = ExecutionRequest.model_validate(dict(spec))
            plans[name] = _prepare(
                catalog,
                request,
                allow_private=False,
                scenario=scenario,
                normalized_uses=None,
            )
        except (ValueError, TypeError) as exc:
            raise TargetPreparationError(
                str(spec.get("metric", "<request>")), name, exc
            ) from exc
    return plans


def _prepare(
    catalog: CompiledCatalog,
    request: ExecutionRequest,
    *,
    allow_private: bool,
    scenario: tuple[tuple[AcceptedIntervention, ...], dict[str, ProviderDeclaration]],
    normalized_uses: Mapping[str, dict] | None,
) -> PreparedExecution:
    node_name = request.metric
    if node_name not in catalog.accepted_sources or (
        not allow_private and not catalog.graph.nodes[node_name].node.is_public_metric
    ):
        message = "Unknown metric" if allow_private else "Unknown public metric"
        raise ValueError(message)
    sources = catalog.accepted_sources[node_name]
    validate_provider_selections(
        request.inputs,
        {
            name: catalog.graph.nodes[node_name]
            .node.location_inputs[name]
            .contract.provider_scope.provider_id
            for name in sources
        },
        sources,
    )
    inputs = []
    for name, selection in request.inputs.items():
        binding = sources[name].get(selection.provider)
        if binding is None:
            message = f"Input {name!r}: unsupported source provider"
            raise ValueError(message)
        inputs.append(PreparedInput(name, tuple(selection.ids), binding))
    if normalized_uses is None:
        # Reject incompatible caller selections at submission. The worker's
        # executor validates the selected graph when it binds the accepted uses.
        validate_execution_plan(
            catalog.graph,
            node_name,
            {item.name: item.binding.operations for item in inputs},
            catalog.dependency_routes,
        )
    effective = prepare_parameter_uses(
        catalog,
        node_name,
        request.parameters,
        inputs,
        normalized_uses=normalized_uses,
    )
    uses, dependency_routes = effective.uses, effective.routes
    parameters = uses["root"]
    changes, targets = scenario
    original_request = SubmittedRequest(
        metric=request.metric,
        parameters=parameters,
        inputs=request.inputs,
        interventions=list(changes),
    )
    revisions = catalog.revisions.plan(
        node_name,
        tuple((item.binding.source, item.binding.operations) for item in inputs),
        tuple((route.source, route.operations) for route in dependency_routes.values()),
    )
    root = catalog.graph.nodes[node_name].node
    if root.kind != "metric":
        message = "Accepted root must be a metric"
        raise ValueError(message)
    return PreparedExecution(
        request=original_request,
        intervention_targets=targets,
        node=node_name,
        inputs=tuple(inputs),
        parameter_uses={key: value for key, value in uses.items() if key != "root"},
        dependency_routes=dependency_routes,
        revisions=revisions,
        computation_identity=catalog.computation.plan(
            node_name, tuple(inputs), dependency_routes, uses
        ),
        outputs=root.outputs,
        locations=tuple(
            contract
            for contract in (
                tuple(p.declaration.contract for p in catalog.providers.values())
            )
            if contract.reference in {b.contract for b in revisions.bindings}
        ),
        has_parameters=catalog.graph.nodes[node_name].node.parameters_schema
        is not None,
        description=catalog.graph.nodes[node_name].node.description,
    )


def _capture_interventions(
    catalog: CompiledCatalog,
    submitted: Sequence[InterventionSpec],
    native_interventions: Sequence[Intervention] | None,
) -> tuple[tuple[AcceptedIntervention, ...], dict[str, ProviderDeclaration]]:
    if native_interventions is not None and (
        submitted
        or not isinstance(native_interventions, Sequence)
        or isinstance(native_interventions, str | bytes | bytearray)
        or not all(isinstance(value, Intervention) for value in native_interventions)
    ):
        msg = "Supply native interventions as a separate sequence of Intervention"
        raise ValueError(msg)
    values = submitted if native_interventions is None else native_interventions
    targets = {}
    schemas = {}
    for value in values:
        provider = catalog.provider_registry.get(value.catalog)
        if provider is None:
            msg = f"Unknown intervention catalog: {value.catalog!r}"
            raise ValueError(msg)
        if not provider.membership_capable:
            msg = f"Intervention target {value.catalog!r} does not support existing_ids"
            raise ValueError(msg)
        targets[value.catalog] = provider.declaration
        schemas[value.catalog] = provider.schema
    return accept_interventions(values, schemas), targets
