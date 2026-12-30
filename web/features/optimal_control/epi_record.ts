/**
 * Contrato de persistência, validação passiva e detecção de obsolescência
 * do controlador EPI na bancada de Controle Ótimo e em arquivos `.ctrlab` (F8 — WP-EPI-26).
 */

import {
  ARCHIVE_SCHEMA,
  computeSpecHash,
  createUserProblemSpec,
  type EpiSerializedArchive,
  type EpiUserProblemInput,
  type EpiWorkbenchSelectorMode,
} from "../../worker/epi/index.mjs";
import {
  DEFAULT_EPI_TRAINING_CONFIG,
  EPI_WORKBENCH_ALLOWED_SELECTORS,
  type EpiDeviceDiagnostic,
  type EpiSimulationSummary,
  type EpiTrainingConfig,
  type EpiTrainingSummary,
} from "../../worker/epi_protocol.ts";

export const EPI_WORKBENCH_RECORD_SCHEMA = "controllab-epi-workbench/1" as const;

export interface EpiSelectorMetadata {
  readonly value: EpiWorkbenchSelectorMode;
  readonly label: string;
  readonly shortLabel: string;
  readonly description: string;
}

export const EPI_SELECTOR_OPTIONS: readonly EpiSelectorMetadata[] = [
  {
    value: "fixed",
    label: "Melhor política na condição inicial (padrão econômico)",
    shortLabel: "Melhor na partida",
    description:
      "Escolhe na condição inicial o melhor especialista do arquivo e o mantém ao longo da trajetória. Nos ensaios WP-EPI-24/25, recuperou cerca de 86%–94% do ganho do chaveamento completo em fração do tempo.",
  },
  {
    value: "champ",
    label: "Campeã individual",
    shortLabel: "Campeã",
    description:
      "Executa apenas a política campeã global, sem troca de especialista. Referência de base com menor custo computacional por passo.",
  },
  {
    value: "memory",
    label: "Especialista regional com memória",
    shortLabel: "Regional c/ memória",
    description:
      "Mantém o especialista ativo em memória e compara apenas o líder regional correspondente quando muda de região.",
  },
  {
    value: "switch_opt",
    label: "Chaveamento completo",
    shortLabel: "Chaveamento completo",
    description:
      "Avalia de forma exata todos os especialistas do arquivo a cada passo, acelerado por reutilização de continuações e poda antecipada matematicamente exata.",
  },
  {
    value: "switch_screen",
    label: "Chaveamento acelerado com confirmação",
    shortLabel: "Triagem c/ confirmação",
    description:
      "Usa críticos FP32 para ordenar os candidatos mais promissores e exige confirmação por simulação antes de aceitar uma troca.",
  },
  {
    value: "bellman_switch",
    label: "MoE guloso por Bellman (1 passo, sem rollouts)",
    shortLabel: "Bellman MoE",
    description:
      "Modalidade WP-EPI-27: integra 1 passo para cada especialista e escolhe argmin_i H(g_i, min_j Vbar_j(x_next)) usando apenas críticos treinados por FPE (0 rollouts no gating).",
  },
  {
    value: "regional_bellman_switch",
    label: "MoE regional por Bellman (1 passo, sem rollouts)",
    shortLabel: "Bellman Regional",
    description:
      "Restringe os candidatos a {campeã, líder regional, especialista ativo} avaliados pelo operador harmônico de 1 passo com envelope dos críticos Bellman.",
  },
  {
    value: "value_switch",
    label: "MoE por valor instantâneo (referência Bellman)",
    shortLabel: "Bellman Valor",
    description:
      "Referência de custo mínimo por passo: escolhe argmin_i Vbar_i(x) diretamente no estado corrente usando apenas críticos Bellman.",
  },
];

export function describeEpiSelector(mode: EpiWorkbenchSelectorMode): EpiSelectorMetadata {
  return (
    EPI_SELECTOR_OPTIONS.find((item) => item.value === mode) ?? EPI_SELECTOR_OPTIONS[0]
  );
}

export interface EpiWorkbenchRecord {
  readonly schema: typeof EPI_WORKBENCH_RECORD_SCHEMA;
  readonly experimental: true;
  readonly production_enabled: false;
  readonly savedAt: string;
  readonly problem: EpiUserProblemInput;
  readonly problemSpecHash: string;
  readonly config: EpiTrainingConfig;
  readonly selectorMode: EpiWorkbenchSelectorMode;
  readonly initialStates: readonly (readonly number[])[];
  readonly serializedArchive: EpiSerializedArchive;
  readonly serializedBellmanArchive?: Record<string, unknown>;
  readonly serializedGridController?: Record<string, unknown>;
  readonly criticsW: readonly number[];
  readonly trainingSummary: EpiTrainingSummary;
  readonly lastSimulation?: EpiSimulationSummary;
  readonly device: EpiDeviceDiagnostic;
}

export function computeEpiProblemHash(problem: EpiUserProblemInput): string {
  const compiled = createUserProblemSpec(problem);
  return computeSpecHash(compiled);
}

