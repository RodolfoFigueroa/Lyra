# Phase 1 — Forward evaluation

Build a forward evaluator that is useful independently of [optimization](optimization.md). It must support general graphs of ordinary Python metrics. Lyra owns generic execution and reuse. Closed-alpha status with no clients or deployments permits breaking changes without compatibility layers or migrations. School accessibility is an example of a shared dependency, not a constraint on graph shape.

**Accepted** describes a design commitment. **Assessed** identifies implementation scope from code inspection. **Proposed** identifies a direction still under discussion. These statuses apply to the design, independently of implementation progress. Terms are defined in the [Lyra glossary](../GLOSSARY.md).

## 1.1 — Dependency and reuse foundations

**Assessed.** The inventory identifies the changes needed for session ownership (1.2) and explicit publication (1.3).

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
| [Execution state][execution] | Keep the session's RAM budget and temporary spill storage outside `RunState`. Preserve dependency sharing and cleanup within each evaluation. Require complete identities and isolation at both boundaries. |

Preserve the distinction between unknown membership and a successfully computed empty selection or partition. Retain geometry and CRS checks, complete selector membership, output inventories, completion counts and dependence on shared inputs. Existing [managed-selector restrictions][selector] suffice for this work. Follow the [behavioral testing policy](../AGENTS.md) when relocating assertions to the new lifecycle boundaries.

## 1.2 — Session ownership and isolation

**Accepted.** A session sets up each built-in or custom `BaseIO` resource on first use and owns it until close. There is no public lifetime setting. One evaluation may be active per session. A second `evaluate()` during execution or cleanup immediately raises `RuntimeError`, and the first evaluation continues. [Resource ownership decision](adr/0001-session-resource-ownership.md)

For the same effective inputs and source data, B after A must give the same logical result as B in a fresh session. Authors can retain infrastructure such as a pool, a DuckDB backend or an index over fixed data. Each evaluation owns its effective relations, location resolver, overlays, temporary objects, transactions, reports, errors and bookkeeping. A reused connection alone establishes neither query-result validity nor a source snapshot.

- Build each managed provider overlay on first use within an evaluation. Register cleanup as soon as each staging object exists, before loading rows or creating another object. Existing resource hooks suffice for authors.
- For DuckDB, unregister staged Arrow tables and keep the base Parquet view for the session. For PostGIS, drop temporary tables on their creating connection, including after a partial load.
- Capture outputs and publication evidence before successful evaluation cleanup. Attempt every registered cleanup on failure and preserve the evaluation error. Retire a connection whose state remains uncertain.
- If setup raises, close the session. Attempt cleanup of the partially initialized instance and all previously opened resources. Retry requires a fresh session.
- Close resources in reverse acquisition order and attempt every close. A single cleanup-only failure propagates its original exception with a note naming the resource. Multiple cleanup-only failures produce an `ExceptionGroup` with each original exception annotated. If setup or evaluation already failed, preserve the primary exception and attach one note per cleanup failure with the resource name and error.

## 1.3 — Granularity, reuse and publication

**Accepted** except for the implementation questions at the end of this item.

### A. Authoring contract

Metrics and location operations declare `granularity` in place of `cache`. The values preserve the semantic distinction of the existing full and per-location modes. [Granularity decision](adr/0002-computation-granularity.md)

| Value | Guarantee |
| --- | --- |
| `"full"` (default) | The unit is the complete bound invocation, including the producer's original location selection and other effective inputs. |
| `"per_location"` | The producer has a primary location input and guarantees independent results per primary location with all other effective inputs fixed. Missing locations may be batched if schema and recombination preserve the result. |

A shared school table changing can invalidate every block's accessibility result. A primary input or output schema alone cannot establish independence. Granularity has no off mode or storage-policy meaning. Stable logical results for identical declared identities and effective inputs are required even when bypassing reuse. The provider SDK contract remains open.

### B. Session memory and spill files

