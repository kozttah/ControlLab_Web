/** User-facing explanation for a stopped adaptive refinement; never certifies a policy. */
const stages: Record<string, string> = {
  transport: "transporte",
  policy: "avaliação ou melhoria da política",
  indicators: "cálculo dos indicadores adaptativos",
  refinement: "refinamento da malha",
  prolongation: "prolongamento da solução",
};

function level(raw: unknown): number | undefined {
  return typeof raw === "number" && Number.isSafeInteger(raw) && raw >= 0 ? raw : undefined;
}

export interface AdaptiveStopNotice {
  heading: string;
  detail: string;
  retained: boolean;
}

/** Optional diagnostics are absent from historical results. A live valid token is authoritative for simulation. */
export function adaptiveStopNotice(raw: unknown, hasToken: boolean): AdaptiveStopNotice | undefined {
  if (!raw || typeof raw !== "object") return undefined;
  const data = raw as Record<string, unknown>;
  if (data.status !== "partial") return undefined;
  const numerical = data.adaptive_status === "numerical_inconclusive";
  const resource = data.adaptive_status === "resource_limit";
  const deadline = resource && data.adaptive_resource_reason === "adaptive_deadline";
  const failed = level(data.adaptive_failed_level);
  const saved = level(data.adaptive_policy_level);
  const stage = typeof data.adaptive_failed_stage === "string" &&
    Object.hasOwn(stages, data.adaptive_failed_stage) ? stages[data.adaptive_failed_stage] : undefined;
  if (!numerical && !deadline && !(resource && (failed !== undefined || saved !== undefined || stage))) return undefined;
  const retained = data.policy_status === "converged" &&
    saved !== undefined && failed !== undefined && saved < failed;
  const heading = numerical ? "Refinamento inconclusivo por falha numérica"
    : deadline ? "Refinamento interrompido pelo prazo de cálculo"
      : "Refinamento interrompido por limite de recursos";
  const location = [failed === undefined ? "" : `nível ${failed}`, stage ? `etapa de ${stage}` : ""]
    .filter(Boolean).join(", ");
  const reason = numerical && typeof data.adaptive_numerical_reason === "string"
    ? data.adaptive_numerical_reason.trim().slice(0, 500) : "";
  const detail = [
    location ? `Interrupção: ${location}.` : "",
    deadline ? "O motor encerrou o refinamento de forma cooperativa antes do limite máximo de execução." : "",
    reason ? `Diagnóstico do motor: ${reason}` : "",
    retained
      ? `A política discreta convergida do último nível completo (${saved}) foi preservada. O critério adaptativo geral não foi atendido.`
      : "O critério adaptativo geral não foi atendido.",
    retained && hasToken
      ? "É possível inspecionar e simular a política preservada nesta sessão; o nível interrompido não foi usado."
      : retained ? "Recalcule a política para simular se não houver uma sessão válida." : "",
  ].filter(Boolean).join(" ");
  return { heading, detail, retained };
}
