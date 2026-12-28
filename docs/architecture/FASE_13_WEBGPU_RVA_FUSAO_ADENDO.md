# Phase 13 — R80 fusion experiment: prospective F7/F9 split

Preserve all prior accepted R80/R2/RVT, A1 ND and original A2 exact manifests. Private experiment only, no production, Auto, PH04, physical timing, EPI/MEPI, or stable. Existing physical phone receipt is exploratory; no rerun implied. This plan fixes roster before native outcome.

## WP-P13-WG-RVA08-F7-FUSED-R80 (engineering)

Dependencies: WP-P13-WG-RVA07-F9-R-QUALITY, WP-P13-WG-RVA07C-F7-R80-RESIDENT. Allowed paths:
- web/worker/optimal_webgpu_actor_r.ts
- web/worker/optimal_webgpu_actor_r_fused.ts
- web/worker/optimal_webgpu_rva_r80_session.ts
- tests/unit/f7/webgpu_actor_r_fused.test.ts
- tests/unit/f7/webgpu_actor_r_session.test.ts
- tests/unit/f7/webgpu_actor_r80_session.test.ts
- docs/audits/handoffs/WP-P13-WG-RVA08-F7-FUSED-R80.md

Literal: `python scripts/project_governance.py && node --test tests/unit/f7/webgpu_actor_r_fused.test.ts tests/unit/f7/webgpu_actor_r_session.test.ts tests/unit/f7/webgpu_actor_r80_session.test.ts tests/unit/f7/webgpu_actor_r.test.ts tests/unit/f7/webgpu_rvi_selective_train.test.ts tests/unit/f7/webgpu_rvi_selective.test.ts tests/unit/f7/webgpu_rvi_critic.test.ts tests/unit/f7/webgpu_rvi_kernel_async.test.ts tests/unit/f7/webgpu_rvi_physical_session.test.ts && npm --prefix web run typecheck && npm --prefix web run build`.

Engineering acceptance only: explicit private R80 opt-in, source gate typed boolean, only resident teacher R80, default R2/R80 unchanged. Fused shader includes exact original scalar bodies (do not duplicate or rewrite math), ordered reduction of each gradient component, serial loss/norm/nonzero/canonical clock decisions, disjoint param Adam, uniform workgroup storage barriers, post witness before advance, tail62/63 exact; sticky errors and all-zero preserve Adam clock/network, old rollback semantics, memory cap unchanged. Structural mocks for both row counts, fused/audit roster, all-zero, invalid readback, cancellation, admission and lifecycle; no native credit. Exact byte reversals 4 files (8/5/2/1 spans) preserve A2 source and old tests. Run literal including pinned build (if local toolchain unavailable verify exact immutable CI build); no global CI claim. F9 review and actual return stage separate.

## WP-P13-WG-RVA09-F9-FUSED-NATIVE (actual native gate, no R80 quality)

Dependencies: RVA08 F7 approved, RVA07 F9 approved. Allowed paths:
- tests/performance/webgpu_rva_fused_short/
- .github/workflows/wg-rva-fused-short.yml
- docs/audits/FASE_13_WEBGPU_RVA_FUSAO_PRE_REGISTRO.md
- docs/audits/handoffs/WP-P13-WG-RVA09-F9-FUSED-NATIVE.md

Literal: `python scripts/project_governance.py && python -m pytest -q tests/performance/webgpu_rva_fused_short/test_gate.py && npm --prefix web run typecheck && npm --prefix web run build && RVA_FUSED_SHORT_RECEIPT=/tmp/wg-rva-fused-short.json timeout 5400s python tests/performance/webgpu_rva_fused_short/browser_gate.py && RVA_FUSED_SHORT_RECEIPT=/tmp/wg-rva-fused-short.json timeout 1200s python tests/performance/webgpu_rva_fused_short/check_receipt.py`.

