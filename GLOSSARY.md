# Lyra

Lyra evaluates graphs of spatial metrics for different scenarios. In intervention planning, those evaluations supply the outcomes used to compare possible changes.

## Language

**Intervention**:
A change to a location provider's baseline data, consisting of additions with their required attributes, removals, or both. Equivalent changes to the same catalog can carry different IDs and revisions in their evaluation reports.

**Scenario**:
The baseline with a particular set of **interventions** applied. Two scenarios can share inputs or computed values.

**Forward evaluation**:
The computation of the outputs of one or more **evaluation targets** for a given **scenario**.

**Evaluation target**:
A request for a metric with its input selection and parameters. In a multi-target **forward evaluation**, the caller gives each target a unique name for identifying its outputs and failures.

**Evaluation session**:
The scope in which successive **forward evaluations** can share resources and matching computation values. Each evaluation sees only its own **scenario**.

**Computation identity**:
The description of a computation and the effective inputs that determine its logical value, including relevant dependencies and source context.

**Origin**:
A declaration of an external data source read by a metric or provider. A supplied revision identifies fixed contents for that source.

**Unversioned read**:
A read of an **origin** for which the **forward evaluation** has neither a declared revision nor equivalent evidence identifying the version actually read.

**Mutable source**:
A source whose records or membership can change between reads at the same path, table name, or other reference. A read of a particular immutable version or snapshot of that source can still supply a stable input to a **forward evaluation**.

**Granularity**:
The unit at which a producer's value is complete and eligible for reuse. It can be the full bound invocation or a single primary location when the producer guarantees independence across primary locations.

**Transient evaluation result**:
The outputs and report of a **forward evaluation** available for inspection before **publication**. Its originating **evaluation session** can publish it while the session is open.

**Publication**:
The act of durably retaining a selected **forward evaluation**, including its result and complete reusable intermediate values.

**Intervention universe**:
The finite set of additions and removals the user allows the optimizer to choose from.

**Proposal**:
A selection from the **intervention universe** submitted for consideration during search. It may still require repair or rejection.

**Verified feasible plan**:
A **proposal** for which all applicable hard constraints have been checked and satisfied.
