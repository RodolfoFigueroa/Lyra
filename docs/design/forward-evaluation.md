# Phase 1 — Forward evaluation

Build a forward evaluator that is useful independently of [optimization](optimization.md). It must support general graphs of ordinary Python metrics. Lyra owns generic execution and reuse. Closed-alpha status with no clients or deployments permits breaking changes without compatibility layers or migrations. School accessibility is an example of a shared dependency, not a constraint on graph shape.

**Accepted** describes a design commitment. **Assessed** identifies implementation scope from code inspection. **Proposed** identifies a direction still under discussion. These statuses apply to the design, independently of implementation progress. Terms are defined in the [Lyra glossary](../../GLOSSARY.md).

## 1.1 — Dependency and reuse foundations

**Assessed.** The following inventory describes [the main-branch revision inspected on 2026-11-30][revision]. It establishes which boundaries must change to deliver 1.2 and 1.3. Each source link identifies the inspected code.

| Component | Scope of work and guarantees |
| --- | --- |
| [Catalog][catalog], [graph][graph], [bindings][bindings] | Keep resource-free catalog compilation, graph closure, cycle checks, named-output bindings and operation lineage. Carry granularity into partition planning. A smaller consumer request preserves the original producer binding. |
| [Computation identity][identity] | Keep canonical finite-JSON validation, `ComputationIdentity` and `value_key()`. Effective inputs determine identity. The execution reuse flag leaves the key intact. |
| [Invocation][invocation], [native inputs][native-inputs], [SDK results][sdk-results] | Keep parameter and dependency validation, exact named outputs, output ownership, schema and serialization checks, and detached frames. Extend mutation isolation to memoized values exposed to callers and handlers. |
| [Metric declarations][scope], [decorators][plugin], [manifests][manifests], [node declarations][declarations], [native bindings][native] | Replace the computation cache field throughout the SDK, intermediate declarations, manifests and bound demands. Preserve output ownership independently. The provider interface remains open. |
| [Resource scope][resources] | Activation currently closes initialized resources on exit. Separate invocation context binding from final disposal while preserving lazy acquisition, dependency injection, configuration checks, partial setup cleanup and error attribution. |
| [Managed providers][managed], [location resolution][locations], [Parquet][parquet], [PostGIS][postgis] | A managed provider can retain its first effective relation until close. Reuse eligible base relations and connections, and give each evaluation its own overlay, staging and fresh resolver. The resolver's provider-ID key alone cannot identify records across scenarios. |
| [Acquisition][acquisition], [intervention validation][validation], [input capture][capture], [location inputs][location-inputs] | Preserve exact IDs, base membership, schema and intervention checks. Capture owned provider records, input selections and validation evidence for later publication without writing during evaluation. |
| [Metric tables][tables], [provider records][records], [operation pairs][pairs], [SQLite store][sqlite] | Reuse typed serialization, immutable values, completeness metadata, correspondence checks and transactions. A lookup against an absent store must return a miss without creating the store. |
| [Graph execution][execution], [local runner][local], [worker][worker] | Preserve per-evaluation bookkeeping. Move durable materialization into publication, including writes midway through execution. Adapt the worker's publication callback so a successful terminal job still has a committed result. |
| [Results][results], [reports][reports], [result descriptions][descriptions], [retrieval][store] | Existing run metadata requires a store path, and the metadata publisher assumes previously retained backing values. Give transient results owned outputs and finalized observations. Check output, report and input consistency when publishing and preserve plugin-independent retrieval. |
| [Reuse policy][reuse] | `publication_required()` currently returns `required or reuse_allowed(policy)`. Remove that coupling for metric values, operation pairs, provider inputs and validation records as well as final results. |
| [Execution state][execution] | Add a bounded cross-evaluation working set outside `RunState`. Preserve dependency sharing and cleanup within each evaluation. Require complete identities and isolation at both boundaries. |

Preserve the distinction between unknown membership and a successfully computed empty selection or partition. Retain geometry and CRS checks, complete selector membership, output inventories, completion counts and dependence on shared inputs. Existing [managed-selector restrictions][selector] suffice for this work. Follow the [behavioral testing policy](../../AGENTS.md) when relocating assertions to the new lifecycle boundaries.

## 1.2 — Session ownership and isolation

**Accepted.** A session sets up each built-in or custom `BaseIO` resource on first use and owns it until close. There is no public lifetime setting. One evaluation may be active per session. A second `evaluate()` during execution or cleanup immediately raises `RuntimeError`, and the first evaluation continues. [Resource ownership decision](../adr/0001-session-resource-ownership.md)

