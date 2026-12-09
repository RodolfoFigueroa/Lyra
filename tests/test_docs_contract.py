"""Assemble consecutive file excerpts, including code nested in MDX steps."""

from __future__ import annotations

import importlib.util
import json
import re
import sys
import tomllib
from copy import deepcopy
from importlib import import_module
from inspect import signature
from pathlib import Path
from typing import TYPE_CHECKING

import pandas as pd
import pytest
from city_example import create_plugin
from city_example.data import blocks_path, streets_path
from jsonschema import validate
from typing_extensions import override

from docs.scripts import generate_docs, versioned_site
from docs.scripts.check_site import api_reference_failures, broken_links
from docs.scripts.generate_docs import (
    CONTENT_DIR,
    ENV_FIELDS,
    config_rows,
    navigation_pages,
    schema_fields,
)
from docs.scripts.mcp_tools import advertised_tools
from docs.scripts.versioned_site import (
    Release,
    inject_selector,
    parse_release,
)
from lyra.contracts.config import LyraConfig, WorkerConfig
from lyra.contracts.errors import LocationProviderContractError
from lyra.contracts.inspection import TerminalResultOutput
from lyra.contracts.plugins import PluginInfo
from lyra.contracts.resources import ResourceConfig
from lyra.runtime.execution import GraphExecutionError
from lyra.runtime.local import LocalRunner
from lyra.runtime.resources import ResourceScope
from lyra.runtime.results import ResultStore
from lyra.sdk.plugin_cli import build_parsers as build_plugin_parsers
from lyra.sdk.plugin_cli import main as plugin_main
from lyra.sdk.plugin_cli import render_manifest
from lyra.server.main import create_app
from lyra.server.mcp.models import (
    DownloadResultOutput,
    InspectionOutput,
    RunMetricOutput,
)
from tests.config_helpers import api_credentials, load_test_config
from tests.plugin_helpers import plugin_config
from tests.smoke_plugin_helpers import SMOKE_PLUGIN_DIR
from tests.sqlite_helpers import database
from tests.tutorial_helpers import (
    CITY_PLUGIN_DIR,
    ROOT,
    city_tutorial_project,
    published_python,
)

__all__ = ["database"]

if TYPE_CHECKING:
    from types import ModuleType

    import geopandas as gpd
    from mcp.types import Tool


@pytest.fixture
def installed_smoke_plugin() -> None:
    """Expose the source manifest through installed-distribution boundaries."""
    plugin_config(SMOKE_PLUGIN_DIR)


@pytest.fixture
def installed_city_plugin() -> None:
    """Supply source metadata for the city plugin without package installation."""
    plugin_config(CITY_PLUGIN_DIR)


def load_documented_module(
    path: Path, name: str, monkeypatch: pytest.MonkeyPatch
) -> ModuleType:
    """Import an assembled example with normal module and decorator semantics."""
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    monkeypatch.setitem(sys.modules, name, module)
    spec.loader.exec_module(module)
    return module


def assert_excerpt_matches(excerpt: object, complete: object) -> None:
    """Check every displayed value against the complete response beside it."""
    if isinstance(excerpt, dict):
        assert isinstance(complete, dict)
        for key, value in excerpt.items():
            assert_excerpt_matches(value, complete[key])
    elif isinstance(excerpt, list):
        assert isinstance(complete, list)
        assert len(excerpt) == len(complete)
        for value, expected in zip(excerpt, complete, strict=True):
            assert_excerpt_matches(value, expected)
    else:
        assert excerpt == complete


def test_mdx_exports_preserve_nested_examples_without_component_markup() -> None:
    body = """import { Steps } from '@astrojs/starlight/components';

<Steps>

1. Read the package metadata:

   <CodeExample path="examples/lyra-plugin/pyproject.toml" lang="toml" />

</Steps>
"""
    markdown = generate_docs.normalize_mdx(body)
    assert "import { Steps }" not in markdown
    assert "<Steps>" not in markdown
    assert "<CodeExample" not in markdown
    assert '   ```toml\n   [project]\n   name = "lyra-smoke-plugin"' in markdown
    assert markdown.rstrip().endswith("```")


def test_navigation_is_complete_unique_and_resolvable() -> None:
    navigation = json.loads((ROOT / "docs" / "navigation.json").read_text())
    authored_slugs = [
        slug
        for group in navigation
        for slug in generate_docs.navigation_slugs(group["items"])
        if slug not in {"reference/generated", "api/lyra"}
    ]

    assert len(authored_slugs) == len(set(authored_slugs))
    assert all(path.is_relative_to(CONTENT_DIR) for path in navigation_pages())
    authored_paths = {
        path
        for path in CONTENT_DIR.rglob("*")
        if path.suffix in {".md", ".mdx"}
        and not path.is_relative_to(generate_docs.GENERATED_DIR)
    }
    assert authored_paths == {
        path
        for path in navigation_pages()
        if not path.is_relative_to(generate_docs.GENERATED_DIR)
    }


def test_link_checker_checks_local_and_cross_page_anchors(tmp_path: Path) -> None:
    (tmp_path / "index.html").write_text(
        '<a href="#intro">Intro</a><h2 id="intro">Intro</h2>'
        '<a href="guide/#valid%20anchor">Guide</a>'
        '<a href="guide/#missing">Missing anchor</a>'
        '<a href="absent/">Missing page</a>'
        '<a href="https://example.com/#outside">External</a>'
    )
    guide = tmp_path / "guide"
    guide.mkdir()
    (guide / "index.html").write_text('<h2 id="valid anchor">Valid</h2>')

    assert broken_links(tmp_path, "/Lyra/latest") == [
        "index.html -> absent/",
        "index.html -> guide/#missing",
    ]


