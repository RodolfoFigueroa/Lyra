# Give the session ownership of reusable resources

Successive evaluations often need the same expensive connection or dataset index. The session owns built-in and custom resources and permits one active evaluation at a time, including cleanup. Each evaluation owns its overlays and staging so that running B after A gives the same logical result for B as a fresh session with the same effective inputs and source data.

## Considered options

Per-evaluation setup with an opt-in session lifetime would make authors choose a lifetime to amortize setup. Requiring stateless resources would also rule out useful infrastructure such as connection pools. A single isolation rule permits both kinds of reuse and applies equally to custom and managed resources.
