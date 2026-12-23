/**
 * User-facing formatting of effective optimal-control engine, per-stage provenance,
 * engine selector options, and Python recovery reasons without leaking internal
 * runtime identifiers (Phase 13 — WP-AUDIT3-FIX-P13-18-F8-UI).
 */

import type {
  OptimalEngineChoice,
  OptimalEngineReport,
} from "../../worker/optimal_wasm_runtime.ts";
import type {
  OptimalEngineProvenanceDto,
  OptimalStageProvenanceDto,
} from "../../bridge/protocol/optimal_control.ts";

export interface FormattedEngineStatus {
  badge: string;
  detail: string;
  isFallback: boolean;
  exportedDiagnostic: {
    engine_requested: string;
    engine_effective: string;
    fallback_reason: string | null;
  };
}

export interface EngineSelectorState {
  selected: OptimalEngineChoice;
  wasmAvailable: boolean;
  /** Must remain false until independent qualification approves automatic activation on this profile. */
  rustEligible: boolean;
  unavailableReason?: string | null;
}

export interface EngineOptionView {
  value: OptimalEngineChoice;
  label: string;
  description: string;
  disabled: boolean;
  selected: boolean;
}

export interface StageDiagnosticView {
  stage: string;
  label: string;
  effectiveLabel: string;
  isHybrid: boolean;
  executedInRust: boolean;
  countsSummary: string;
  fallbackDetail: string;
  elapsedSeconds?: number;
}

export interface FormattedExecutionProvenance {
  badge: string;
  requestedLabel: string;
  detail: string;
  isFallback: boolean;
  isHybrid: boolean;
  qualificationNote: string;
  aggregateCountsSummary: string;
  hasActorStage: boolean;
  stages: StageDiagnosticView[];
  exportedDiagnostic: {
    task_id: string;
    engine_requested: OptimalEngineChoice;
    engine_effective: "python" | "rust_wasm" | "hybrid";
    executed_in_rust: boolean;
    mixed_path: boolean;
    fallback_reason: string | null;
    operation_counts: Record<string, number>;
    stages: Record<string, { engine_effective: string; executed_in_rust: boolean; mixed_path: boolean }>;
  };
}

const FALLBACK_COPY: Record<string, string> = {
  main_method_uses_python_for_point_target: "O método principal roda em Python com este alvo por ponto. A avaliação do LQR terminal pode usar Rust/WASM.",
  auto_profile_not_promoted: "Este perfil ainda não foi habilitado para Rust/WASM no modo Automático.",
  unsupported_grid_profile: "O perfil de malha solicitado não tem suporte em Rust/WASM.",
  picard_indicator_recovered_python: "O indicador adaptativo foi recuperado em Python após a não convergência de Picard.",
  unsupported_meshless_profile: "Treino incompatível com Rust/WASM; executado em Python.",
  diagnostic_uses_python_reference: "Diagnóstico executado no motor Python de referência.",
  wasm_unavailable: "Executado em Python (módulo acelerado indisponível neste dispositivo).",
  incompatible_abi: "Executado em Python (versão do módulo acelerado incompatível).",
  missing_exports: "Executado em Python (módulo acelerado incompleto).",
  missing_wasm_source: "Executado em Python (artefato acelerado não configurado).",
  runtime_disposed: "Executado em Python (instância acelerada encerrada).",
  stiff_picard_fallback: "Recuperado no motor Python verificado para dinâmica rígida.",
  not_dispatched_to_wasm: "Módulo disponível, mas etapa executada no motor Python de referência.",
  terminal_setup_uses_python_reference: "A preparação do alvo LQR é calculada em Python.",
  terminal_lqr_uses_python_reference: "Alvo LQR terminal executado no motor Python de referência.",
  rust_native_unavailable: "Executado em Python (biblioteca acelerada não disponível neste ambiente).",
  gpi_gn_unavailable: "A busca Gauss–Newton deste GPI não dispõe da implementação acelerada completa; consulte as etapas executadas.",
};

