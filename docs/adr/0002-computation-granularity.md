# Let producers declare the unit of independent computation

A consumer can request fewer locations than its producer originally bound, and a primary location on an output establishes ownership without proving independence. Metrics and location operations therefore default to the complete bound invocation and may declare per-location computation when other primary locations cannot affect a location's value. This lets Lyra batch missing locations and reuse complete partitions while preserving dependence on shared inputs.

## Considered options

Inferring independence from arbitrary Python, geography, or the output schema could change results. A separate author-facing cache setting would mix the producer's semantic guarantee with the caller's choice to reuse work.
