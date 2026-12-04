# Publish the selected evaluation and its reusable intermediates

Exploration may evaluate many scenarios before the caller chooses one. Evaluation is transient, and publication commits the selected outputs, evidence, and complete reusable intermediates together so later requests can reuse work even for a different target. The ordinary single-run interface performs both actions.

## Considered options

Independent memory and durable cache modes, including read-write, read-only, and off, made it unclear whether a durable read could populate session memory or whether permission to reuse a value implied a durable write. Retaining only enough to reopen the final result would lose reuse across targets. A separate eligibility switch for published values would prevent reuse even when identity and completeness had already been verified.

## Consequences

Session memory and temporary spill files can supply unpublished values to later evaluations in the same session. This lets sequential requests share a large intermediate table before the caller decides what to publish. Closing the session releases its temporary storage. The originating session must keep a caller-held result publishable through eviction and failed publication.

Phase 1 retains each publication for the lifetime of its store. Two published runs can share an intermediate, and an open session can depend on that same stored copy to publish a third run. Deferring individual deletion and garbage collection keeps those references valid.
