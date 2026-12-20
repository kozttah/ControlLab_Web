import test from "node:test";
import assert from "node:assert/strict";
import {
  describeFallbackReason,
  formatOptimalEngineStatus,
  formatStageProgress,
} from "../../../web/features/optimal_control/engine_status.ts";

test("F8 Phase 13 engine status formats Python default, WASM active, and plain-language fallback", () => {
  const pyDefault = formatOptimalEngineStatus({
    engine_requested: "python",
    engine_effective: "python",
    abi_version: null,
    wasm_available: false,
    fallback_reason: null,
  });
  assert.equal(pyDefault.isFallback, false);
  assert.match(pyDefault.badge, /Python/);
  assert.equal(pyDefault.exportedDiagnostic.engine_effective, "python");

  const wasmActive = formatOptimalEngineStatus({
    engine_requested: "rust_wasm",
    engine_effective: "rust_wasm",
    abi_version: 1,
    wasm_available: true,
    fallback_reason: null,
  });
  assert.equal(wasmActive.isFallback, false);
  assert.match(wasmActive.badge, /WASM/);
  assert.equal(wasmActive.exportedDiagnostic.engine_effective, "rust_wasm");

  const fallback = formatOptimalEngineStatus({
    engine_requested: "rust_wasm",
    engine_effective: "python",
    abi_version: 99,
    wasm_available: false,
    fallback_reason: "incompatible_abi",
  });
  assert.equal(fallback.isFallback, true);
  assert.doesNotMatch(fallback.detail, /incompatible_abi/);
  assert.match(fallback.detail, /incompatível/i);
  assert.equal(fallback.exportedDiagnostic.fallback_reason, "incompatible_abi");

  assert.match(describeFallbackReason("load_failed_http_404"), /carregar/i);
  assert.match(describeFallbackReason("stiff_picard_fallback"), /rígida/i);

  assert.equal(formatStageProgress("critic", 4, 10, "rust_wasm"), "Treinando crítico (4/10) · WASM");
  assert.equal(formatStageProgress("actor", 2, 5, "python"), "Refinando ator (2/5) · Python");
  assert.equal(formatStageProgress("grid", 1, 1, "rust_wasm"), "Resolvendo malha (1/1) · WASM");
});