const STAGE_LABELS: Record<string, string> = {
  transport: "Transporte em malha",
  howard: "Iteração de política (Howard)",
  adaptive_refinement: "Refinamento adaptativo",
  critic_vi: "Crítico (VI harmônica)",
  critic_fixed: "Crítico da política fixa",
  actor_refine: "Ator (refinamento)",
  actor_direct: "Ator GPI direto",
  diagnose: "Bateria de diagnóstico",
  rollout: "Simulação em malha fechada",
  terminal_evaluation: "Avaliação do alvo terminal",
  gpi: "Treino GPI por alvos",
  direct_gpi: "Treino GPI direto",
  critic_teacher: "Busca dos comandos de referência",
  simulate: "Simulação",
  vi: "Iteração de valor",
  actor: "Ator",
  tape: "Avaliação da dinâmica",

};

export function describeFallbackReason(reason: string | null): string {
  if (!reason) return "";
  if (Object.hasOwn(FALLBACK_COPY, reason)) return FALLBACK_COPY[reason];
  if (reason.startsWith("picard_failures_")) {
    return "Recuperado no motor Python após não convergência de Picard.";
  }
  if (reason.startsWith("load_failed")) {
    return "Executado em Python (não foi possível carregar o módulo acelerado).";
  }
  return "O motor não forneceu uma explicação detalhada para este código.";
}

/** Prospective selector: an unavailable explicit request can be refused, not executed. */
function describeUnavailableSelection(reason: string): string {
  const unavailable =
    reason === "missing_exports" ? "Módulo acelerado incompleto nesta verificação."
      : reason === "incompatible_abi" ? "Versão do módulo acelerado incompatível nesta verificação."
        : reason.startsWith("load_failed") ? "Não foi possível carregar o módulo acelerado nesta verificação."
          : reason === "missing_wasm_source" ? "Artefato acelerado não configurado nesta verificação."
            : "Disponibilidade do módulo acelerado não confirmada nesta verificação.";
  return `${unavailable} O pedido explícito de Rust/WASM pode ser recusado pela operação.`;
}

export function formatOptimalEngineStatus(report: OptimalEngineReport): FormattedEngineStatus {
  const isFallback =
    report.engine_requested !== "python" && report.engine_effective === "python";
  const badge =
    report.engine_effective === "rust_wasm"
      ? "Motor efetivo: acelerado (WASM)"
      : "Motor efetivo: Python (referência)";
  const detail = isFallback
    ? describeFallbackReason(report.fallback_reason)
    : report.engine_effective === "rust_wasm"
      ? "Cálculo numérico acelerado ativo com referência Python preservada."
      : "Executado no motor Python padrão da bancada.";
  return {
    badge,
    detail,
    isFallback,
    exportedDiagnostic: {
      engine_requested: report.engine_requested,
      engine_effective: report.engine_effective,
      fallback_reason: report.fallback_reason,
    },
  };
}

export function formatStageProgress(
  stage: "critic" | "actor" | "grid",
  completed: number,
  total: number,
  engineEffective: "python" | "rust_wasm" | "hybrid",
): string {
  const label =
    stage === "critic"
      ? "Treinando crítico"
      : stage === "actor"
        ? "Refinando ator"
        : "Resolvendo malha";
  const engineTag =
    engineEffective === "rust_wasm"
      ? "WASM"
      : engineEffective === "hybrid"
        ? "Híbrido"
        : "Python";
  const safeTotal = Math.max(1, total);
  const safeDone = Math.max(0, Math.min(completed, safeTotal));
  return `${label} (${safeDone}/${safeTotal}) · ${engineTag}`;
}

export function restoreEngineSelection(raw: unknown): OptimalEngineChoice {
  if (raw === "python" || raw === "rust_wasm" || raw === "auto") {
    return raw;
  }
  return "python";
}

export function serializeEngineSelection(choice: OptimalEngineChoice): OptimalEngineChoice {
  return restoreEngineSelection(choice);
}

/**
 * Describe the expected engine. Only observed backend counters prove Rust execution.
 */
export function resolveOptimalEngine(state: EngineSelectorState): {
  effectiveExpected: "python" | "rust_wasm";
  note: string;
} {
  if (state.selected === "python") {
    return {
      effectiveExpected: "python",
      note: "Motor de referência Python selecionado.",
    };
  }
  if (state.selected === "rust_wasm") {
    if (!state.wasmAvailable) {
      return {
        effectiveExpected: "python",
        note: describeUnavailableSelection(state.unavailableReason ?? "wasm_unavailable"),
      };
    }
    return {
      effectiveExpected: "rust_wasm",
      note: "Motor Rust/WASM solicitado; a operação pode executar etapas em Python ou informar que não tem suporte.",
    };
  }
  if (state.wasmAvailable && state.rustEligible) {
    return {
      effectiveExpected: "rust_wasm",
      note: "Automático: prioriza Rust/WASM no escopo habilitado; o resultado confirma o motor efetivo.",
    };
  }
  return {
    effectiveExpected: "python",
    note: state.wasmAvailable
      ? "Automático: esta operação usa Python conforme a habilitação informada; disponibilidade não qualifica outro perfil."
      : "Automático: módulo acelerado indisponível; usando Python.",
  };
}