export function isEpiRecordStale(
  record: EpiWorkbenchRecord | undefined,
  currentProblem: EpiUserProblemInput | null,
): { stale: boolean; reason: string | null } {
  if (!record || !currentProblem) return { stale: false, reason: null };
  try {
    const currentHash = computeEpiProblemHash(currentProblem);
    if (currentHash !== record.problemSpecHash) {
      return {
        stale: true,
        reason:
          "A definição do problema (estados, ações, dinâmica, alvo, custo, Δt ou horizonte) foi alterada após o treinamento. Retreine o EPI antes de simular para evitar reutilização silenciosa de um controlador obsoleto.",
      };
    }
    return { stale: false, reason: null };
  } catch (error) {
    return {
      stale: true,
      reason: `Definição atual incompatível com o controlador salvo: ${error instanceof Error ? error.message : String(error)}`,
    };
  }
}

function isPlainRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function isFiniteNumberArray(value: unknown): value is number[] {
  return Array.isArray(value) && value.every((v) => typeof v === "number" && Number.isFinite(v));
}

export function validateEpiWorkbenchRecord(raw: unknown): EpiWorkbenchRecord | null {
  if (!isPlainRecord(raw)) return null;
  if (raw.schema !== EPI_WORKBENCH_RECORD_SCHEMA) return null;
  if (!isPlainRecord(raw.problem) || !isPlainRecord(raw.serializedArchive)) return null;
  if (raw.serializedArchive.schema !== ARCHIVE_SCHEMA) return null;
  if (typeof raw.problemSpecHash !== "string" || raw.problemSpecHash.length < 4) return null;
  if (!Array.isArray(raw.criticsW) || !isFiniteNumberArray(raw.criticsW)) return null;
  if (!Array.isArray(raw.initialStates) || !raw.initialStates.every(isFiniteNumberArray)) {
    return null;
  }

  const rawSelector = String(raw.selectorMode ?? DEFAULT_EPI_TRAINING_CONFIG.selectorMode);
  if (!EPI_WORKBENCH_ALLOWED_SELECTORS.includes(rawSelector as EpiWorkbenchSelectorMode)) {
    return null;
  }

  // Revalida o problema de forma passiva (sem executar código)
  let verifiedHash: string;
  try {
    verifiedHash = computeEpiProblemHash(raw.problem as unknown as EpiUserProblemInput);
  } catch {
    return null;
  }
  if (verifiedHash !== raw.problemSpecHash) {
    return null;
  }

  const rawCfg = isPlainRecord(raw.config) ? raw.config : {};
  const mergedConfig: EpiTrainingConfig = {
    ...DEFAULT_EPI_TRAINING_CONFIG,
    ...(rawCfg as Partial<EpiTrainingConfig>),
    selectorMode: rawSelector as EpiWorkbenchSelectorMode,
  };

  if (!isPlainRecord(raw.trainingSummary) || !isPlainRecord(raw.device)) return null;

  let validatedBellmanArchive: Record<string, unknown> | undefined;
  if (raw.serializedBellmanArchive !== undefined) {
    if (
      !isPlainRecord(raw.serializedBellmanArchive) ||
      raw.serializedBellmanArchive.schema !== "epi-bellman-moe-archive/1" ||
      raw.serializedBellmanArchive.criticSource !== "fitted_bellman"
    ) {
      return null;
    }
    validatedBellmanArchive = structuredClone(raw.serializedBellmanArchive);
  }

  let validatedGridController: Record<string, unknown> | undefined;
  if (raw.serializedGridController !== undefined) {
    if (
      !isPlainRecord(raw.serializedGridController) ||
      raw.serializedGridController.schema !== "epi-grid-controller/1"
    ) {
      return null;
    }
    validatedGridController = structuredClone(raw.serializedGridController);
  }

  return {
    schema: EPI_WORKBENCH_RECORD_SCHEMA,
    experimental: true,
    production_enabled: false,
    savedAt: typeof raw.savedAt === "string" ? raw.savedAt : new Date().toISOString(),
    problem: structuredClone(raw.problem) as unknown as EpiUserProblemInput,
    problemSpecHash: verifiedHash,
    config: mergedConfig,
    selectorMode: rawSelector as EpiWorkbenchSelectorMode,
    initialStates: (raw.initialStates as number[][]).map((row) => [...row]),
    serializedArchive: structuredClone(raw.serializedArchive) as unknown as EpiSerializedArchive,
    ...(validatedBellmanArchive ? { serializedBellmanArchive: validatedBellmanArchive } : {}),
    ...(validatedGridController ? { serializedGridController: validatedGridController } : {}),
    criticsW: [...raw.criticsW],
    trainingSummary: structuredClone(raw.trainingSummary) as unknown as EpiTrainingSummary,
    lastSimulation: isPlainRecord(raw.lastSimulation)
      ? (structuredClone(raw.lastSimulation) as unknown as EpiSimulationSummary)
      : undefined,
    device: structuredClone(raw.device) as unknown as EpiDeviceDiagnostic,
  };
}

export function extractEpiRecordFromCtrlabResult(
  projectResult: Record<string, unknown>,
): EpiWorkbenchRecord | undefined {
  const artifacts = projectResult.artifacts;
  if (!isPlainRecord(artifacts)) return undefined;
  const entry = artifacts["exports/epi_control.json"] ?? artifacts["epi_control.json"];
  if (!isPlainRecord(entry) || typeof entry.content !== "string") return undefined;
  try {
    const parsed: unknown = JSON.parse(entry.content);
    return validateEpiWorkbenchRecord(parsed) ?? undefined;
  } catch {
    return undefined;
  }
}
