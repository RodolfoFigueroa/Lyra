# Lyra: Forward Evaluation and Optimization Decision Ledger

**Last updated:** 2026-11-30  
**Document status:** Decision record with the original Phase 2 outline restored; no implementation is claimed.  

## Purpose and reading guide

Track the original two-phase roadmap, distinguish agreed decisions from proposals, and preserve the reasons for decisions that superseded earlier suggestions. Phase 1 prepares forward evaluation; Phase 2 adds optimization on top of it.

**Accepted** means the design was agreed in this discussion. It does not mean the code already implements it. **Open** means a decision remains. **Proposed** means an earlier recommendation has not yet been reviewed item by item. **Superseded** means an earlier proposal should no longer guide implementation.

**Assessed** means a source-based engineering assessment has established implementation scope from accepted requirements. It does not imply that implementation is complete or that unrelated open design choices have been approved.

### Outline provenance

The available conversation record preserves the Phase 1 numbering, **1.1–1.8**, and the subjects of those items. Their headings below are descriptive paraphrases, not a claim to reproduce the original wording verbatim.

The lettered subdivisions under 1.3 were added for this ledger; they are not additional original roadmap items.

**The original Phase 2 items, 2.1–2.6, were supplied by the user on 2026-11-30 and are now restored below with their original headings.** The temporary `OPT-*` headings have been replaced; their mapping is recorded under Evidence and Maintenance. The original proposal's substantive content is preserved, with status annotations and explicit notes where later Phase 1 decisions refine it.

Supplying the original outline resolves its provenance; it does not constitute new acceptance of every proposed implementation detail. Library versions mentioned in the original references are historical reference labels, not selected dependency pins or a fresh verification of current APIs.

## Roadmap at a glance

| Original item | Subject | Decision status |
| --- | --- | --- |
| 1.1 | Existing dependency and reuse foundations | Assessed; component scope recorded, with detailed contracts tracked in later items |
| 1.2 | Evaluation sessions and ownership | Accepted, including scenario isolation, one active evaluation per session, and cleanup after success or failure. |
| 1.3 | Granularity, session reuse, and publication | Public behavior accepted; implementation details open |
| 1.4 | Scenario and computation identity | Existing key construction retained under 1.1. Refinements remain open. |
| 1.5 | Stable source data and snapshot contracts | Proposed; detailed decisions open |
| 1.6 | Multi-target evaluation | Proposed; detailed decisions open |
| 1.7 | Semantic safeguards and optional acceleration | Existing safeguards carry forward under 1.1 and 1.3. Extensions remain open. |
| 1.8 | Benchmarks and completion criteria | Proposed; detailed decisions open |
| 2.1 | Component-by-component ownership | Ownership direction accepted; detailed contracts open |
| 2.2 | Use ALNS for the search machinery | Initial direction accepted; adapter and operator details open |
| 2.3 | Use a solver for difficult repair | Proposed optional capability; detailed decisions open |
| 2.4 | Reuse the current job infrastructure and standard concurrency tools | Proposed deployment and concurrency approach; details open |
| 2.5 | Keep evaluation budgets in Lyra | Proposed accounting and cancellation approach; details open |
| 2.6 | Keep evaluation caching distinct from score caching | Proposed separation of reusable value types; must respect accepted 1.3 lifecycle |

## Project constraints and agreed direction

- **Build the forward evaluator first.** Phase 1 must be useful independently of optimization and should not quietly implement the optimizer.
- **Keep ordinary Python plugin authoring.** Do not require a Lyra-specific operations library, mathematical DSL, or symbolic implementation of every metric.
- **Keep plugin obligations small.** Lyra should handle generic execution and reuse and integrate the search machinery on behalf of plugin authors.
- **Allow breaking changes.** Lyra is in closed alpha with no existing clients or deployments. Compatibility layers, migrations, and preservation of the current API are not requirements.
- **Support general graphs.** The school example illustrates the problem; it must not determine the architecture.
- **Keep large candidate universes in scope.** The example of 50,000 possible planting sites and 1,000 selections is a scale consideration, not a demonstrated performance guarantee.
- **Use the user's finite intervention universe.** Potential additions arrive with their required attributes; potential removals are also supplied. The optimizer chooses interventions from those allowed sets.
- **Use a user-defined scalar objective and optional hard constraints.** Search may generate trials that need repair or rejection. Every plan returned as a solution must satisfy all applicable constraints. Exact authoring interfaces remain open.
- **Start with heuristic subset search.** The division between Lyra-defined search moves and reused `alns` machinery was accepted as a useful direction. This does not settle every optimizer interface, operator, or library integration detail.

# Phase 1 — Forward-Evaluation Groundwork

## 1.1 — Preserve and build on the existing dependency and reuse foundations

**Status:** Assessed on 2026-11-30 against commit `16ed7c6586f3a0c4113ff6a805c2575c31075278`, verified as `main` at the time of inspection. This is an implementation-scope assessment, not an implementation completion claim or new approval of the remaining design choices.

### Intended purpose

Use the existing dependency graph, computation identities, schemas, provider records, and retained-value machinery as starting points. Refactor where needed without replacing working semantic guarantees merely because the public API changes.

### Assessment outcome

**Keep the semantic planning, validation, and typed-storage foundations. Refactor resource ownership, execution orchestration, and publication boundaries. Replace the overlapping cache-policy abstraction.** Add the session and transient-result capabilities required by 1.2 and 1.3 around those foundations.

The already accepted behavior is sufficient to establish this scope; no additional user decision is needed to complete this inventory. Detailed policy choices remain in their owning ledger items below.

### Component inventory and required scope