export function buildEngineSelectorOptions(state: EngineSelectorState): EngineOptionView[] {
  const selected = restoreEngineSelection(state.selected);
  return [
    {
      value: "python",
      label: "Python (referência)",
      description: "Motor de referência verificado; padrão para projetos legados.",
      disabled: false,
      selected: selected === "python",
    },
    {
      value: "rust_wasm",
      label: state.wasmAvailable ? "Rust/WASM" : "Rust/WASM (indisponível)",
      description: state.wasmAvailable
        ? "Solicita Rust/WASM; a execução pode ser híbrida, em Python ou recusada conforme a capacidade da operação."
        : describeUnavailableSelection(state.unavailableReason ?? "wasm_unavailable"),
      disabled: !state.wasmAvailable && selected !== "rust_wasm",
      selected: selected === "rust_wasm",
    },
    {
      value: "auto",
      label: "Automático",
      description: "Segue a política vigente por operação; disponibilidade do módulo não qualifica um perfil novo.",
      disabled: false,
      selected: selected === "auto",
    },
  ];
}

const OPERATION_LABELS: Record<string, string> = {
  rust_advance_calls: "avanços da dinâmica",
  rust_transport_tables: "tabelas de transporte",
  rust_howard_solves: "resoluções Howard",
  rust_indicator_advance_batches: "lotes dos indicadores adaptativos",
  rust_domain_rk4_batches: "lotes de integração RK4",
  rust_domain_rk4_rows: "linhas de integração RK4",
  rust_vi_batches: "lotes da iteração de valor",
  rust_vi_rows: "linhas da iteração de valor",
  rust_vi_compose_rows: "linhas da composição harmônica",
  rust_saved_rk4_rows: "linhas RK4 com trajetória retida",
  rust_actor_vjp_batches: "lotes do produto vetor–jacobiano",
  rust_actor_vjp_rows: "linhas do produto vetor–jacobiano",
  rust_terminal_batches: "lotes de avaliação terminal",
  rust_terminal_rows: "linhas de avaliação terminal",
  rust_actor_mlp_forward_batches: "lotes da avaliação da rede do ator",
  rust_actor_mlp_forward_rows: "linhas da avaliação da rede do ator",
  rust_actor_mlp_vjp_batches: "lotes das derivadas da rede do ator",
  rust_actor_mlp_vjp_rows: "linhas das derivadas da rede do ator",
  rust_actor_trajectory_rows: "linhas do adjunto da trajetória",
  rust_score_rk4_rows: "linhas RK4 para gradiente estocástico",
  rust_score_admitted_rk4_rows: "linhas RK4 admitidas no gradiente estocástico",
  rust_c_visited_domain_rk4_rows: "linhas RK4 do gradiente determinístico",
  rust_c_objective_saved_rk4_rows: "linhas RK4 retidas do gradiente determinístico",
  rust_c_actor_mlp_vjp_rows: "linhas de derivadas do ator no gradiente determinístico",
  rust_c_terminal_rows: "linhas terminais do gradiente determinístico",
  rust_c_objective_terminal_rows: "linhas terminais retidas do gradiente determinístico",
  rust_d_rollout_rows: "linhas simuladas para retropropagação na trajetória",
  rust_d_retained_vjp_rows: "linhas retidas para retropropagação na trajetória",
  rust_d_actor_input_vjp_rows: "linhas de derivadas em relação às entradas do ator na trajetória",
  rust_d_actor_param_vjp_rows: "linhas de derivadas dos parâmetros do ator na trajetória",
  rust_d_terminal_rows: "linhas terminais para retropropagação na trajetória",
  rust_d_trajectory_adjoint_rows: "linhas do adjunto da trajetória",
  rust_e_score_rk4_rows: "linhas RK4 do termo REINFORCE",
  rust_e_actor_raw_vjp_rows: "linhas de derivadas do ator no termo REINFORCE",
  rust_e_terminal_rows: "linhas terminais do termo REINFORCE",
  rust_sim_ok_rows: "linhas de simulação aceitas",
  rust_rk4_steps: "passos RK4",
  wasm_vi_batches: "lotes da iteração de valor",
  python_actor_completed_epochs: "épocas do ator concluídas",
  python_actor_reported_epochs: "épocas do ator informadas",
  python_critic_completed_fits: "ajustes do crítico concluídos",
  python_diagnose_runs: "execuções de diagnóstico",
  python_frozen_teacher_validation_points: "pontos de validação do crítico congelado",
  python_terminal_reference_rechecks: "reavaliações terminais de referência",
  python_terminal_setup: "preparações do LQR terminal",
  python_validation_completed_passes: "avaliações de validação concluídas",
  python_vi_iterations: "iterações de valor coordenadas",
  python_mlp_evals: "avaliações de MLP",
  python_gn_rk4_rows: "linhas RK4 da busca Gauss–Newton",
  python_scalar_gn_rows: "linhas escalares da busca Gauss–Newton",
  python_direct_adjoint_rows: "linhas do adjunto da dinâmica",
  python_ellipsoid_adjoint_rows: "linhas do adjunto para alvo elipsoidal",
  python_stencil_transport_tables: "tabelas de estênceis de transporte",
  python_transport_tables: "tabelas de transporte",
  python_howard_solves: "resoluções Howard",
  python_indicator_fallback_attempts: "tentativas de recuperação dos indicadores",
  python_transport_fallback_attempts: "tentativas de recuperação do transporte",
  python_scalar_fallbacks: "recuperações escalares",
  python_scalar_boundary_rows: "linhas escalares de fronteira",
  python_rk4_classification_rows: "linhas de classificação RK4",
  python_actor_mlp_forward_fallback_rows: "linhas de recuperação da avaliação do ator",
  python_actor_mlp_vjp_fallback_rows: "linhas de recuperação das derivadas do ator",
  python_actor_trajectory_fallback_rows: "linhas de recuperação do adjunto do ator",
  python_c_visited_cost_rows: "linhas de custo visitado",
  python_c_visited_rechecks: "reavaliações de custo visitado",
  python_c_visited_fallback_origins: "origens de recuperação do custo visitado",
  python_d_classification_rows: "linhas de classificação da trajetória",
  python_d_fallback_origins: "origens de recuperação da trajetória",
  python_e_fallback_origins: "origens de recuperação do gradiente estocástico",
  python_e_return_rows: "linhas de retorno harmônico",
  python_e_rng_rows: "linhas de geração de amostras aleatórias",
  python_cost_rows: "linhas de avaliação de custo",
  python_retained_operations: "operações retidas",
  python_rollout_actions: "ações na simulação",
  python_rollout_trajectories: "trajetórias simuladas",
  python_sim_replays: "repetições de simulação",
  python_actions: "ações avaliadas",
  python_trims: "trimagens",
  python_diagnostic_runs: "execuções de diagnóstico",
};

