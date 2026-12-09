---
title: Parameter and handler rules
description: Look up supported parameter types, model settings, handler and callback signatures, and naming rules.
contentType: Reference
sidebar: { label: "Parameter and handler rules" }
---

Use this reference when a plugin registration or preparation error points to a parameter model field, function signature, or node name. For a worked metric example, see [Write and register metrics](../../plugins/authoring/).

## Metric handler signatures

Metric functions are synchronous Python functions. Lyra accepts positional-or-keyword and keyword-only arguments and passes all arguments by keyword:

| Argument | Annotation and rule |
| --- | --- |
| `parameters` | Concrete `MetricParameters` subclass; omit when the metric takes no parameters |
| Location arguments | Any declared location input name in `inputs`, annotated `geopandas.GeoDataFrame` or `Annotated[geopandas.GeoDataFrame, Field(description="...")]` |
| `context` | Optional `RunContext` argument for structured logging, scratch storage, and progress reporting |
| Dependency arguments | Names matching `Dependency` keys in the decorator’s `inputs` mapping |
| Resource arguments | Any non-reserved argument name not in `inputs`, annotated `Annotated[ResourceType, Resource("resource_name")]` |

Lyra rejects argument defaults, positional-only arguments, `*args`/`**kwargs`, async functions, and generators. Return annotations are optional; the decorator’s `outputs` schemas govern runtime validation.

## Operation callback signatures

Lyra calls location-operation callbacks by position. Positional argument names can differ between the selector, the mapping callback, and the source `inputs` key, while `.bind()` always uses the key declared in `inputs`:

| Callback | Positional arguments, in order |
| --- | --- |
| ID-only mapping callback | Source `GeoDataFrame` |
| Target selector | Source `GeoDataFrame`, symbolic `ibis.expr.types.Table` |
| Mapping callback with a selector | Source `GeoDataFrame`, candidate `GeoDataFrame` |

Both callbacks accept an optional keyword-only `parameters` argument annotated with a concrete `MetricParameters` subclass. Lyra infers the parameter model from the mapping callback, and when you declare `target_selector`, both callbacks must annotate `parameters` with the exact same class (or both omit it). Operations with `canonical=True` must declare defaults on every parameter field; noncanonical operations may declare required fields.

Operation callbacks must be synchronous functions without defaults or `yield`. See [Target selection rules](../target-selection/) for Ibis selector and correspondence constraints.

## Model settings

Declare the root parameter model and every nested model as concrete subclasses of `MetricParameters`. Keep the inherited Pydantic settings: unknown fields are forbidden, defaults are validated, and floats must be finite.

Every root field requires a nonblank `description`. Nested field descriptions and examples are optional. Use plain Python field names without aliases.

## Supported values

Parameter models accept these JSON-compatible types when nested members follow the same rules:

| Type | Notes |
| --- | --- |
| `str` and `bool` | JSON scalar values |
| `int` and finite `float` | `NaN` and infinities are rejected |
| `None` (`T \| None`) | Declare nullability explicitly |
| `Literal` enums | All literal values share one scalar type |
| `list[T]` | Elements follow supported value rules |
| `dict[str, T]` | String-keyed mappings with supported value types |
| Unions and nested `MetricParameters` | Every branch follows the same contract |
| `JsonValue` | Recursive JSON scalars, lists, and string-keyed dicts |

Use list fields with fixed output columns when a metric accepts multiple values; run independent parameter sweeps as separate jobs or named targets.

## Defaults, forwarding, and validators

Use `Field(default_factory=...)` for mutable containers and nested models. During preparation, Lyra validates parameters for the requested metric and every upstream dependency or operation invocation before acquiring locations or running handlers, producing **resolved parameters** (called *effective* parameters in report schemas: complete validated values including defaults and `null`s). Operations on [canonical routes](../../concepts/graphs/#convert-accepted-public-selections) always use their declared defaults.

Omitting a parameter and passing its default explicitly produce identical resolved parameters and computation keys. Lyra forwards parameter values between nodes using these rules:

- Parameters with matching names forward automatically; explicit `.bind()` overrides take precedence.
- Each named object or list forwards as one complete value.
- Fields unique to a receiving model use that model’s defaults.
- Missing required fields fail preparation before execution starts.

Each producer invocation keeps its own resolved parameters, and nested operation bindings read parameters from the caller declaring the binding.

Default factories and Pydantic validators must satisfy three rules:

- **Deterministic**: return identical values for identical inputs.
- **No external input/output (I/O)**: never read files or call external services.
- **Idempotent across JSON transport**: preserve already-normalized values when revalidated after `model_dump_json()`.

Normalize fields in `@field_validator` (returning fresh containers when transforming lists or dicts) and keep `@model_validator` checks read-only. Discovery generates JSON Schemas without executing factories or validators; avoid literal dict defaults containing a `$ref` key because Pydantic schema generation can reject them.

## Effective parameter example

This model combines nested container defaults with a field validator that strips surrounding whitespace:

```python title="effective_parameters.py"
from pydantic import Field, JsonValue, field_validator
from lyra.sdk import MetricParameters


class Filters(MetricParameters):
    tags: list[str] = Field(default_factory=list, description="Required tags.")


class Parameters(MetricParameters):
    radius: float = Field(100.0, gt=0, description="Search radius.")
    label: str | None = Field(None, description="Optional label.")
    filters: Filters = Field(
        default_factory=Filters, description="Search filters."
    )
    options: dict[str, JsonValue] = Field(
        default_factory=dict, description="Options."
    )

    @field_validator("label")
    @classmethod
    def normalize_label(cls, value: str | None) -> str | None:
        return value.strip() if value is not None else None
```

JSON serialization emits every resolved field, including defaults and `null`s, and revalidation preserves normalized values:

```python title="effective_parameters.py"
values = Parameters(options={"enabled": True}).model_dump(mode="json")
assert values == {
    "radius": 100.0,
    "label": None,
    "filters": {"tags": []},
    "options": {"enabled": True},
}
assert Parameters(label=" north ").label == "north"
```

Workers receive complete resolved values and revalidate them for every node invocation. Lyra passes isolated model copies to handlers and returns detached copies from inspection so caller edits never mutate saved bindings or computation identities.

## Unsupported model features

Lyra rejects these Pydantic constructs at plugin registration:

- `Any`, arbitrary Python classes, `RootModel`, recursive models, and unresolved generics
- `set`, `tuple`, `bytes`, `datetime`, `Decimal`, and non-string dictionary keys
- Field aliases, field exclusions, custom serializers or encoders, and computed fields
- Custom JSON Schema hooks or structural schema overrides

Registration errors report the exact node name and field path. Adapt incompatible types into a dedicated `MetricParameters` model explicitly.

## Node, output, and dependency naming rules

Metric, location operation, and output names must match `^[a-z][a-z0-9_]*$` and cannot start with `lyra_`. Node names (metrics and location operations) must be unique across all enabled plugins; output names are local to each producer metric.

Dependency input names are local Python argument names. They cannot use the reserved names `parameters` or `context`, and cannot collide with declared location or `Resource(...)` arguments.