Before dispatch: source pin SHA/tree, exact new manifest (all A2 manifest paths plus A2 manifest, derivative files, new shader, tests and all relevant transitive module inputs), exact inverse revised four files back to A2 and nested original A3/R2 source manifests; compiled session bundle pin from regular checkout esbuild 0.25.5, no symlinks; old artifacts not modified. Candidate source gate fails closed. Python/Node/toolchain/software browser versions same as A2. Preflight strict Ruff, old source/tests and new F7 literal. No native until F9 prospectively reviews exact derivative helpers, native observer expected rosters and offline tests/negative controls. Workflow manual single run, main private owner, permissions contents read, serial non-cancelling concurrency and job cap 145min. A timeout/incomplete gate is ND, not evidence of speed. No retries unless separate Coordinator decision.

### Actual fixed roster

First smallest native adversarial actor canaries: synthetically constructed trusted R80 teacher transfer from production module, same original and fused shader, zero gradients with nonzero old moments (verify no clock increment/no state change), near ReLU kink and canonical positive update, corrupted noncanonical flag and invalid readback fail closed. Do not change product shader or kernel to insert synthetic math. Use actual native test observer and readback linked to observed map bytes; F7 mocks alone do not prove shader compile or behavior. If an adversary cannot be reached without violating private R80 lease, preserve actual R2 historical proof plus F7 structural only, state limitation before any run rather than fabricating marker.

Eight positive short composition cells in fixed order:
1. seed0 modular lean
2. seed0 modular audit
3. seed0 fused lean
4. seed0 fused audit
5. seed9 modular lean
6. seed9 modular audit
7. seed9 fused lean
8. seed9 fused audit

Each cell a fresh real software Worker, source critic Q01 exact u40/960, 81 teachers and historical actual source counts, no GN, same original fixture, 1536/96, 66816 origins/469422 candidates; active1534/1535 and historical per-seed final source identity/teacher proof. Existing source lease cannot legally be created before complete u40. This is not completing R80: execute exactly two committed epochs of the R80 private capability (48 batches, tail62 or63), request cancellation after epoch2 from progress boundary, verify returned status failed/reason canceled and last committed actor epoch2 retained, flags/digest and cleanup. No third actor epoch and no full post-seal claim, source/teacher preseal and actual transfer verified. No physical device, no heldout rollout, no quality battery or new seed. Stop on first science/engineering mismatch and preserve partial receipt. All per-cell timing bounds owned by source unchanged (native30s, init software75s, source blocks300s, actor boundary75s, parent per-lane6570s, global campaign 5400s; no extension after output).

Compare each modular/fused lean vs audit pair and cross-variant same teacher/witness/source, exact initial P/m/v and orders, same 48 attempted/nonzero clocks and order of row count. Actual observer verifies full native dispatch/binds, all actual map bytes linked to pack/audit, no per-minibatch reads, no extra teacher H2D, one transfer. Fused lean 49 dispatch/epoch (24 forward +24 fused +pack), 3 pipelines and 1 map/epoch. Fused audit 73 dispatch/epoch (24 pre +24 forward+24 fused +pack), 4 pipelines, 2 maps/epoch; historical modular 121/169, 6/8, 1/2 respectively. Count exact writes/upload/copy/allocation/cleanup as original, two completed epoch boundaries, stage counters reflect actual native call roster not self-reported only. Compare full raw64/represented64/ordered32 same-snapshot all48 batches/each audited cell, independent exact batch ordering and tail, all p/m/v, per-row activations/actions/loss, gradients and nonzero decisions with original ATOL1e-5+RTOL1e-4 and near-kink treatment/far mask0. Exact within-variant lean/audit pack and network hashes; cross-variant exact is expected (same arithmetic), if differs report exact diff/numeric under original envelope and explicit review before acceptance; do not silently weaken same-snapshot criteria. No bitwise global quality inference.

Final receipt bounded 1MiB; raw audit streamed and discarded one epoch in flight; only counters/hashes/metrics and exact retained-epoch result, error labels allowlist. Verify receipt independently without training. Accepted only if all prescribed short arms and adversaries satisfy scoped gates; counts savings actual only after successful native gate. Physical performance, setup, long R80, actor-only quality, other loss/shape profiles remain separate; no claim of a reduction beyond observed dispatch count. Further full/native/physical benchmark requires explicit decision.