1. Look for a complete matching computation unit in session memory or in the session's reusable spill files.
2. On a miss, look in durable storage. The runtime may admit a durable hit to memory.
3. If neither has a verified match for the effective inputs and source context, compute and validate the unit. Items 1.4 and 1.5 cover finer equivalence and source validity.

The default RAM budget is **256 MiB (268,435,456 bytes) per session**. Set `session_cache_bytes` on `LocalRunner(...)` or `LocalRunner.from_definitions(...)`, or under `[worker]` in `lyra.toml` for central deployment. Sessions inherit the setting. Caller-held results and temporary spill files are outside the RAM budget. Phase 1 imposes no per-session disk quota.

Estimate size once per RAM admission decision, including key and entry overhead, column data, indexes, string contents and geometry coordinates. Store the estimate. Use `collections.OrderedDict` and a byte counter. Move memory hits to the most-recently-used end and evict oldest entries first. A newly computed reusable unit larger than the entire RAM budget goes directly to a session spill file without displacing existing entries. Later evaluations in the same session can reuse that file before publication. Before eviction, secure the value for live owners as specified below. Subtract its stored size only when released. On spill failure keep the memory entry and its charge. Release remaining memo entries at session close.

Successful intervention membership checks can use the same budget. Check that additions are absent and removals present in the base dataset. With reuse enabled, a prior successful check covers the same provider, verified baseline and equivalent intervention contents (1.4). An uncertain baseline requires a fresh lookup. Report whether the check ran.

### C. Transient evaluation and explicit publication

Open a session with `runner.session()`, which takes no arguments and inherits the runner configuration. Evaluation may read retained values and keep computed values in session memory or temporary files. Durable writes of provider records, operation pairs, metric outputs, captured inputs, validation records and reports belong to publication. [Publication decision](adr/0003-explicit-publication.md)

| Operation | Result and lifetime |
| --- | --- |
| `session.evaluate(...)` | Returns an `EvaluationResult` with an inspectable report and outputs. A single-metric result exposes `.tables`. A multi-target result exposes tables by target name (1.6). Outputs and report remain readable after close while the caller holds the result. |
| `session.publish(result)` | Accepts one `EvaluationResult` from this open session and returns a committed `RunResult` with outputs, report and `.metadata.store_path`. Retrieval survives session close. |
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

Check completeness at declared granularity. A full invocation needs its complete value. For per-location values with A and B durable and C only in memory, spill only C. Eviction must preserve both transient publishability and durable retrieval. Create the session's temporary directory on first spill and remove it on normal or exceptional close. A spilled value can back a publication. To serve a later evaluation it must also meet the reuse and source-validity rules in 1.3.B and 1.5. Individual results need no explicit close.

### D. Bypassing reuse

`reuse=False` on evaluate or run forces fresh computation throughout the requested dependency graph. Bypass earlier provider records, operation pairs and metric outputs in memory, session spill files and durable storage. Repeat intervention membership checks. Exclude the new values and validation outcomes from session reuse, including any temporary copies needed for publication. Within the evaluation, consumers still share computed dependencies, and session resources remain available. Explicit publication retains complete values under the usual rules.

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

Unpublished work can accelerate later evaluations while a matching value is available in session memory or spill storage. Closing the session releases both. Cross-session reuse requires complete retained values. Broader retention and checkpointing can be considered if workloads justify them.

Phase 1 retains published results and their backing values for the lifetime of the store. Individual run deletion and garbage collection are deferred. This lets another publication or an open session rely on a shared durable value through memo eviction.

**Open.** How should typed storage and completeness checks share the publication transaction? What replaces the provider's Boolean cache control while keeping storage policy out of authoring? How should dependency execution propagate the accepted reuse flag?

## 1.4 — Scenario and computation identity

**Accepted intervention equivalence.** For the same verified baseline and target catalog, two interventions are equivalent when they remove the same location IDs and add the same location IDs with identical validated geometries and attributes. Submission order is immaterial. Each report retains the submitted intervention ID and revision. With the other effective inputs fixed, a computation can reuse a matching value across differently named interventions. [Intervention equivalence decision](adr/0006-intervention-content-for-reuse.md)

