# Require version evidence to reuse an external read

An origin ID can name a table or file whose contents change at the same address. Treating an omitted revision as a promise of fixed contents would let an ordinary omission silently serve stale results. Lyra therefore treats the observed version as unknown unless the author supplies a revision or the provider establishes equivalent evidence tied to the read.

Within one evaluation, consumers can share a computed dependency. Across evaluations, reuse requires matching evidence for each external source that contributed to the value.
