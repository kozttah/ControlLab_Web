import test from "node:test";
import assert from "node:assert/strict";
import {
  applyEngineSelection, buildEngineSelectorOptions, describeEngineCapabilities,
  describeEngineSelection, formatExecutionProvenance, formatOperationCounts,
  resolveOptimalEngine, restoreEngineSelection,
} from "../../../web/features/optimal_control/engine_status.ts";
import type { OptimalEngineProvenanceDto, OptimalStageProvenanceDto } from "../../../web/bridge/protocol/optimal_control.ts";

const base = {
  task_id: "p13-hybrid-ui", contract_version: "1.0", engine_abi_version: "1",
  engine_requested: "auto", wasm_available: true, execution_verified: true,
} as const;

function provenance(overrides: Partial<OptimalEngineProvenanceDto> = {}): OptimalEngineProvenanceDto {
  return {
    ...base, engine_effective: "python", executed_in_rust: false, mixed_path: false,
    fallback_reason: "auto_profile_not_promoted", operation_counts: {}, stages: {},
    ...overrides,
  };
}

function stage(overrides: Partial<OptimalStageProvenanceDto>): OptimalStageProvenanceDto {
  return {
    ...base, stage: "critic_vi", capability: "vi", engine_effective: "hybrid",
    executed_in_rust: true, mixed_path: true, fallback_reason: null, operation_counts: {},
    ...overrides,
  };
}

test("Automático sem qualificação nova não promete aceleração nem altera a opção", () => {
  assert.match(describeEngineSelection("auto"), /perfis ainda não habilitados/u);
  const options = buildEngineSelectorOptions({ selected: "auto", wasmAvailable: true, rustEligible: false });
  assert.equal(options[2].selected, true);
  assert.match(options[2].description, /não qualifica/u);
  const formatted = formatExecutionProvenance(provenance());
  assert.equal(formatted.requestedLabel, "Automático");
  assert.match(formatted.badge, /Python/u);
  assert.match(formatted.detail, /ainda não foi habilitado/u);
  assert.match(formatted.qualificationNote, /não qualificam outro perfil/u);
});

test("pedido explícito é prospectivo e não garante execução ou recuperação", () => {
  assert.match(describeEngineSelection("rust_wasm"), /pode.*Python.*não tem suporte/u);
  assert.doesNotMatch(describeEngineSelection("rust_wasm"), /executado|velocidade/u);
});

test("módulo disponível não prova qualificação ou execução", () => {
  const out = describeEngineCapabilities({
    wasm_available: true, supported_stages: ["vi", "rollout"], fallback_reason: "auto_profile_not_promoted",
  })!;
  assert.match(out, /disponível.*Etapas informadas: Iteração de valor, Simulação/u);
  assert.match(out, /não confirma execução nem ganho/u);
  assert.doesNotMatch(out, /Motor efetivo/u);
});

test("ABI incompatível na preparação não é resultado executado", () => {
  const out = describeEngineCapabilities({ wasm_available: false, fallback_reason: "incompatible_abi" })!;
  assert.match(out, /incompatível nesta verificação/u);
  assert.doesNotMatch(out, /executado em Python/i);
  const result = formatExecutionProvenance(provenance({
    engine_requested: "rust_wasm", wasm_available: false, fallback_reason: "incompatible_abi",
  }));
  assert.equal(result.isFallback, true);
  assert.match(result.detail, /incompatível/u);
});

test("seleção próxima e procedência salva são independentes", () => {
  const previous = provenance({
    engine_requested: "rust_wasm", engine_effective: "hybrid", executed_in_rust: true, mixed_path: true,
  });
  const saved = applyEngineSelection({ engine_selection: "rust_wasm", engine_provenance: previous }, "auto");
  assert.equal(saved.engine_selection, "auto");
  assert.equal(saved.engine_provenance, previous);
  assert.equal(formatExecutionProvenance(saved.engine_provenance).requestedLabel, "Rust/WASM");
  assert.equal(restoreEngineSelection(undefined), "python");
});

