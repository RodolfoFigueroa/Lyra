# Keep intervention semantics in Lyra and reuse heuristic search machinery

Lyra must search a finite intervention universe over general graphs of ordinary Python metrics. Lyra owns intervention semantics and the integration with forward evaluation, and uses adaptive large neighborhood search (ALNS) as its initial search direction. This keeps search mechanics out of plugins while leaving Lyra in control of which changes are allowed and which plans are feasible.

## Considered options

Requiring a mathematical operations library or symbolic implementation for every metric would change the plugin authoring contract. Exact or symbolic composition and Bayesian optimization over black-box graphs remain alternatives for later investigation. The adapter contract, search operators, and optional repair solver still require design.