| Component | Assessment | Concrete scope |
| --- | --- | --- |
| Compiled catalog, dependency graph, and bound planning | **Keep; propagate the granularity field** | `compile_live_catalog()` already captures reusable declarations without acquiring resources. Keep graph closure, cycle checks, named-output binding, operation lineage, and the distinction between original producer bindings and requested groups. Update partition decisions that currently read `node.cache`; do not replace the planning engine. Sources: [catalog][s11-catalog], [graph][s11-graph], [bindings][s11-bindings]. |
| Canonical computation identity | **Keep as the baseline** | `ComputationIdentity` and `value_key()` already describe effective computation inputs independently of execution and storage. Keep canonical finite-JSON validation and key construction. `reuse=False` changes execution behavior, not the value's semantic identity. Intervention-content equivalence and finer invalidation remain 1.4. Source: [value identity][s11-identity]. |
| Handler invocation, native schemas, and mutation isolation | **Keep; extend protection to memo boundaries** | Preserve parameter and dependency validation, exact named outputs, output ownership, schema/serialization checks, and detached frames. Session memo entries must not expose mutable ownership to handlers or callers. Sources: [invocation][s11-invocation], [native inputs][s11-native-inputs], [SDK result validation][s11-sdk-results]. |
| Author declarations and compiled manifests | **Replace the computation cache field consistently** | Carry `granularity` through decorators, `NodeDefinition`, intermediate declarations, native-binding adapters, manifests, and bound-demand construction. Preserve output ownership as a separate concept. Do not keep parallel author-facing `cache` and `granularity` fields. The provider-specific replacement remains 1.3 / providers. Sources: [metric scope][s11-metric-scope], [plugin SDK][s11-plugin], [manifests][s11-manifests], [node declarations][s11-declarations], [native bindings][s11-native-bindings]. |
| Resource acquisition and lifetime | **Keep lazy acquisition and validation; refactor ownership** | Separate activation/context binding from final disposal. Keep dependency injection, configuration validation, cleanup of partial initialization, and error attribution. Make eligible resource setup session-owned while keeping invocation context current. Source: [ResourceScope][s11-resources]. |
| Managed providers, backend staging, and location resolution | **Refactor scenario ownership; keep adapters and validation** | Keep eligible base connections/relations across evaluations. Move effective overlays and staged changes to evaluation-owned state. Keep `LocationResolver` fresh per evaluation; its provider-ID-keyed record dictionary is not a valid cross-scenario session cache. Clean up evaluation-owned DuckDB registrations and PostGIS temporary tables when that evaluation ends. Sources: [managed provider][s11-managed-provider], [locations][s11-locations], [Parquet provider][s11-parquet], [PostGIS provider][s11-postgis]. |
| Provider acquisition, intervention validation, and input capture | **Split validation/capture from durable writes** | Preserve exact-ID, base-membership, schema, and intervention checks. Acquisition and validation must be usable without automatically publishing records, input selections, or validation certificates. Capture the data/provenance needed for later publication in an owned transient form. Sources: [provider acquisition][s11-acquisition], [intervention validation][s11-intervention-validation], [input capture][s11-input-capture], [location inputs][s11-location-inputs]. |
| Typed values, provider records, operation pairs, and SQLite transactions | **Keep primitives; refactor access and callers** | Reuse typed serialization, immutable publication, completeness metadata, correspondence validation, and transaction machinery. Route writes through explicit publication. A retained-value lookup against an absent store must return a miss without creating the durable store. Sources: [metric tables][s11-metric-tables], [provider records][s11-provider-records], [operation pairs][s11-operation-pairs], [SQLite store][s11-sqlite]. |
| Graph execution, local runner, and ordinary background-job execution | **Refactor orchestration** | Keep per-evaluation execution state. Make evaluation produce a transient outcome and move durable materialization/final publication into the publication path. `LocalRunner.run()` delegates to evaluate-and-publish. Preserve the background job's successful-terminal-result guarantee while adapting its existing publication callback. Sources: [execution][s11-execution], [local runner][s11-local], [worker][s11-worker]. |
| Results, reports, and retained-result retrieval | **Keep durable retrieval and consistency checks; add a transient result boundary** | Existing `RunMetadata` requires a store path, and local/worker success currently requires a committed report. Those requirements belong to the published result path. Evaluation needs owned outputs and finalized observations that remain publishable after memo eviction. Keep final output/report/input consistency checks and plugin-independent retained retrieval. Sources: [runtime results][s11-results], [report collection][s11-reports], [result descriptions][s11-result-descriptions], [result store][s11-result-store]. |
| Reuse/retention policy helpers | **Replace the coupled policy** | `publication_required()` currently returns `required or reuse_allowed(policy)`. Replace the implication that permission to reuse requires a durable write. Semantic granularity, execution reuse control, and explicit publication have distinct responsibilities. Source: [reuse helpers][s11-reuse]. |
| Session value memoization | **Add a bounded, identity-based working set** | Introduce automatic cross-evaluation reuse outside `RunState`. Keep the current within-evaluation sharing and cleanup behavior. Entries need complete identities and mutation isolation. Section 1.3.B specifies the cache implementation and reuse of successful intervention membership checks. Sources: [RunState and execution][s11-execution], [native inputs][s11-native-inputs]. |

### Concrete coupling that must be removed

1. **Resource activation currently disposes resources.** `ResourceScope.activate()` marks the scope closed and closes initialized resources on exit. Repeated activation cannot become session reuse without splitting those responsibilities. [Source][s11-resources]
2. **A managed provider currently retains its first effective overlay.** `ManagedLocationProvider.select_effective()` initializes `_effective_relation` once and reuses it until `close()`. Extending the provider lifetime without separating this state would leak the first scenario into later evaluations. [Source][s11-managed-provider]
3. **Disabling terminal retention does not make evaluation transient.** Provider acquisition, metric input capture, metric output publication, operation-pair publication, and intervention-validation bookkeeping can still write during execution. Audit and refactor these paths together, including retained-value lookups that initialize missing storage. [Sources: execution][s11-execution], [acquisition][s11-acquisition], [input capture][s11-input-capture], [intervention validation][s11-intervention-validation]
4. **Final publication currently assumes its computation values were persisted earlier.** `_ResultPublication.publish_metadata()` validates and commits references to backing values. Under 1.3.C, the explicit publisher must commit all new backing values and the result record in one SQLite transaction. [Source][s11-result-descriptions]

### Contracts and assertions to preserve or relocate

Preserve these correctness guarantees:

- Complete effective input identities, correct dependency routes, and shared-input dependence.
- Original producer scope: a consumer requesting fewer locations must not silently narrow a whole-invocation producer.
- Unknown membership remains distinct from a successfully computed empty selection or empty partition.
- Exact provider membership, validated schemas, geometry/CRS contracts, and complete selector membership.
- Primary-location ownership remains distinct from a declaration of per-location independence.
- Output inventories, completion counts, immutable retained values, and consistency between stored outputs, inputs, and reports.
- Detached mutable values, cleanup after partial initialization, and preservation of the original failure when cleanup also fails.

The audit found **no need to weaken these semantic guarantees to implement the accepted session/publication design**. Existing managed-selector restrictions also need not change for this work; any deliberate expansion remains 1.7. [Sources: bindings][s11-bindings], [selector validation][s11-selector], [invocation][s11-invocation], [resource cleanup][s11-resources], [publication checks][s11-result-descriptions]

Change or relocate requirements that encode the old lifecycle: every local execution requiring a committed report, intervention validation requiring a durable store, closing reusable resources after each evaluation, and computing a cache-enabled value implying immediate persistence. This preserves the valid underlying checks while applying them at the correct boundary.

Follow the repository's [behavioral testing policy][s11-agents]: preserve observable correctness, reuse, isolation, and lifecycle coverage; update assertions tied only to retired APIs or incidental internal organization. No implementation changes or test execution are claimed by this assessment.

### Scope deliberately left in later items

| Owning item | Remaining choice |
| --- | --- |
| 1.3 / lifecycle | Durable ownership, deletion, and reference management. |
| 1.3 / providers | The exact provider authoring contract replacing the current Boolean cache control. |
| 1.4–1.5 | Scenario equivalence, precise invalidation, source revisions, and snapshot guarantees. |
| 1.6–1.8 | Multi-target execution, optional semantic/acceleration extensions, and measured completion criteria. |
| Phase 2 | Optimizer state, search, repair, budgets, concurrency, and checkpoints. |

**Completion of 1.1:** The component inventory, necessary boundary changes, and safeguard assessment are recorded. Subsequent items can resolve their specific contracts without reopening the basic inventory unless new evidence changes the scope.

[s11-catalog]: src/lyra/runtime/planning/catalog.py
[s11-graph]: src/lyra/runtime/planning/graph.py
[s11-bindings]: src/lyra/runtime/planning/bindings.py
[s11-identity]: src/lyra/contracts/value_identity.py
[s11-invocation]: src/lyra/runtime/invocation.py
[s11-native-inputs]: src/lyra/runtime/native_inputs.py
[s11-sdk-results]: src/lyra/sdk/results.py
[s11-metric-scope]: src/lyra/contracts/metric_scope.py
[s11-plugin]: src/lyra/sdk/plugin.py
[s11-manifests]: src/lyra/contracts/plugins.py
[s11-declarations]: src/lyra/runtime/planning/node_declarations.py
[s11-native-bindings]: src/lyra/runtime/planning/native_bindings.py
[s11-resources]: src/lyra/runtime/resources.py
[s11-managed-provider]: src/lyra/sdk/managed_provider.py
[s11-locations]: src/lyra/runtime/locations.py
[s11-parquet]: src/lyra/sdk/parquet.py
[s11-postgis]: src/lyra/sdk/postgis.py
[s11-acquisition]: src/lyra/runtime/provider_acquisition.py
[s11-intervention-validation]: src/lyra/runtime/intervention_validation.py
[s11-input-capture]: src/lyra/runtime/input_capture.py
[s11-location-inputs]: src/lyra/runtime/location_inputs.py
[s11-metric-tables]: src/lyra/runtime/metric_tables.py
[s11-provider-records]: src/lyra/runtime/provider_records.py
[s11-operation-pairs]: src/lyra/runtime/operation_pairs.py
[s11-sqlite]: src/lyra/runtime/sqlite_store.py
[s11-execution]: src/lyra/runtime/execution.py
[s11-local]: src/lyra/runtime/local.py
[s11-worker]: src/lyra/server/worker.py
[s11-results]: src/lyra/runtime/results.py
[s11-reports]: src/lyra/runtime/report_collection.py
[s11-result-descriptions]: src/lyra/runtime/result_descriptions.py
[s11-result-store]: src/lyra/runtime/result_store.py
[s11-reuse]: src/lyra/runtime/reuse.py
[s11-selector]: src/lyra/runtime/selector_validation.py
[s11-agents]: AGENTS.md