test("rota híbrida descreve parcelas registradas sem somar contadores heterogêneos", () => {
  const counts = { rust_domain_rk4_rows: 15, rust_terminal_rows: 3, python_critic_completed_fits: 2 };
  const result = formatExecutionProvenance(provenance({
    engine_effective: "hybrid", executed_in_rust: true, mixed_path: true, fallback_reason: null,
    operation_counts: counts, stages: { critic_vi: stage({ operation_counts: counts }) },
  }));
  assert.match(result.badge, /Híbrido/u);
  assert.match(result.stages[0].countsSummary, /Rust\/WASM: linhas de integração RK4: 15, linhas de avaliação terminal: 3 · Python: ajustes do crítico concluídos: 2/u);
  assert.match(result.qualificationNote, /não percentuais de tempo/u);
  assert.doesNotMatch(result.stages[0].countsSummary, /%|rust_|python_/u);
  assert.deepEqual(result.exportedDiagnostic.operation_counts, counts);
});

test("apenas terminal em Rust não implica método principal em Rust", () => {
  const result = formatExecutionProvenance(provenance({
    engine_effective: "hybrid", executed_in_rust: true, mixed_path: true,
    fallback_reason: "main_method_uses_python_for_point_target", operation_counts: { rust_terminal_rows: 4 },
    stages: { terminal_evaluation: stage({ stage: "terminal_evaluation", capability: "terminal",
      engine_effective: "rust_wasm", mixed_path: false, operation_counts: { rust_terminal_rows: 4 } }) },
  }));
  assert.match(result.detail, /método principal roda em Python/u);
  assert.match(result.stages[0].countsSummary, /Rust\/WASM: linhas de avaliação terminal: 4/u);
  assert.match(result.qualificationNote, /não comprovam ganho/u);
});

test("trabalho Python de ajuste, validação, custo e Gauss–Newton tem rótulos distintos", () => {
  const out = formatOperationCounts({ python_critic_completed_fits: 2, python_actor_completed_epochs: 3,
    python_validation_completed_passes: 4, python_cost_rows: 5,
    python_scalar_gn_rows: 6, python_stencil_transport_tables: 7 });
  assert.match(out, /Python: ajustes do crítico concluídos: 2, épocas do ator concluídas: 3, avaliações de validação concluídas: 4, linhas de avaliação de custo: 5, linhas escalares da busca Gauss–Newton: 6, tabelas de estênceis de transporte: 7/u);
});

test("contadores sem rótulo são preservados no export, sem identificadores opacos na interface", () => {
  const counts = { rust_future: 1, python_future: 2, bridge_future: 3 };
  const result = formatExecutionProvenance(provenance({ operation_counts: counts }));
  assert.equal(result.aggregateCountsSummary, "Contadores adicionais sem rótulo: 3 (diagnóstico exportado)");
  assert.deepEqual(result.exportedDiagnostic.operation_counts, counts);
  assert.doesNotMatch(result.aggregateCountsSummary, /future/u);
});

test("zero, negativos, infinito e NaN não são mostrados como trabalho positivo", () => {
  assert.equal(formatOperationCounts({ rust_domain_rk4_rows: 0, python_cost_rows: -1,
    python_scalar_gn_rows: NaN, rust_terminal_rows: Infinity }), "sem operações registradas");
});

test("fallback da bateria não é atribuído ao ator", () => {
  const result = formatExecutionProvenance(provenance({
    engine_effective: "hybrid", executed_in_rust: true, mixed_path: true,
    fallback_reason: "not_dispatched_to_wasm",
    stages: {
      actor_refine: stage({ stage: "actor_refine", capability: "actor", engine_effective: "rust_wasm",
        mixed_path: false, operation_counts: { rust_actor_mlp_vjp_rows: 4 } }),
      diagnose: stage({ stage: "diagnose", capability: "simulate", engine_effective: "python",
        executed_in_rust: false, mixed_path: false, fallback_reason: "not_dispatched_to_wasm",
        operation_counts: { python_diagnose_runs: 2 } }),
    },
  }));
  assert.equal(result.stages[0].fallbackDetail, "");
  assert.match(result.stages[1].fallbackDetail, /Python de referência/u);
  assert.match(result.stages[1].countsSummary, /Python: execuções de diagnóstico: 2/u);
  assert.doesNotMatch(result.detail, /recuperado|motor Python de referência/u);
});

