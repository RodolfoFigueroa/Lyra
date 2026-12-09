from pathlib import Path

import pytest

from lyra.contracts.dependencies import Input
from lyra.contracts.outputs import ColumnMetadata, OutputMetadata
from lyra.contracts.plugins import PluginInspection
from lyra.sdk.dependencies import Dependency, LocationDependency
from lyra.sdk.diagrams import render_mermaid
from lyra.sdk.plugin_cli import main
from test_support.plugin_graph import manifest, node, operation
from tests.plugin_project_helpers import write_project


def test_detailed_metric_inputs() -> None:
    declaration = node(
        "consumer",
        inputs={
            "totals": Dependency("summary", producer="population_summary"),
            "entrée": Dependency("areas", producer="population_source"),
        },
    )
    plugin = manifest("plugin", declaration)
    detailed = render_mermaid([plugin], detailed=True)
    assert (
        "<b>Inputs</b><br/>#8226;#160;entrée:#160;areas<br/>"
        "#8226;#160;totals:#160;summary<br/><br/><b>Output: consumer</b>" in detailed
    )
    assert "External output: areas" in detailed
    producers = manifest(
        "sources",
        node("population_source", outputs=("areas",)),
        node("population_summary", outputs=("summary",)),
    )
    resolved = render_mermaid([plugin, producers], detailed=True)
    assert "entrée:#160;population_source#46;areas" in resolved
    assert "totals:#160;population_summary#46;summary" in resolved
    assert resolved == render_mermaid([producers, plugin], detailed=True)
    assert "<b>Inputs</b>" not in render_mermaid([plugin])
    declaration.inputs = dict(reversed(list(declaration.inputs.items())))
    assert render_mermaid([plugin], detailed=True) == detailed
    declaration.inputs = {}
    assert "<b>Inputs</b>" not in render_mermaid([plugin], detailed=True)


def test_partial_complete_and_deterministic() -> None:
    consumer = manifest(
        "consumer",
        node(
            "metric",
            inputs={
                "data": Dependency("table", producer="source"),
                "other": Dependency("table", producer="source"),
            },
        ),
    )
    producer = manifest("producer", node("source", outputs=("table",)))
    partial = render_mermaid([consumer])
    assert partial.count("External output: table") == 1
    assert partial.count("-->") == 2
    complete = render_mermaid([consumer, producer])
    assert complete == render_mermaid([producer, consumer])
    assert "External output" not in complete
    assert "subgraph" in complete
    assert "Metric: source" in complete
    assert "Metric: metric" in complete
    assert complete.endswith("\n")


def test_cycles_and_escaping() -> None:
    diagram = render_mermaid(
        [
            manifest(
                'plugin"<&',
                node("end", inputs={"entrée": Dependency("end", producer="end")}),
            ),
            manifest("other", node("isolated")),
        ]
    )
    assert "#34;#60;#38;" in diagram
    assert "entrée" in diagram
    assert "n0 -->" in diagram
    assert "isolated" in diagram


@pytest.mark.parametrize("kind", ["empty", "plugin", "node", "output", "collision"])
def test_ambiguous_input(kind: str) -> None:
    first = manifest("first", node("source", outputs=("table",)))
    second = manifest("second", node("other"))
    items = [first, second]
    if kind == "empty":
        items = []
    elif kind == "plugin":
        items = [first, first]
    elif kind == "node":
        second.nodes = [node("source")]
    elif kind == "output":
        second.nodes = [node("other", outputs=("table",))]
    else:
        second.nodes = [node("table")]
    if kind in {"output", "collision"}:
        assert render_mermaid(items)
        return
    with pytest.raises(ValueError, match=r"At least|Duplicate"):
        render_mermaid(items)


