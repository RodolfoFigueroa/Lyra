# Phase 2 — Intervention optimization

Build optimization on the independently useful [forward evaluator](forward-evaluation.md). The user supplies a finite intervention universe, including required attributes for possible additions and the allowed removals. Search chooses a subset using a user-defined scalar objective and optional hard constraints. A trial may need repair or rejection. Every plan returned as a solution must satisfy all applicable constraints. See the [Lyra glossary](../../GLOSSARY.md).

**Accepted direction.** Lyra owns intervention semantics and integrates heuristic subset search for general graphs of ordinary Python metrics. Large universes are in scope. Choosing 1,000 of 50,000 planting sites illustrates a workload to consider. Its performance has yet to be established. Detailed interfaces below are proposals unless explicitly identified as accepted. Library references provide design evidence. Dependency versions remain open. [Optimizer ownership decision](../adr/0004-optimizer-ownership.md)

## 2.1 — Component-by-component ownership

The ownership principle and balance between Lyra-defined moves and reused search mechanics are accepted. The table describes a proposed division of implementation work.

| Component | Foundation to reuse | Responsibility in Lyra |
| --- | --- | --- |
| Candidates and proposals | Location schemas, Pandera/Pydantic, Arrow/data loaders, Python or NumPy containers | Validate candidates, build immutable references to allowed actions, represent selections canonically, and define add/remove semantics and identity. |
| Evaluation and objective | Forward evaluation and the user's Python callable | Supply objective and constraint inputs for the same proposal and source context. Invoke the objective, validate finite results and identify the result. Multi-target requests depend on 1.6. |
| Constraints and repair | Numerical/data operations and optionally OR-Tools CP-SAT | Define fast checks for counts, totals and exclusions. Translate supported constraints and neighborhood boundaries for difficult repairs (2.3). |
| Search loop and moves | `alns`, its acceptance and adaptive selection modules, NumPy sampling and spatial indexes | Adapt selection state, configure strategies, and implement add, remove, swap and group-replacement moves (2.2). |
| Reuse | Forward computation identities and stores | Reuse complete computation units under 1.3. Duplicate-proposal score reuse belongs to 2.6. The forward memo uses `collections.OrderedDict`. A library such as `cachetools` is an option for the proposed optimizer memo. |
| Concurrency and jobs | Standard-library executors and the existing RQ/Valkey integration | Initialize workers and sessions, bound submissions and define jobs, restarts and checkpoints (2.4). |
| Budgets and cancellation | Standard timing and concurrency mechanisms | Define admission, accounting, and what happens to in-flight work (2.5). |
| Results and diagnostics | Existing reports and logging, ALNS statistics | Return the best verified feasible plan or report that none was verified within budget. Define constraint results and search history. |

**Open.** Decide candidate IDs, ingestion validation, the immutable catalog representation and addition/removal conflicts. Define canonical proposals against scenario identity (1.4) and source context (1.5). Set callable contracts, stability of objective and constraint identities, finite-value handling and failure behavior. Identify which constraints have cheap checks and which require graph outcomes. Define the result, diagnostics and history formats.

## 2.2 — Use ALNS for the search machinery