/** Display only observed counters, never add unlike work units or infer time shares. */
export function formatOperationCounts(counts: Record<string, number>): string {
  const groups = { rust: [] as string[], python: [] as string[], other: [] as string[] };
  let extra = 0;
  for (const [key, value] of Object.entries(counts)) {
    if (!Number.isFinite(value) || value <= 0) continue;
    const group = key.startsWith("rust_") || key.startsWith("wasm_")
      ? groups.rust : key.startsWith("python_") ? groups.python : groups.other;
    if (Object.hasOwn(OPERATION_LABELS, key)) {
      group.push(`${OPERATION_LABELS[key]}: ${value}`);
    } else {
      extra += 1;
    }
  }
  return [
    groups.rust.length ? `Rust/WASM: ${groups.rust.join(", ")}` : "",
    groups.python.length ? `Python: ${groups.python.join(", ")}` : "",
    groups.other.length ? `Outros registros: ${groups.other.join(", ")}` : "",
    extra ? `Contadores adicionais sem rótulo: ${extra} (diagnóstico exportado)` : "",
  ].filter(Boolean).join(" · ") || "sem operações registradas";
}

export function describeEngineSelection(choice: OptimalEngineChoice): string {
  if (choice === "python") return "Motor de referência solicitado.";
  if (choice === "rust_wasm") return "A operação pode executar etapas em Python ou informar que não tem suporte.";
  return "Segue a política vigente por operação, preservando Python nos perfis ainda não habilitados.";
}

