"""Generate all source-derived Lyra documentation and machine contracts."""

from __future__ import annotations

import inspect
import json
import os
import re
import shutil
from dataclasses import dataclass
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import TYPE_CHECKING, Any, get_args, get_origin
from urllib.parse import urljoin

import yaml
from fastapi import FastAPI
from filelock import FileLock
from marko import Markdown
from marko.block import LinkRefDef
from marko.inline import Image, Link
from marko.md_renderer import MarkdownRenderer
from pydantic import BaseModel, TypeAdapter

from lyra.api.admin_cli import build_parsers as build_admin_parsers
from lyra.contracts.config import LyraConfig
from lyra.sdk.plugin_cli import build_parsers as build_plugin_parsers
from lyra.server.main import build_parser as build_server_parser
from lyra.server.mcp.server import SERVER_INSTRUCTIONS
from lyra.server.routes.registration import register_http_routes
from lyra.server.worker_launcher import build_parser as build_worker_parser
from lyra.version import APP_VERSION

from .mcp_tools import advertised_tools

if TYPE_CHECKING:
    import argparse

    from marko.element import Element
    from mcp.types import Tool

ROOT = Path(__file__).resolve().parents[2]
DOCS_DIR = ROOT / "docs"
CONTENT = Path("src/content/docs")
GENERATED = Path("reference/generated")
PUBLIC_FILES = (
    "openapi.json",
    "config.schema.json",
    "mcp-tools.json",
    "llms.txt",
    "llms-full.txt",
)
CONTENT_DIR = DOCS_DIR / CONTENT
GENERATED_DIR = CONTENT_DIR / GENERATED
PUBLIC_DIR = DOCS_DIR / "public"
SITE = "https://rodolfofigueroa.github.io"
DEFAULT_BASE = "/Lyra/latest"
PYTHON_API_SLUG = "api/lyra"

ENV_FIELDS = {
    "LYRA_ADMIN_API_KEY": ("API", "Administrator Bearer key"),
    "LYRA_AGENT_API_KEY": ("API", "Agent Bearer key, required even with MCP disabled"),
}


class DocumentationGenerationError(ValueError):
    """Raised when documentation inputs violate the generation contract."""


@dataclass(frozen=True)
class ConfigRow:
    """Describe one leaf configuration field for the generated reference table."""

    path: str
    type_name: str
    required: bool
    default: str
    constraints: str
    description: str


def checked_path(root: Path, relative: Path) -> Path:
    """Return a path below root, rejecting traversal and symlink components.

    Raises:
        DocumentationGenerationError: If the path crosses the ownership boundary.
    """
    if relative.is_absolute() or ".." in relative.parts or root.is_symlink():
        message = f"Unsafe documentation path: {root} / {relative}"
        raise DocumentationGenerationError(message)
    path = root
    for part in relative.parts:
        path /= part
        if path.is_symlink():
            message = f"Symlink in documentation path: {path}"
            raise DocumentationGenerationError(message)
    return path


def main(docs_dir: Path = DOCS_DIR) -> None:
    """Stage a complete generation before replacing any published output."""
    lock = checked_path(docs_dir, Path(".generate-docs.lock"))
    with (
        FileLock(lock),
        TemporaryDirectory(dir=docs_dir, prefix=".generate-docs-") as temp,
    ):
        stage = Path(temp)
        generated = checked_path(stage, CONTENT / GENERATED)
        public = stage / "public"
        generate_contracts(generated, public)
        generate_llm_files(docs_dir, generated, public)
        publish_outputs(stage, docs_dir)


def publish_outputs(stage: Path, docs_dir: Path) -> None:
    """Publish the validated tree and named files. Rerun after an I/O error.

    Raises:
        DocumentationGenerationError: If a public output is missing or unexpected,
            or a staged or live output has an unsafe type.
    """
    public = checked_path(stage, Path("public"))
    if {path.name for path in public.iterdir()} != set(PUBLIC_FILES):
        message = "Staged public files differ from the documentation output inventory"
        raise DocumentationGenerationError(message)

    reference = CONTENT / GENERATED
    outputs = [reference, *(Path("public") / name for name in PUBLIC_FILES)]
    for relative in outputs:
        source = checked_path(stage, relative)
        target = checked_path(docs_dir, relative)
        expected_type = Path.is_dir if relative == reference else Path.is_file
        if not expected_type(source) or (target.exists() and not expected_type(target)):
            message = f"Unexpected documentation output type: {relative}"
            raise DocumentationGenerationError(message)

    staged_reference = stage / reference
    for entry in staged_reference.rglob("*"):
        if entry.is_symlink():
            message = f"Symlink in staged documentation: {entry}"
            raise DocumentationGenerationError(message)

    live_reference = docs_dir / reference
    live_reference.parent.mkdir(parents=True, exist_ok=True)
    if live_reference.exists():
        shutil.rmtree(live_reference)
    staged_reference.replace(live_reference)

    live_public = docs_dir / "public"
    live_public.mkdir(exist_ok=True)
    for name in PUBLIC_FILES:
        (public / name).replace(live_public / name)