@pytest.mark.parametrize("path_kind", ["relative", "symlink"])
def test_link_checker_accepts_site_path_aliases(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, path_kind: str
) -> None:
    site = tmp_path / "site"
    site.mkdir()
    (site / "index.html").write_text('<a href="missing/">Missing</a>')
    if path_kind == "relative":
        monkeypatch.chdir(tmp_path)
        supplied_site = Path("site")
    else:
        supplied_site = tmp_path / "alias"
        supplied_site.symlink_to(site, target_is_directory=True)

    assert broken_links(supplied_site, "/Lyra/latest") == ["index.html -> missing/"]


def test_llm_exports_link_to_versioned_python_export(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / "navigation.json").write_text("[]")
    monkeypatch.setenv("LYRA_DOCS_BASE", "/Lyra/versions/test/")

    generate_docs.generate_llm_files(tmp_path, tmp_path / "generated", tmp_path)

    for name in ("llms.txt", "llms-full.txt"):
        content = (tmp_path / name).read_text()
        assert "/Lyra/versions/test/api/lyra/llms.txt" in content


def test_portable_markdown_resolves_links_and_preserves_code() -> None:
    body = """[Relative](../target/?q=value#part) and [Local](#part).

[Reference][shared] and ![Image](./image.png).

[shared]: <../reference/> "Reference title"

| Link | Code |
| --- | --- |
| [Nested **label**](../nested_(page)/) | `[Code](../unchanged/)` |

- [List item](../list/)

```markdown
[Code](../unchanged/)
```

```mermaid
flowchart LR
  A[Source] --> B[Target]
```

[External](https://example.org/path) and [Email](mailto:reader@example.org).
"""
    page_url = "https://example.org/Lyra/versions/test/use/page/"
    rendered = generate_docs.portable_markdown(body, page_url)
    assert (
        "(https://example.org/Lyra/versions/test/use/target/?q=value#part)" in rendered
    )
    assert f"({page_url}#part)" in rendered
    assert (
        '(https://example.org/Lyra/versions/test/use/reference/ "Reference title")'
        in rendered
    )
    assert f"![Image]({page_url}image.png)" in rendered
    assert "(<https://example.org/Lyra/versions/test/use/nested_(page)/>)" in rendered
    assert "(https://example.org/Lyra/versions/test/use/list/)" in rendered
    assert "`[Code](../unchanged/)`" in rendered
    assert "```markdown\n[Code](../unchanged/)\n```" in rendered
    assert "```mermaid\nflowchart LR\n  A[Source] --> B[Target]\n```" in rendered
    assert "(https://example.org/path)" in rendered
    assert "(mailto:reader@example.org)" in rendered
    assert "[shared]" not in rendered