const QUALIFICATION_NOTE =
  "Os contadores registram trabalho realizado, não percentuais de tempo. " +
  "Os registros de coordenação não atribuem a etapa inteira a um motor. " +
  "Disponibilidade e execução em Rust/WASM não qualificam outro perfil para o Automático e não comprovam ganho de velocidade.";

function formatStageEntry(st: OptimalStageProvenanceDto, executionVerified: boolean): StageDiagnosticView {
  const effectiveLabel =
    st.engine_effective === "rust_wasm"
      ? "Rust/WASM"
      : st.engine_effective === "hybrid"
        ? "Híbrido (Rust/WASM + Python)"
        : "Python";
  const elapsedSeconds=executionVerified ? readEngineElapsed(st) : undefined;
  const countsSummary = formatOperationCounts(st.operation_counts);
  return {
    stage: st.stage,
    label: Object.hasOwn(STAGE_LABELS, st.stage) ? STAGE_LABELS[st.stage] : "Etapa adicional",
    effectiveLabel: executionVerified ? effectiveLabel : `${effectiveLabel} (rota informada, execução não verificada)`,
    isHybrid: st.mixed_path || st.engine_effective === "hybrid",
    executedInRust: executionVerified && st.executed_in_rust,
    countsSummary: executionVerified ? countsSummary : `Contadores informados (não verificados): ${countsSummary}`,
    fallbackDetail: executionVerified || !st.fallback_reason
      ? describeFallbackReason(st.fallback_reason)
      : `Motivo informado (não verificado): ${describeFallbackReason(st.fallback_reason)}`,
    ...(elapsedSeconds===undefined?{}:{elapsedSeconds}),
  };
}

export function formatExecutionProvenance(
  provenance: OptimalEngineProvenanceDto,
): FormattedExecutionProvenance {
  const executionVerified = provenance.execution_verified === true;
  const stages = Object.values(provenance.stages).map(st => formatStageEntry(st, executionVerified));
  const isHybrid = provenance.mixed_path || provenance.engine_effective === "hybrid";
  const isFallback =
    provenance.engine_requested !== "python" &&
    provenance.engine_effective === "python" &&
    provenance.fallback_reason !== null;
  const hasActorStage = "actor_refine" in provenance.stages;

  const badge =
    provenance.engine_effective === "rust_wasm"
      ? "Motor efetivo: Rust/WASM"
      : isHybrid
        ? "Motor efetivo: Híbrido (Rust/WASM + Python)"
        : "Motor efetivo: Python (referência)";

  const detail = !executionVerified
    ? "O motor informou esta rota, mas não verificou a execução."
    : isFallback || provenance.fallback_reason === "main_method_uses_python_for_point_target"
    ? describeFallbackReason(provenance.fallback_reason)
    : isHybrid
      ? ["O motor registrou operações em Rust/WASM e em Python.",
        provenance.fallback_reason === "gpi_gn_unavailable" ? describeFallbackReason(provenance.fallback_reason) : ""
      ].filter(Boolean).join(" ")
      : provenance.engine_effective === "rust_wasm"
        ? "O motor registrou execução em Rust/WASM; isso não mede ganho de velocidade."
        : "Executado integralmente no motor Python de referência.";

  const exportedStages: Record<
    string,
    { engine_effective: string; executed_in_rust: boolean; mixed_path: boolean }
  > = {};
  for (const [k, st] of Object.entries(provenance.stages)) {
    exportedStages[k] = {
      engine_effective: st.engine_effective,
      executed_in_rust: st.executed_in_rust,
      mixed_path: st.mixed_path,
    };
  }

  return {
    badge: executionVerified ? badge : `${badge} (execução não verificada)`,
    requestedLabel: engineChoiceLabel(provenance.engine_requested),
    detail,
    isFallback,
    isHybrid,
    qualificationNote: executionVerified ? QUALIFICATION_NOTE
      : "Os registros informados não comprovam execução ou percentuais de tempo; também não comprovam ganho de velocidade ou qualificação para o Automático.",
    aggregateCountsSummary: executionVerified ? formatOperationCounts(provenance.operation_counts)
      : `Contadores informados (não verificados): ${formatOperationCounts(provenance.operation_counts)}`,
    hasActorStage,
    stages,
    exportedDiagnostic: {
      task_id: provenance.task_id,
      engine_requested: provenance.engine_requested,
      engine_effective: provenance.engine_effective,
      executed_in_rust: provenance.executed_in_rust,
      mixed_path: provenance.mixed_path,
      fallback_reason: provenance.fallback_reason,
      operation_counts: { ...provenance.operation_counts },
      stages: exportedStages,
    },
  };
}