## 1.2 — Introduce evaluation sessions with explicit ownership

**Status:** Accepted. The session ownership, isolation, concurrency, and teardown contracts are settled.

### Decision

The session owns `BaseIO` resources by default. It calls `setup()` on first use, can reuse the instance across successive evaluations, and calls `close()` when the session ends. This contract applies to built-in and custom resources without a public `lifetime` field.

**If `BaseIO.setup()` raises, the session closes.** Setup can fail after acquiring a connection or another handle. Lyra attempts cleanup of the partially initialized instance and every session resource already opened, even if a cleanup call also fails. The caller receives the original setup error and can retry in a fresh session.

**At session teardown, close resources in reverse acquisition order.** A provider can finish cleanup while its database connection is still open. If a `close()` call raises, Lyra still attempts every remaining close.

| Failure during session teardown | What the caller receives |
| --- | --- |
| One resource's `close()` raises and cleanup is the only failure | The original exception with a note naming the resource. |
| Several resources' `close()` methods raise and cleanup is the only failure | An `ExceptionGroup` containing each original exception, each with a note naming its resource. |
| Setup or evaluation already raised and cleanup also fails | The original setup or evaluation exception with one note per cleanup failure. Each note names the resource and describes the error. |

**One active evaluation per session.** A session can evaluate successive scenarios. If a second `evaluate()` call arrives while the first is running, including during its cleanup, that call immediately raises `RuntimeError` and the first evaluation continues. This keeps two scenarios from using the same resource instance at the same time.

**Resource authoring rule.** Given the same effective inputs and source data for B, evaluating B after A must produce the same logical result as evaluating B in a fresh session. A resource may retain a connection pool, a DuckDB backend, or an index over a fixed dataset. Each resource author is responsible for this behavior, including Lyra for its managed providers.

Each evaluation owns its intervention overlays, location-resolution state, reports, errors, and execution bookkeeping. Its temporary tables, registrations, and scenario-specific transactions must be cleaned up on success or failure, even when the underlying connection stays open.

**Each scenario starts from the same logical baseline, with only its own interventions applied.** Evaluating B after A never carries A's overlay into B. Whether both evaluations see the same revision of a changing source depends on the source contract in 1.5.

### Managed-provider overlays and cleanup

The session keeps the connection or backend. Each evaluation owns its effective relation for each managed provider. The first query that needs an overlay builds it, and later queries in that evaluation can reuse it. Lyra handles this inside its evaluator and managed providers. Plugin authors continue to use the existing resource hooks.

Each evaluation owns a cleanup stack. As soon as the adapter creates a staging object, it registers that object's cleanup, before loading rows or creating the next object.

| Adapter | Cleanup at evaluation exit |
| --- | --- |
| DuckDB | Unregister this evaluation's staged Arrow tables. Keep the base Parquet view for the session. |
| PostGIS | Drop this evaluation's temporary tables on the connection that created them. Register each drop immediately after table creation so a failed row load is covered. |

On success, Lyra captures the outputs and supporting data needed for later publication before it runs cleanup. On failure, it still attempts every registered cleanup and preserves the original evaluation error. If cleanup leaves a connection's state uncertain, Lyra retires it before another evaluation can use it.

### Why

Scenario exploration and optimization can reuse expensive setup. Requiring each resource to preserve evaluation isolation gives authors a single rule regardless of how often a caller evaluates a scenario.

### Explicit boundaries

- Reusing a connection does not mean caching the results of queries issued through it.
- Reusing a provider's setup does not mean reusing a scenario overlay.
- Extending resource lifetime does not establish a consistent snapshot of a changing data source.
- Generic reuse of provider records and metric outputs belongs to 1.3.
- Stable source identity and snapshot guarantees belong to 1.5.

## 1.3 — Separate computation granularity, session reuse, and publication

**Status:** Public behavior and conceptual responsibilities accepted. Implementation details remain open.

### 1.3.A — Authoring contract: `granularity` replaces `cache`

**Decision:** Replace the author-facing `cache` declaration on metrics and location operations with a semantic `granularity` declaration.

```python
# Proposed authoring vocabulary.
granularity: Literal["full", "per_location"] = "full"
```

| Value | Meaning |
| --- | --- |
| `"full"` | The reusable unit is the producer's complete bound invocation, including its original location selection and other effective inputs. A downstream request for fewer rows preserves that scope. This is the conservative default. |
| `"per_location"` | A primary location's output can be computed and reused independently of the other requested primary locations, with all other effective inputs held fixed. |

`granularity` preserves the semantic distinction previously carried by `cache="full"` and `cache="per_location"`. It is not a new claim that those existing modes lacked that distinction.

Important consequences:

- `per_location` requires a primary location input and an actual independence guarantee.
- Lyra cannot reliably infer this guarantee from arbitrary Python, a schema, or the existence of a primary input.
- Missing locations may still be computed together in a batch. The output schema and recombination rules must be valid for that use.
- Independence from other primary locations does not imply independence from shared inputs. A change to a shared school table could invalidate every block's accessibility value.
- `granularity` does not select storage, eviction, persistence, or resource lifetime.
- There is no `granularity="off"`.
- Disabling reuse does not exempt a computation from stable logical-result contracts for the same declared identity and effective inputs.

The exact SDK treatment of location providers remains open; do not assume that a metric's granularity field applies unchanged to every provider interface.

### 1.3.B — Automatic session memory and one lookup procedure

**Decision:** Lyra manages bounded session memoization automatically. Users and plugin authors do not configure independent RAM and persistent cache policies.

With reuse enabled, evaluation uses this lookup order for each eligible computation unit.

1. Use a matching value in session memory if present.
2. On a memory miss, use a matching retained value in durable storage if present.
3. On a miss in both places, compute and validate the value.

Either lookup requires a complete value matching the effective inputs, including the relevant source context. If that match cannot be established, compute the unit. Items 1.4 and 1.5 cover how to establish equivalence and source validity. Loading a retained value into memory is an internal runtime choice.

Each session defaults to **256 MiB (268,435,456 bytes)** for reusable values in RAM, shared across its cache entries. To override the default locally, set the optional `session_cache_bytes` keyword on `LocalRunner(...)` or `LocalRunner.from_definitions(...)`. On a central deployment, set `session_cache_bytes` under `[worker]` in `lyra.toml`. Sessions inherit the runner's setting. Caller-held results and temporary spill files are outside this cache budget.

Estimate each computation unit's in-memory size once when considering it for admission. Include the key and per-entry bookkeeping, which matter for small per-location values. For tables, include column data, indexes, and variable-size values such as string contents and geometry coordinates. Keep the estimate with the admitted entry and use it for budget accounting through eviction.

When admitting a value would exceed the budget, evict the least recently used entries first. An individual computation unit larger than the entire budget skips cache admission, preserving the existing entries. It can still be used in the current evaluation and published under 1.3.C. Closing the session releases its remaining memo entries.

