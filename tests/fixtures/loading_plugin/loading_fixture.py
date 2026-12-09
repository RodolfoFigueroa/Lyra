"""A live plugin factory for acquisition-free loading and planning tests."""

from lyra.sdk.plugin import PluginDefinition
from test_support.routing_plugins import routed_plugins


def create_plugin() -> PluginDefinition:
    plugins = routed_plugins()
    return PluginDefinition(
        metrics=[node.function for node in plugins["metrics"].declarations],
        location_operations=[node.function for node in plugins["routes"].declarations],
        resources=plugins["routes"].resources,
    )