For the same effective inputs and source data, B after A must give the same logical result as B in a fresh session. Authors can retain infrastructure such as a pool, a DuckDB backend or an index over fixed data. Each evaluation owns its effective relations, location resolver, overlays, temporary objects, transactions, reports, errors and bookkeeping. A reused connection alone establishes neither query-result validity nor a source snapshot.

- Build each managed provider overlay on first use within an evaluation. Register cleanup as soon as each staging object exists, before loading rows or creating another object. Existing resource hooks suffice for authors.
- For DuckDB, unregister staged Arrow tables and keep the base Parquet view for the session. For PostGIS, drop temporary tables on their creating connection, including after a partial load.
- Capture outputs and publication evidence before successful evaluation cleanup. Attempt every registered cleanup on failure and preserve the evaluation error. Retire a connection whose state remains uncertain.
- If setup raises, close the session. Attempt cleanup of the partially initialized instance and all previously opened resources. Retry requires a fresh session.
- Close resources in reverse acquisition order and attempt every close. A single cleanup-only failure propagates its original exception with a note naming the resource. Multiple cleanup-only failures produce an `ExceptionGroup` with each original exception annotated. If setup or evaluation already failed, preserve the primary exception and attach one note per cleanup failure with the resource name and error.

## 1.3 — Granularity, reuse and publication

**Accepted** except for the implementation questions at the end of this item.

### A. Authoring contract

Metrics and location operations declare `granularity` in place of `cache`. The values preserve the semantic distinction of the existing full and per-location modes. [Granularity decision](../adr/0002-computation-granularity.md)

| Value | Guarantee |
| --- | --- |
| `"full"` (default) | The unit is the complete bound invocation, including the producer's original location selection and other effective inputs. |
| `"per_location"` | The producer has a primary location input and guarantees independent results per primary location with all other effective inputs fixed. Missing locations may be batched if schema and recombination preserve the result. |

A shared school table changing can invalidate every block's accessibility result. A primary input or output schema alone cannot establish independence. Granularity has no off mode or storage-policy meaning. Stable logical results for identical declared identities and effective inputs are required even when bypassing reuse. The provider SDK contract remains open.

### B. Session memory

1. Look for a complete matching computation unit in the session memo.
2. On a miss, look in durable storage. The runtime may admit a durable hit to memory.
3. If neither has a verified match for the effective inputs and source context, compute and validate the unit. Items 1.4 and 1.5 cover finer equivalence and source validity.

The default budget is **256 MiB (268,435,456 bytes) per session**. Set `session_cache_bytes` on `LocalRunner(...)` or `LocalRunner.from_definitions(...)`, or under `[worker]` in `lyra.toml` for central deployment. Sessions inherit the setting. Caller-held results and temporary spill files are outside the budget.

Estimate size once per admission, including key and entry overhead, column data, indexes, string contents and geometry coordinates. Store the estimate. Use `collections.OrderedDict` and a byte counter. Move hits to the most-recently-used end and evict oldest entries first. Skip admission of a unit larger than the entire budget without displacing existing entries. The unit remains usable and publishable. Before eviction, secure the value for live owners as specified below. Subtract its stored size only when released. On spill failure keep the entry and its charge. Release remaining memo entries at session close.

Successful intervention membership checks can use the same budget. Check that additions are absent and removals present in the base dataset. With reuse enabled, skip the lookup only for the same provider, source revision and intervention. An uncertain baseline requires a fresh lookup. Report whether the check ran.

### C. Transient evaluation and explicit publication

Open a session with `runner.session()`, which takes no arguments and inherits the runner configuration. Evaluation may read retained values and remember computed values in memory. Durable writes of provider records, operation pairs, metric outputs, captured inputs, validation records and reports belong to publication. [Publication decision](../adr/0003-explicit-publication.md)

| Operation | Result and lifetime |
| --- | --- |
| `session.evaluate(...)` | Returns an `EvaluationResult` with inspectable `.tables` and `.report` and no required store path. Both remain readable after close while the caller holds the result. |
| `session.publish(result)` | Accepts one `EvaluationResult` from this open session and returns a committed `RunResult` with tables, report and `.metadata.store_path`. Retrieval survives session close. |
| `runner.run(...)` | Opens a session, evaluates, publishes, and closes. Returns the published `RunResult` only on success. |

An open session raises `ValueError` for another session's result, even on the same runner. A closed session raises `RuntimeError` for evaluate or publish. Closing the originating session ends the result's publication opportunity.