Use `collections.OrderedDict` and a running byte counter. A hit moves its entry to the most-recently-used end. For eviction, inspect the oldest entry. Track which live results need the value and remember verified durable references. Once the value is safe to release under 1.3.C, remove the entry and subtract its stored size. If a required spill fails, keep the entry and its size in the cache.

**Intervention membership checks.** A session can remember a successful check that all proposed additions are absent from the provider's base dataset and all proposed removals are present. Charge the entry to the same byte budget as other memo entries. A later evaluation with reuse enabled can skip that lookup only when the provider, source revision, and intervention match. If Lyra cannot establish the same baseline, it repeats the check. The evaluation report records whether the membership lookup was executed or skipped.

### 1.3.C — Transient evaluation and explicit durable publication

Call `runner.session()` with no arguments to open a session using the runner's configuration.

**Decision:** `session.evaluate(...)` is transient. By default it may reuse retained values and remember new values in session memory. Durable writes of evaluation artifacts belong to publication. This includes provider records, operation pairs, metric outputs, captured inputs, validation records, and the final report.

Only the open session that produced an `EvaluationResult` can publish it, via `session.publish(result)`. An open session raises `ValueError` if given a result from another session, even if both came from the same runner. Closing the originating session ends the opportunity to publish that evaluation and releases temporary data held solely for publication. Calling `evaluate()` or `publish()` on a closed session raises `RuntimeError`.

| Operation | Returns | Agreed behavior |
| --- | --- | --- |
| `session.evaluate(...)` | `EvaluationResult` | Reuse available values, compute misses, and return the transient evaluation. |
| `session.publish(result)` | `RunResult` | Accept a single `EvaluationResult` argument and publish it together with its supporting artifacts. |
| `runner.run(...)` | `RunResult` | Open a session, evaluate, publish, close the session, and return the published result. |

Both types expose `.tables` and `.report` for inspection and comparison. An `EvaluationResult` requires no store path. Its tables and report remain readable after session close for as long as the caller holds the result. The existing `RunResult` includes `.metadata.store_path` and confirms that publication succeeded. The published result can be retrieved after the session closes.

Complete retained computation values become available for future reuse automatically. Do not introduce a separate flag or index whose purpose is to make otherwise valid published values ineligible for reuse.

**Default retention.** Publication durably stores the selected evaluation's outputs, report, metadata, backing data for published references, and all complete reusable intermediate values computed or reused for that evaluation. These can include intermediate metric outputs, provider records, and operation correspondences. The publisher uses the same computation keys and durable store used for evaluation lookups and can reference a matching value already there. Completeness is assessed at the declared granularity. The default applies across client interfaces and also applies when `runner.run()` publishes its result.

For example, an HTTP client on a central deployment publishes `accessibility_score`, which uses the `travel_times` metric. A later Python or MCP request for `weighted_accessibility` can reuse those stored travel times when the effective inputs and source revision match. If the first client explores several scenarios and publishes only one, publication covers the intermediates used by that scenario. Values unique to the other trials stay transient.

**Atomic publication.** One SQLite transaction writes any missing intermediate values, final outputs, and other required backing data together with the report and result metadata. It references verified values already in the store. `publish()` returns a `RunResult` only after commit. If a write fails, the transaction rolls back all writes from that attempt. Other clients continue to see the previously committed data. The `EvaluationResult` and its supporting data remain available for retry in its open originating session.

Ownership guarantees:

- While its originating session is open, a transient result must retain, or have a way to materialize, the outputs and supporting data needed for publication, even after a later scenario runs in that session.
- Incidental memo-cache eviction must not make a valid result unpublishable.
- Memory eviction must never delete or invalidate a published result.
- References recorded in a successful publication must have the durable backing needed for later retrieval.

**Keeping a result publishable through eviction.** Each evaluation holds an ownership token and records the keys of the values it computes or reuses for publication. Each corresponding memo entry holds a weak reference to that token. On success, the returned `EvaluationResult` takes ownership of the token. At eviction, the session checks the entry's weak references to see whether a running evaluation or a caller-held result still needs the value.

| At eviction | Action |
| --- | --- |
| All owner tokens for the entry have expired | Drop the memo entry. |
| A token is live and a matching complete value is committed in the durable store | Keep the computation key as a reference and release the memo entry. Verify identity and completeness at the unit's declared granularity. Any future store cleanup must honor live references. |
| A token is live and eviction would discard the only copy | Preserve the unit in a session-owned temporary file before releasing the memory. Live results that need the same unit can share that copy. |

For a `full` metric, the unit is the complete bound invocation. For a `per_location` metric, check each primary location with its other effective inputs held fixed. If A and B are already durable and C exists only in the memo, only C needs a temporary copy to keep the result publishable.

Temporary files serve publication. Evaluation lookups continue to use session memory and the durable store as specified in 1.3.B. On the first spill, the session creates its own temporary directory. Spill files stay there until session close, when Lyra removes the whole directory, including on exceptional exit. Individual results can be discarded without a close call. Caller-held tables and reports remain readable after cleanup.

### 1.3.D — Explicit bypass with `reuse=False`

**Decision:** Both `session.evaluate()` and `runner.run()` take a keyword-only `reuse` argument that defaults to `True`. Set it to `False` to force a fresh computation, for example when checking that a metric produces the same result when its handler runs.

```python
result = session.evaluate(metric, inputs=inputs, reuse=False)
```

- Bypass reusable computed values from earlier evaluations throughout the requested dependency graph, including provider records, operation pairs, and metric outputs in session memory or durable storage.
- Perform intervention membership checks afresh. As with computed values, keep that evaluation's validation outcomes out of the session memo.
- Do not admit newly computed values from this evaluation to the session's reusable working set.
- Still share a dependency's computed result among its consumers within this evaluation.
- Still reuse eligible connections and resources established under 1.2.

Explicitly publishing that result retains its complete reusable values under the same default as any other publication. The bypass applies to reuse during evaluation.

### 1.3.E — `.run()` is the ordinary single-run interface

**Decision:** For a single metric, `runner.run()` and `session.evaluate()` accept the same arguments. The first argument is the metric name. The keyword-only arguments are `inputs=None`, `parameters=None`, `interventions=None`, and `reuse=True`. The runner passes all five arguments to the session and publishes the result.

```python
def run(self, metric, *, inputs=None, parameters=None, interventions=None, reuse=True):
    with self.session() as session:
        result = session.evaluate(
            metric,
            inputs=inputs,
            parameters=parameters,
            interventions=interventions,
            reuse=reuse,
        )
        return session.publish(result)
```

- `.run()` returns the published `RunResult`.
- It returns successfully only after publication succeeds.
- It is the default in introductory documentation and single-run examples.
- Explicit sessions are introduced for multiple alternatives or selective publication.

Example progression:

```python
# Ordinary use: evaluate one analysis and retain its result.
saved_result = runner.run(metric, inputs=inputs)
```

```python
# Exploration: evaluate alternatives and retain the chosen result.
with runner.session() as session:
    result_a = session.evaluate(metric, inputs=inputs, interventions=interventions_a)
    result_b = session.evaluate(metric, inputs=inputs, interventions=interventions_b)
    saved_result = session.publish(result_a)  # A can still be selected after B runs.
```

### 1.3.F — Accepted tradeoff

An unpublished intermediate can accelerate later evaluations while it remains in the session memo. Eviction or session close ends that memo entry's availability for reuse. A transient result's access to data needed for publication is a separate lifetime under 1.3.C.

Cross-session reuse is limited to complete computation values that were actually retained. Automatic durable caching of every potentially useful speculative computation is deliberately excluded from this first design.

Checkpointing or broader retention can be considered later if measured workloads justify them. They are not commitments for Phase 1.

### Why this design was selected

