# LocationInput

Design specification for the proposed Lyra SDK and runtime contract.

## Handler contract

A metric receives a `LocationInput` for each named location argument. Its two public attributes are sufficient for direct selections and operation-derived selections.

| Attribute | Type | Meaning |
| --- | --- | --- |
| `records` | `geopandas.GeoDataFrame` | One complete row per distinct target `location_id` in the current input, with the target provider’s columns, dtypes, geometry and CRS. |
| `targets_by_source` | `Mapping[str, tuple[str, ...]] \| None` | Read-only mapping for the immediate operation. A direct selection carries `None`. |

Every target in a source group occurs exactly once in that group. The union of the groups’ target IDs equals the IDs in the derived record frame. The same target may occur in several groups. A completed source with zero matches has an entry with an empty tuple. A derived input for zero sources has an empty mapping. An empty record frame retains its provider schema and CRS in all three cases. A handler can work with its frame without changing another handler’s input or a cached value.

For example, three blocks can select the following streets.

```python
{"B1": ("S1", "S2"), "B2": ("S2", "S3"), "B3": ()}
```

The street frame contains three records. An accessibility metric can pass `streets.records` to its graph builder. A metric that reports a street length for each block–street correspondence can compute three lengths and look them up for each of the four relationships. A later operation from streets to crossings exposes street IDs as its immediate sources.

Providers supply schema-validated record frames. Location operations produce source groups. The runtime retains both through input resolution, cache selection and handler invocation. It must be possible to deliver an input to a handler without constructing a geometry-bearing row for every correspondence.

Location IDs and source groups express membership. Record row order, mapping iteration order, and target tuple position carry no ranking. Authors who need ranking express it as data. [Existing ordering contract](../skills/lyra-metric/references/authoring.md#select-records-or-relationships)

## Operation arguments

| Function | Positional arguments | Returns |
| --- | --- | --- |
| Optional target selector | Source `LocationInput`, symbolic target Ibis table | Filtered Ibis table |
| Mapper with a target selector | Source `LocationInput`, candidate `GeoDataFrame` with one provider record per matching target ID | Source-to-target mapping |
| Mapper without a target selector | Source `LocationInput` | Source-to-target mapping |

In a district → block → street route, the street mapper receives block records and can inspect the district → block mapping on its source input. Its candidate street frame contains the streets selected by the Ibis filter. The mapper produces the block → street mapping that the next consumer sees. If the caller selected the blocks directly, the same mapper receives a source with `targets_by_source=None`.

For the accessibility example, the selector filters the street provider for the block batch. Lyra materializes those candidates once for the mapper. The mapper can use one in-memory spatial join to identify matching block–street pairs, then group them by block. This requires no second street-provider query. The selector can apply a conservative spatial filter as long as the candidate pool contains every street the mapper needs.

## Direct construction

Authors can construct inputs for direct handler calls with `LocationInput(records=frame)` or `LocationInput(records=frame, targets_by_source=groups)`. Construction works without a registered provider. It requires a GeoDataFrame with an active `geometry` column, a declared CRS, and unique, nonempty string `location_id` values. Source and target IDs in the mapping must also be nonempty strings.

Construction rejects repeated targets within a group, mapped targets with no record, and derived records with no corresponding target. The same target appearing once in each of two different groups is valid. The registered provider schema validates dataset-specific requirements such as an exact CRS and positive travel times. Authors can apply that schema explicitly to a fixture before constructing the input.

## Saved inputs

Local and Python-client readers reconstruct a `LocationInput` for the entire requested batch from saved data. A run requesting B1 and B2 returns the records and source groups for both blocks even if B1’s score came from cache and the handler ran only for B2. A shared street occurs once in the combined records and remains in each applicable source group. Cold, partially cached, and fully cached runs expose the same logical input for the same request. The execution report identifies which computations ran. An input marked `not_materialized` retains its existing unavailable status. [Saved-input availability](../docs/src/content/docs/use/results.md#read-location-inputs-and-export-geoparquet)

Records and mappings are independently downloadable. The records download uses the provider’s spatial schema. For a derived input, the mapping download is an Arrow table with one row per immediate source and two columns, `source_location_id` (string) and `target_location_ids` (list of strings).

| Selection | Downloadable mapping | Python `targets_by_source` |
| --- | --- | --- |
| Direct selection | No mapping component, identified by the saved input’s provider kind | `None` |
| Operation with zero sources | Zero rows with the declared mapping schema | `{}` |
| B3 selected, zero matches | One row containing B3 and an empty list | `{"B3": ()}` |

A GeoParquet export contains one feature per distinct record and carries the job ID and input name in its Lyra metadata. Clients can download the mapping separately when they need the block assignments.

## Cache semantics

Operation and metric granularity remain independent. Full-granularity computations retain the identity of their entire bound input. Per-location operations retain completed groups, including empty groups. For per-location metrics, the runtime restricts related inputs to the demanded primary locations, keeps the applicable relationships, and supplies the distinct records reachable through them. Independent inputs retain their full context.

In the example, a block-owned cache miss for B2 alone supplies `{"B2": ("S2", "S3")}` and two street records. A miss for B3 alone supplies `{"B3": ()}` and an empty street frame. A street-owned miss for S2 alone supplies one street record and `{"B1": ("S2",), "B2": ("S2",)}`. Both incoming relationships contribute to that street’s calculation. Full and partial hits must preserve the same observable selections as fresh execution for the same demand.

Two bindings can have identical target records and assign them to different source groups. Cache identity must retain the participating operation computations, provider scopes and relevant groups. The existing revision and intervention rules apply. The new handler contract needs a distinct cache protocol identity because the meaning of counting input rows changes.

## Implementation and verification

- Preserve unique target records at the point where the executor currently expands them. Keep relationship membership independently of frame row positions through chained operations, target selection, partial reuse, and saved-input capture. [Operation forwarding](../src/lyra/runtime/operations.py) · [Input slicing](../src/lyra/runtime/native_inputs.py) · [Lineage](../src/lyra/runtime/lineage.py)
- Keep one immutable mapping available to readers where ownership permits and give each handler an isolated working frame. The storage layout can continue using qualified records, operation pairs and source-group completion data. [Handler arguments](../src/lyra/runtime/arguments.py) · [Operation storage](../src/lyra/runtime/operation_pairs.py) · [Saved input capture](../src/lyra/runtime/input_capture.py)
- Verify direct and derived empty inputs, overlapping targets, zero-match groups, chained routes, interventions, and handler mutation isolation. Compare results on cold execution, a full hit, and a partial hit for both block-owned and street-owned outputs. Include a relationship-aware calculation as well as a records-only calculation.
- Compare local and client reads of the same logical input after cold, partially cached, and fully cached runs. Include a shared target and a source with zero targets. Decode the Arrow components independently and check that the GeoParquet export contains unique features and identifies the job and input.
- Exercise direct construction without a provider registration. Cover shared targets, malformed IDs, missing active geometry or CRS, and each invalid membership case.
- Benchmark peak memory and input preparation as the number of relationships grows with the distinct target count held constant. Count distinct records and relationships separately to make the comparison interpretable. [Benchmark guide](../docs/src/content/docs/contribute/benchmarks.mdx)

## Related documents

[Glossary](GLOSSARY.md) · [Decision on records and correspondences](docs/adr/0001-separate-records-and-correspondences.md) · [Proposed Ibis correspondence queries](location-queries.md)
