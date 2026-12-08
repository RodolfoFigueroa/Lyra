"""Reusable plugin graph fixtures."""

from pydantic import Field

from lyra.contracts.outputs import ColumnMetadata, OutputMetadata
from lyra.contracts.plugins import (
    LocationInputDeclaration,
    LocationOperationManifest,
    MetricManifest,
    NodeManifest,
    PluginInfo,
    PluginManifest,
)
from lyra.sdk.dependencies import Dependency
from lyra.sdk.parameters import MetricParameters, build_parameter_schema
from test_support.location_helpers import node_contract


class Required(MetricParameters):
    year: int | None = Field(description="Required even when nullable.")


class Defaulted(MetricParameters):
    year: int | None = Field(default=None, description="Default year.")


class Renamed(MetricParameters):
    vintage: int = Field(default=2020, description="Consumer year.")


class Nested(MetricParameters):
    settings: Required = Field(description="Nested settings.")


def node(
    name: str,
    *,
    outputs: tuple[str, ...] | None = None,
    inputs: dict[str, Dependency] | None = None,
    parameters: type[MetricParameters] | None = None,
    spatial: set[str] | None = None,
) -> MetricManifest:
    return MetricManifest(
        code_revision="1",
        name=name,
        description=name,
        parameters_schema=build_parameter_schema(name, parameters),
        location_inputs={
            key: LocationInputDeclaration(contract=node_contract())
            for key in spatial or ()
        },
        inputs=inputs or {},
        outputs={
            key: OutputMetadata(
                columns=[
                    ColumnMetadata(
                        name="value",
                        dtype="int64",
                        description="Sample value",
                        unit=None,
                    )
                ]
            )
            for key in outputs or (name,)
        },
    )


def manifest(name: str, *nodes: NodeManifest) -> PluginManifest:
    return PluginManifest(
        plugin=PluginInfo(name=name, version="1"),
        factory="unavailable:create_plugin",
        nodes=list(nodes),
    )


def operation(
    name: str,
    *,
    inputs: dict[str, Dependency] | None = None,
    parameters: type[MetricParameters] | None = None,
    spatial: set[str] | None = None,
) -> LocationOperationManifest:
    contract = node(name, inputs=inputs, parameters=parameters, spatial=spatial)
    return LocationOperationManifest(
        **contract.model_dump(
            exclude={
                "kind",
                "scope",
                "primary_input",
                "granularity",
                "outputs",
                "private",
                "origins",
                "inputs",
            }
        ),
        inputs=contract.inputs,
        output_contract=node_contract(),
    )