Across client interfaces, publication retains outputs, report, metadata, backing data for references, and **all complete reusable intermediates computed or reused for the selected evaluation**. This includes provider records, correspondences and intermediate metric outputs. Use the evaluation lookup keys and store. A later Python or MCP request for a different metric may reuse travel times from an HTTP client's published accessibility result if inputs and source revision match. Values unique to an unpublished scenario stay transient.

Commit missing intermediates, outputs and backing data together with the report and metadata in **one SQLite transaction**. Reference verified values already committed. Return only after commit. On write failure, roll back the whole attempt. Other readers see previously committed data, and the open originating session can retry using the same result.

**Ownership through eviction.** Each running evaluation owns a token and records the keys of values computed or reused for publication. Each corresponding memo entry holds weak references to its owners' tokens. A successful result takes over its evaluation's token. At eviction:

| Condition | Action |
| --- | --- |
| All tokens expired | Drop the memo entry. |
| A token is live and a complete matching value is committed | Keep its key as a verified durable reference. Future store cleanup must honor live references. |
| A token is live and the only copy would be lost | Preserve the unit in a session-owned temporary file before releasing it. Multiple live owners may share a copy. |

Check completeness at declared granularity. A full invocation needs its complete value. For per-location values with A and B durable and C only in memory, spill only C. Eviction must preserve both transient publishability and durable retrieval. Create the session's temporary directory on first spill and remove it on normal or exceptional close. Spill files support publication only. Evaluation lookups follow 1.3.B. Individual results need no explicit close.

### D. Bypassing reuse

`reuse=False` on evaluate or run forces fresh computation throughout the requested dependency graph. Bypass earlier provider records, operation pairs and metric outputs in both memory and durable storage. Repeat intervention membership checks and exclude new values and validation outcomes from the reusable session memo. Within the evaluation, consumers still share computed dependencies, and session resources remain available. Explicit publication retains complete values under the usual rules.

### E. Single-run interface

For a single metric, both entry points accept the metric name followed by keyword-only `inputs=None`, `parameters=None`, `interventions=None` and `reuse=True`. The runner forwards all five arguments. Use the single-run form in introductory examples and explicit sessions for comparing alternatives.

```python
saved_result = runner.run(metric, inputs=inputs)

with runner.session() as session:
    first = session.evaluate(metric, inputs=inputs, interventions=first_changes)
    second = session.evaluate(metric, inputs=inputs, interventions=second_changes)
    saved_result = session.publish(first)
```

### F. Retention trade-off and remaining questions

Unpublished work can accelerate later evaluations until memo eviction or session close. Cross-session reuse requires complete retained values. Broader retention and checkpointing can be considered if workloads justify them.

**Open.** How should typed storage and completeness checks share the publication transaction? Who owns retained artifacts, which references protect them, and when can unreferenced data be collected? What replaces the provider's Boolean cache control while keeping storage policy out of authoring? How should dependency execution propagate the accepted reuse flag?

## 1.4 — Scenario and computation identity

**Assessed baseline, proposed refinements.** Use conservative identities and the canonical key in 1.1. Determine whether identical intervention contents under different labels can share work. Decide how to encode the baseline, additions, removals, attributes, parameters and dependencies. Keep provenance and result ownership separate from value identity. Finer invalidation must preserve dependence on shared inputs and scale to many neighboring scenarios over large intervention universes. The equivalence representation and invalidation algorithm are open.

## 1.5 — Source revisions and snapshots

**Proposed.** Define the source data an evaluation observes and the evidence needed to reuse a value. Decide whether providers expose fixed versions, explicit snapshots or transactions, who supplies revision information, and how a session handles changes. Connect declared origins and source identity to reproducibility and publication provenance. The snapshot mechanism, refresh policy, automatic detection guarantees and responsibilities of external services remain open.

## 1.6 — Multi-target evaluation

**Proposed.** Several targets could share a dependency closure in one evaluation. Ordinary analyses and optimizers with distinct objective and constraint metrics both benefit. Decide the request and result shapes, binding and deduplication for differently parameterized or selected instances of a metric, failure and partial-result semantics, and how several outputs publish together.

## 1.7 — Semantic safeguards and optional acceleration

**Accepted safeguards.** Preserve schemas, ownership checks, valid dependency routes, mutation isolation and declared per-location independence. Output type alone cannot establish affected locations or geographic locality. Generic evaluation must support ordinary Python without a new operations language or an optimizer implemented by plugin authors.