For example, `parks-draft` and `parks-final` can share an accessibility computation when both make the same changes. Changing an added site's capacity makes the interventions different. Reuse of any individual computation then depends on which inputs determine its value, including shared inputs.

**Accepted geometry rule.** Choosing a different starting vertex for the same polygon ring preserves intervention equivalence. Prefer Shapely or GeoPandas operations for geometry normalization, comparison and encoding, and the existing Lyra computation key for hashing.

**Proposed.** Use Shapely's normalized polygon for validation, execution and encoding in the identity. This gives a metric that inspects the first coordinate the same input for either ring start. Normalization also gives reversed rings a consistent order and preserves extra vertices along an edge. The proposed scope is polygonal additions. [Shapely normalization](https://shapely.readthedocs.io/en/stable/reference/shapely.normalize.html)

**Open.** Choose the canonical encoding of the baseline and validated changes and settle which other geometry differences preserve equivalence. Specify how effective parameters and dependencies contribute to each computation's identity and how to identify affected computations across neighboring scenarios over large intervention universes.

## 1.5 — Source revisions and snapshots

Production pipelines are expected to use versioned inputs. Development and small scratch pipelines are the main workloads for unversioned inputs.

**Accepted for cross-evaluation reuse.** An origin names a direct external source of a metric or provider. With an explicit revision, Lyra trusts the author's promise that the ID and revision identify fixed contents. Omitting the revision (`revision=None`) supplies no guarantee across reads. A provider may separately establish the version actually read, for example by binding its reads to an identified immutable snapshot. [Source revision decision](adr/0005-origin-revision-for-reuse.md)

For example, a provider could read a publisher's manifest that points to the current schools release. The release ID in that manifest and access to that immutable release could supply evidence about the rows the provider reads. A provider configured directly for a fixed release already has the author's revision declaration.

**Accepted for unversioned reads.** An evaluation can share one read among its consumers. Independent reads remain distinct even within that evaluation. On the next evaluation, repeat affected membership checks and recompute records and downstream values that depend on the unversioned read. The rule applies to session memory, spill files and durable storage.

Publication preserves the exact captured inputs and outputs and reports the source version as unknown. If two evaluations read school capacities of 400 and 450, reopening each publication must recover its own capacity and score, whichever evaluation was published first. Phase 1 accepts duplicate storage across publications of unversioned reads. Cross-publication deduplication for these reads is deferred.

**Open.** Specify how providers bind version evidence to reads and when a session refreshes it. Snapshot mechanisms, change detection and consistency across multiple reads or providers remain open. Today's provider records, operation correspondences and metric outputs all treat omitted implementation revisions as stable. Phase 1 still needs to decide what an omission guarantees across evaluations for all three, at both full and per-location granularity where applicable. [Current cache identity contract](../docs/src/content/docs/concepts/caching.md)

## 1.6 — Multi-target evaluation

**Accepted target names.** In a multi-target request the caller gives each target a unique name. For example, `walk_15` and `walk_30` can request the registered metric `accessibility` with different cutoffs. Both expose the metric's declared table `scores`, accessible as `result.targets["walk_15"].tables["scores"]` and `result.targets["walk_30"].tables["scores"]`. If two names resolve to the same computation identity, the evaluator can compute the value once and expose it under both names.

**Accepted failure behavior.** A multi-target request returns one publishable result only when every requested target succeeds. An error identifies the failing target by its caller-chosen name and, for a dependency failure, identifies the failing dependency. Callers who want independent outcomes can issue separate evaluations in the same session.

**Proposed request shape.** The single-metric form in 1.3.E returns tables by their declared output names. A caller may instead pass a `targets` mapping with the metric, inputs and parameters for each name. Interventions and the reuse flag apply to the whole request. With one entry in the mapping, the caller still looks up the result by its target name. This lets a program build requests from a variable-length list and use the same lookup for one or several entries.