def test_cli(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    write_project(tmp_path)
    source = tmp_path / "pyproject.toml"
    original = source.read_text()
    assert main(["diagram", "--project", str(tmp_path)]) == 0
    assert capsys.readouterr().out.startswith("flowchart LR")
    output = tmp_path / "diagram.mmd"
    assert main(["diagram", "--project", str(tmp_path), "--output", str(output)]) == 0
    assert output.read_text().startswith("flowchart LR")
    assert not capsys.readouterr().out
    assert main(["diagram", "--project", str(tmp_path), "--output", str(source)]) == 2
    assert source.read_text() == original
    source.write_text("[project]")
    assert main(["diagram", "--project", str(tmp_path)]) == 2


def test_cli_included_manifests(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    primary = tmp_path / "inspection.json"
    primary.write_text(
        manifest(
            "root",
            node("root", inputs={"data": Dependency("table", producer="producer")}),
        ).model_dump_json()
    )
    paths = []
    for name, output in [("producer", "table"), ("disconnected", "unused")]:
        path = tmp_path / f"{name}.json"
        path.write_text(manifest(name, node(name, outputs=(output,))).model_dump_json())
        paths.extend(["--include-project", str(path)])
    monkeypatch.setattr(
        "lyra.sdk.plugin_cli.render_manifest",
        lambda path: (primary if path == tmp_path else path).read_text(),
    )
    assert main(["diagram", "--project", str(tmp_path), *paths]) == 0
    result = capsys.readouterr().out
    assert "External output" not in result
    assert "disconnected" in result
    assert result.count("subgraph") == 3
    assert (
        main(
            [
                "diagram",
                "--project",
                str(tmp_path),
                "--include-project",
                str(tmp_path / "missing.json"),
            ]
        )
        == 2
    )
    assert "lyra-plugin:" in capsys.readouterr().err


def test_output_metadata() -> None:
    declaration = node("example")
    declaration.outputs = {
        "summary": OutputMetadata(
            columns=[
                ColumnMetadata(
                    name="population",
                    dtype="int64",
                    unit="count",
                    description="Hidden description",
                    nullable=True,
                ),
                ColumnMetadata(
                    name="density",
                    dtype="float64",
                    unit="count/km**2",
                    description="Hidden description",
                ),
                ColumnMetadata(
                    name="code",
                    dtype="str",
                    unit=None,
                    description="Hidden description",
                ),
                ColumnMetadata(
                    name="ratio",
                    dtype="float64",
                    unit="dimensionless",
                    description="Hidden description",
                ),
                ColumnMetadata(
                    name="shape", dtype="geometry", description="Geometry", unit=None
                ),
            ],
            geometry="shape",
        ),
        "empty": OutputMetadata(columns=[]),
    }
    plugin = manifest("plugin", declaration)
    plain = render_mermaid([plugin])
    assert '    n0["<b>Metric: example</b><br/><br/>' in plain
    separator = "<br/><br/>"
    assert f"<b>Output: empty</b>{separator}<b>Output: summary</b>" in plain
    assert f"<b>Output: empty</b>{separator}<b>Output: summary</b>" in render_mermaid(
        [plugin], detailed=True
    )
    assert "population:" not in plain
    detailed = render_mermaid([plugin], detailed=True)
    assert '    n0["<b>Metric: example</b><br/><br/>' in detailed
    assert (
        "#8226;#160;population:#160;#91;count#93;<br/>"
        "#8226;#160;density:#160;#91;count #47; kilometer #42;#42; 2#93;<br/>"
        "#8226;#160;code:#160;str<br/>"
        "#8226;#160;ratio:#160;#91;dimensionless#93;<br/>#8226;#160;Geometry:#160;shape"
        in detailed
    )
    assert "Hidden description" not in detailed
    assert "nullable" not in detailed
    declaration.outputs = dict(reversed(list(declaration.outputs.items())))
    assert render_mermaid([plugin], detailed=True) == detailed


def test_metadata_escaping() -> None:
    declaration = node("source")
    declaration.outputs = {
        "table": OutputMetadata(
            columns=[
                ColumnMetadata(
                    name='entrée"<&[]', dtype="str", unit=None, description="Unused"
                ),
                ColumnMetadata(
                    name="shape<br/>",
                    dtype="geometry",
                    description="Geometry",
                    unit=None,
                ),
            ],
            geometry="shape<br/>",
        )
    }
    result = render_mermaid([manifest("plugin", declaration)], detailed=True)
    assert (
        "#8226;#160;entrée#34;#60;#38;#91;#93;:#160;str<br/>"
        "#8226;#160;Geometry:#160;shape#60;br#47;#62;" in result
    )


@pytest.mark.parametrize("file_output", [False, True])
def test_detailed_cli(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
    *,
    file_output: bool,
) -> None:
    declaration = node("source")
    declaration.outputs = {
        "spatial": OutputMetadata(
            columns=[
                ColumnMetadata(
                    name="shape", dtype="geometry", description="Geometry", unit=None
                )
            ],
            geometry="shape",
        )
    }
    plugin = manifest("plugin", declaration)
    monkeypatch.setattr(
        "lyra.sdk.plugin_cli.render_manifest", lambda _: plugin.model_dump_json()
    )
    output = tmp_path / "diagram.mmd"
    args = ["diagram", "--project", str(tmp_path), "--detailed"]
    if file_output:
        args.extend(["--output", str(output)])
    assert main(args) == 0
    stdout = capsys.readouterr().out
    actual = output.read_text() if file_output else stdout
    assert actual == render_mermaid([plugin], detailed=True)
    assert "#8226;#160;Geometry:#160;shape" in actual
    if file_output:
        assert not stdout


def test_mixed_diagram_preserves_nested_receiving_paths() -> None:

    root = node(
        "root",
        spatial={"source"},
        inputs={
            "data": Dependency(
                "table",
                producer="table",
            ).bind(
                target=LocationDependency(
                    "select",
                ).bind(area=LocationDependency("buffer").bind(source=Input("source")))
            )
        },
    )
    plugin = manifest("consumer", root)
    producers = manifest(
        "producers",
        node("table", spatial={"target"}),
        operation(
            "select",
            spatial={"area"},
            inputs={"lookup": Dependency("lookup", producer="lookup")},
        ),
        operation("buffer", spatial={"source"}),
        node("lookup"),
    )
    partial = render_mermaid([plugin])
    assert partial.count("stroke-dasharray") == 3
    assert partial.count("-.->") == 2
    complete = render_mermaid([plugin, producers], detailed=True)
    assert complete == render_mermaid([producers, plugin], detailed=True)
    assert "External" not in complete
    lines = complete.splitlines()
    labels = {
        label.split("</b>", 1)[0]: prefix.strip()
        for line in lines
        for prefix, separator, label in (line.partition('["<b>'),)
        if separator
    }
    consumer = labels["Metric: root"]
    producer = labels["Metric: table"]
    select = labels["Location operation: select"]
    buffer = labels["Location operation: buffer"]
    edges = [line.strip() for line in lines if " -->" in line or " -.->" in line]
    assert f'{producer} -->|"table #8594; data"| {consumer}' in edges
    target = "inputs#46;data#46;locations#46;target"
    assert f'{select} -.->|"locations: select #8594; {target}"| {consumer}' in edges
    receiving_area = f"{target}#46;locations#46;area"
    assert (
        f'{buffer} -.->|"locations: buffer #8594; {receiving_area}"| {consumer}'
        in edges
    )
    assert complete.count("-.->") == 2
    assert complete.count(" -->") == 2
    assert "ID: id" in complete
    restored = PluginInspection.model_validate_json(plugin.model_dump_json())
    assert restored.nodes[0]["inputs"] == root.model_dump(mode="json")["inputs"]