**Open extensions.** Which managed-selector restrictions could safely change? Do measured workloads warrant locality hints, prepared structures, delta evaluation or other optional hooks in Phase 1? Each proposed hook needs validation obligations and a correct generic fallback.

## 1.8 — Benchmarks and completion criteria

**Proposed verification scenarios.** These exercise accepted guarantees and identify measurements to design. Fixtures, instrumentation, quantitative targets and the completion gate remain open.

| Area | Candidate checks |
| --- | --- |
| Repeated evaluation | Compare cold and repeated runs. Separate setup, data acquisition and metric execution. Vary identical scenarios, interventions and shared dependencies. Exercise both granularities and a large allowed universe with representative selections. |
| Session isolation and overlap | Compare B after A with B in a fresh session for fixed inputs and data. Reject a second call while A cleans up, then run B after A succeeds. Fail A after its first staging object is created in an in-process fake, verify release, and repeat the B comparison. |
| Setup and teardown | Have a fake acquire a handle and raise. Check cleanup of it and earlier resources, rejection of further evaluation, and preservation of the setup error. Use a provider needing its dependency during close. Check single-error notes, grouped close failures, and cleanup notes on a primary evaluation error. |
| Reuse and publication | Exercise transient evaluation, explicit publication and bypass. Two metrics can share a successful membership check on a versioned in-process provider. A changed baseline or bypass forces the lookup. Publish one of two scenarios, then use a fresh session and different target to verify reuse of the selected intermediate and computation of one unique to the unpublished trial. |
| Result ownership | Publish after eviction and retrieve after close. Drop A while B shares a value, evict it and publish B. Check spill-directory cleanup on normal and exceptional close. Read a transient result after close and check that another session from the same runner rejects publication. |
| Atomicity and retry | Exercise cleanup on evaluation failure. Fail a report write after writing a new intermediate. Check that neither the result nor the intermediate became visible, prior values remain readable, and retry succeeds in the same session. |
| Session memory | Measure bounded growth over many evaluations. Compare time and peak memory for repeated small per-location hits and eviction of a large full-invocation table, once with a verified durable copy and once with a required spill. |

## Where to resume the design interview

Start with the choices that already have a settled boundary. Who may delete a published result that shares values with another result or a live session (1.3)? What evidence can providers supply about membership and source revision (1.3, 1.5)? What should a caller receive when one of several requested targets fails (1.6)?

Source validity constrains equivalence and safe invalidation in 1.4. Use concrete provider and target contracts when deciding which selector or acceleration changes are safe in 1.7. Choose benchmark thresholds and the completion gate in 1.8 once the behaviors and representative workloads are defined.