**Open.** Confirm the request shape and specify how published reports and retrieval represent the targets. Define how to plan shared dependencies across different target bindings.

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
| Source validity | Use an in-process provider with an explicit fixed revision, then omit the revision and supply no snapshot evidence. Across evaluations, verify matching values can be reused for the fixed release and that membership and dependent values are recomputed when the version is unknown. Exercise a metric that reads an unversioned origin directly as well as one that consumes the provider. |
| Unversioned publication | Read 400 and 450 in separate evaluations of an in-process provider, publish in reverse order, close the session, and reopen both. Each publication must recover its captured inputs and outputs and report an unknown source version. |
| Intervention equivalence | Rename an intervention, reorder its actions, or rotate a polygon ring's starting vertex against the same verified baseline. Verify reuse, each report's submitted identity and agreement with fresh evaluation. Change a capacity that affects a target and verify its result reflects the change. |
| Named targets | Request two cutoffs of accessibility and retrieve each score by target name. Give identical requests two names and check that both expose the result. If a dependency of one target raises, the error identifies that target by name and its failing dependency, and the caller receives no publishable result. |
| Session memory and spill | Measure RAM growth over many evaluations. Compare time and peak memory for repeated small per-location hits and eviction of a large full-invocation table, once with a verified durable copy and once with a required spill. With a fixed source and an oversized table, check that a second evaluation in the session can reuse the spill before publication, and that a fresh session must compute the unpublished value again. |

## Where to resume the design interview

When a provider can resolve a changing source to an immutable release, how long should the evaluation use that release (1.5)? Which rule for omitted implementation revisions should apply across all kinds of stored values (1.1, 1.5)? Should polygonal additions use Shapely's normalized form during execution and identity construction (1.4)? Should the named-target request and result shapes apply to a single entry as well (1.6)?

Source validity constrains equivalence and safe invalidation in 1.4. Use concrete provider and target contracts when deciding which selector or acceleration changes are safe in 1.7. Choose benchmark thresholds and the completion gate in 1.8 once the behaviors and representative workloads are defined.

[catalog]: ../src/lyra/runtime/planning/catalog.py
[graph]: ../src/lyra/runtime/planning/graph.py
[bindings]: ../src/lyra/runtime/planning/bindings.py
[identity]: ../src/lyra/contracts/value_identity.py
[invocation]: ../src/lyra/runtime/invocation.py
[native-inputs]: ../src/lyra/runtime/native_inputs.py
[sdk-results]: ../src/lyra/sdk/results.py
[scope]: ../src/lyra/contracts/metric_scope.py
[plugin]: ../src/lyra/sdk/plugin.py
[manifests]: ../src/lyra/contracts/plugins.py
[declarations]: ../src/lyra/runtime/planning/node_declarations.py
[native]: ../src/lyra/runtime/planning/native_bindings.py
[resources]: ../src/lyra/runtime/resources.py
[managed]: ../src/lyra/sdk/managed_provider.py
[locations]: ../src/lyra/runtime/locations.py
[parquet]: ../src/lyra/sdk/parquet.py
[postgis]: ../src/lyra/sdk/postgis.py
[acquisition]: ../src/lyra/runtime/provider_acquisition.py
[validation]: ../src/lyra/runtime/intervention_validation.py
[capture]: ../src/lyra/runtime/input_capture.py
[location-inputs]: ../src/lyra/runtime/location_inputs.py
[tables]: ../src/lyra/runtime/metric_tables.py
[records]: ../src/lyra/runtime/provider_records.py
[pairs]: ../src/lyra/runtime/operation_pairs.py
[sqlite]: ../src/lyra/runtime/sqlite_store.py
[execution]: ../src/lyra/runtime/execution.py
[local]: ../src/lyra/runtime/local.py
[worker]: ../src/lyra/server/worker.py
[results]: ../src/lyra/runtime/results.py
[reports]: ../src/lyra/runtime/report_collection.py
[descriptions]: ../src/lyra/runtime/result_descriptions.py
[store]: ../src/lyra/runtime/result_store.py
[reuse]: ../src/lyra/runtime/reuse.py
[selector]: ../src/lyra/runtime/selector_validation.py
