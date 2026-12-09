# Agent instructions

## Behavioral testing policy

Test supported behavior and observable invariants: returned values, supported
interfaces, validation, mutation isolation, cache hits avoiding handlers, and
resource lifecycles. Assertions about retired APIs, historical module
organization, or incidental algorithms and helper counts should not constrain
refactors. In mixed tests, retain or replace the useful behavioral assertions;
remove a whole test only when it protects no supported requirement.

Internal assertions remain appropriate for an explicit correctness, resource,
or performance requirement. Make that requirement clear in the test; internal
access alone is not a reason to remove coverage, and an existing assertion alone
does not establish a requirement.

Use the [benchmark guide](docs/src/content/docs/contribute/benchmarks.mdx) for ASV execution-time and memory
comparisons. Ordinary optimization differences belong in those comparisons;
deliberate performance requirements still deserve targeted regression tests.
Do not replace incidental helper counts with fragile wall-clock thresholds.

## Authoring guidance

Skills, bundled references, and plugin authoring guides must describe the current
supported contract. When removing a capability, remove its author-facing prose
and examples instead of adding historical comparisons, lists of retired features,
or migration notes. State supported behavior directly. Include historical or
migration guidance only when the user explicitly requests it; keep it separate
from the instructions agents use to author plugins. Preserve necessary current
validation rules and operational guidance.

## Verification scope

Do not perform wheel or package-distribution smoke checks unless the user
explicitly requests them. This includes building or installing wheels for
verification, creating temporary package-installation environments, inspecting
wheel contents or entry points, and testing commands from installed wheels.

Use the existing project environment and relevant project checks to verify changes.

## Documentation tests

Do not add tests that require or forbid specific content, text, or prose in
documentation, including READMEs, skills, bundled references, and generated
documentation. Do not pin documentation wording with substring assertions,
regular expressions, or whole-file snapshots. Mechanical checks for structure,
layout, rendering, links, schemas, and executable examples are permitted, provided
they do not enforce editorial wording or which topics the documentation covers.

## Test resource isolation

Tests must not create real connections to databases, Redis, HTTP services, cloud
APIs, or any other external resource, including services on localhost or Unix
sockets. Use mocks, dummies, or in-process fakes for all service clients,
connections, engines, and acquisition operations. Do not use live credentials,
start service processes or containers, or rely on an available development service.
Replace live-service tests with isolated equivalents that preserve their assertions.
Keep the test-suite service-access guard enabled. Mock the relevant service boundary.

Tests may use these local resources:

- In-process Asynchronous Server Gateway Interface (ASGI) transports
- Temporary files
- Embedded DuckDB over local Parquet files with a preinstalled `spatial` extension
- Asyncio’s internal socket pairs

Keep network sockets blocked for embedded DuckDB tests.

## Test-suite sandbox escalation

Run pytest with `-n auto` to use multiprocessing and speed up the test suite.

Run the full test suite with sandbox escalation (`sandbox_permissions="require_escalated"`):

```sh
uv run pytest -n auto --cov=lyra --cov-report=term-missing --cov-report=xml
```

The restricted sandbox blocks asyncio's internal socket wakeups with
`PermissionError: [Errno 1] Operation not permitted`. Tests using thread executors
can hang as a result, including database-runtime tests and asynchronous file I/O.
This is an environment restriction, not a test failure. Focused tests that do not
need these wakeups can run in the sandbox; escalate them if the same issue occurs.
Do not change application code or weaken tests to work around this restriction.

## Subagent usage

When delegating work to subagents, use the following reasoning levels:

- `medium` for bounded factual lookups; 
- `high` for tracing behavior across components; 
- `xhigh` for an independent challenge to an architectural decision.