**Accepted direction, proposed adapter.** Use adaptive large neighborhood search as the initial search approach. The ALNS library can supply the loop, acceptance, adaptive operator selection, stopping criteria and statistics. Lyra supplies state, initialization and destroy/repair operators. Plugin authors continue to write ordinary metrics. [ALNS template](https://alns.readthedocs.io/en/latest/setup/template.html)

Candidate operators include one-for-one swaps, several-for-several replacements, additions or deletions for variable cardinality, spatially grouped replacements, and constraint-preserving or repaired completion. A fixed universe could share one Shapely `STRtree` for spatial and nearest queries. Lyra would translate matches into intervention changes. Bound candidate sampling and operator evaluations so a repair cannot exhaust the budget by evaluating every possible insertion. [Shapely STRtree](https://shapely.readthedocs.io/en/stable/strtree.html)

Proposed adapter behavior:

- Share immutable study data and construct fresh small selection states. The state's `objective()` returns the scalar already obtained for that evaluation. Negative utility can represent maximization.
- Establish hard feasibility before submitting either the initial state or a candidate to ALNS. Operators can generate, repair or discard infeasible trials internally. Verify this against the selected library version. Its classification logic can mark an improvement `BETTER` or `BEST` after calling the acceptance function, so a rejecting callback alone is insufficient. [ALNS implementation](https://github.com/N-Wouda/ALNS/blob/master/alns/ALNS.py)
- Use transient evaluation when a graph result is needed. Cheap rejection and a valid duplicate score/feasibility hit (2.6) can avoid it. Publish selected evaluations using 1.3. A stored scalar on one state can serve repeated objective calls even without broader duplicate-proposal reuse.
- The stock search loop is synchronous. Candidate sites for parallelism include work inside evaluation or repair and independent restarts.

**Open.** Choose initialization, the first operators, sampling and neighborhood sizes, rankings and per-operator limits. Decide acceptance, selection, seeds, stopping rules and reproducibility. Specify state immutability, objective conversion and feasibility admission. Select the dependency version and integration tests.

## 2.3 — Use a solver for difficult repair

**Optional proposal.** Sampling and swaps can handle a simple exactly-k selection. With interacting budgets, counts, capacities, exclusions or implications, Lyra could translate Boolean choices and supported integer constraints into an OR-Tools CP-SAT model. Limit neighborhood repair to selected variables while accounting for contributions from fixed incumbent decisions. Possible repair objectives include closeness to the proposal and a cheap candidate ranking. [OR-Tools CP-SAT](https://developers.google.com/optimization/cp/cp_solver)

CP-SAT needs integer coefficients. Choose meaningful units or faithful scaling to preserve feasibility. Arbitrary Python constraints require an explicit solver formulation or independent checks. Before admission, establish the user's actual objective and verify every applicable hard constraint, including those omitted from the repair model. Valid matching evaluations may supply the graph outcomes. An unsuccessful neighborhood repair supports a conclusion only about that attempt.

**Open.** Select the constraint schema, translation, units, limits, treatment of solver statuses, neighborhood construction, fixed-decision accounting and repair objective. Define what happens on failed repair, on a graph-dependent constraint, and when the run finds no verified feasible solution. Solver adoption remains a Phase 2 choice.

## 2.4 — Reuse job infrastructure and standard concurrency tools

**Proposed.** Start with sequential search. One RQ/Valkey background job could own a longer-lived evaluation session for a run or restart, report progress through existing infrastructure, and write selected optimizer checkpoints. Measure before choosing threads, processes or independent queued restarts. A distributed workflow framework remains an option for deployments that need it and would still depend on Lyra's scenario identity, snapshot and reuse contracts. [RQ documentation](https://python-rq.org/docs/)

For local parallelism, thread or process executors could submit small proposal descriptions to workers that initialize their own suitable sessions. Keep live database handles and mutable execution state in the owning process. Concurrent evaluations need separate sessions under 1.2. Plugins that mutate process-global state also need synchronization or process isolation. Cross-worker source consistency depends on 1.5. [Python executors](https://docs.python.org/3.11/library/concurrent.futures.html)

Progress and logs can be emitted while trial values remain transient. Selected evaluated results use explicit publication. Resuming a search may require optimizer state beyond a published result.

**Open.** Define job/restart ownership, session lifetime, worker initialization and resource isolation. Choose the execution model from workload measurements. Specify submission bounds, cross-worker reuse and source consistency, progress, selected-result publication, checkpoint contents and retention, resume semantics, API and cleanup.

## 2.5 — Keep evaluation budgets in Lyra

**Proposed.** ALNS stopping criteria can bound runtime, iterations or iterations without improvement. A single repair may invoke several graph evaluations. Lyra can check the budget before expensive work, including initialization and repair. [ALNS stopping criteria](https://alns.readthedocs.io/en/latest/api/stop.html)

Distinguish proposed selections, graph evaluation requests, duplicate proposals served by verified score and feasibility hits, reused forward computation units (including partial hits), scenarios needing new computation, and individual metric executions. Which of these to charge is open.

Stopping admission of new work and interrupting arbitrary running Python have different consequences. Standard executor cancellation can cancel pending work but cannot stop a task that is already running. [Executor cancellation](https://docs.python.org/3.11/library/concurrent.futures.html)

**Open.** Choose user-facing limits and units, including charges for both forms of reuse, retries, failures, initialization and repair. Specify reservations and admission under concurrency, deadline and cancellation policy for in-flight results, progress reporting, and how to report budget exhaustion before a feasible plan is verified.

## 2.6 — Keep evaluation caching distinct from score caching

**Proposed.** Forward values include provider records, operation correspondences and metric outputs. Reusing a proposal's scalar score and feasibility verdict would also require matching the proposal, evaluation context (including source versions), objective and constraint definitions. A valid hit can avoid another graph evaluation. Publishing the chosen scenario still requires a publishable evaluation with outputs and provenance under 1.3.C.

For example, a new population-weighting objective might need another target. It can still reuse existing metric outputs wherever their effective inputs match. Include objective identity in the score key and include it in an upstream computation identity only when it affects that computation. The forward evaluation and publication rules continue to apply.

**Open.** Define canonical proposal and context keys, and how authors or Lyra establish stable objective and constraint identities for arbitrary Python callbacks. Decide admission, scope, memory bounds, lifetime, any durable retention, and whether callers can bypass score reuse. Forward `reuse=False` applies whenever the evaluator is invoked. Decide whether publication or checkpoints include scores and feasibility evidence and how reuse would validate them.

## Where to resume the design interview

Which candidate actions are valid, and what happens when proposed additions and removals conflict (2.1)? What evidence must a result expose for the user to accept it as a verified feasible plan (2.1)? Which unit should a caller be able to budget, including when repair performs additional work (2.5)?

Once the candidate, objective and constraint contracts are known, settle admission to ALNS (2.2) and the constraints eligible for solver repair (2.3). Score reuse (2.6) also needs scenario identity and source-validity rules from Phase 1. Worker scheduling, reservations and checkpoint/resume (2.4–2.5) depend on the chosen budget, state and source contracts. Bayesian optimization over black-box graphs and exact or symbolic composition remain deferred research directions.