The earlier design exposed overlapping memory and persistent cache modes and complicated their interaction with publication. The accepted interface gives each action a clear purpose: reuse previous work when evaluating, retain selected results when publishing, and make the common single-run case convenient.

### Open implementation questions

- How publication shares its transaction across the existing typed storage and completeness checks.
- Durable ownership, deletion, reference management, and collection of unreferenced artifacts.
- How the current provider caching controls are removed or translated without introducing new storage policies for authors.
- How the runtime propagates the agreed `reuse` behavior through dependency execution.

## 1.4 — Refine scenario and computation identity

**Status:** The existing key construction is the baseline assessed in 1.1. Refinements to scenario equivalence and invalidation remain proposals.

### Intended purpose

Allow genuinely equivalent computations to share values while ensuring that changed effective inputs invalidate dependent work. Operational identifiers and scenario labels should not unnecessarily determine value identity.

### Topics to resolve

- Whether equivalent intervention contents under different labels should produce the same relevant computation identities.
- How to represent baseline state, additions, removals, attributes, parameters, and dependency identities.
- How to avoid invalidating unrelated work without asserting unsupported locality.
- How identity construction scales to large candidate universes and many neighboring scenarios.
- How to keep computation identity separate from execution provenance and retained-result ownership.

The existing canonical finite-JSON encoding and `value_key()` remain the baseline under 1.1. The representation of intervention equivalence and any finer invalidation algorithm remain open. The accepted interface in 1.3 can use conservative identities in the meantime.

## 1.5 — Establish stable source data and snapshot contracts

**Status:** Proposed; detailed decisions open.

### Intended purpose

Make it clear which underlying data an evaluation uses and when a retained value remains valid. Session lifetime alone must not imply that live external data has stopped changing.

### Topics to resolve

- Representation of source versions and revisions.
- Fixed source versions versus explicit snapshots or transactions.
- Detection or treatment of changes during a session.
- Responsibilities of provider authors and external services.
- Interaction among declared origins, computation identities, reproducibility, and publication provenance.

No universal database snapshot mechanism, source refresh policy, or automatic change-detection guarantee has been selected.

## 1.6 — Support multi-target evaluation

**Status:** Proposed; detailed decisions open.

### Intended purpose

Evaluate several requested outputs over their shared dependency closure in one evaluation. This can support ordinary analyses with multiple outputs and later support objectives and constraints that depend on different metrics.

### Topics to resolve

- Public request and result shape for multiple targets.
- Binding and deduplication when the same metric appears with different parameters or input selections.
- Failure and partial-result behavior.
- Publication of several outputs from one evaluation.

No finalized multi-target API has been accepted.

## 1.7 — Preserve semantic safeguards; make acceleration optional

**Status:** The correctness guarantees identified in 1.1 and the granularity contract in 1.3.A carry forward. Changes to selector support and optional acceleration hooks remain proposals.

### Intended purpose

Keep the generic evaluator correct while leaving room for optional, justified acceleration. Plugin authors should not need a new operations DSL or a manually implemented optimizer to participate.

### Recorded direction

- Preserve appropriate schemas, ownership checks, dependency validity, and mutation isolation.
- Treat primary-location independence as an explicit semantic contract.
- Do not infer affected locations or geographic locality from the output type alone.
- Assess optional locality hints, prepared structures, delta evaluation, or other accelerators separately from the generic execution path.

### Open

- Which restrictions, including managed-selector limits, warrant changes that preserve the correctness guarantees in 1.1 and 1.3.
- Whether any optional acceleration hooks are needed in Phase 1.
- Their validation obligations and fallback behavior.

Permission to make breaking changes does not itself select a weaker correctness contract.

## 1.8 — Define benchmarks and completion criteria

**Status:** Proposed; detailed decisions open.

### Intended purpose

Establish that the groundwork improves repeated evaluation while preserving correct results, isolation, and publication behavior.

### Candidate checks, not a finalized test plan

- Cold versus repeated evaluations, with resource setup measured separately from data acquisition and metric execution.
- Repeated identical scenarios, changed scenarios, and changes to shared dependencies.
- Overlap handling. While A is in cleanup, a second call on its session is rejected. After A finishes successfully, the same session can evaluate B.
- Whole-invocation and per-location reuse behavior.
- Isolation of overlays and temporary state between evaluations. With fixed inputs and source data for B, compare B's result after A with B's result in a fresh session.
- Partial staging failure. Using an in-process backend fake, fail A after its first staging object is created, verify that object is released, then compare B in the same session with B in a fresh session.
- Partial resource setup failure. Use a fake that acquires a handle and then raises. Verify cleanup is attempted for it and previously opened resources, the session rejects further evaluations, and the setup error reaches the caller even if cleanup also raises.
- Session teardown. Use a provider that needs its dependency during cleanup. Check that a single close failure reaches the caller with its resource name, multiple close failures are grouped, and an earlier evaluation error remains primary with a note for each cleanup failure.
- Transient evaluation versus publication, including `reuse=False`.
- Intervention validation reuse. With a versioned in-process provider, two metrics can share a successful membership check for the same intervention. A changed baseline or `reuse=False` forces a fresh lookup.
- Selective publication across sessions. Publish one of two evaluated scenarios. In a fresh session with the same store, a different target can reuse a matching intermediate from the selected scenario. An intermediate unique to the unpublished trial still requires computation.
- Publication of a transient result after memo eviction, and retrieval of a published result after the session closes.
- Shared intermediates. Discard A while B still depends on the same value, evict it from memory, and publish B. Verify the session removes its spill directory on normal and exceptional exit.
- Read a transient result's tables and report after session close. Verify that a different session from the same runner rejects an attempt to publish that result.
- Cleanup after evaluation failure. For publication, inject a report-write failure after a new intermediate has been written. Verify that the result and new intermediate are absent, previously committed values remain readable, and the same session can retry successfully.
- Memory growth and bounded memoization over many evaluations.
- Repeated hits on small per-location entries, and eviction of a large full-invocation table both with a verified durable copy and with a required spill. Compare execution time and peak memory.
- Repeated forward evaluations over a large allowed intervention universe, using representative selections as inputs.

Benchmark fixtures, quantitative targets, instrumentation, and the final completion gate remain open. No benchmark or test result is claimed by this ledger.

# Phase 2 — What to implement and what to reuse for optimization

**Status:** Broad direction accepted; detailed architecture remains open. The original headings and recommendations are restored below. Notes labeled **Reconciliation with accepted decisions** explain how the later Phase 1 decisions constrain those recommendations.

The original division of responsibility is:

> **Lyra owns intervention semantics and integration. Established tools provide search algorithms, constraint solving, storage primitives, and execution infrastructure.**

## 2.1 Component-by-component ownership

**Status:** The ownership principle and the balance of custom moves with reused search machinery are accepted directions. The individual contracts and integrations below remain proposals unless already settled in Phase 1.

### Original ownership proposal

| Component | Reuse | Lyra implements |
| --- | --- | --- |
| Candidate ingestion | Existing location schemas, Pandera/Pydantic, Arrow/data loaders | Immutable allowed-action catalog and references |
| Proposal representation | Python/NumPy containers | Canonical selections, addition/removal semantics, identity |
| Scenario evaluation | The improved forward runtime | Adapter returning objective and constraint results |
| Objective | User's ordinary Python callable | Invocation, finite-value validation, result identity |
| Simple constraints | Existing numerical/data operations | Small schema and fast checks for counts, totals, exclusions |
| Difficult feasibility and repair | **OR-Tools CP-SAT**, where appropriate | Translation of supported constraints and neighborhood boundaries |
| Main search loop | **`alns`** | State adapter and configuration |
| Acceptance and adaptive operator selection | **`alns.accept`, `alns.select`** | Selection of suitable supplied strategies |
| Search moves | NumPy sampling and existing spatial indexes | Add/remove/swap/group-replacement operators |
| Evaluation caching | Lyra's value identities and stores; optionally `cachetools` | Keys for matching forward computations (1.3) and, separately, duplicate proposals (2.6) |
| Local concurrency | Standard-library executors | Worker/session initialization and bounded submission |
| Background jobs | Existing RQ/Valkey integration | Optimization job lifecycle and checkpoint meaning |
| Budgets and cancellation | Standard timing/concurrency mechanisms | Admission, accounting, and in-flight-work policy |
| Results and diagnostics | Existing reports and logging; ALNS statistics | Best verified feasible plan, constraint results, search history |

