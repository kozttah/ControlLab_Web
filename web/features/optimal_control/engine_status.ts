/**
 * User-facing formatting of effective optimal-control engine, progress, and
 * Python recovery reasons without leaking internal runtime identifiers (Phase 13).
 */

import type { OptimalEngineReport } from "../../worker/optimal_wasm_runtime.ts";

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

const FALLBACK_COPY: Record<string, string> = {
  wasm_unavailable: "Executado em Python (módulo acelerado indisponível neste dispositivo).",
  incompatible_abi: "Executado em Python (versão do módulo acelerado incompatível).",
  missing_exports: "Executado em Python (módulo acelerado incompleto).",
  missing_wasm_source: "Executado em Python (artefato acelerado não configurado).",
  runtime_disposed: "Executado em Python (instância acelerada encerrada).",
  stiff_picard_fallback: "Recuperado no motor Python verificado para dinâmica rígida.",
};

export function describeFallbackReason(reason: string | null): string {
  if (!reason) return "";
  if (reason in FALLBACK_COPY) return FALLBACK_COPY[reason];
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
  engineEffective: "python" | "rust_wasm",
): string {
  const label =
    stage === "critic"
      ? "Treinando crítico"
      : stage === "actor"
        ? "Refinando ator"
        : "Resolvendo malha";
  const engineTag = engineEffective === "rust_wasm" ? "WASM" : "Python";
  const safeTotal = Math.max(1, total);
  const safeDone = Math.max(0, Math.min(completed, safeTotal));
  return `${label} (${safeDone}/${safeTotal}) · ${engineTag}`;
}
