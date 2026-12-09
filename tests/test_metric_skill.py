from __future__ import annotations

import importlib
import json
import re
import shutil
import sys
from pathlib import Path
from typing import TYPE_CHECKING

import pandas as pd
import pytest
from typing_extensions import override
from yaml import safe_load

from lyra.contracts.errors import MetricInputError
from lyra.runtime.invocation import BoundPlugin
from lyra.runtime.local import LocalRunner
from lyra.sdk.loading import load_plugin_definition
from lyra.sdk.plugin import PluginDefinition
from lyra.sdk.plugin_cli import render_description, render_manifest
from test_support.location_helpers import (
    fixture_locations,
    output_schema,
    scoped_payload,
)
from tests.fixture_plugin_helpers import CONTRACT_PLUGIN_DIR, feature_collection

if TYPE_CHECKING:
    from collections.abc import Iterator
    from types import ModuleType

    import geopandas as gpd

ROOT = Path(__file__).parents[1]
SKILL = ROOT / "skills/lyra-metric"
FIXTURES = ROOT / "tests/fixtures/skill_workflows"
VALUES = {"parameter_1": 3, "parameter_2": 0.5, "parameter_3": ["urban"]}


@pytest.fixture
def adapted(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> Iterator[tuple[ModuleType, Path]]:
    reference = (SKILL / "references/authoring.md").read_text(encoding="utf-8")
    blocks = re.findall(r'```python title="adapter.py"\n(.*?)```', reference, re.DOTALL)
    assert blocks
    (tmp_path / "skill_trial_adapter.py").write_text(
        "\n".join(blocks), encoding="utf-8"
    )
    shutil.copyfile(FIXTURES / "workflow.py", tmp_path / "workflow.py")
    (tmp_path / "pyproject.toml").write_text(
        '[project]\nname = "skill-trial"\nversion = "0.1.0"\n'
        '[project.entry-points."lyra.plugins"]\n'
        'plugin = "skill_trial_adapter:create_plugin"\n',
        encoding="utf-8",
    )
    monkeypatch.syspath_prepend(str(tmp_path))
    for name in ("workflow", "skill_trial_adapter"):
        monkeypatch.delitem(sys.modules, name, raising=False)
    module = importlib.import_module("skill_trial_adapter")
    yield module, tmp_path
    for name in ("workflow", "skill_trial_adapter"):
        sys.modules.pop(name, None)


@pytest.fixture
def location() -> gpd.GeoDataFrame:
    payload = feature_collection(("zone-z", "zone-a", "zone-m"))
    for feature, value, category in zip(
        payload["features"], [2.0, 5.0, 7.0], ["urban", "rural", "urban"], strict=True
    ):
        feature["properties"] = {"base_value": value, "category": category}
    return (
        fixture_locations(
            scoped_payload(payload),
            schema=output_schema(base_value=float, category=str),
        )
        .copy(deep=True)
        .rename(columns={"id": "location_id"})
    )


def test_skill_structure_and_local_references() -> None:
    text = (SKILL / "SKILL.md").read_text(encoding="utf-8")
    frontmatter = text.split("---", 2)
    assert len(frontmatter) == 3
    metadata = safe_load(frontmatter[1])
    assert metadata["name"] == "lyra-metric"
    assert isinstance(metadata["description"], str)
    assert metadata["description"].strip()
    links = re.findall(r"\]\((references/[^)#]+)(?:#[^)]*)?\)", text)
    assert links
    for target in links:
        resolved = (SKILL / target).resolve()
        assert resolved.is_relative_to(SKILL.resolve())
        assert resolved.is_file()


def test_reference_preserves_calculation_and_feature_order(
    adapted: tuple[ModuleType, Path], location: gpd.GeoDataFrame
) -> None:
    module, _ = adapted
    plugin = module.create_plugin()
    binding = BoundPlugin(plugin)
    assert isinstance(plugin, PluginDefinition)
    parameters = binding.prepare_parameters("zone_score", VALUES)
    actual = module.run(location=location, parameters=parameters)
    workflow = importlib.import_module("workflow")
    expected = workflow.calculate_metric(
        location.set_index("location_id").rename_axis("id"),
        parameter_1=3,
        parameter_2=0.5,
        parameter_3=["urban"],
    )
    pd.testing.assert_frame_equal(actual, expected)
    result = binding.normalize_result("zone_score", actual)
    assert isinstance(result, dict)
    result = next(iter(result.values()))
    assert result.index.tolist() == [0, 1, 2]
    assert result.to_numpy().tolist() == [[6.5], [0.0], [21.5]]


def test_reference_declared_locations_support_graph_execution(
    adapted: tuple[ModuleType, Path], location: gpd.GeoDataFrame
) -> None:
    module, _ = adapted
    native = module.location_schema.validate(location.copy(deep=True))

    class FixtureZones(module.ZoneProvider):
        @override
        def resolve(self, ids: list[str]) -> gpd.GeoDataFrame:
            return native.loc[native.location_id.isin(ids)].copy()

    runner = LocalRunner.from_definitions(
        {"adapter": module.create_plugin()},
        resource_overrides={"zones": FixtureZones},
    )
    tables = runner.run_development(
        "zone_score",
        inputs={
            "location": {
                "provider": module.ZoneProvider.id,
                "ids": native.location_id.tolist(),
            }
        },
        parameters=VALUES,
    ).tables
    assert tables["zone_score"].to_numpy().tolist() == [[6.5], [0.0], [21.5]]


@pytest.mark.parametrize(
    "values",
    [
        {},
        {**VALUES, "parameter_1": "invalid"},
        {**VALUES, "parameter_2": float("inf")},
        {**VALUES, "parameter_3": [1]},
        {**VALUES, "unexpected": True},
    ],
)
def test_reference_rejects_invalid_parameters(
    adapted: tuple[ModuleType, Path], values: object
) -> None:
    module, _ = adapted
    with pytest.raises(MetricInputError):
        BoundPlugin(module.create_plugin()).prepare_parameters("zone_score", values)


@pytest.mark.parametrize("defect", ["row_order", "missing_row", "column"])
def test_reference_preserves_producer_owned_rows_and_columns(
    adapted: tuple[ModuleType, Path], location: gpd.GeoDataFrame, defect: str
) -> None:
    module, _ = adapted
    binding = BoundPlugin(module.create_plugin())
    result = module.run(
        location=location,
        parameters=binding.prepare_parameters("zone_score", VALUES),
    )
    if defect == "row_order":
        result = result.iloc[::-1]
    elif defect == "missing_row":
        result = result.iloc[:2]
    else:
        result = result.rename(columns={"score": "unknown"})
    if defect == "column":
        with pytest.raises(ValueError, match="declared columns"):
            binding.normalize_result("zone_score", result)
    else:
        pd.testing.assert_frame_equal(
            binding.normalize_result("zone_score", result)["zone_score"],
            result.reset_index(drop=True),
        )


def test_reference_metadata_survives_manifest_and_inspection(
    adapted: tuple[ModuleType, Path],
) -> None:
    module, project = adapted
    description = module.create_plugin().describe("zone_score")
    generated = json.loads(render_manifest(project))
    inspected = json.loads(render_description(project, "zone_score", json_output=True))
    assert generated["nodes"][0] == description.manifest.model_dump(mode="json")
    assert inspected["nodes"][0] == {
        **description.model_dump(mode="json"),
        "request_schema": description.manifest.request_schema,
    }
    parameter_schema = description.manifest.request_schema["properties"]["parameters"]
    while "$ref" in parameter_schema:
        reference = parameter_schema["$ref"]
        assert reference.startswith("#/")
        parameter_schema = description.manifest.request_schema
        for key in reference[2:].split("/"):
            parameter_schema = parameter_schema[
                key.replace("~1", "/").replace("~0", "~")
            ]
    for name, field in module.Parameters.model_fields.items():
        assert parameter_schema["properties"][name]["description"] == field.description
    assert (
        generated["nodes"][0]["outputs"]["zone_score"]["columns"][0]["description"]
        == description.manifest.outputs["zone_score"].columns[0].description
    )
    assert description.manifest.description in render_description(project, "zone_score")


def test_reference_extends_copied_plugin_and_preserves_existing_behavior(
    adapted: tuple[ModuleType, Path],
    location: gpd.GeoDataFrame,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    module, project = adapted
    copied = project / "existing"
    shutil.copytree(CONTRACT_PLUGIN_DIR, copied / "existing_plugin")
    monkeypatch.syspath_prepend(str(copied))
    original = load_plugin_definition("existing_plugin.plugin:create_plugin")
    combined = PluginDefinition(
        metrics=[*(node.function for node in original.declarations), module.run],
        resources={**original.resources, "zones": module.ZoneProvider},
    )
    binding = BoundPlugin(combined)
    assert set(combined.metric_names) == {*original.metric_names, "zone_score"}
    for name in original.metric_names:
        assert combined.describe(name) == original.describe(name)

    capacity = next(
        node.function for node in original.declarations if node.name == "capacity"
    )
    frame = capacity(
        location=location,
        parameters=binding.prepare_parameters("capacity", {"units": 7}),
    )
    result = binding.normalize_result("capacity", frame)
    assert isinstance(result, dict)
    assert result["capacity"].index.tolist() == [0, 1, 2]
    assert result["capacity"]["capacity"].tolist() == [7, 7, 7]

    frame = module.run(
        location=location,
        parameters=binding.prepare_parameters("zone_score", VALUES),
    )
    result = binding.normalize_result("zone_score", frame)
    assert isinstance(result, dict)
    assert result["zone_score"].to_numpy().tolist() == [[6.5], [0.0], [21.5]]