This leaves meaningful application code in Lyra while reusing general-purpose infrastructure.

### Reconciliation with accepted decisions

- In the evaluation-caching row, the forward runtime reuses individual computation values under 1.3. Recognizing a duplicate proposal and reusing its score and feasibility belongs to the proposed optimizer layer in 2.6.
- The adapter needs objective and constraint inputs for the same proposal and source context. Item 1.6 owns the open question of how callers request multiple graph targets.
- The original proposal listed `cachetools` as an option. The forward session cache uses `collections.OrderedDict` under 1.3.B. The optimizer's score memoization remains open under 2.6.
- Ordinary Python plugin metrics remain supported. The optimizer adapter belongs to Lyra.

### Open

- Candidate identifiers and validation, immutable action-catalog representation, and addition/removal conflicts.
- Canonical proposal state and its relationship to the identities in 1.4 and source context in 1.5.
- Objective and constraint callable contracts, stable identities, finite-value handling, and failure behavior.
- The supported simple-constraint vocabulary and the boundary between cheap checks and graph-dependent constraints.
- Result, diagnostic, and search-history formats, including how to report the best verified feasible plan or that none was verified within the budget.

## 2.2 Use ALNS for the search machinery

**Status:** ALNS is the accepted initial direction. The operator portfolio, adapter specification, strategy choices, and dependency version are not finalized.

### Original proposal

