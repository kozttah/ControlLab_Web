import assert from "node:assert/strict";
import test from "node:test";
import { optimalTimeoutPolicy } from "../../../web/features/optimal_control/timeout_policy.ts";
import { adaptiveStopNotice } from "../../../web/features/optimal_control/adaptive_status.ts";
import { MESHLESS_OPERATIONS, OPTIMAL_CONTROL_OPERATIONS as grid } from "../../../web/bridge/protocol/optimal_control.ts";

test("somente síntese adaptativa solicita prazo cooperativo; limite máximo permanece 120 s", () => {
  for (const max_refinements of [null, 1, 12]) {
    const payload = {problem:{grid:{kind:"adaptive"},options:{max_refinements}},engine:"rust_wasm"};
    assert.deepEqual(optimalTimeoutPolicy(grid.solve,payload),
      {hard_timeout_ms:120_000,soft_timeout_ms:105_000});
    assert.equal(payload.problem.options.max_refinements,max_refinements);
  }
  assert.deepEqual(optimalTimeoutPolicy(grid.solve,{problem:{grid:{kind:"uniform"}}}),{hard_timeout_ms:120_000});
  assert.deepEqual(optimalTimeoutPolicy(grid.solve,{problem:null}),{hard_timeout_ms:120_000});
});

test("prepare, simulação e operações sem malha preservam prazos anteriores", () => {
  const payload={problem:{grid:{kind:"adaptive"}}};
  for (const op of [grid.prepare,MESHLESS_OPERATIONS.prepare])
    assert.deepEqual(optimalTimeoutPolicy(op,payload),{hard_timeout_ms:30_000});
  assert.deepEqual(optimalTimeoutPolicy(MESHLESS_OPERATIONS.train,payload),{hard_timeout_ms:900_000});
  for (const op of [grid.rollout,MESHLESS_OPERATIONS.diagnose])
    assert.deepEqual(optimalTimeoutPolicy(op,payload),{hard_timeout_ms:120_000});
});

test("resultado parcial por prazo não é falha numérica nem falta de memória", () => {
  const raw = {
    status:"partial",adaptive_status:"resource_limit",adaptive_resource_reason:"adaptive_deadline",
    adaptive_policy_level:3,adaptive_failed_level:4,adaptive_failed_stage:"transport",policy_status:"converged",
  };
  const notice=adaptiveStopNotice(raw,true);
  assert.match(notice?.heading??"",/prazo de cálculo/u);
  assert.doesNotMatch(notice?.heading??"",/numérica|memória/u);
  assert.equal(notice?.retained,true);
  assert.match(notice?.detail??"",/último nível completo \(3\)/u);
  assert.match(notice?.detail??"",/critério adaptativo geral não foi atendido/u);
  assert.match(notice?.detail??"",/simular.*nesta sessão/u);
  assert.doesNotMatch(adaptiveStopNotice({...raw,adaptive_resource_reason:"adaptive_peak_memory"},true)?.heading??"",/prazo/u);
});