def generate_contracts(generated: Path, public: Path) -> None:
    """Render the reference pages and their machine-readable contracts together."""
    openapi = generate_http_reference(generated)
    config_schema = generate_config_reference(generated)
    generate_cli_reference(generated)
    tools = list(advertised_tools().values())
    generate_mcp_reference(generated, tools)
    write_json(public / "openapi.json", openapi)
    write_json(public / "config.schema.json", config_schema)
    write_json(
        public / "mcp-tools.json",
        {
            "instructions": SERVER_INSTRUCTIONS,
            "tools": [
                tool.model_dump(mode="json", exclude_none=True) for tool in tools
            ],
        },
    )


def write_text(path: Path, content: str) -> None:
    """Write UTF-8 text after normalizing it to one trailing newline."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(f"{content.rstrip()}\n", encoding="utf-8")


def write_json(path: Path, content: object) -> None:
    """Serialize an object as deterministic, indented JSON."""
    write_text(path, json.dumps(content, indent=2, sort_keys=True))


def frontmatter(title: str, description: str) -> str:
    """Build the required frontmatter for a generated documentation page.

    Returns:
        YAML metadata declaring the title, description, content type, and label.
    """
    return (
        f"---\ntitle: {title}\ndescription: {description}\n"
        f"contentType: Reference\n"
        f"sidebar: {{ label: {json.dumps(title)} }}\n---\n"
    )


def create_openapi_app() -> FastAPI:
    """Create a schema-only FastAPI application containing every public router.

    Returns:
        An application suitable for generating the complete OpenAPI document.
    """
    app = FastAPI(title="Lyra API", version=APP_VERSION)
    register_http_routes(app)
    return app


def _http_response_table(responses: dict[str, Any]) -> list[str]:
    """Render an OpenAPI responses map as a Markdown table.

    Returns:
        Markdown lines for the responses heading and table.
    """
    lines = [
        "#### Responses",
        "",
        "| Status | Meaning | Content type | Schema |",
        "| --- | --- | --- | --- |",
    ]
    for code, response in sorted(
        responses.items(),
        key=lambda item: (not item[0].isdigit(), item[0]),
    ):
        meaning = markdown_cell(response.get("description", ""))
        content = response.get("content", {})
        if not content:
            lines.append(f"| {code} | {meaning} | — | — |")
            continue
        for media_type, details in content.items():
            response_schema = details.get("schema")
            schema_cell = (
                f"`{markdown_code_cell(schema_type(response_schema))}`"
                if response_schema
                else "—"
            )
            lines.append(
                f"| {code} | {meaning} | `{markdown_code_cell(media_type)}` "
                f"| {schema_cell} |"
            )
    return [*lines, ""]


def generate_http_reference(generated: Path) -> dict[str, Any]:
    """Generate HTTP operation details and the complete OpenAPI schema.

    Returns:
        The generated OpenAPI schema written alongside the Markdown reference.
    """
    schema = create_openapi_app().openapi()
    lines = [
        frontmatter(
            "HTTP API reference",
            "Generated routes, authentication boundaries, and OpenAPI operations.",
        ),
        (
            "Use this reference to look up a route, its inputs, "
            "and its authentication. "
            "For a first request, follow [the server tutorial](../../../quickstart/). "
            "Download [the complete OpenAPI contract](../../../openapi.json) "
            "for nested request and response schemas."
        ),
        "",
    ]
    groups: dict[str, list[tuple[str, str, dict[str, Any]]]] = {}
    for path, path_item in sorted(schema["paths"].items()):
        for method in (
            "get",
            "post",
            "put",
            "patch",
            "delete",
            "head",
            "options",
            "trace",
        ):
            operation = path_item.get(method)
            if operation is None:
                continue
            group = next(iter(operation.get("tags", [])), "Other routes")
            groups.setdefault(group, []).append((path, method, operation))
    for group, operations in groups.items():
        lines.extend([f"## {group}", ""])
        for path, method, operation in operations:
            lines.extend([f"### `{method.upper()} {path}`", ""])
            summary = " ".join(
                operation.get("description", "").split("\n\n", 1)[0].split()
            )
            lines.extend(
                [summary or operation.get("summary", operation["operationId"]), ""]
            )
            security = operation.get("security", [])
            schemes = sorted(item for entry in security for item in entry)
            credentials = {
                "AgentBearer": "Agent Bearer key (`LYRA_AGENT_API_KEY`)",
                "AdminBearer": "Administrator Bearer key (`LYRA_ADMIN_API_KEY`)",
            }
            authentication = ", ".join(credentials.get(name, name) for name in schemes)
            authentication = authentication or "Public; no key required"
            lines.extend(
                [
                    f"**Authentication**: {authentication}.",
                    "",
                ]
            )
            parameters = operation.get("parameters", [])
            if parameters:
                fields = {
                    "properties": {
                        item["name"]: {
                            **item.get("schema", {}),
                            "description": (
                                f"{item['in']} parameter. {item.get('description', '')}"
                            ).strip(),
                        }
                        for item in parameters
                    },
                    "required": [
                        item["name"] for item in parameters if item.get("required")
                    ],
                }
                lines.extend(
                    ["#### Parameters", "", *schema_fields(fields, root=schema)]
                )
            body = operation.get("requestBody", {})
            body_schema = (
                body.get("content", {}).get("application/json", {}).get("schema")
            )
            if body_schema:
                lines.extend(
                    [
                        "#### JSON request body",
                        "",
                        *schema_fields(body_schema, root=schema),
                    ]
                )
            lines.extend(_http_response_table(operation.get("responses", {})))
    write_text(generated / "http.md", "\n".join(lines))
    return schema


def resolve_schema(schema: dict[str, Any], root: dict[str, Any]) -> dict[str, Any]:
    """Resolve a local JSON Schema reference against its root document.

    Returns:
        The referenced definition, or ``schema`` itself when it is inline.

    Raises:
        DocumentationGenerationError: If the reference is not a supported local
            definition reference.
    """
    reference = schema.get("$ref")
    if reference is None:
        return schema
    for prefix, definitions in (
        ("#/$defs/", root.get("$defs", {})),
        ("#/components/schemas/", root.get("components", {}).get("schemas", {})),
    ):
        if reference.startswith(prefix):
            return definitions[reference.removeprefix(prefix)]
    message = f"Unsupported schema reference: {reference}"
    raise DocumentationGenerationError(message)


def schema_type(schema: dict[str, Any]) -> str:
    """Render a JSON Schema's effective type as compact display text.

    Returns:
        A type name or union assembled from the schema structure.
    """
    if "type" in schema:
        value = schema["type"]
        if value == "array":
            if "items" in schema:
                item_type = schema_type(schema["items"])
            elif "prefixItems" in schema:
                item_type = " | ".join(
                    dict.fromkeys(schema_type(item) for item in schema["prefixItems"])
                )
            else:
                item_type = "object"
            return f"array of {item_type}"
        if value == "object" and isinstance(schema.get("additionalProperties"), dict):
            return f"object of {schema_type(schema['additionalProperties'])}"
        return " | ".join(value) if isinstance(value, list) else str(value)
    for keyword in ("anyOf", "oneOf"):
        if keyword in schema:
            return " | ".join(schema_type(item) for item in schema[keyword])
    if "$ref" in schema:
        return schema["$ref"].rsplit("/", 1)[-1]
    return "object"


def schema_constraints(schema: dict[str, Any]) -> str:
    """Render supported validation constraints from a JSON Schema field.

    Returns:
        A comma-separated list of constraint assignments.
    """
    names = (
        "const",
        "enum",
        "minimum",
        "maximum",
        "exclusiveMinimum",
        "exclusiveMaximum",
        "minLength",
        "maxLength",
        "minItems",
        "maxItems",
        "pattern",
    )
    parts = []
    for name in names:
        if name not in schema:
            continue
        value = json.dumps(schema[name]) if name in {"const", "enum"} else schema[name]
        parts.append(f"{name}={value}")
    return ", ".join(parts)


def markdown_cell(value: str) -> str:
    """Escape table separators, markup, and newlines in a generated cell.

    Returns:
        A single-line value suitable for a Markdown table.
    """
    return (
        " ".join(value.split())
        .replace("|", r"\|")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
    )


def markdown_code_cell(value: str) -> str:
    """Escape table separators and newlines inside an inline-code table cell.

    Returns:
        A single-line value safe inside backticks in a Markdown table.
    """
    return " ".join(value.split()).replace("|", r"\|")


def _union_branches(schema: dict[str, Any]) -> list[dict[str, Any]]:
    """Return branches of a union schema, or an empty list for non-unions."""
    for keyword in ("anyOf", "oneOf"):
        if keyword in schema:
            return list(schema[keyword])
    return []


def _nested_ref_unions(
    field: dict[str, Any], root: dict[str, Any]
) -> list[dict[str, Any]]:
    """Return object `$ref` variants when a field is a multi-model union."""
    branches = [
        branch
        for branch in _union_branches(field)
        if "$ref" in branch and resolve_schema(branch, root).get("properties")
    ]
    return branches if len(branches) >= 2 else []


def _mapped_target_ref(
    field: dict[str, Any], root: dict[str, Any]
) -> dict[str, Any] | None:
    """Return the referenced entry model for a `targets` object mapping field."""
    candidates = _union_branches(field) or [field]
    for candidate in candidates:
        additional = candidate.get("additionalProperties")
        if (
            isinstance(additional, dict)
            and "$ref" in additional
            and resolve_schema(additional, root).get("properties")
        ):
            return additional
    return None


def _collect_nested_sections(
    properties: dict[str, Any],
    *,
    root: dict[str, Any],
    seen: set[str],
) -> list[tuple[str, dict[str, Any]]]:
    """Collect nested union variants and target entry schemas to render after a table.

    Returns:
        Ordered ``(heading, schema)`` pairs for nested variant tables.
    """
    nested_sections: list[tuple[str, dict[str, Any]]] = []
    for name, field in properties.items():
        nested_sections.extend(
            (f"**Variant for `{name}`: `{schema_type(variant)}`**", variant)
            for variant in _nested_ref_unions(field, root)
            if variant["$ref"] not in seen
        )
        if name == "targets":
            target_ref = _mapped_target_ref(field, root)
            if target_ref is not None and target_ref["$ref"] not in seen:
                nested_sections.append(
                    (f"**Target entry (`{schema_type(target_ref)}`)**", target_ref)
                )
    return nested_sections


def schema_fields(
    schema: dict[str, Any],
    *,
    root: dict[str, Any],
    rendered_refs: set[str] | None = None,
) -> list[str]:
    """Describe contract fields while unwrapping top-level and `result` unions.

    Returns:
        Markdown field tables, including separate tables for union variants.
    """
    seen = set() if rendered_refs is None else rendered_refs
    if "$ref" in schema:
        seen.add(schema["$ref"])
    resolved = resolve_schema(schema, root)
    variants = _union_branches(resolved)
    if variants:
        lines: list[str] = []
        for variant in variants:
            lines.extend(
                [
                    f"**Variant: `{schema_type(variant)}`**",
                    "",
                    *schema_fields(variant, root=root, rendered_refs=seen),
                ]
            )
        return lines
    properties = resolved.get("properties", {})
    if not properties:
        return ["No named fields. See the full schema for the accepted value.", ""]
    if list(properties) == ["result"] and _union_branches(
        resolve_schema(properties["result"], root)
    ):
        return [
            "Wrapped inside `result`:",
            "",
            *schema_fields(properties["result"], root=root, rendered_refs=seen),
        ]
    required = set(resolved.get("required", []))
    lines = [
        "| Field | Type | Required | Default | Description and constraints |",
        "| --- | --- | --- | --- | --- |",
    ]
    for name, field in properties.items():
        effective = {**resolve_schema(field, root), **field}
        details = effective.get("description", "")
        constraints = schema_constraints(effective)
        details = f"{details} {constraints}".strip() or "—"
        default = json.dumps(effective["default"]) if "default" in effective else "—"
        field_name = markdown_code_cell(name)
        field_type = markdown_code_cell(schema_type(field))
        lines.append(
            f"| `{field_name}` | `{field_type}` "
            f"| {'yes' if name in required else 'no'} "
            f"| `{markdown_code_cell(default)}` | {markdown_cell(details)} |"
        )
    result_lines = [*lines, ""]
    for heading, nested_schema in _collect_nested_sections(
        properties, root=root, seen=seen
    ):
        if nested_schema.get("$ref") in seen:
            continue
        result_lines.extend(
            [
                heading,
                "",
                *schema_fields(nested_schema, root=root, rendered_refs=seen),
            ]
        )
    return result_lines


def config_rows(
    schema: dict[str, Any],
    *,
    root: dict[str, Any],
    model: type[BaseModel] = LyraConfig,
    prefix: str = "",
) -> list[ConfigRow]:
    """Describe fields and section defaults from their owning configuration model.

    Requiredness is relative to a supplied parent section. When a partial
    section is supplied, optional fields within that section inherit their
    model defaults.

    Returns:
        Section and field rows in declaration order.

    Raises:
        DocumentationGenerationError: If a field has no description.
    """
    properties = resolve_schema(schema, root).get("properties", {})
    rows: list[ConfigRow] = []
    for name, field in model.model_fields.items():
        path = f"{prefix}.{name}" if prefix else name
        raw = properties[name]
        description = field.description
        if not description:
            message = f"Config field lacks a description: {path}"
            raise DocumentationGenerationError(message)
        default = "—"
        if not field.is_required():
            value = field.get_default(call_default_factory=True)
            default = json.dumps(
                TypeAdapter(
                    field.annotation if field.annotation is not None else Any
                ).dump_python(value, mode="json"),
                sort_keys=True,
            )
        rows.append(
            ConfigRow(
                path=path,
                type_name=schema_type(raw),
                required=field.is_required(),
                default=default,
                constraints=schema_constraints(raw) or "—",
                description=description,
            )
        )
        annotation = field.annotation
        candidates = (
            [annotation]
            if get_origin(annotation) in {dict, list}
            else [annotation, *get_args(annotation)]
        )
        nested_model = next(
            (
                item
                for item in candidates
                if isinstance(item, type) and issubclass(item, BaseModel)
            ),
            None,
        )
        if nested_model is not None:
            nested_schema = next(
                (branch for branch in raw.get("anyOf", []) if "$ref" in branch), raw
            )
            rows.extend(
                config_rows(nested_schema, root=root, model=nested_model, prefix=path)
            )
        elif get_origin(annotation) in {dict, list}:
            is_mapping = get_origin(annotation) is dict
            value_type = get_args(annotation)[1 if is_mapping else 0]
            if isinstance(value_type, type) and issubclass(value_type, BaseModel):
                rows.extend(
                    config_rows(
                        raw["additionalProperties" if is_mapping else "items"],
                        root=root,
                        model=value_type,
                        prefix=f"{path}.<name>" if is_mapping else f"{path}[]",
                    )
                )
    return rows


def _config_table(rows: list[ConfigRow]) -> list[str]:
    """Render configuration field rows as a compact Markdown table.

    Returns:
        Markdown table lines followed by a blank line.
    """
    lines = [
        "| Field | Type | Required | Default | Constraints | Description |",
        "| --- | --- | --- | --- | --- | --- |",
    ]
    for row in rows:
        default_cell = (
            "—" if row.default == "—" else f"`{markdown_code_cell(row.default)}`"
        )
        lines.append(
            f"| `{markdown_code_cell(row.path)}` "
            f"| `{markdown_code_cell(row.type_name)}` "
            f"| {'yes' if row.required else 'no'} | {default_cell} "
            f"| {markdown_cell(row.constraints)} | {markdown_cell(row.description)} |"
        )
    return [*lines, ""]


def generate_config_reference(generated: Path) -> dict[str, Any]:
    """Generate the TOML and environment configuration reference.

    Returns:
        The complete JSON Schema generated from ``LyraConfig``.

    """
    schema = LyraConfig.model_json_schema()
    toml_rows = config_rows(schema, root=schema)
    lines = [
        frontmatter(
            "Configuration reference",
            "Generated TOML fields, environment variables, defaults, and constraints.",
        ),
        (
            "The API and worker load `/lyra_data/config/lyra.toml` at startup. "
            "Pass a path with `--config` to load another file. "
            "Supply API credentials through environment variables. "
            "Keep the Valkey URL private if it contains credentials."
        ),
        "",
        (
            "Supply every required top-level field and required section. "
            "When you supply a partial section, Lyra merges default values for "
            "omitted optional fields from `LyraConfig`. "
            "If you omit an entire optional section, Lyra applies all of its defaults."
        ),
        "",
        "In field paths, `[]` identifies an entry in an array of TOML tables.",
        "",
        (
            "For setup and secret ownership, read [Configure Lyra, resources, and "
            "storage](../../../operate/configuration/). "
            "Download the [complete configuration schema](../../../config.schema.json) "
            "for nested types."
        ),
        "",
    ]
    sections: dict[str, list[ConfigRow]] = {}
    for row in toml_rows:
        sections.setdefault(row.path.partition(".")[0], []).append(row)
    top_level = [fields[0] for fields in sections.values() if len(fields) == 1]
    if top_level:
        lines.extend(["## Top-level settings", "", *_config_table(top_level)])
    for section, fields in sections.items():
        if len(fields) == 1:
            continue
        header, *nested = fields
        requirement = (
            "Required section."
            if header.required
            else "Optional section; defaults apply when omitted."
        )
        lines.extend(
            [
                f"## `{section}`",
                "",
                f"{header.description.rstrip('.')}. {requirement}",
                "",
                *_config_table(nested),
            ]
        )
    lines.extend(
        [
            "## Environment variables",
            "",
            "| Variable | Required by | Secret | Description |",
            "| --- | --- | --- | --- |",
        ]
    )
    for variable, (roles, description) in ENV_FIELDS.items():
        lines.append(f"| `{variable}` | {roles} | yes | {description} |")
    write_text(generated / "configuration.md", "\n".join(lines))
    return schema


def _cli_parser_section(
    parser: argparse.ArgumentParser, heading_level: int
) -> list[str]:
    """Render one CLI parser heading, description, and help block.

    Returns:
        Markdown lines for the command section and formatted help output.

    Raises:
        DocumentationGenerationError: If the parser lacks a description.
    """
    if not parser.description:
        message = f"CLI parser lacks a description: {parser.prog}"
        raise DocumentationGenerationError(message)
    help_text = parser.format_help().rstrip()
    expandable = len(help_text.splitlines()) > 25
    hashes = "#" * heading_level
    return [
        f"{hashes} `{parser.prog}`",
        "",
        inspect.cleandoc(parser.description),
        "",
        *(
            ["<details>", "<summary>Complete command help</summary>", ""]
            if expandable
            else []
        ),
        "```text",
        help_text,
        "```",
        "",
        *(["</details>", ""] if expandable else []),
    ]


def generate_cli_reference(generated: Path) -> None:
    """Generate formatted help for every supported command-line interface."""
    plugin_root, *plugin_subcommands = build_plugin_parsers()
    admin_root, *admin_subcommands = build_admin_parsers()
    server_launchers = (build_server_parser(), build_worker_parser())
    lines = [
        frontmatter(
            "CLI reference",
            "Generated help for Lyra's supported command-line interfaces.",
        ),
        (
            "Use `lyra-plugin` for authoring, `lyra-admin` for server inspection, and "
            "the server launchers (`python -m lyra.server.main` and "
            "`python -m lyra.server.worker_launcher`) to run the API server "
            "and workers."
        ),
        "",
        (
            "For procedures, read [Test a plugin](../../../plugins/testing/) or "
            "[Monitor and administer a deployment](../../../operate/monitoring/). "
            "The help below comes from the command parsers."
        ),
        "",
    ]
    for root_parser, subcommands in (
        (plugin_root, plugin_subcommands),
        (admin_root, admin_subcommands),
    ):
        lines.extend(_cli_parser_section(root_parser, 2))
        for parser in subcommands:
            lines.extend(_cli_parser_section(parser, 3))
    lines.extend(["## Server launchers", ""])
    for parser in server_launchers:
        lines.extend(_cli_parser_section(parser, 3))
    write_text(generated / "cli.md", "\n".join(lines))


def generate_mcp_reference(generated: Path, tools: list[Tool]) -> None:
    """Generate readable MCP tool input and output tables.

    Raises:
        DocumentationGenerationError: If a tool lacks schemas or annotations.
    """
    lines = [
        frontmatter(
            "MCP tool reference",
            "Generated tool inputs, outputs, and annotations.",
        ),
        (
            "The Model Context Protocol (MCP) endpoint uses Streamable HTTP with "
            "`LYRA_AGENT_API_KEY` Bearer authentication. "
            "Read [the MCP workflow](../../../use/mcp/) for discovery, submission, and "
            "result access, or inspect "
            "[complete payload examples](../../mcp-payloads/)."
        ),
        "",
        (
            "Output schemas describe `structuredContent`. For job, result-description, "
            "and report inspections, read the response fields inside "
            "`structuredContent.result`. For other tools, "
            "read them directly from `structuredContent`. Tool errors set "
            "`isError: true` and may return only text content."
        ),
        "",
        (
            "The tables summarize tool input and output fields, including union "
            "variants. Download [the complete tool contracts](../../../mcp-tools.json) "
            "for full JSON Schemas and nested definitions."
        ),
    ]
    for contract in tools:
        if contract.annotations is None or contract.outputSchema is None:
            message = f"Missing MCP annotations or output schema: {contract.name}"
            raise DocumentationGenerationError(message)
        annotations = [
            "read-only" if contract.annotations.readOnlyHint else "writes state"
        ]
        if contract.annotations.idempotentHint:
            annotations.append("idempotent")
        if contract.annotations.openWorldHint:
            annotations.append("open-world")
        description = inspect.cleandoc(contract.description or "")
        lines.extend(
            [
                "",
                f"## `{contract.name}`",
                "",
                description,
                "",
                f"Annotations: {', '.join(annotations)}.",
                "",
                "### Input",
                "",
                *schema_fields(contract.inputSchema, root=contract.inputSchema),
                "### Output",
                "",
                *schema_fields(contract.outputSchema, root=contract.outputSchema),
            ]
        )
    write_text(generated / "mcp.md", "\n".join(lines))


def read_frontmatter(path: Path) -> tuple[str, str, str]:
    """Read a page's required metadata and Markdown body.

    Returns:
        The page title, description, and Markdown body with its whitespace preserved.

    Raises:
        DocumentationGenerationError: If frontmatter is missing, malformed, or
            lacks a title or description.
    """
    content = path.read_text(encoding="utf-8")
    match = re.match(
        r"^---\n(.*?)^---(?:\n|$)(.*)\Z", content, flags=re.DOTALL | re.MULTILINE
    )
    if match is None:
        message = f"Missing frontmatter: {path}"
        raise DocumentationGenerationError(message)
    metadata, body = match.groups()
    try:
        fields = yaml.safe_load(metadata)
    except (yaml.YAMLError, ValueError) as exc:
        message = f"Invalid frontmatter in {path}: {exc}"
        raise DocumentationGenerationError(message) from exc
    if not isinstance(fields, dict):
        message = f"Expected a frontmatter mapping in {path}"
        raise DocumentationGenerationError(message)
    for key in ("title", "description"):
        value = fields.get(key)
        if not isinstance(value, str) or not value.strip():
            message = f"Expected a nonblank frontmatter {key} in {path}"
            raise DocumentationGenerationError(message)
    return fields["title"], fields["description"], body


def navigation_slugs(items: list[str | dict[str, Any]]) -> list[str]:
    """Return page slugs in reading order from nested sidebar groups."""
    slugs: list[str] = []
    for item in items:
        if isinstance(item, str):
            slugs.append(item)
        else:
            slugs.extend(navigation_slugs(item["items"]))
    return slugs


def navigation_pages(
    docs_dir: Path = DOCS_DIR, *, generated_dir: Path | None = None
) -> list[Path]:
    """Resolve navigation entries to their source documentation pages.

    Returns:
        Pages in navigation order, with generated sections expanded by filename.

    Raises:
        DocumentationGenerationError: If a configured page does not exist.
    """
    content = checked_path(docs_dir, CONTENT)
    if generated_dir is None:
        generated_dir = checked_path(content, GENERATED)
    navigation = json.loads(
        checked_path(docs_dir, Path("navigation.json")).read_text(encoding="utf-8")
    )
    pages: list[Path] = []
    for slug in navigation_slugs(navigation):
        if slug == PYTHON_API_SLUG:
            continue
        relative = Path(slug)
        if relative == GENERATED:
            pages.extend(
                checked_path(generated_dir, path.relative_to(generated_dir))
                for path in sorted(generated_dir.rglob("*.md"))
            )
            continue
        root = content
        if relative.is_relative_to(GENERATED):
            root = generated_dir
            relative = relative.relative_to(GENERATED)
        candidates = (
            checked_path(root, Path(f"{relative}.md")),
            checked_path(root, Path(f"{relative}.mdx")),
        )
        page = next(
            (candidate for candidate in candidates if candidate.is_file()), None
        )
        if page is None:
            message = f"Navigation page does not exist: {slug}"
            raise DocumentationGenerationError(message)
        pages.append(page)
    return pages


def page_slug(relative: Path) -> str:
    """Convert a documentation source path to its site-relative URL slug.

    Returns:
        The normalized slug, or an empty string for the site index.
    """
    value = relative.with_suffix("").as_posix()
    if value == "index":
        return ""
    return value.removesuffix("/index")


def normalize_mdx(body: str) -> str:
    """Convert supported MDX-only constructs into portable Markdown.

    Returns:
        Markdown with imports removed and code examples expanded from source.
    """
    body = re.sub(r"^import .*?;\n", "", body, flags=re.MULTILINE)
    body = re.sub(r"^\s*</?Steps>\s*$", "", body, flags=re.MULTILINE)

    def expand_code(match: re.Match[str]) -> str:
        attributes = dict(re.findall(r'(\w+)="([^"]+)"', match.group(0)))
        source = checked_path(ROOT, Path(attributes["path"]))
        code = source.read_text(encoding="utf-8")
        region = attributes.get("region")
        if region:
            start_marker = f"# docs:start {region}"
            end_marker = f"# docs:end {region}"
            start = code.index(start_marker)
            end = code.index(end_marker)
            code = code[code.index("\n", start) + 1 : end]
        title = attributes.get("title")
        metadata = f' title="{title}"' if title else ""
        block = f"```{attributes.get('lang', 'text')}{metadata}\n{code.strip()}\n```"
        return "\n".join(match["indent"] + line for line in block.splitlines())

    return re.sub(
        r"(?P<indent>^[ \t]*)<CodeExample\b.*?\s*/>",
        expand_code,
        body,
        flags=re.DOTALL | re.MULTILINE,
    )


def portable_markdown(body: str, page_url: str) -> str:
    """Resolve Markdown links against their source page for concatenated exports.

    Returns:
        Markdown with absolute link and image targets, preserving code contents.
        Reference links become inline links so page-local labels cannot collide.
    """
    markdown = Markdown(renderer=MarkdownRenderer, extensions=["gfm"])
    document = markdown.parse(normalize_mdx(body))
    document.link_ref_defs.clear()
    pending: list[Element] = [document]
    while pending:
        element = pending.pop()
        if isinstance(element, (Link, Image)):
            element.dest = urljoin(page_url, element.dest)
        children = getattr(element, "children", None)
        if isinstance(children, list):
            children[:] = [
                child for child in children if not isinstance(child, LinkRefDef)
            ]
            pending.extend(children)
    return markdown.render(document)


def generate_llm_files(docs_dir: Path, generated: Path, public: Path) -> None:
    """Generate the concise and full-text LLM documentation exports."""
    base = os.environ.get("LYRA_DOCS_BASE", DEFAULT_BASE).rstrip("/")
    pages = navigation_pages(docs_dir, generated_dir=generated)
    index_lines = [
        "# Lyra documentation",
        "",
        "Canonical documentation and generated contracts for Lyra.",
        "",
    ]
    full_lines = ["# Lyra documentation", ""]
    for path in pages:
        title, description, body = read_frontmatter(path)
        relative = (
            GENERATED / path.relative_to(generated)
            if path.is_relative_to(generated)
            else path.relative_to(docs_dir / CONTENT)
        )
        slug = page_slug(relative)
        url = f"{SITE}{base}/{slug}/" if slug else f"{SITE}{base}/"
        index_lines.append(f"- [{title}]({url}): {description}")
        full_lines.extend(
            [
                f"# {title}",
                "",
                f"Source: [{title}]({url})",
                "",
                description,
                "",
                portable_markdown(body, url),
                "",
            ]
        )
    api_url = f"{SITE}{base}/{PYTHON_API_SLUG}/llms.txt"
    api_link = f"[Python API reference]({api_url})"
    index_lines.append(f"- {api_link}: Complete Python API Markdown export.")
    full_lines.extend(
        [
            "# Python API reference",
            "",
            f"Python API content is published separately: {api_link}.",
            "",
        ]
    )
    write_text(public / "llms.txt", "\n".join(index_lines))
    write_text(public / "llms-full.txt", "\n".join(full_lines))


if __name__ == "__main__":
    main()