Use ALNS for the loop, acceptance criteria, adaptive operator selection, stopping criteria, and statistics. Lyra supplies a state, an initial solution, and destroy/repair operators. The original reference was the [ALNS 7.0.0 template documentation](https://alns.readthedocs.io/en/latest/setup/template.html).

The proposed initial operator portfolio is small:

- One-for-one swaps.
- Several-for-several replacements.
- Additions/deletions when cardinality can vary.
- Spatially grouped replacements.
- Constraint-preserving or constraint-repaired completion.

Spatial grouping can reuse the Shapely stack. The original proposal was to build an `STRtree` once for a fixed candidate universe and use its spatial and nearest queries, with Lyra translating query results into intervention changes. The original reference was the [Shapely 2.2.0 STRtree documentation](https://shapely.readthedocs.io/en/stable/strtree.html).

Avoid exhaustive marginal evaluation inside an operator. A greedy repair that runs the full graph for every possible insertion can consume the evaluation budget. The proposed approach uses bounded candidate samples and explicit evaluation limits.

### Keep ALNS-specific details inside the adapter

The original integration guidance was:

- `objective()` returns a cached scalar from a completed evaluation, rather than triggering a new graph evaluation on every call.
- Maximization can use negative utility internally.
- Operators create a fresh small selection state while sharing immutable study data.
- The stock loop is synchronous; parallelism belongs inside evaluation/repair or across independent restarts.
- In the proposed adapter, the initial state and each candidate handed to ALNS must already satisfy all applicable hard constraints. Operators may generate, repair, or discard infeasible trials before that point.

The original analysis identified a specific integration hazard: ALNS can classify an objective improvement as `BETTER` or `BEST` after calling the acceptance function, so a rejecting acceptance callback alone is not a sufficient hard-feasibility gate. Preserve this as an adapter verification requirement against the version eventually selected. Original source: [ALNS implementation](https://github.com/N-Wouda/ALNS/blob/master/alns/ALNS.py).

These details belong in a tested Lyra adapter; plugin authors should not need to know them.

### Reconciliation with accepted decisions

When a trial needs graph evaluation, the optimizer uses transient `session.evaluate(...)`. It can reject a trial on a cheap constraint or, under the 2.6 proposal, reuse a valid score and feasibility result without invoking the evaluator. Explicit publication retains selected evaluations. The ordinary single-run interface remains `runner.run(...)`.

An ALNS state's already-computed scalar and broader duplicate-proposal score reuse in 2.6 are related implementation concerns, but neither requires a public RAM/disk policy matrix.

### Open

- The initial solution strategy and exact first operator portfolio.
- Sampling and neighborhood sizes, candidate rankings, and operator evaluation limits.
- Acceptance and operator-selection strategies, random seeds, stopping rules, and reproducibility.
- Exact state immutability, objective conversion, and feasibility-admission contracts.
- The library version and tests that verify its integration behavior.

## 2.3 Use a solver for difficult repair

**Status:** Proposed optional capability. CP-SAT integration is not a Phase 1 requirement or a finalized dependency choice.

### Original proposal

For exactly-k selection without additional restrictions, sampling and swaps can suffice. A solver becomes useful as constraints interact.

OR-Tools CP-SAT was proposed for Boolean selections with integer counts, budgets, capacities, exclusions, and implications, using its distinct feasibility statuses and time limits. Original reference: [OR-Tools CP-SAT documentation](https://developers.google.com/optimization/cp/cp_solver).

Lyra translates supported constraint descriptions into a solver model. For neighborhood repair, most incumbent decisions can remain fixed while the solver changes a selected neighborhood. Contributions from the fixed decisions must still be included.

The repair objective can favor proximity to a proposed selection or a cheap candidate ranking. Before ALNS admission, Lyra must establish the user's objective value and verify every applicable hard constraint, including any omitted from the repair model. Matching evaluation results can supply the graph-dependent values.

The original proposal specifies three boundaries:

1. **CP-SAT constraints require integer coefficients.** Use meaningful units or faithful scaling; arbitrary rounding changes the problem.
2. **A callback constraint is not automatically solver-encodable.** Outcome constraints still require graph evaluation unless an explicit formulation exists.
3. **A repair result describes the repair problem.** Failure to find a feasible neighborhood does not prove the full problem infeasible.

Lyra implements translation and verification; OR-Tools performs the combinatorial constraint solving.

### Open

- The supported constraint schema and translation rules.
- Scaling, units, solver limits, and treatment of each solver status.
- Neighborhood construction, fixed-decision accounting, and repair objectives.
- Handling of graph-dependent constraints, failed repair, and lack of a verified feasible solution.

## 2.4 Reuse the current job infrastructure and standard concurrency tools

**Status:** Proposed deployment and concurrency approach. Job, worker, session, and checkpoint contracts remain open.

### Original proposal

Reuse the existing RQ worker path and RQ/Valkey integration to host an optimization run or independent restart. Original reference: [RQ documentation](https://python-rq.org/docs/).

The proposed initial deployment model is:

- For sequential search, one background job owns a longer-lived evaluation session and performs a search or restart.
- Use the existing job infrastructure to report progress. The proposal also calls for selected optimizer checkpoints, whose contents and storage contract remain open.

For local parallelism, reuse standard-library `concurrent.futures` thread or process executors. Workers initialize their own suitable sessions and receive small proposal descriptions. Do not pass live database handles or arbitrary mutable execution state between processes. Original reference: [Python 3.11 concurrent.futures documentation](https://docs.python.org/3.11/library/concurrent.futures.html), originally cited as Python 3.11.18.

Start with sequential repeated evaluation, then add concurrency where measurements justify it. Threads, processes, and separate queued restarts suit different metric workloads and resource-safety constraints.

A distributed workflow framework remains an option if a deployment needs it. Such a framework would still need Lyra's scenario identity, snapshot consistency, and reuse semantics.

### Reconciliation with accepted decisions

- Progress events and logs do not imply durable retention of every candidate's provider or metric values.
- Selected evaluated results use explicit publication under 1.3.
- An optimizer checkpoint may also need optimizer-specific state. Its contents, retention, and API remain open; `publish(result)` has not been declared a complete optimizer-checkpoint API.
- Checkpointing is a Phase 2 topic, not a new Phase 1 requirement.
- Overlapping evaluations require separate sessions under 1.2. Separate sessions isolate resource instances. Plugins that mutate process-global state also need synchronization or separate processes. Source snapshot guarantees remain under 1.5.

### Open

- Job and restart ownership, worker initialization, session lifetime, and resource isolation.
- Whether measurements justify threads, processes, independent queued restarts, or another execution model.
- Bounded submission, cross-worker reuse, and source consistency across workers.
- Progress, selected-result publication, checkpoint contents, resume behavior, and cleanup.

## 2.5 Keep evaluation budgets in Lyra

**Status:** Original proposal recorded; exact accounting and cancellation contracts remain open.

### Original proposal

ALNS runtime, iteration, and no-improvement stopping criteria govern the search loop. One repair operation may perform several graph evaluations, so loop stopping is not a complete evaluation budget. Original reference: [ALNS 7.0.0 stopping-criteria documentation](https://alns.readthedocs.io/en/latest/api/stop.html).

The proposed Lyra accounting distinguishes:

- Proposed selections.
- Graph evaluation requests.
- Duplicate proposals served by valid score and feasibility results, if 2.6 is implemented.
- Forward computation units reused under 1.3, including hits in evaluations that also have misses.
- Scenario evaluations that require new computation.
- Individual metric executions.

Check the relevant budget before launching expensive work, including initialization and repair. The exact units charged to a user's budget have not been selected.

Cancellation also needs an explicit meaning. Stopping admission of new evaluations is different from forcibly interrupting an arbitrary running Python computation. Standard executor cancellation does not stop already-running tasks. Original reference: [Python concurrent.futures documentation](https://docs.python.org/3.11/library/concurrent.futures.html).

Lyra owns the accounting because it knows what work should count and which work can safely be abandoned.

### Open

- User-facing budget types, units, limits, and accounting rules.
- How score reuse, metric reuse, retries, failed evaluations, initialization, and repair are counted.
- Admission and reservation rules when work is concurrent.
- In-flight-work policy at a deadline or cancellation request, including whether results already being computed are collected or discarded.
- Progress reporting and behavior when a budget ends before any feasible plan is verified.

## 2.6 Keep evaluation caching distinct from score caching

**Status:** Original architectural proposal recorded; score-reuse contracts have not yet been reviewed in detail. The accepted storage and publication behavior in 1.3 still applies.

### Original proposal

The forward runtime reuses metric outputs according to computation inputs and identities. The optimization layer may additionally reuse an already-computed score and feasibility result for an identical proposal under the same evaluation context and objective/constraint definitions:

```text
proposal + evaluation context + objective/constraint definition
    → score and feasibility
```

A valid hit can satisfy a score and feasibility request without a new graph evaluation. If the optimizer also needs to publish the selected evaluation, it needs a publishable result under 1.3.C. A scalar and a feasibility verdict alone do not supply the evaluated outputs or their provenance.

A new population-weighting objective should be able to reuse existing metric outputs when it does not change their inputs. Objective identity therefore belongs in the score-reuse key, not indiscriminately in every upstream metric key. A new objective may require additional target outputs; that does not invalidate existing matching computation values.

This separation supports the optimizer consuming a general evaluation session.

### Reconciliation with accepted decisions

**This section distinguishes two kinds of reusable values, not two independently configurable storage tiers.**

- Forward values include provider records, location-operation correspondences, and metric outputs.
- Optimizer scores and feasibility results additionally depend on the objective, constraints, proposal, and evaluation context.
- The distinction does not restore independent RAM/durable-cache controls or automatic persistent writes during ordinary evaluation.
- The scope, bounds, and retention of score memoization are still open. No separate persistent score cache has been approved.
- Do not assume stable identities for arbitrary Python callbacks can be inferred automatically. The required objective and constraint identity contract remains to be designed.

### Open

- Canonical proposal and evaluation-context keys, including relevant source versions and definitions.
- Objective and constraint identities and stability contracts.
- Scope, memory bounds, admission, and lifetime of score reuse.
- Whether and how the optimizer exposes a recomputation request that bypasses score reuse. Section 1.3.D defines what `reuse=False` requires when the forward evaluator is invoked.
- Whether score/feasibility data is included in a publication or a future optimizer checkpoint, and what is required to validate it on reuse.

## Deferred alternatives outside the original 2.1–2.6 outline

Bayesian optimization, including approaches that use a graph of black boxes, and exact or symbolic composition remain recorded alternatives for later exploration. They are not the initial implementation direction and do not justify a mandatory custom operations library.

This preserves the earlier `OPT-ADVANCED` note without inventing an original section 2.7. No claim has been made that an arbitrary Python metric graph can automatically be solved exactly.

# Superseded Proposals

These entries remain in the ledger to prevent their accidental reintroduction as accepted requirements.

| Earlier proposal | Current disposition |
| --- | --- |
| Default custom resources to one instance per evaluation and offer `lifetime = "session"` as an opt-in | Section 1.2 gives `BaseIO` a session lifetime and requires safe reuse across successive evaluations. |
| Forbid all state on `BaseIO` resources | Section 1.2 permits reusable infrastructure and requires each evaluation's logical result to be independent of earlier scenarios. |
| Require authors to use a custom library of reusable mathematical operations | Rejected as the general authoring model; keep ordinary Python metrics. |
| Keep both author-facing `cache` and `granularity` | Superseded; `granularity` replaces the semantic computation field. |
| Expose independent RAM and persistent cache policies | Superseded; session memory is automatic, and publication owns durable retention. |
| Make `read_write` / `read_only` / `off` the main execution interface | Superseded by transient evaluation, explicit publication, and a reuse bypass. |
| Interpret `read_only` as prohibiting new session memo entries or promotion of retained values into RAM | Superseded; transient evaluation may remember values in session memory. |
| Automatically persist computed provider/metric values whenever reuse is enabled | Superseded; permission to reuse does not imply a durable write. |
| Retain intermediate values only when needed to reopen the final result | Publication also retains the selected evaluation's complete reusable intermediates for later requests. |
| Keep published values ineligible for reuse through a separate cache-eligibility switch | Superseded; complete valid retained computation values are automatically reusable. |

# Open-Decision Register

| Reference | Decision still needed | Relationship to accepted work |
| --- | --- | --- |
| 1.3 / lifecycle | Durable ownership, reference management, and deletion | Publication commits in one SQLite transaction. After rollback, the open originating session can retry. |
| 1.3 / providers | Exact provider-facing contract changes | Avoid adding storage policy declarations for authors |
| 1.4 | Intervention equivalence and finer invalidation | Builds on the canonical computation key retained in 1.1 |
| 1.5 | Stable source/snapshot policy | Resource reuse alone is insufficient |
| 1.6 | Multi-target API and execution semantics | Proposed, not finalized |
| 1.7 | Changes to restrictions, optional accelerators, validation, and fallback | Existing safeguards and declared independence remain requirements |
| 1.8 | Benchmarks and acceptance criteria | No results or quantitative targets established |
| 2.1 | Candidate, proposal, objective, constraint, and result contracts | Ownership direction does not settle the interfaces |
| 2.2 | ALNS adapter, operators, strategies, initialization, and integration tests | ALNS direction accepted; implementation details open |
| 2.3 | Constraint translation and optional solver-assisted repair | CP-SAT is a proposed tool, not a Phase 1 dependency |
| 2.4 | Job/worker ownership, concurrency, progress, checkpoints, and resume | Must respect transient evaluation and explicit publication |
| 2.5 | Budget accounting, admission, cancellation, and in-flight work | Search-loop stopping alone does not define the budget |
| 2.6 | Score identities, memoization scope, and retention | Different reusable values do not imply separate storage-tier policies |

# Evidence and Maintenance

## Decision basis

This ledger records the design discussion through 2026-11-30. The accepted decisions include the session lifetime and isolation contract for `BaseIO` in 1.2 and the use of `.run()` for ordinary single-run examples in 1.3.

The user supplied the original Section 2 text on 2026-11-30. It is the source for the restored 2.1–2.6 headings, ownership table, technical recommendations, and linked references. Those references are preserved from the original proposal; this update does not select library versions or claim a new dependency audit. Reconciliation notes apply decisions already accepted under 1.3 and do not silently approve the remaining Phase 2 proposals.

The repository observations below describe [commit `16ed7c6`](https://github.com/RodolfoFigueroa/Lyra/commit/16ed7c6586f3a0c4113ff6a805c2575c31075278).

- [`src/lyra/runtime/reuse.py`](src/lyra/runtime/reuse.py) couples reuse permission to publication through `publication_required()`.
- [`src/lyra/runtime/execution.py`](src/lyra/runtime/execution.py) uses that decision when computing and publishing metric outputs.

The accepted design in 1.3 deliberately removes that coupling. The 1.1 component inventory cites repository paths inspected at the same commit on 2026-11-30. Other roadmap descriptions summarize the earlier analysis.

## Resolved outline gap and temporary-label mapping

**OUTLINE-2 resolved on 2026-11-30:** The user supplied the original Phase 2 outline. The temporary labels are no longer active roadmap headings.

| Former temporary label | Restored location |
| --- | --- |
| `OPT-SPEC` | 2.1; constraint formulation also 2.3 |
| `OPT-EVAL` | 2.1 and 2.6 |
| `OPT-MOVES` | 2.2; solver-assisted repair also 2.3 |
| `OPT-ALNS` | 2.2 |
| `OPT-FEASIBILITY` | 2.3; ALNS feasibility-admission guidance also 2.2 |
| `OPT-SCALE` | 2.2 bounded sampling/indexes, 2.4 concurrency, and 2.5 budgets |
| `OPT-OPERATIONS` | 2.1 results/diagnostics, 2.4 jobs/checkpoints, and 2.5 budgets/cancellation |
| `OPT-ADVANCED` | Unnumbered deferred-alternatives note after 2.6 |

## Update rules

1. Preserve original roadmap identifiers when they are known. Do not silently renumber items.
2. Record an accepted decision in its owning item, with its rationale and remaining implementation questions.
3. Move displaced proposals into the superseded record instead of leaving contradictory active requirements.
4. Keep design acceptance separate from implementation and verification status.
5. Preserve the resolved Phase 2 mapping above as history; use the restored 2.1–2.6 identifiers for future decisions.
6. Update this file in place as the discussion continues.

## Change log

| Date | Change |
| --- | --- |
| 2026-11-30 | Created the initial ledger. Recorded accepted session, granularity, transient evaluation, publication, reuse-bypass, and `.run()` decisions. Marked remaining roadmap decisions open and the original Phase 2 numbering unresolved. |
| 2026-11-30 | Restored original sections 2.1–2.6 from the user's supplied text, preserved the ownership table and technical recommendations, and resolved OUTLINE-2. Reconciled evaluation reuse, score reuse, optimizer trials, and checkpoints with the accepted transient-evaluation/publication model. Split the Phase 2 open-decision register into the six original items and recorded the former-label mapping. |
| 2026-11-30 | Completed the source-based assessment for 1.1 at commit 16ed7c6586f3a0c4113ff6a805c2575c31075278. Recorded keep/refactor/replace/add scope, hidden write paths, ownership traps, and safeguards to preserve. Removed 1.1 from the open-decision register; detailed contracts remain under their existing items. No implementation or test execution is claimed. |
| 2026-11-30 | Reconciled scenario isolation with source validity, and bounded memo reuse with result ownership. Aligned the roadmap and open register with the existing identity and correctness requirements. Clarified feasibility checks, score reuse, publication, and budget accounting in the optimizer proposals. |
| 2026-11-30 | Accepted session lifetime for built-in and custom `BaseIO` resources without an author-facing opt-in. Recorded the scenario-isolation rule and its behavioral check in 1.2 and 1.8. |
| 2026-11-30 | Accepted lazy, evaluation-owned provider overlays and cleanup on success or failure. Recorded DuckDB and PostGIS cleanup, retirement of connections left in an uncertain state, and a partial-staging regression check. |
| 2026-11-30 | Accepted one active evaluation per session, including cleanup, with immediate rejection of overlapping evaluation calls. Recorded the implication for parallel workers in 2.4. |
| 2026-11-30 | Accepted session closure after `BaseIO.setup()` raises, cleanup of partially initialized and previously opened resources, and preservation of the setup error. Retries use a fresh session. |
| 2026-11-30 | Settled 1.2. Session teardown closes resources in reverse acquisition order, attempts every close, and reports all cleanup errors while preserving an earlier setup or evaluation failure. |
| 2026-11-30 | Accepted the same single-metric arguments for `runner.run()` and `session.evaluate()`, including keyword-only `reuse=True`. Result types and exception contracts remain open. |
| 2026-11-30 | Accepted `EvaluationResult` for transient evaluation and the existing `RunResult` for successful publication. Both expose tables and a report. Publication of an `EvaluationResult` after session close remains open. |
| 2026-11-30 | Settled transient result lifetime. Tables and reports remain readable after session close. Only the open originating session can publish its result. |
| 2026-11-30 | Accepted `ValueError` for publishing another session's result through an open session and `RuntimeError` for evaluation or publication on a closed session or a second overlapping evaluation. |
| 2026-11-30 | Accepted `runner.session()` with no arguments, inheriting the runner's configuration, and `session.publish(result)` with the selected `EvaluationResult` as its sole argument. |
| 2026-11-30 | Settled 1.3 / API. Recorded the original exception for a single close failure, an `ExceptionGroup` for multiple close failures, and resource-specific notes on a primary setup or evaluation error. |
| 2026-11-30 | Accepted a single publication default across client interfaces. Publishing a selected evaluation retains its complete reusable intermediates for later requests. Evaluation alone stays transient. |
| 2026-11-30 | Settled eviction behavior for publishable intermediates. Use a verified durable value or preserve the last needed copy in temporary storage at the declared granularity. Session close cleans up spill files. |
| 2026-11-30 | Accepted a per-session byte budget configured through `session_cache_bytes` on local runners and in the worker configuration. Recorded least-recently-used eviction and the oversized-entry rule. The numeric default remains open. |
| 2026-11-30 | Set the default `session_cache_bytes` to 256 MiB for both local and centrally deployed sessions. |
| 2026-11-30 | Accepted one in-memory size estimate per cache admission, including table indexes, string contents, and geometry coordinates. Cache hits reuse the stored estimate. |
| 2026-11-30 | Selected `collections.OrderedDict` with a byte counter for the forward session cache. Count key and entry overhead, preserve the value on spill failure, and benchmark small-entry hits and large-table evictions. |
| 2026-11-30 | Settled 1.3 / memory. The bounded session cache may reuse a successful intervention membership check for the same provider, source revision, and intervention. An uncertain baseline or `reuse=False` requires a fresh check. |
| 2026-11-30 | Accepted weak ownership-token references for deciding when an evicted value needs a spill. The session creates its temporary directory on first spill and removes it at close. |
| 2026-11-30 | Accepted one SQLite transaction per publication. Missing values, the report, and result metadata commit together. A rolled-back write leaves the evaluated result available for retry in its open session. |
