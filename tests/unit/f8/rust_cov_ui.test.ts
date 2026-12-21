import assert from "node:assert/strict";
import test from "node:test";
import {
  adaptiveStageTimings, applyEngineSelection, buildEngineSelectorOptions, describeEngineCapabilities,
  formatExecutionProvenance, restoreEngineSelection,
} from "../../../web/features/optimal_control/engine_status.ts";
import type { OptimalEngineProvenanceDto } from "../../../web/bridge/protocol/optimal_control.ts";

test("disponibilidade prospectiva não confunde suporte com execução nem muda escolha explícita", () => {
  const opts=buildEngineSelectorOptions({selected:"rust_wasm",wasmAvailable:false,rustEligible:false});
  assert.equal(opts[1].selected,true);
  assert.equal(opts[1].disabled,false);
  const capability=describeEngineCapabilities({
    wasm_available:true,supported_stages:["rollout"],fallback_reason:"auto_profile_not_promoted",
  });
  assert.match(capability??"",/disponível.*Simulação.*ainda não foi habilitado.*não confirma execução/u);
  assert.equal(describeEngineCapabilities({wasm_available:"yes"}),undefined);
});

test("procedência híbrida mantém pedido, etapas de execução e fallback sem prometer ganho", () => {
  const base={task_id:"t",contract_version:"1.0",engine_abi_version:"1",wasm_available:true};
  const shaped={
    ...base, engine_requested:"rust_wasm",engine_effective:"hybrid",
    execution_verified:true,executed_in_rust:true,mixed_path:true,
    fallback_reason:null,operation_counts:{rust_rk4_steps:8,python_actions:2},
    stages:{
      rollout:{...base,stage:"rollout",capability:"rollout",engine_requested:"rust_wasm",engine_effective:"hybrid",
        executed_in_rust:true,mixed_path:true,fallback_reason:null, operation_counts:{rust_rk4_steps:8,python_actions:2}},
      terminal_evaluation:{...base,stage:"terminal_evaluation",capability:"terminal",engine_requested:"rust_wasm",
        engine_effective:"python",executed_in_rust:false,mixed_path:false,fallback_reason:"terminal_setup_uses_python_reference",
        operation_counts:{python_trims:1}},
    },
  } satisfies OptimalEngineProvenanceDto;
  const result=formatExecutionProvenance(shaped);
  assert.equal(result.requestedLabel,"Rust/WASM");
  assert.match(result.badge,/Híbrido/u);
  assert.doesNotMatch(result.detail,/ganho|aceleração/u);
  assert.equal(result.stages[0].label,"Simulação em malha fechada");
  assert.equal(result.stages[1].effectiveLabel,"Python");
  assert.match(result.stages[1].fallbackDetail,/LQR.*Python/u);
  assert.equal(result.stages[0].elapsedSeconds,undefined);
});

test("apresenta tempos medidos por nível, sem inventar tempo ou atribuir uma etapa inteira a Rust", () => {
  const levels=adaptiveStageTimings([
    {level:4,stages:{transport:{seconds:.2,rust_advance_seconds:.05},howard:{seconds:.1,rust_advance_seconds:0}}},
    {level:5,stages:{indicators:{seconds:NaN},unexpected:{seconds:1}}},
  ]);
  assert.deepEqual([...levels],[[4,[{label:"Transporte",seconds:.2,rustSeconds:.05},{label:"Howard",seconds:.1}]]]);
});

test("salvar e reabrir seleção Python não herda o motor antigo do resultado", () => {
  const history={engine_requested:"rust_wasm",engine_effective:"rust_wasm"};
  const previouslySaved={engine_selection:"rust_wasm",engine_provenance:history};
  const saved=applyEngineSelection(previouslySaved,"python");
  assert.equal(restoreEngineSelection(saved.engine_selection),"python");
  assert.equal(saved.engine_provenance,history);
  assert.equal(saved.engine_provenance.engine_requested,"rust_wasm");
});

test("alvo por ponto explica o método principal sem confundir possibilidade com execução Rust", () => {
  const base = {
    task_id:"point", contract_version:"1.0", engine_abi_version:"1",
    engine_requested:"rust_wasm", wasm_available:true, execution_verified:true,
    fallback_reason:"main_method_uses_python_for_point_target", operation_counts:{},
  } as const;
  for (const engine_effective of ["python","hybrid"] as const) {
    const usedRust=engine_effective==="hybrid";
    const formatted=formatExecutionProvenance({
      ...base, engine_effective, executed_in_rust:usedRust, mixed_path:usedRust, stages:{},
    });
    assert.equal(formatted.requestedLabel,"Rust/WASM");
    assert.match(formatted.badge, usedRust?/Híbrido/u:/Motor efetivo: Python/u);
    assert.match(formatted.detail,/método principal roda em Python.*alvo por ponto/u);
    assert.match(formatted.detail,/LQR terminal pode usar Rust\/WASM/u);
    assert.equal(formatted.exportedDiagnostic.executed_in_rust,usedRust);
  }
});

test("refit híbrido não atribui ao treino o motivo informado só pelo diagnóstico", () => {
  const base = {
    task_id:"refit", contract_version:"1.0", engine_abi_version:"1",
    engine_requested:"rust_wasm", wasm_available:true, execution_verified:true,
  } as const;
  const reason="not_dispatched_to_wasm";
  const formatted=formatExecutionProvenance({
    ...base, engine_effective:"hybrid", executed_in_rust:true, mixed_path:true,
    fallback_reason:reason, operation_counts:{rust_actor_steps:7,python_diagnostic_runs:2},
    stages:{
      actor_refine:{...base,stage:"actor_refine",capability:"actor",engine_effective:"rust_wasm",
        executed_in_rust:true,mixed_path:false,fallback_reason:null,operation_counts:{rust_actor_steps:7}},
      diagnose:{...base,stage:"diagnose",capability:"simulate",engine_effective:"python",
        executed_in_rust:false,mixed_path:false,fallback_reason:reason,operation_counts:{python_diagnostic_runs:2}},
    },
  });
  assert.equal(formatted.isFallback,false);
  assert.match(formatted.badge,/Híbrido/u);
  assert.match(formatted.detail,/Rust\/WASM e em Python/u);
  assert.doesNotMatch(formatted.detail,/referência/u);
  assert.equal(formatted.stages[0].effectiveLabel,"Rust/WASM");
  assert.equal(formatted.stages[0].fallbackDetail,"");
  assert.equal(formatted.stages[1].label,"Bateria de diagnóstico");
  assert.equal(formatted.stages[1].effectiveLabel,"Python");
  assert.match(formatted.stages[1].fallbackDetail,/Python de referência/u);
  assert.equal(formatted.exportedDiagnostic.fallback_reason,reason);
});
