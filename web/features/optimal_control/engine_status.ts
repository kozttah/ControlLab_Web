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
};

const STAGE_LABELS: Record<string, string> = {
  transport: "Transporte em malha",
  howard: "Iteração de política (Howard)",
  adaptive_refinement: "Refinamento adaptativo",
  critic_vi: "Crítico (VI harmônica)",
  actor_refine: "Ator (refinamento)",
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
  if (reason in FALLBACK_COPY) return FALLBACK_COPY[reason];
  if (reason.startsWith("picard_failures_")) {
    return "Recuperado no motor Python após não convergência de Picard.";
  }
  if (reason.startsWith("load_failed")) {
    return "Executado em Python (não foi possível carregar o módulo acelerado).";
  }
  return "O motor não forneceu uma explicação detalhada para este código.";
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
        note: describeFallbackReason(state.unavailableReason ?? "wasm_unavailable"),
      };
    }
    return {
      effectiveExpected: "rust_wasm",
      note: "Motor acelerado Rust/WASM solicitado; recuperação explícita em Python se necessário.",
    };
  }
  if (state.wasmAvailable && state.rustEligible) {
    return {
      effectiveExpected: "rust_wasm",
      note: "Automático: prioriza Rust/WASM no treino compatível; usa Python se não houver suporte.",
    };
  }
  return {
    effectiveExpected: "python",
    note: state.wasmAvailable
      ? "Automático: esta operação usa Python; Rust/WASM é priorizado no treino compatível sem malha."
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
        ? "Aceleração numérica em WebAssembly com recuperação explícita em Python."
        : describeFallbackReason(state.unavailableReason ?? "wasm_unavailable"),
      disabled: !state.wasmAvailable && selected !== "rust_wasm",
      selected: selected === "rust_wasm",
    },
    {
      value: "auto",
      label: "Automático",
      description: "Prioriza Rust/WASM no treino compatível sem malha e usa Python quando necessário.",
      disabled: false,
      selected: selected === "auto",
    },
  ];
}

function formatStageEntry(st: OptimalStageProvenanceDto): StageDiagnosticView {
  const effectiveLabel =
    st.engine_effective === "rust_wasm"
      ? "Rust/WASM"
      : st.engine_effective === "hybrid"
        ? "Híbrido (Rust/WASM + Python)"
        : "Python";
  const elapsedSeconds=readEngineElapsed(st);
  const entries = Object.entries(st.operation_counts).filter(([, v]) => v > 0);
  const countsSummary = entries.length
    ? entries.map(([k, v]) => `${k}: ${v}`).join(", ")
    : "sem operações registradas";
  return {
    stage: st.stage,
    label: STAGE_LABELS[st.stage] ?? st.stage,
    effectiveLabel,
    isHybrid: st.mixed_path || st.engine_effective === "hybrid",
    executedInRust: st.executed_in_rust,
    countsSummary,
    fallbackDetail: describeFallbackReason(st.fallback_reason),
    ...(elapsedSeconds===undefined?{}:{elapsedSeconds}),
  };
}

export function formatExecutionProvenance(
  provenance: OptimalEngineProvenanceDto,
): FormattedExecutionProvenance {
  const stages = Object.values(provenance.stages).map(formatStageEntry);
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

  const detail = isFallback || provenance.fallback_reason === "main_method_uses_python_for_point_target"
    ? describeFallbackReason(provenance.fallback_reason)
    : isHybrid
      ? "O motor registrou operações em Rust/WASM e em Python."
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
    badge,
    requestedLabel: engineChoiceLabel(provenance.engine_requested),
    detail,
    isFallback,
    isHybrid,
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
  const reason=code==="wasm_unavailable"?""
    :code==="unsupported_meshless_profile"?"Perfil sem malha não habilitado nesta verificação."
    :typeof code==="string"?describeFallbackReason(code):"";
  const stages="supported_stages" in raw&&Array.isArray(raw.supported_stages)
    ? raw.supported_stages.filter((v):v is string=>typeof v==="string").map(v=>STAGE_LABELS[v]??v):[];
  const status=raw.wasm_available?"Módulo Rust/WASM disponível para esta verificação."
    :"Esta preparação não confirmou a disponibilidade de Rust/WASM; a execução verifica a rota efetiva.";
  return [status,stages.length?`Perfis informados: ${stages.join(", ")}.`:"",reason,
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
