import tomllib
from pathlib import Path

from yaml import safe_load

from lyra.contracts.config import LyraConfig


def test_deployment_uses_shared_image_configuration_and_dependencies() -> None:
    root = Path(__file__).resolve().parents[1]
    compose = safe_load((root / "compose.yml").read_text())
    services = [compose["services"][name] for name in ("api", "worker")]
    assert len({service["image"] for service in services}) == 1
    assert all(service["build"] == services[0]["build"] for service in services)
    assert all(service["volumes"] == services[0]["volumes"] for service in services)
    project = tomllib.loads((root / "pyproject.toml").read_text())["project"]
    config = LyraConfig.model_validate(tomllib.loads((root / "lyra.toml").read_text()))
    assert all(
        plugin.distribution in project["dependencies"]
        for plugin in config.plugins.installed
        if plugin.enabled
    )