test("busca Gauss–Newton do GPI incompleta tem explicação específica", () => {
  const result = formatExecutionProvenance(provenance({
    engine_effective: "hybrid", executed_in_rust: true, mixed_path: true,
    fallback_reason: "gpi_gn_unavailable",
    stages: { gpi: stage({ stage: "gpi", capability: "gpi", fallback_reason: "gpi_gn_unavailable",
      operation_counts: { rust_domain_rk4_rows: 7, python_scalar_gn_rows: 3 } }) },
  }));
  assert.match(result.detail, /Gauss–Newton deste GPI.*não dispõe/u);
  assert.match(result.stages[0].fallbackDetail, /Gauss–Newton/u);
  assert.match(result.stages[0].countsSummary, /Python: linhas escalares da busca Gauss–Newton: 3/u);
});

test("procedência não verificada não se transforma em confirmação de execução", () => {
  const result = formatExecutionProvenance(provenance({
    execution_verified: false, engine_effective: "rust_wasm", executed_in_rust: false,
    fallback_reason: null,
  }));
  assert.match(result.badge, /execução não verificada/u);
  assert.match(result.detail, /não verificou a execução/u);
  assert.match(result.qualificationNote, /não comprovam ganho/u);
});

test("crítico da política fixa e ator GPI direto aparecem como etapas distintas", () => {
  const result = formatExecutionProvenance(provenance({
    engine_effective: "hybrid", executed_in_rust: true, mixed_path: true, fallback_reason: null,
    stages: {
      critic_fixed: stage({ stage: "critic_fixed", capability: "vi" }),
      actor_direct: stage({ stage: "actor_direct", capability: "direct_gpi" }),
    },
  }));
  assert.deepEqual(result.stages.map(s => s.label), ["Crítico da política fixa", "Ator GPI direto"]);
  assert.equal(result.exportedDiagnostic.stages.critic_fixed.engine_effective, "hybrid");
  assert.equal(result.exportedDiagnostic.stages.actor_direct.engine_effective, "hybrid");
});

test("pedido explícito com exports ausentes não promete execução em Python", () => {
  const unavailable = { selected: "rust_wasm", wasmAvailable: false, rustEligible: false,
    unavailableReason: "missing_exports" } as const;
  const opts = buildEngineSelectorOptions(unavailable);
  assert.equal(opts[1].selected, true);
  assert.equal(opts[1].disabled, false);
  assert.match(opts[1].description, /Módulo acelerado incompleto.*pedido explícito.*pode ser recusado/u);
  assert.doesNotMatch(opts[1].description, /Executado em Python/u);
  const expected = resolveOptimalEngine(unavailable);
  assert.equal(expected.effectiveExpected, "python"); // preserva contrato prospectivo
  assert.match(expected.note, /pode ser recusado/u);
  assert.doesNotMatch(expected.note, /Executado em Python/u);
});

test("proveniência não verificada qualifica também etapas, contadores e fallback informados", () => {
  const counts = { rust_domain_rk4_rows: 7, python_scalar_gn_rows: 3 };
  const reportedStage = {
    ...stage({ stage: "actor_direct", capability: "direct_gpi",
      fallback_reason: "gpi_gn_unavailable", operation_counts: counts }), elapsed_seconds: 0.5,
  };
  const result = formatExecutionProvenance(provenance({
    execution_verified: false, engine_effective: "hybrid", executed_in_rust: true, mixed_path: true,
    fallback_reason: "gpi_gn_unavailable", operation_counts: counts,
    stages: { actor_direct: reportedStage },
  }));
  assert.match(result.badge, /execução não verificada/u);
  assert.match(result.stages[0].effectiveLabel, /Híbrido.*rota informada, execução não verificada/u);
  assert.equal(result.stages[0].executedInRust, false);
  assert.equal(result.stages[0].elapsedSeconds, undefined);
  assert.match(result.stages[0].countsSummary, /^Contadores informados \(não verificados\): Rust\/WASM: linhas de integração RK4: 7 · Python: linhas escalares da busca Gauss–Newton: 3$/u);
  assert.match(result.stages[0].fallbackDetail, /^Motivo informado \(não verificado\):/u);
  assert.match(result.aggregateCountsSummary, /^Contadores informados \(não verificados\):/u);
  assert.match(result.qualificationNote, /não comprovam execução/u);
  // Exporta o relato original; a apresentação não o converte em execução comprovada.
  assert.equal(result.exportedDiagnostic.executed_in_rust, true);
  assert.equal(result.exportedDiagnostic.stages.actor_direct.executed_in_rust, true);
  assert.deepEqual(result.exportedDiagnostic.operation_counts, counts);
});
