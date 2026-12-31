# Separate historical WebGPU diagnostics from current release gates

Coordinator decision, 2026-12-31: authorize separating immutable diagnostic
campaigns from the current preview CI, keeping their workflows, inputs, pins,
results and previous F9 acceptance unchanged. The aggregate D/G gate previously
collected private, mutually incompatible helper modules in the same interpreter;
17 collection errors prevented all mandatory product tests from executing.
Several historical entry points explicitly validate a past commit/tree/source
manifest or are standalone diagnostic scripts, not current pytest suites.

`scripts/ci_historical_diagnostics.json` is the exact 31-file routing inventory.
Each entry binds a diagnostic test path and its SHA-256 to the existing manually
dispatched, candidate-pinned workflow and its SHA-256. Run a historical campaign
at its original reviewed revision with that workflow's original inputs and
entry points; this routing change does not claim a new pass or acceptance for
any historical experiment. A changed/missing/duplicate entry fails closed.
No wildcard/directory exclusions are used. New or unlisted test files remain
mandatory, including the prospective C80/RBC80 policy quality test.
The remaining D/G suites, JUnit no-empty/no-skip/xfail check, independent corpus
receipts and release checks are unchanged. E keeps its real RPC response checks;
engine initialization is observed separately under the existing initialization
deadline so cold browser provisioning is not misclassified as solve latency.

This correction is infrastructure-only; no model, numerical tolerances, motor
selection, production training or stable release is altered.
