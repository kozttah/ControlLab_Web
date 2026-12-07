# Phase 17 operations (RPC 1.0, additive)

All references are exact and scoped to the request project. The request must supply either a canonical inline source or a reference, not both. A reference uses `{id, revision}`, optionally with a `kind` matching the registered object. The Worker does not evaluate code or design gains. A preview does not register or overwrite assets.

## statespace.inspect_closed_loop and statespace.simulate_closed_loop

Both use a linear `plant_ref` (or canonical `plant`) and `controller_ref` (or canonical `controller`). An eligible nonlinear composition binds the saved plant by its canonical snapshot; an explicit competing plant cannot silently replace it. The descriptor identifies the profile, model revisions, named and dimensioned ports, directed connections, sign and domain. Inspecting a model is not a promise that the selected profile can be simulated or exported.

Simulation adds `x0`, `controller_x0`, `n_steps`, `horizon`, and `reference` as appropriate. For a discrete model the horizon follows its declared period; a continuous model uses its declared integration profile with an explicit output grid. A regulation-only controller has no reference port. Results include the descriptor, finite time grid, named signals, and diagnostics; a preview is not proof of stability.

## statespace.export_closed_loop_pvm

Passes the exact pinned, audited nominal configuration to the existing official file exporter. Only the declared exportable subset is enabled; check the same initial states, reference, sign and timing before serializing. A response contains `bytes_base64`, size, SHA-256 and the inspected descriptor. The app does not execute the file, and the external simulator requires an explicit user action.

## frequency.tune_siso

Takes `plant_ref` or `plant`, `method`, a `structure` where applicable, and method-specific `parameters`. The domain follows the source; manual gains and discrete parametrization never imply a domain conversion. The returned canonical controller and closed loop are separate from the provenance and achieved evidence. An unavailable rule or inadmissible target returns a diagnostic rather than silently switching methods. The legacy `frequency.design_pid` remains unchanged.

For `method=direct`, the original plant must be strictly stable. Set either `target_tf` or the standard-target parameters (`target_time_constant`, optional `target_order` and `target_dc_gain`, default 0.9). The explicit target must retain any nonminimum-phase plant zeros with multiplicity. The resulting controller must be proper and strictly BIBO-stable; the original plant/controller interconnection must also be internally stable. A unit DC target can require a marginal integrator and be rejected.

Empirical methods may set `reduction_mode=automatic` instead of supplying `process_gain`, `tau1`, `tau2` or `delay`. The automatic profile covers compatible continuous all-pole real-lag models and reports the selected/recommended order, effective delay and adjustment errors. The tuning rule still determines admissible order and delay. Existing requests without the mode continue to use manual inputs.

## statespace.run_experiment and statespace.build_experiment_pi

A/B plant references accept canonical, strictly proper, SISO `StateSpace` or `TransferFunction` at the same rate/domain as the controllers. A TF must use `x0: []` for initial rest; a state-space plant takes the state vector of its registered realization. The simulator realizes the rational TF internally, without replacing its source kind, original revision or archive evidence. The operation does not add an external delay or perform model discretization. The P/PI builder takes `dt: null` for continuous design or a positive sampling period for the existing discrete Euler design.
