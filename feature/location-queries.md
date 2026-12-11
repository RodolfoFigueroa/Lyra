# Discover location correspondences with Ibis

Design proposal under discussion. This proposal covers how a location operation discovers its targets. The companion proposal covers how metrics receive the resulting records and source groups. [LocationInput](location-input.md)

## Operation contract

A query-backed location operation declares one source input and one managed target provider. The author expresses the relationship in Ibis. Lyra supplies the selected sources and the target catalog visible to the request, including accepted interventions. The backend computes matching source and target IDs. Lyra completes a source group for every requested source, including sources with zero matches. A target shared by two sources belongs to both groups.

A direct-ID operation can also obtain a target ID from a source attribute. For example, a block can carry an assigned tree ID. The target provider resolves that exact ID and reports a missing reference as an error. This supports providers that implement exact-ID lookup alone. [Assigned trees](../examples/location-plugin/location_plugin/managed.py#L153) · [Target resolution](../docs/src/content/docs/plugins/location-operations.md#resolve-existing-target-records)

## Workloads

| Operation | Relationship the operation must produce |
| --- | --- |
| Streets near blocks | For each selected block, return every street within the configured distance in a common projected CRS. |
| Children of an administrative area | For a catalog whose child IDs follow `XYZ-##`, match each three-character parent ID to the first three characters of the child ID. |
| Nearest schools | For each block, retain up to three schools within 2 km. Order eligible schools by distance and then school ID to determine membership deterministically. |
| Streets for accessibility | Select streets intersecting each origin's search area. The metric builds a network from the distinct street records and applies its travel-time cutoff. |

These workloads require the selected source rows to be available on the target backend. A block supplied by an intervention or obtained from another provider must participate in the same relationship as any other selected block. The ID hierarchy needs only source IDs. The distance operation also needs source geometries. The target backend can compare each street to its actual source block and return both IDs in the same query.

## Intervention behavior to specify

Suppose a run has saved the result for block A. For a pairwise distance rule, a target addition can only introduce pairs involving the added target. A new street might match block B while contributing no pair for A. For nearest schools, an eligible addition can displace a previously selected school. For accessibility, a new street inside the search area can change the metric's network even when travel-time filtering ultimately yields the same score.

Today the entire effective target catalog contributes to the operation key, and that key contributes to the metric key. The desired cross-intervention reuse therefore involves a change to the cache contract in the companion proposal. A per-block comparison must account for source groups and the versions of the records the metric receives. [Existing cache contract](location-input.md#cache-semantics) · [Selector reuse rules](../docs/src/content/docs/concepts/caching-and-revisions.md#identify-a-dataset-with-interventions)

## Relationship to LocationInput

The proposals can be implemented in two increments using the same correspondence format. The first provides distinct records, immediate source groups, and saved-input reconstruction. The second produces those groups on the target backend. A routing metric that reads the street records gets one geometry per street even when several blocks select it.

Two choices affect both specifications. In a district → block → street chain, the existing proposal lets the second operation inspect which districts supplied each block. A query receiving only distinct block records would have less information. Separately, run reports need to identify the intervention actually evaluated even when a metric value can be reused from another scenario. [Operation arguments](location-input.md#operation-arguments) · [Saved inputs](location-input.md#saved-inputs)