[revision]: https://github.com/RodolfoFigueroa/Lyra/commit/16ed7c6586f3a0c4113ff6a805c2575c31075278
[catalog]: https://github.com/RodolfoFigueroa/Lyra/blob/16ed7c6586f3a0c4113ff6a805c2575c31075278/src/lyra/runtime/planning/catalog.py
[graph]: https://github.com/RodolfoFigueroa/Lyra/blob/16ed7c6586f3a0c4113ff6a805c2575c31075278/src/lyra/runtime/planning/graph.py
[bindings]: https://github.com/RodolfoFigueroa/Lyra/blob/16ed7c6586f3a0c4113ff6a805c2575c31075278/src/lyra/runtime/planning/bindings.py
[identity]: https://github.com/RodolfoFigueroa/Lyra/blob/16ed7c6586f3a0c4113ff6a805c2575c31075278/src/lyra/contracts/value_identity.py
[invocation]: https://github.com/RodolfoFigueroa/Lyra/blob/16ed7c6586f3a0c4113ff6a805c2575c31075278/src/lyra/runtime/invocation.py
[native-inputs]: https://github.com/RodolfoFigueroa/Lyra/blob/16ed7c6586f3a0c4113ff6a805c2575c31075278/src/lyra/runtime/native_inputs.py
[sdk-results]: https://github.com/RodolfoFigueroa/Lyra/blob/16ed7c6586f3a0c4113ff6a805c2575c31075278/src/lyra/sdk/results.py
[scope]: https://github.com/RodolfoFigueroa/Lyra/blob/16ed7c6586f3a0c4113ff6a805c2575c31075278/src/lyra/contracts/metric_scope.py
[plugin]: https://github.com/RodolfoFigueroa/Lyra/blob/16ed7c6586f3a0c4113ff6a805c2575c31075278/src/lyra/sdk/plugin.py
[manifests]: https://github.com/RodolfoFigueroa/Lyra/blob/16ed7c6586f3a0c4113ff6a805c2575c31075278/src/lyra/contracts/plugins.py
[declarations]: https://github.com/RodolfoFigueroa/Lyra/blob/16ed7c6586f3a0c4113ff6a805c2575c31075278/src/lyra/runtime/planning/node_declarations.py
[native]: https://github.com/RodolfoFigueroa/Lyra/blob/16ed7c6586f3a0c4113ff6a805c2575c31075278/src/lyra/runtime/planning/native_bindings.py
[resources]: https://github.com/RodolfoFigueroa/Lyra/blob/16ed7c6586f3a0c4113ff6a805c2575c31075278/src/lyra/runtime/resources.py
[managed]: https://github.com/RodolfoFigueroa/Lyra/blob/16ed7c6586f3a0c4113ff6a805c2575c31075278/src/lyra/sdk/managed_provider.py
[locations]: https://github.com/RodolfoFigueroa/Lyra/blob/16ed7c6586f3a0c4113ff6a805c2575c31075278/src/lyra/runtime/locations.py
[parquet]: https://github.com/RodolfoFigueroa/Lyra/blob/16ed7c6586f3a0c4113ff6a805c2575c31075278/src/lyra/sdk/parquet.py
[postgis]: https://github.com/RodolfoFigueroa/Lyra/blob/16ed7c6586f3a0c4113ff6a805c2575c31075278/src/lyra/sdk/postgis.py
[acquisition]: https://github.com/RodolfoFigueroa/Lyra/blob/16ed7c6586f3a0c4113ff6a805c2575c31075278/src/lyra/runtime/provider_acquisition.py
[validation]: https://github.com/RodolfoFigueroa/Lyra/blob/16ed7c6586f3a0c4113ff6a805c2575c31075278/src/lyra/runtime/intervention_validation.py
[capture]: https://github.com/RodolfoFigueroa/Lyra/blob/16ed7c6586f3a0c4113ff6a805c2575c31075278/src/lyra/runtime/input_capture.py
[location-inputs]: https://github.com/RodolfoFigueroa/Lyra/blob/16ed7c6586f3a0c4113ff6a805c2575c31075278/src/lyra/runtime/location_inputs.py
[tables]: https://github.com/RodolfoFigueroa/Lyra/blob/16ed7c6586f3a0c4113ff6a805c2575c31075278/src/lyra/runtime/metric_tables.py
[records]: https://github.com/RodolfoFigueroa/Lyra/blob/16ed7c6586f3a0c4113ff6a805c2575c31075278/src/lyra/runtime/provider_records.py
[pairs]: https://github.com/RodolfoFigueroa/Lyra/blob/16ed7c6586f3a0c4113ff6a805c2575c31075278/src/lyra/runtime/operation_pairs.py
[sqlite]: https://github.com/RodolfoFigueroa/Lyra/blob/16ed7c6586f3a0c4113ff6a805c2575c31075278/src/lyra/runtime/sqlite_store.py
[execution]: https://github.com/RodolfoFigueroa/Lyra/blob/16ed7c6586f3a0c4113ff6a805c2575c31075278/src/lyra/runtime/execution.py
[local]: https://github.com/RodolfoFigueroa/Lyra/blob/16ed7c6586f3a0c4113ff6a805c2575c31075278/src/lyra/runtime/local.py
[worker]: https://github.com/RodolfoFigueroa/Lyra/blob/16ed7c6586f3a0c4113ff6a805c2575c31075278/src/lyra/server/worker.py
[results]: https://github.com/RodolfoFigueroa/Lyra/blob/16ed7c6586f3a0c4113ff6a805c2575c31075278/src/lyra/runtime/results.py
[reports]: https://github.com/RodolfoFigueroa/Lyra/blob/16ed7c6586f3a0c4113ff6a805c2575c31075278/src/lyra/runtime/report_collection.py
[descriptions]: https://github.com/RodolfoFigueroa/Lyra/blob/16ed7c6586f3a0c4113ff6a805c2575c31075278/src/lyra/runtime/result_descriptions.py
[store]: https://github.com/RodolfoFigueroa/Lyra/blob/16ed7c6586f3a0c4113ff6a805c2575c31075278/src/lyra/runtime/result_store.py
[reuse]: https://github.com/RodolfoFigueroa/Lyra/blob/16ed7c6586f3a0c4113ff6a805c2575c31075278/src/lyra/runtime/reuse.py
[selector]: https://github.com/RodolfoFigueroa/Lyra/blob/16ed7c6586f3a0c4113ff6a805c2575c31075278/src/lyra/runtime/selector_validation.py
