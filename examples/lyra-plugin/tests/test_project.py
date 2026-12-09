import shutil
import tomllib
from importlib.metadata import EntryPoint, EntryPoints
from pathlib import Path
from types import SimpleNamespace

import pytest

from lyra.sdk.loading import load_installed_plugin_definition
from lyra.sdk.plugin_cli import describe_plugin, main


def test_copied_starter_loads_through_installed_entry_point(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import_path = Path(__file__).resolve().parents[1]
    shutil.copyfile(import_path / "pyproject.toml", tmp_path / "pyproject.toml")
    shutil.copytree(import_path / "smoke_plugin", tmp_path / "smoke_plugin")
    metadata = tomllib.loads((tmp_path / "pyproject.toml").read_text())["project"]
    entries = metadata["entry-points"]["lyra.plugins"]
    assert set(entries) == {"plugin"}
    monkeypatch.syspath_prepend(str(tmp_path))
    entry_point = EntryPoint(
        name="plugin", value=entries["plugin"], group="lyra.plugins"
    )
    monkeypatch.setattr(
        "importlib.metadata.distribution",
        lambda _name: SimpleNamespace(entry_points=EntryPoints([entry_point])),
    )
    definition = load_installed_plugin_definition(metadata["name"])
    assert definition.metric_names
    assert {item.manifest.name for item in describe_plugin(tmp_path)} == set(
        definition.node_names
    )
    assert main(["diagram", "--project", str(tmp_path)]) == 0