def test_llm_export_keeps_each_pages_link_context(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    content_dir = tmp_path / generate_docs.CONTENT
    pages = [content_dir / section / "index.md" for section in ("first", "second")]
    for page in pages:
        page.parent.mkdir(parents=True)
        page.write_text(
            "---\ntitle: Test\ndescription: Test page\n---\n"
            "[Target][shared]\n\n[shared]: ./target/\n"
        )
    (tmp_path / "navigation.json").write_text(
        json.dumps([{"items": ["first/index", "second/index"]}])
    )
    monkeypatch.setenv("LYRA_DOCS_BASE", "/Lyra/versions/test/")
    generate_docs.generate_llm_files(tmp_path, tmp_path / "generated", tmp_path)
    rendered = (tmp_path / "llms-full.txt").read_text()
    for section in ("first", "second"):
        url = f"{generate_docs.SITE}/Lyra/versions/test/{section}/"
        assert f"[Test]({url})" in rendered
        assert f"[Target]({url}target/)" in rendered


def test_generated_plugin_help_includes_each_subcommand(tmp_path: Path) -> None:
    generate_docs.generate_cli_reference(tmp_path)
    rendered = (tmp_path / "cli.md").read_text()
    help_blocks = re.findall(r"```text\n(.*?)\n```", rendered, re.DOTALL)
    parsers = build_plugin_parsers()
    assert all(parser.format_help().rstrip() in help_blocks for parser in parsers)


def test_api_reference_checker_validates_artifacts_and_anchors(tmp_path: Path) -> None:
    api = tmp_path / "api" / "lyra"
    api.mkdir(parents=True)
    for name in ("objects.inv", "llms.txt"):
        (api / name).write_text("artifact")
    (api / "index.html").write_text('<h2 id="lyra.Example">Example</h2>')
    for suffix in (".md", ".md.txt"):
        (tmp_path / f"api/lyra{suffix}").write_text("# lyra")
    symbols = [
        {"page": "api/lyra", "anchor": "", "kind": "module"},
        {"page": "api/lyra", "anchor": "lyra.Example", "kind": "class"},
    ]
    index = api / "symbols.json"
    index.write_text(json.dumps({"symbols": symbols}))
    assert api_reference_failures(tmp_path) == []

    (api / "index.html").write_text("<h2>Missing anchor</h2>")
    assert api_reference_failures(tmp_path) == [
        "Missing API symbol anchor: api/lyra#lyra.Example"
    ]
    (api / "objects.inv").unlink()
    assert "Missing or empty API artifact: api/lyra/objects.inv" in (
        api_reference_failures(tmp_path)
    )
    index.write_text("invalid json")
    assert "Invalid API symbol index" in api_reference_failures(tmp_path)


def test_api_reference_checker_rejects_missing_and_empty_index(tmp_path: Path) -> None:
    assert "Missing or empty API artifact: api/lyra/symbols.json" in (
        api_reference_failures(tmp_path)
    )
    api = tmp_path / "api" / "lyra"
    api.mkdir(parents=True)
    (api / "symbols.json").write_text('{"symbols": []}')
    assert "API symbol index must contain symbols" in api_reference_failures(tmp_path)


def test_generated_http_contract_matches_application(tmp_path: Path) -> None:
    generated = tmp_path / "reference"
    public = tmp_path / "public"
    generate_docs.generate_contracts(generated, public)
    schema = json.loads((public / "openapi.json").read_text())
    app = create_app(load_test_config(tmp_path), credentials=api_credentials())

    def operations(paths: dict) -> set[tuple[str, str]]:
        return {
            (method.upper(), path)
            for path, item in paths.items()
            for method, operation in item.items()
            if isinstance(operation, dict) and "operationId" in operation
        }

    expected = operations(app.openapi()["paths"])
    assert operations(schema["paths"]) == expected
    headings = re.findall(
        r"^### `([A-Z]+) (/[^\n`]+)`$",
        (generated / "http.md").read_text(),
        re.MULTILINE,
    )
    assert set(headings) == expected

    schemes = schema["components"]["securitySchemes"]

    assert set(schemes) == {"AdminBearer", "AgentBearer"}
    assert schema["paths"]["/live"]["get"].get("security", []) == []
    assert schema["paths"]["/jobs"]["post"]["security"] == [{"AgentBearer": []}]
    assert schema["paths"]["/admin/jobs"]["get"]["security"] == [{"AdminBearer": []}]
    assert all(
        operation.get("tags")
        for path_item in schema["paths"].values()
        for operation in path_item.values()
        if isinstance(operation, dict) and "operationId" in operation
    )


def test_every_leaf_config_field_is_documentable() -> None:
    schema = LyraConfig.model_json_schema()
    rows = config_rows(schema, root=schema)
    paths = {row.path for row in rows}

    assert rows
    assert all(row.description for row in rows)
    assert "valkey.url" in paths
    assert {
        "plugins.installed[].distribution",
        "plugins.installed[].enabled",
        "jobs.queue",
    } <= paths


def test_environment_example_covers_generated_environment_reference() -> None:
    example = (ROOT / ".env.example").read_text()

    assert all(variable in example for variable in ENV_FIELDS)


def test_canonical_plugin_example_is_the_only_documented_example() -> None:
    example = ROOT / "examples" / "lyra-plugin"

    metadata = tomllib.loads((example / "pyproject.toml").read_text())
    assert (
        metadata["project"]["entry-points"]["lyra.plugins"]["plugin"]
        == "smoke_plugin.plugin:create_plugin"
    )
    assert (example / "smoke_plugin" / "metrics.py").is_file()
    assert (example / "smoke_plugin" / "plugin.py").is_file()


def test_release_parser_accepts_only_product_tags() -> None:
    assert parse_release("v0.8.0") == Release((0, 8, 0), "v0.8.0")
    for tag in (
        "lyra-app-v0.7.0",
        "lyra-sdk-v9.0.0",
        "lyra-v1.0.0",
        "v1.0",
        "v1.0.0-rc1",
        "v01.0.0",
    ):
        assert parse_release(tag) is None


def test_version_links_are_idempotent(tmp_path: Path) -> None:
    release = Release((0, 8, 0), "v0.8.0")
    page = tmp_path / "index.html"
    page.write_text("<html><body>Docs</body></html>")
    for _ in range(2):
        inject_selector(tmp_path, release, "/Lyra/latest", unreleased=True)
    rendered = page.read_text()
    assert rendered.count('class="lyra-version-selector"') == 1
    assert 'href="/Lyra/latest/" aria-current="page"' in rendered
    assert 'href="/Lyra/versions/0.8.0/"' in rendered
    assert "<script>" not in rendered


@pytest.mark.parametrize("development", [False, True])
def test_version_dropdown_identifies_current_target(*, development: bool) -> None:
    release = Release((0, 26, 0), "v0.26.0")
    base = "/Lyra/latest" if development else release.base
    rendered = versioned_site.selector_markup(release, base, unreleased=development)
    assert "<details><summary>" in rendered
    assert "</summary>" in rendered
    assert f'href="{base}/" aria-current="page"' in rendered
    assert rendered.count(' aria-current="page"') == 1
    assert "position:fixed" in rendered
    assert "bottom:1rem" in rendered


@pytest.mark.parametrize(
    "relative",
    ["use/mcp.md", "reference/mcp-payloads.md"],
)
def test_mcp_workflow_examples_match_serialization_schemas(relative: str) -> None:
    page = (CONTENT_DIR / relative).read_text()
    examples = []
    for match in re.finditer(
        r"```json[^\n]*\n(?P<inline>.*?)\n```"
        r"|\]\(\.\./\.\./(?P<download>examples/[^)]+\.json)\)",
        page,
        re.DOTALL,
    ):
        if match["inline"] is not None:
            examples.append(json.loads(match["inline"]))
        else:
            path = (generate_docs.PUBLIC_DIR / match["download"]).resolve()
            assert path.is_relative_to(generate_docs.PUBLIC_DIR.resolve())
            examples.append(json.loads(path.read_text()))
    assert examples
    tools = advertised_tools()
    for index, payload in enumerate(examples):
        if "mcpServers" in payload:
            validate(
                payload,
                {
                    "type": "object",
                    "required": ["mcpServers"],
                    "properties": {
                        "mcpServers": {
                            "type": "object",
                            "minProperties": 1,
                            "additionalProperties": {
                                "type": "object",
                                "required": ["url", "headers"],
                                "properties": {
                                    "url": {"type": "string", "pattern": r"/mcp/$"},
                                    "headers": {
                                        "type": "object",
                                        "required": ["Authorization"],
                                        "properties": {
                                            "Authorization": {
                                                "type": "string",
                                                "pattern": r"^Bearer ",
                                            }
                                        },
                                    },
                                },
                            },
                        }
                    },
                },
            )
            continue
        if set(payload) in ({"outputs"}, {"provenance"}):
            assert_excerpt_matches(payload, examples[index + 1]["result"])
            continue
        if "metric" in payload and "inputs" in payload:
            validate(payload, tools["lyra_run_metric"].inputSchema)
            continue
        if validate_retrieval_example(payload, tools):
            continue
        if set(payload) == {"job_id", "output_name"}:
            validate(payload, tools["lyra_download_table"].inputSchema)
            continue
        if "status" not in payload and "error" in payload:
            validate(
                payload["error"],
                {
                    "type": "object",
                    "properties": {
                        "code": {"type": "string"},
                        "message": {"type": "string"},
                    },
                    "required": ["code", "message"],
                },
            )
            continue
        name = (
            "lyra_run_metric"
            if "status" not in payload and "next_tool" in payload
            else "lyra_download_result"
            if "format" in payload
            else "lyra_get_job_result"
        )
        validate(payload, tools[name].outputSchema)
        _validate_mcp_output_model(name, payload)


def _validate_mcp_output_model(name: str, payload: dict) -> None:
    models = {
        "lyra_run_metric": RunMetricOutput,
        "lyra_download_result": DownloadResultOutput,
        "lyra_get_job_result": InspectionOutput,
    }
    models[name].model_validate(payload)


def test_static_mcp_examples_pass_strict_pydantic_validation() -> None:
    example_dir = generate_docs.PUBLIC_DIR / "examples" / "mcp"
    files = sorted(example_dir.glob("*.json"))
    assert [path.name for path in files] == [
        "compact-provenance.json",
        "multiple-outputs.json",
        "table-result.json",
    ]
    for path in files:
        parsed = InspectionOutput.model_validate_json(path.read_text(encoding="utf-8"))
        assert isinstance(parsed.result, TerminalResultOutput)
        assert "truncation" in json.loads(path.read_text(encoding="utf-8"))["result"]
        if parsed.result.provenance is not None:
            assert "provenance.accepted.plan details" in (
                parsed.result.truncation.omitted_sections
            )


def validate_retrieval_example(payload: dict, tools: dict[str, Tool]) -> bool:
    if set(payload) == {"name", "arguments"}:
        validate(payload["arguments"], tools[payload["name"]].inputSchema)
    elif "kind" in payload.get("result", {}):
        result = payload["result"]
        name = (
            "lyra_describe_result"
            if "description" in result or "description" in result.get("omitted", [])
            else "lyra_inspect_report"
        )
        validate(payload, tools[name].outputSchema)
    elif "download_url" in payload:
        name = (
            "lyra_download_location_input"
            if "input_name" in payload
            else "lyra_download_table"
        )
        validate(payload, tools[name].outputSchema)
    else:
        return False
    return True


def test_generated_field_tables_preserve_union_variants_and_constraints() -> None:
    schema = {
        "$defs": {
            "Active": {
                "type": "object",
                "properties": {
                    "status": {"type": "string", "const": "running"},
                    "note": {
                        "anyOf": [{"type": "string"}, {"type": "null"}],
                        "default": None,
                        "description": "One | two\nlines",
                    },
                    "limit": {"type": "integer", "minimum": 1, "default": 5},
                },
                "required": ["status"],
            },
            "Terminal": {
                "type": "object",
                "properties": {
                    "outputs": {"type": "array", "items": {"type": "string"}}
                },
                "required": ["outputs"],
            },
        },
        "anyOf": [{"$ref": "#/$defs/Active"}, {"$ref": "#/$defs/Terminal"}],
    }
    rendered = "\n".join(schema_fields(schema, root=schema))

    assert "Variant: `Active`" in rendered
    assert "Variant: `Terminal`" in rendered
    assert '| `status` | `string` | yes | `—` | const="running" |' in rendered
    assert r"| `note` | `string \| null` | no | `null` | One \| two lines |" in rendered
    assert "| `limit` | `integer` | no | `5` | minimum=1 |" in rendered
    assert "| `outputs` | `array of string` | yes |" in rendered

    wrapped = {
        "$defs": schema["$defs"],
        "type": "object",
        "properties": {"result": {"anyOf": schema["anyOf"]}},
        "required": ["result"],
    }
    wrapped_rendered = "\n".join(schema_fields(wrapped, root=wrapped))
    assert "Wrapped inside `result`:" in wrapped_rendered
    assert "Variant: `Active`" in wrapped_rendered
    assert "Variant: `Terminal`" in wrapped_rendered


@pytest.mark.usefixtures("require_duckdb_spatial")
def test_published_local_tutorial_runs_without_services(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    source = published_python("start/local.mdx", "try_local.py")
    path = tmp_path / "try_local.py"
    path.write_text(source)
    spec = importlib.util.spec_from_file_location("try_local", path)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    monkeypatch.setitem(sys.modules, "try_local", module)
    spec.loader.exec_module(module)

    assert list(module.tables) == ["maintenance"]
    assert module.tables["maintenance"].location_id.tolist() == ["street-1"]
    assert module.tables["maintenance"].maintenance_length_m.tolist() == [100.0]
    assert capsys.readouterr().out.strip()


def test_published_plugin_test_runs_without_services(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.syspath_prepend(str(SMOKE_PLUGIN_DIR))
    source = published_python("plugins/testing.md", "test_plugin.py")
    path = tmp_path / "plugin_test.py"
    path.write_text(source)
    spec = importlib.util.spec_from_file_location("plugin_test", path)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    monkeypatch.setitem(sys.modules, "plugin_test", module)
    spec.loader.exec_module(module)

    module.test_table_metric(module.streets.__wrapped__())


def test_published_graph_examples_run_without_services(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.syspath_prepend(str(SMOKE_PLUGIN_DIR))
    source = published_python("plugins/testing.md", "test_graph.py")
    path = tmp_path / "documented_graph_test.py"
    path.write_text(source)
    spec = importlib.util.spec_from_file_location("documented_graph_test", path)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    monkeypatch.setitem(sys.modules, "documented_graph_test", module)
    spec.loader.exec_module(module)

    module.test_city_graph(tmp_path / "success")
    module.test_city_source_failure(tmp_path / "failure")


@pytest.mark.usefixtures("require_duckdb_spatial")
def test_published_dependency_example_runs_with_a_fake_source(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.syspath_prepend(str(SMOKE_PLUGIN_DIR))
    path = tmp_path / "maintenance_graph.py"
    path.write_text(published_python("plugins/dependencies.md", "maintenance_graph.py"))
    spec = importlib.util.spec_from_file_location("population_graph", path)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    monkeypatch.setitem(sys.modules, "population_graph", module)
    spec.loader.exec_module(module)

    assert module.tables["maintenance"].location_id.tolist() == ["street-1"]
    assert module.tables["maintenance"].maintenance_length_m.tolist() == [100.0]


def test_published_requests_validate_against_example_manifest() -> None:
    manifest = create_plugin().manifest(
        plugin=PluginInfo(name="city", version="1"),
        factory="city_example:create_plugin",
    )
    schemas = {metric.name: metric.request_schema for metric in manifest.nodes}
    requests = []
    for relative in ("plugins/authoring.md", "use/rest-api.md"):
        content = (CONTENT_DIR / relative).read_text()
        for block in re.findall(r"```json[^\n]*\n(.*?)\n```", content, re.DOTALL):
            payload = json.loads(block)
            if "metric" in payload and "inputs" in payload:
                validate(
                    {
                        **payload["inputs"],
                        **(
                            {"parameters": payload["parameters"]}
                            if "parameters" in payload
                            else {}
                        ),
                    },
                    schemas[payload["metric"]],
                )
                requests.append(payload)
    assert requests


@pytest.mark.usefixtures("installed_city_plugin", "require_duckdb_spatial")
def test_server_quickstart_request_runs_with_deployment_plugins() -> None:
    manifest = create_plugin().manifest(
        plugin=PluginInfo(name="city", version="1"),
        factory="city_example:create_plugin",
    )
    schemas = {node.name: node.request_schema for node in manifest.nodes}
    content = (CONTENT_DIR / "quickstart.mdx").read_text()
    bodies = re.findall(r"-d '(.*?)'", content, re.DOTALL)
    assert bodies
    config = LyraConfig.model_validate(
        tomllib.loads((ROOT / "examples/lyra-deployment/lyra.toml").read_text())
    )
    runner = LocalRunner(
        plugins=[
            item.distribution for item in config.plugins.installed if item.enabled
        ],
        resource_config={
            "city_streets": ResourceConfig(config={"path": streets_path()}),
            "city_blocks": ResourceConfig(config={"path": blocks_path()}),
        },
    )
    for body in bodies:
        request = json.loads(body)
        validate(
            {
                **request["inputs"],
                **(
                    {"parameters": request["parameters"]}
                    if "parameters" in request
                    else {}
                ),
            },
            schemas[request["metric"]],
        )
        tables = runner.run(
            request["metric"],
            inputs=request["inputs"],
            parameters=request.get("parameters"),
        ).tables
        assert tables["maintenance"].location_id.tolist() == ["street-1"]
        assert tables["maintenance"].maintenance_length_m.tolist() == [100.0]


@pytest.mark.usefixtures("installed_city_plugin", "require_duckdb_spatial")
def test_installed_plugin_guide_runs_without_services(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    source = published_python("use/local-execution.md", "run_installed.py")
    path = tmp_path / "run_installed.py"
    path.write_text(source)
    spec = importlib.util.spec_from_file_location("run_installed", path)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    monkeypatch.setitem(sys.modules, "run_installed", module)
    spec.loader.exec_module(module)
    assert module.tables["maintenance"].location_id.tolist() == ["street-1"]
    assert module.tables["maintenance"].maintenance_length_m.tolist() == [100.0]
    assert module.result.report.job_id == module.result.metadata.job_id
    assert module.result.report.request.parameters == {"condition_threshold": 50}
    routed = module.runner.run(
        "city_street_maintenance",
        inputs={"streets": {"provider": "city_blocks", "ids": ["block-1", "block-2"]}},
    ).tables["maintenance"]
    assert routed.location_id.tolist() == ["street-1", "street-2", "street-3"]
    assert routed.maintenance_length_m.tolist() == [100.0, 0.0, 300.0]


@pytest.mark.usefixtures("installed_city_plugin", "database", "require_duckdb_spatial")
def test_retained_result_example_reopens_detached_values(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    # The SQL boundary uses the shared in-process fake. Only file existence is
    # needed for the read-only facade; this does not create a database connection.
    store_path = tmp_path / ".lyra/results.sqlite3"
    store_path.parent.mkdir()
    store_path.touch()
    path = tmp_path / "reopen_result.py"
    path.write_text(published_python("use/results.md", "reopen_result.py"))
    module = load_documented_module(path, "reopen_result", monkeypatch)

    assert module.store_path == store_path
    assert module.job_id != module.second.metadata.job_id
    assert module.report == module.first.report == module.restored.report
    assert module.report is not module.restored.report
    assert module.restored.metadata.job_id == module.job_id
    assert module.maintenance.location_id.tolist() == ["street-1"]
    assert module.maintenance.maintenance_length_m.tolist() == [100.0]
    pd.testing.assert_frame_equal(
        module.maintenance, module.restored.tables["maintenance"]
    )
    with pytest.raises(RuntimeError, match="closed"):
        module.store.read_result(module.job_id)
    module.restored.metadata.parameters.clear()
    module.restored.report.request.parameters.clear()
    module.report.request.inputs["streets"].ids.append("caller-edit")
    module.restored.tables["maintenance"]["maintenance_length_m"] = 999.0
    with ResultStore.open(store_path) as reader:
        again = reader.read_result(module.job_id)
        retained_report = reader.read_report(module.job_id)
    assert again.metadata.parameters == module.first.metadata.parameters
    assert again.report == retained_report == module.first.report
    pd.testing.assert_frame_equal(module.maintenance, again.tables["maintenance"])


@pytest.mark.usefixtures("require_duckdb_spatial")
def test_plugin_packaging_python_excerpts_are_executable(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "inspect_plugin.py"
    path.write_text(published_python("plugins/packaging.md", "inspect_plugin.py"))
    spec = importlib.util.spec_from_file_location("inspect_plugin", path)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    monkeypatch.setitem(sys.modules, "inspect_plugin", module)
    spec.loader.exec_module(module)
    runner = LocalRunner.from_definitions(
        {"example": module.create_plugin()},
        resource_config={
            "city_streets": ResourceConfig(config={"path": streets_path()}),
            "city_blocks": ResourceConfig(config={"path": blocks_path()}),
        },
    )
    tables = runner.run(
        "city_street_maintenance",
        inputs={
            "streets": {
                "provider": "city_streets",
                "ids": ["street-1"],
            }
        },
        parameters={"condition_threshold": 50},
    ).tables
    assert tables["maintenance"].location_id.tolist() == ["street-1"]
    assert tables["maintenance"].maintenance_length_m.tolist() == [100.0]


@pytest.mark.usefixtures("require_duckdb_spatial")
@pytest.mark.parametrize("chapter", range(1, 9))
def test_published_city_tutorial_builds_progressively(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    chapter: int,
) -> None:
    """Build each chapter's workspace and run its scripts and cumulative tests."""
    with city_tutorial_project(tmp_path, monkeypatch, chapter) as (sources, workspace):
        verify_city_tutorial_workspace(tmp_path, workspace, capsys, chapter, sources)


def verify_city_tutorial_workspace(
    project: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    chapter: int,
    sources: dict[str, str],
) -> None:
    """Verify the current executable example and every test authored so far."""
    expected_runs = (
        ("lengths", "length_m", [100.0, 200.0, 300.0]),
        ("lengths", "length_m", [300.0, 100.0]),
        ("maintenance", "maintenance_length_m", [0.0, 100.0]),
        ("maintenance", "maintenance_length_m", [300.0, 100.0]),
        ("maintenance", "maintenance_length_m", [100.0, 0.0, 300.0]),
        ("summary", "maintenance_length_m", [100.0, 300.0, 0.0]),
        ("summary", "maintenance_length_m", [100.0, 300.0, 0.0]),
        ("summary", "maintenance_length_m", [100.0, 300.0, 0.0]),
    )
    output, column, expected = expected_runs[chapter - 1]
    monkeypatch.chdir(project)
    capsys.readouterr()
    runner_module = load_documented_module(
        project / "run_tutorial.py", "run_tutorial", monkeypatch
    )
    # Importing run_tutorial.py must not execute runs or create a local store.
    assert not capsys.readouterr().out
    assert not (project / ".lyra").exists()

    result = runner_module.main()
    assert capsys.readouterr().out.strip()
    frame = result.tables[output]
    assert frame[column].tolist() == expected
    assert frame.index.tolist() == list(range(len(expected)))
    identity = "street_id" if chapter == 1 else "location_id"
    assert frame[identity].is_unique
    if chapter == 7:
        outcomes = {node.node_id: node.outcome for node in result.report.nodes}
        assert outcomes["city_block_maintenance"] == "mixed"
        assert outcomes["city_streets_for_blocks"] == "mixed"
        assert outcomes["city_street_maintenance"] == "skipped"

    for filename in sources:
        if filename.startswith("tests/test_"):
            module = load_documented_module(
                project / filename, f"authored_{Path(filename).stem}", monkeypatch
            )
            for test_name, test in vars(module).items():
                if test_name.startswith("test_") and callable(test):
                    if "tmp_path" in signature(test).parameters:
                        test_dir = project / test_name
                        test_dir.mkdir(parents=True, exist_ok=True)
                        test(tmp_path=test_dir)
                    else:
                        test()

    if chapter == 8:
        verify_city_tutorial_manifest(project, capsys)


def verify_city_tutorial_manifest(
    project: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Exercise the handoff commands against the authored source factory."""
    create_plugin = import_module("city_example").create_plugin
    assert create_plugin.__module__ == "city_example.tutorial"
    manifest = json.loads(render_manifest(project))
    assert {
        node["name"]
        for node in manifest["nodes"]
        if node["kind"] == "metric" and not node["private"]
    } == {"city_street_lengths", "city_street_maintenance", "city_block_maintenance"}
    selector = next(
        node for node in manifest["nodes"] if node["name"] == "city_streets_for_blocks"
    )
    assert selector["canonical"] is True
    assert selector["has_target_selector"] is True
    assert selector["granularity"] == "per_location"
    capsys.readouterr()
    assert (
        plugin_main(
            [
                "describe",
                "city_street_maintenance",
                "--project",
                str(project),
                "--json",
            ]
        )
        == 0
    )
    description = json.loads(capsys.readouterr().out)
    assert (
        description["nodes"][0]["handler"] == "city_example.tutorial.street_maintenance"
    )
    diagram = project / "graph.mmd"
    assert (
        plugin_main(
            [
                "diagram",
                "--project",
                str(project),
                "--detailed",
                "--output",
                str(diagram),
            ]
        )
        == 0
    )
    assert diagram.is_file()


@pytest.mark.parametrize("same_commit", [True, False])
@pytest.mark.parametrize("prebuilt", [True, False])
def test_two_target_assembly(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    *,
    same_commit: bool,
    prebuilt: bool,
) -> None:
    calls = []

    def build(ref: str, base: str, destination: Path, worktrees: Path) -> None:
        assert worktrees.is_dir()
        calls.append((ref, base))
        destination.mkdir()
        (destination / "index.html").write_text("<html><body>Docs</body></html>")

    monkeypatch.setattr(versioned_site, "build_ref", build)
    latest_sha = "a" * 40
    release_sha = latest_sha if same_commit else "b" * 40
    latest = None
    if prebuilt:
        latest = tmp_path / "validated"
        latest.mkdir()
        (latest / "index.html").write_text("<html><body>Validated</body></html>")
        (latest / "source-sha.txt").write_text(latest_sha)
        (latest / "source-base.txt").write_text("/Lyra/latest")
    output = tmp_path / "site"
    (output / "versions" / "old").mkdir(parents=True)
    versioned_site.assemble(output, latest_sha, "v0.8.0", release_sha, latest)
    assert calls == ([] if prebuilt else [(latest_sha, "/Lyra/latest")]) + [
        (release_sha, "/Lyra/versions/0.8.0")
    ]
    assert [p.name for p in (output / "versions").iterdir()] == ["0.8.0"]
    assert not (output / "versions.json").exists()
    assert "url=/Lyra/versions/0.8.0/" in (output / "index.html").read_text()
    assert not broken_links(output, "/Lyra")
    if latest:
        assert "lyra-version-selector" not in (latest / "index.html").read_text()


def test_latest_only_assembly(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    latest_sha = "a" * 40

    def build(ref: str, base: str, destination: Path, _worktrees: Path) -> None:
        assert (ref, base) == (latest_sha, "/Lyra/latest")
        destination.mkdir()
        (destination / "index.html").write_text("<html><body>Latest</body></html>")

    monkeypatch.setattr(versioned_site, "build_ref", build)
    site = tmp_path / "site"
    versioned_site.assemble(site, latest_sha)
    assert not (site / "versions").exists()
    assert "url=/Lyra/latest/" in (site / "index.html").read_text()
    assert not broken_links(site, "/Lyra")


@pytest.mark.parametrize("failure", ["identity", "build", "links", "tag", "sha"])
def test_assembly_failure_preserves_output(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, failure: str
) -> None:
    output = tmp_path / "site"
    output.mkdir()
    (output / "index.html").write_text("existing")
    latest = tmp_path / "latest"
    latest.mkdir()
    (latest / "index.html").write_text(
        '<html><body><a href="missing">bad</a></body></html>'
        if failure == "links"
        else "<html><body>Docs</body></html>"
    )
    (latest / "source-sha.txt").write_text(
        "wrong" if failure == "identity" else "a" * 40
    )
    (latest / "source-base.txt").write_text("/Lyra/latest")

    def build(_ref: str, _base: str, destination: Path, _worktrees: Path) -> None:
        if failure == "build":
            message = "build failed"
            raise RuntimeError(message)
        destination.mkdir()
        (destination / "index.html").write_text("<html><body>Docs</body></html>")

    monkeypatch.setattr(versioned_site, "build_ref", build)
    with pytest.raises((versioned_site.VersionedSiteError, RuntimeError)):
        versioned_site.assemble(
            output,
            "bad" if failure == "sha" else "a" * 40,
            "other" if failure == "tag" else "v0.8.0",
            "b" * 40,
            latest,
        )
    assert (output / "index.html").read_text() == "existing"


def test_config_defaults_match_actual_models() -> None:

    schema = LyraConfig.model_json_schema()
    rows = {row.path: row for row in config_rows(schema, root=schema)}
    assert rows["plugins.installed"].default == "[]"
    assert rows["api.forwarded_allow_ips"].default == '["127.0.0.1"]'
    assert json.loads(rows["worker.concurrency"].default) == WorkerConfig().concurrency


def test_release_build_cleans_worktree_after_failure(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    commands = []

    def run(*command: str, **_kwargs: object) -> None:
        commands.append(command)
        if command[:2] == ("npm", "ci"):
            message = "installation failed"
            raise RuntimeError(message)

    monkeypatch.setattr(versioned_site, "run", run)
    with pytest.raises(RuntimeError, match="installation failed"):
        versioned_site.build_ref(
            "a" * 40, "/Lyra/latest", tmp_path / "output", tmp_path
        )
    assert commands[-1] == (
        "git",
        "worktree",
        "remove",
        "--force",
        str(tmp_path / ("a" * 40)),
    )


@pytest.mark.parametrize("invalid_id", [None, "unknown", "block-1"])
def test_published_location_graph(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, invalid_id: str | None
) -> None:
    """Exercise published bindings and provider failures without service access."""
    source = published_python("plugins/location-providers.md", "location_example.py")
    path = tmp_path / "location_example.py"
    path.write_text(source)
    spec = importlib.util.spec_from_file_location("location_example", path)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    monkeypatch.setitem(sys.modules, "location_example", module)
    spec.loader.exec_module(module)
    events = []

    class FakeStreets(module.Streets):
        @override
        def setup(self) -> None:
            events.append("setup")

        @override
        def resolve(self, ids: list[str]) -> gpd.GeoDataFrame:
            events.append(("street", ids.copy()))
            return super().resolve(ids)

        @override
        def close(self) -> None:
            events.append("close")

    runner = LocalRunner.from_definitions(
        {"metrics": module.plugin, "geography": module.provider},
        resource_overrides={"streets": FakeStreets},
        result_store_path=tmp_path / "streets.sqlite3",
    )
    request = deepcopy(module.request)
    if invalid_id is not None:
        request["streets"]["ids"].append(invalid_id)
        with pytest.raises(GraphExecutionError) as error:
            runner.run(
                "block_length_totals",
                inputs={k: v for k, v in request.items() if k != "parameters"},
                parameters=request.get("parameters"),
            )
        assert error.value.node == "block_length_totals"
        cause = error.value.__cause__
        assert isinstance(cause, LocationProviderContractError)
        assert cause.input_name == "streets"
        assert cause.ids == (invalid_id,)
    else:
        request["streets"]["ids"].append("street-1")
        result = runner.run(
            "block_length_totals",
            inputs={k: v for k, v in request.items() if k != "parameters"},
            parameters=request.get("parameters"),
        ).tables
        assert result["block_totals"].to_dict("records") == [
            {"block_id": "block-1", "length_m": 300.0}
        ]
        assert events[1:-1] == [("street", ["street-1", "street-2"])]
    assert events[0] == "setup"
    assert events[-1] == "close"


def test_published_derived_location_graph(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Execute the operation tutorial with in-memory provider fixtures."""
    monkeypatch.syspath_prepend(str(ROOT / "examples/location-plugin"))
    source = published_python("plugins/location-operations.md", "derived_example.py")
    path = tmp_path / "derived_example.py"
    path.write_text(source)
    spec = importlib.util.spec_from_file_location("derived_example", path)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    monkeypatch.setitem(sys.modules, "derived_example", module)
    spec.loader.exec_module(module)
    empty = module.runner.run(
        "block_score",
        inputs={
            "blocks": {
                "provider": "city_blocks",
                "ids": ["b-empty"],
            }
        },
    ).tables
    assert empty["block_scores"].to_dict("records") == [{"id": "b-empty", "score": 0.0}]


def test_resource_guide_execution_and_inherited_dependency(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    source = published_python("plugins/resources.md", "resource_example.py")
    path = tmp_path / "resource_example.py"
    path.write_text(source)
    monkeypatch.chdir(tmp_path)
    example = load_documented_module(path, "resource_example", monkeypatch)
    # Importing the resource module must not write sample fixtures on disk.
    assert not (tmp_path / "example-data").exists()
    data_dir = example.write_sample_data(tmp_path / "example-data")
    config = {"shared_files": ResourceConfig(config={"directory": str(data_dir)})}
    runner = LocalRunner.from_definitions(
        {"example": example.plugin}, resource_config=config
    )
    result = runner.run("observations").tables
    assert result["observations"].value.tolist() == [20.0, 80.0, 40.0]
    scope = ResourceScope(
        {
            "shared_files": example.DataFrameIO,
            "regional": example.RegionalObservationAccess,
        },
        config,
    )
    with scope.activate():
        regional = scope.get("regional")
        assert isinstance(regional, example.RegionalObservationAccess)
        assert regional.files is scope.get("shared_files")
        assert regional.observations().value.tolist() == [20.0, 80.0, 40.0]
