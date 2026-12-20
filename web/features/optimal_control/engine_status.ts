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
  profileQualifiedForAuto: boolean;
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
}

export interface FormattedExecutionProvenance {
  badge: string;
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
  wasm_unavailable: "Executado em Python (módulo acelerado indisponível neste dispositivo).",
  incompatible_abi: "Executado em Python (versão do módulo acelerado incompatível).",
  missing_exports: "Executado em Python (módulo acelerado incompleto).",
  missing_wasm_source: "Executado em Python (artefato acelerado não configurado).",
  runtime_disposed: "Executado em Python (instância acelerada encerrada).",
  stiff_picard_fallback: "Recuperado no motor Python verificado para dinâmica rígida.",
  not_dispatched_to_wasm: "Módulo disponível, mas etapa executada no motor Python de referência.",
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
};

export function describeFallbackReason(reason: string | null): string {
  if (!reason) return "";
  if (reason in FALLBACK_COPY) return FALLBACK_COPY[reason];
  if (reason.startsWith("picard_failures_")) {
    return "Recuperado no motor Python verificado após não convergência de Picard em dinâmica rígida.";
  }
  if (reason.startsWith("load_failed")) {
    return "Executado em Python (não foi possível carregar o módulo acelerado).";
  }
  return "Executado no motor Python de referência.";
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
 * Conservative resolution for the UI selector: `auto` stays on `python` unless
 * the active device profile has explicit independent qualification approval.
 */
export function resolveConservativeEngine(state: EngineSelectorState): {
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
  // `auto` remains conservative until profile qualification is granted
  if (state.wasmAvailable && state.profileQualifiedForAuto) {
    return {
      effectiveExpected: "rust_wasm",
      note: "Automático: perfil qualificado, acelerado Rust/WASM habilitado.",
    };
  }
  return {
    effectiveExpected: "python",
    note: state.wasmAvailable
      ? "Automático (conservador): mantém Python até qualificação independente deste perfil."
      : "Automático (conservador): módulo acelerado indisponível; executando em Python.",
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
      label: state.wasmAvailable ? "Rust/WASM (acelerado)" : "Rust/WASM (indisponível)",
      description: state.wasmAvailable
        ? "Aceleração numérica em WebAssembly com recuperação explícita em Python."
        : describeFallbackReason(state.unavailableReason ?? "wasm_unavailable"),
      disabled: !state.wasmAvailable,
      selected: selected === "rust_wasm",
    },
    {
      value: "auto",
      label: "Automático",
      description:
        state.wasmAvailable && state.profileQualifiedForAuto
          ? "Seleciona Rust/WASM neste perfil qualificado."
          : "Conservador: mantém Python até qualificação independente do perfil.",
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

  const detail = isFallback
    ? describeFallbackReason(provenance.fallback_reason)
    : isHybrid
      ? "Etapas numéricas aceleradas em Rust/WASM combinadas com operações mantidas em Python."
      : provenance.engine_effective === "rust_wasm"
        ? "Etapas executadas com aceleração Rust/WASM comprovada."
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