export function engineChoiceLabel(choice: OptimalEngineChoice): string {
  return choice==="rust_wasm"?"Rust/WASM":choice==="auto"?"Automático":"Python";
}

export function readEngineElapsed(raw: unknown): number | undefined {
  if(!raw||typeof raw!=="object"||!("elapsed_seconds" in raw))return undefined;
  const elapsed=raw.elapsed_seconds;
  return typeof elapsed==="number"&&Number.isFinite(elapsed)&&elapsed>=0?elapsed:undefined;
}

/** Availability describes this preparation, not execution or other stages. */
export function describeEngineCapabilities(raw: unknown): string | undefined {
  if(!raw||typeof raw!=="object"||!("wasm_available" in raw)||typeof raw.wasm_available!=="boolean")return undefined;
  const code="fallback_reason" in raw?raw.fallback_reason:null;
  const reason=code==="incompatible_abi"?"Versão do módulo acelerado incompatível nesta verificação."
    :code==="missing_exports"?"Módulo acelerado incompleto nesta verificação."
    :code==="unsupported_meshless_profile"?"Perfil sem malha não habilitado nesta verificação."
    :code==="auto_profile_not_promoted"?describeFallbackReason(code)
    :code==="missing_wasm_source"?"Artefato acelerado não configurado nesta verificação."
    :typeof code==="string"&&code.startsWith("load_failed")?"Não foi possível carregar o módulo acelerado nesta verificação."
    :"";
  const stages="supported_stages" in raw&&Array.isArray(raw.supported_stages)
    ? raw.supported_stages.filter((v):v is string=>typeof v==="string").map(v=>Object.hasOwn(STAGE_LABELS,v)?STAGE_LABELS[v]:"Etapa adicional"):[];
  const status=raw.wasm_available?"Módulo Rust/WASM disponível para esta verificação."
    :"Esta preparação não confirmou a disponibilidade de Rust/WASM; a execução verifica a rota efetiva.";
  return [status,stages.length?`Etapas informadas: ${stages.join(", ")}.`:"",reason,
    "Disponibilidade não confirma execução nem ganho de velocidade."].filter(Boolean).join(" ");
}


export function adaptiveStageTimings(raw: unknown): Map<number, {label:string; seconds:number; rustSeconds?:number}[]> {
  const timings=new Map<number,{label:string; seconds:number; rustSeconds?:number}[]>();
  if(!Array.isArray(raw))return timings;
  const labels:Record<string,string>={transport:"Transporte",howard:"Howard",indicators:"Indicadores"};
  for(const entry of raw){
    if(!entry||!Number.isSafeInteger(entry.level)||entry.level<0||!entry.stages||typeof entry.stages!=="object")continue;
    const rows=Object.entries(entry.stages).flatMap(([key,rawStage])=>{
      if(!labels[key]||!rawStage||typeof rawStage!=="object"||!("seconds" in rawStage))return [];
      const {seconds}=rawStage;
      if(typeof seconds!=="number"||!Number.isFinite(seconds)||seconds<0)return [];
      const rust="rust_advance_seconds" in rawStage?rawStage.rust_advance_seconds:undefined;
      return [{label:labels[key],seconds,
        ...(typeof rust==="number"&&Number.isFinite(rust)&&rust>0?{rustSeconds:rust}:{})}];
    });
    if(rows.length)timings.set(entry.level,rows);
  }
  return timings;
}


/** The next request may use a different engine from the one that produced this snapshot. */
export function applyEngineSelection<T extends object>(snapshot:T, choice:OptimalEngineChoice):
  Omit<T,"engine_selection"> & {engine_selection:OptimalEngineChoice} {
  return {...snapshot,engine_selection:choice};
}
