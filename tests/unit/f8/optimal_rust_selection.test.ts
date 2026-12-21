import test from "node:test";
import assert from "node:assert/strict";
import {
  buildEngineSelectorOptions,
  formatExecutionProvenance,
  resolveOptimalEngine,
  restoreEngineSelection,
  serializeEngineSelection,
} from "../../../web/features/optimal_control/engine_status.ts";
import type { OptimalEngineProvenanceDto } from "../../../web/bridge/protocol/optimal_control.ts";

test("WP-18 selector exposes Python, Rust/WASM, and Rust-first Auto according to capabilities", () => {
  // Unsupported operations stay on Python
  const optsUnqualified = buildEngineSelectorOptions({
    selected: "auto",
    wasmAvailable: true,
    rustEligible: false,
  });
  assert.deepEqual(
    optsUnqualified.map((o) => o.value),
    ["python", "rust_wasm", "auto"],
  );
  assert.equal(optsUnqualified[1].disabled, false);
  assert.equal(optsUnqualified[2].selected, true);

  const conservative = resolveOptimalEngine({
    selected: "auto",
    wasmAvailable: true,
    rustEligible: false,
  });
  assert.equal(conservative.effectiveExpected, "python");
  assert.match(conservative.note, /esta operação usa Python/i);
  const automatic = resolveOptimalEngine({ selected: "auto", wasmAvailable: true, rustEligible: true });
  assert.equal(automatic.effectiveExpected, "rust_wasm");
  assert.match(automatic.note, /prioriza Rust/i);
  assert.equal(resolveOptimalEngine({ selected: "auto", wasmAvailable: false, rustEligible: true }).effectiveExpected, "python");

  // When WASM is unavailable: Rust/WASM is disabled and explains why
  const optsNoWasm = buildEngineSelectorOptions({
    selected: "rust_wasm",
    wasmAvailable: false,
    rustEligible: false,
    unavailableReason: "load_failed_http_404",
  });
  assert.equal(optsNoWasm[1].disabled, false);
  assert.equal(optsNoWasm[1].selected, true);
  assert.match(optsNoWasm[1].label, /indisponível/i);
  const resolvedNoWasm = resolveOptimalEngine({
    selected: "rust_wasm",
    wasmAvailable: false,
    rustEligible: false,
    unavailableReason: "load_failed_http_404",
  });
  assert.equal(resolvedNoWasm.effectiveExpected, "python");
  assert.match(resolvedNoWasm.note, /carregar/i);

  // Persistence defaults legacy/invalid values to python
  assert.equal(restoreEngineSelection(undefined), "python");
  assert.equal(restoreEngineSelection("unknown"), "python");
  assert.equal(serializeEngineSelection("rust_wasm"), "rust_wasm");
  assert.equal(serializeEngineSelection("auto"), "auto");
});

test("WP-18 formats hybrid stages, critic-only without actor, and Python recovery diagnostics", () => {
  // Critic-only (no actor stage) hybrid provenance
  const criticOnlyProv: OptimalEngineProvenanceDto = {
    contract_version: "optimal-rust-ir/1.0",
    engine_abi_version: "optimal-rust-abi/1.0",
    task_id: "task-critic-only",
    engine_requested: "rust_wasm",
    engine_effective: "hybrid",
    wasm_available: true,
    execution_verified: true,
    executed_in_rust: true,
    mixed_path: true,
    fallback_reason: null,
    operation_counts: { wasm_vi_batches: 6, python_mlp_evals: 6 },
    stages: {
      critic_vi: {
        stage: "critic_vi",
        capability: "vi",
        contract_version: "optimal-rust-ir/1.0",
        engine_abi_version: "optimal-rust-abi/1.0",
        task_id: "task-critic-only",
        engine_requested: "rust_wasm",
        engine_effective: "hybrid",
        wasm_available: true,
        executed_in_rust: true,
        mixed_path: true,
        operation_counts: { wasm_vi_batches: 6, python_mlp_evals: 6 },
        fallback_reason: null,
      },
    },
  };
  const formattedCritic = formatExecutionProvenance(criticOnlyProv);
  assert.equal(formattedCritic.isHybrid, true);
  assert.equal(formattedCritic.hasActorStage, false);
  assert.match(formattedCritic.badge, /Híbrido/i);
  assert.equal(formattedCritic.stages.length, 1);
  assert.equal(formattedCritic.stages[0].stage, "critic_vi");
  assert.equal(formattedCritic.exportedDiagnostic.executed_in_rust, true);
  assert.equal(formattedCritic.exportedDiagnostic.mixed_path, true);

  // Stiff Picard recovery provenance
  const recoveryProv: OptimalEngineProvenanceDto = {
    contract_version: "optimal-rust-ir/1.0",
    engine_abi_version: "optimal-rust-abi/1.0",
    task_id: "task-stiff",
    engine_requested: "rust_wasm",
    engine_effective: "python",
    wasm_available: true,
    execution_verified: true,
    executed_in_rust: false,
    mixed_path: false,
    fallback_reason: "picard_failures_12_recovered_python",
    operation_counts: { python_transport_tables: 1, python_howard_solves: 1 },
    stages: {
      transport: {
        stage: "transport",
        capability: "transport",
        contract_version: "optimal-rust-ir/1.0",
        engine_abi_version: "optimal-rust-abi/1.0",
        task_id: "task-stiff",
        engine_requested: "rust_wasm",
        engine_effective: "python",
        wasm_available: true,
        executed_in_rust: false,
        mixed_path: false,
        operation_counts: { python_transport_tables: 1 },
        fallback_reason: "picard_failures_12_recovered_python",
      },
    },
  };
  const formattedRecovery = formatExecutionProvenance(recoveryProv);
  assert.equal(formattedRecovery.isFallback, true);
  assert.match(formattedRecovery.detail, /Picard/i);
  assert.equal(
    formattedRecovery.exportedDiagnostic.fallback_reason,
    "picard_failures_12_recovered_python",
  );
});
