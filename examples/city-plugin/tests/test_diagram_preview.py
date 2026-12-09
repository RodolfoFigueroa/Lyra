"""Keep the published Mermaid block synchronized with the city plugin."""

from pathlib import Path

from lyra.contracts.plugins import PluginInspection
from lyra.sdk.diagrams import render_mermaid
from lyra.sdk.plugin_cli import render_manifest


def test_diagram_preview_matches_renderer() -> None:
    project = Path(__file__).resolve().parents[1]
    plugin = PluginInspection.model_validate_json(render_manifest(project))
    preview = (project / "preview.md").read_text(encoding="utf-8")
    diagram = preview.split("```mermaid\n", 1)[1].split("```", 1)[0]
    assert diagram == render_mermaid([plugin], detailed=True)
