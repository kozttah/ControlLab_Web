/**
 * Worker dedicado para o método experimental EPI WebGPU (F7 — WP-EPI-26).
 *
 * Isolado do Pyodide Worker (`pyodide_worker.ts`) e dos kernels WebGPU dos
 * métodos tradicionais. Quando WebGPU não está disponível, reporta o diagnóstico
 * claramente e nunca substitui o EPI silenciosamente por outro solver.
 */

import { probeOptimalWebGpu } from "./optimal_webgpu_capability.ts";
import {
  ARCHIVE_SCHEMA,
  adaptBellmanArchiveForRolloutReference,
  buildBellmanFrozenArchive,
  buildDetailedResearchExport,
  buildFrozenArchive,
  buildResearchExportZip,
  buildScientificExport,
  canEstablishNonNegativeStageCost,
  computeSpecHash,
  createUserProblemSpec,
  deserializeArchive,
  deserializeBellmanArchive,
  deserializeGridEpiController,
  estimateMeshfreeBytes,
  fitArchiveCriticsFP32,
  probeEpiPreviewCapability,
  sampleUserStates,
  serializeArchive,
  serializeBellmanArchive,
  serializeGridEpiController,
  simulateBellmanMoeEpisode,
  simulateClosedLoopEpisode,
  simulateCriticEpisode,
  simulateGridEpiEpisode,
  solveBellmanEPI,
  solveGridEPI,
  solveMeshfreeEPI,
  type EpiBellmanGatingMode,
  type EpiCompiledUserSpec,
  type EpiEpisodeResult,
  type EpiFrozenArchive,
  type EpiSerializedArchive,
  type EpiWorkbenchSelectorMode,
} from "./epi/index.mjs";
import {
  EPI_WORKBENCH_ALLOWED_SELECTORS,
  type EpiDeviceDiagnostic,
  type EpiExportResult,
  type EpiNormalizedRun,
  type EpiPreparedEstimate,
  type EpiProgressNotification,
  type EpiSelectorComparisonEntry,
  type EpiSelectorComparisonResult,
  type EpiSimulationSummary,
  type EpiTrainedBundle,
  type EpiTrainingConfig,
  type EpiWorkerOutboundMessage,
  type EpiWorkerRequest,
  type EpiWorkerResponse,
} from "./epi_protocol.ts";

export interface EpiWorkerDependencies {
  readonly gpu?: {
    requestAdapter?: () => Promise<{
      readonly limits?: Record<string, number>;
      readonly info?: Record<string, unknown>;
      readonly isFallbackAdapter?: boolean;
      requestDevice?: () => Promise<{
        readonly lost?: Promise<{ readonly reason?: string; readonly message?: string }>;
        destroy?: () => void;
        [key: string]: unknown;
      }>;
    } | null>;
  };
  readonly isDedicatedWorker?: boolean;
  readonly isSecureContext?: boolean;
  readonly emitProgress?: (msg: EpiProgressNotification) => void;
  readonly signal?: AbortSignal;
}

const activeControllers = new Map<string, AbortController>();

function formatAdapterName(summary: EpiDeviceDiagnostic["adapterSummary"]): string {
  if (!summary) return "adaptador não identificado";
  const parts = [summary.vendor, summary.architecture, summary.device, summary.description]
    .map((s) => s.trim())
    .filter(Boolean);
  return parts.length > 0 ? parts.join(" · ") : "adaptador não identificado";
}

function unavailableReasonText(reason: string | null): string {
  switch (reason) {
    case "insecure_context":
      return "Contexto não seguro (WebGPU exige HTTPS ou localhost).";
    case "api_unavailable":
      return "Este navegador não expõe a API WebGPU (navigator.gpu indisponível).";
    case "adapter_unavailable":
      return "Nenhum adaptador GPU WebGPU foi disponibilizado pelo sistema.";
    case "limits_unsupported":
      return "Os limites de buffer/compute do adaptador WebGPU estão abaixo do mínimo necessário.";
    case "device_failed":
    case "device_lost":
      return "Falha ao inicializar ou manter o dispositivo WebGPU.";
    case "compute_failed":
    case "readback_mismatch":
      return "A sonda de computação WebGPU falhou na verificação de leitura.";
    case "timeout":
      return "Tempo limite excedido ao sondar o dispositivo WebGPU.";
    case "cancelled":
      return "Verificação de WebGPU cancelada.";
    default:
      return "WebGPU indisponível neste ambiente.";
  }
}

export async function probeEpiDevice(deps: EpiWorkerDependencies = {}): Promise<EpiDeviceDiagnostic> {
  const gpu = deps.gpu ?? (globalThis.navigator as unknown as { gpu?: EpiWorkerDependencies["gpu"] } | undefined)?.gpu;
  const isDedicated =
    deps.isDedicatedWorker ??
    (Object.prototype.toString.call(globalThis) === "[object DedicatedWorkerGlobalScope]" ||
      globalThis.constructor?.name === "DedicatedWorkerGlobalScope");
  const isSecure = deps.isSecureContext ?? globalThis.isSecureContext === true;

  const previewProbe = await probeEpiPreviewCapability({
    gpu,
    signal: deps.signal ?? null,
    requirePhysicalGpu: false,
  });

  if (!previewProbe.available) {
    const reason = previewProbe.reason ?? "api_unavailable";
    return {
      available: false,
      classification: "unavailable",
      reason,
      message: `${unavailableReasonText(reason)} O método EPI requer WebGPU e não é substituído automaticamente por outro algoritmo; selecione outro método de Controle Ótimo caso deseje prosseguir sem WebGPU.`,
      isSoftwareAdapter: previewProbe.isSoftwareAdapter,
      fallbackAdapter: previewProbe.fallbackAdapter,
      adapterSummary: previewProbe.adapterSummary,
      computeProbePassed: false,
    };
  }

  let computeProbePassed = true;
  if (isDedicated && gpu && typeof gpu.requestAdapter === "function") {
    const strictProbe = await probeOptimalWebGpu({
      environment: {
        dedicatedWorker: true,
        secureContext: isSecure,
        gpu: gpu as never,
      },
      signal: deps.signal,
      timeoutMs: 5000,
    });
    computeProbePassed = strictProbe.available;
    if (!strictProbe.available) {
      const reason = strictProbe.reason ?? "compute_failed";
      return {
        available: false,
        classification: "unavailable",
        reason,
        message: `${unavailableReasonText(reason)} O método EPI requer WebGPU funcional; escolha outro método de Controle Ótimo se preferir.`,
        isSoftwareAdapter: previewProbe.isSoftwareAdapter,
        fallbackAdapter: strictProbe.fallbackAdapter ?? previewProbe.fallbackAdapter,
        adapterSummary: previewProbe.adapterSummary,
        computeProbePassed: false,
      };
    }
  }

  const label = formatAdapterName(previewProbe.adapterSummary);
  if (previewProbe.isSoftwareAdapter === true || previewProbe.fallbackAdapter === true) {
    return {
      available: true,
      classification: "software_emulated",
      reason: null,
      message: `WebGPU ativo em adaptador emulado/software (${label}). Útil para verificação funcional, não equivalente a desempenho em GPU física.`,
      isSoftwareAdapter: true,
      fallbackAdapter: previewProbe.fallbackAdapter,
      adapterSummary: previewProbe.adapterSummary,
      computeProbePassed,
    };
  }
  if (previewProbe.isUnidentifiedAdapter) {
    return {
      available: true,
      classification: "unidentified",
      reason: null,
      message: `WebGPU ativo, mas o navegador não expôs metadados suficientes do adaptador (${label}). Não assuma validação de GPU física sem conferência do dispositivo.`,
      isSoftwareAdapter: false,
      fallbackAdapter: previewProbe.fallbackAdapter,
      adapterSummary: previewProbe.adapterSummary,
      computeProbePassed,
    };
  }
  return {
    available: true,
    classification: "physical",
    reason: null,
    message: `WebGPU pronto em GPU física (${label}).`,
    isSoftwareAdapter: false,
    fallbackAdapter: false,
    adapterSummary: previewProbe.adapterSummary,
    computeProbePassed,
  };
}

export function validateEpiConfig(config: EpiTrainingConfig): void {
  if (config.basisType !== "elm" && config.basisType !== "ts") {
    throw new RangeError("Representação EPI inválida: escolha ELM ou TS-RBF.");
  }
  if (!EPI_WORKBENCH_ALLOWED_SELECTORS.includes(config.selectorMode)) {
    throw new RangeError(
      `Seletor '${String(config.selectorMode)}' não permitido na bancada. Seletores recomendados: ${EPI_WORKBENCH_ALLOWED_SELECTORS.join(", ")}.`,
    );
  }
  const intRange = (value: number, min: number, max: number, label: string) => {
    if (!Number.isInteger(value) || value < min || value > max) {
      throw new RangeError(`${label} deve ser um inteiro entre ${min} e ${max}.`);
    }
  };
  intRange(config.policies, 4, 128, "Número de políticas");
  intRange(config.generations, 1, 100, "Número de gerações");
  intRange(config.basisUnits, 4, 128, "Funções de base (H)");
  intRange(config.collocationPoints, 32, 4096, "Pontos de colocação (N)");
  intRange(config.evalSweeps, 2, 64, "Varreduras de avaliação (K)");
  intRange(config.maxSpecialists, 1, 32, "Máximo de especialistas");
  intRange(config.maxRegions, 1, 32, "Máximo de regiões");
  intRange(config.staySteps, 0, 60, "Passos adicionais de permanência");
  intRange(config.substeps, 1, 16, "Subpassos RK4");
  if (!Number.isFinite(config.seed)) throw new RangeError("Semente inválida.");
  if (!Number.isFinite(config.ridge) || config.ridge <= 0) throw new RangeError("Regularização (ridge) deve ser > 0.");
  if (!Number.isFinite(config.mutationRate) || config.mutationRate < 0 || config.mutationRate > 1) {
    throw new RangeError("Taxa de mutação deve estar em [0, 1].");
  }
  if (!Number.isFinite(config.mutationSigma) || config.mutationSigma <= 0) {
    throw new RangeError("Desvio de mutação (sigma) deve ser > 0.");
  }
  if (config.switchParents !== 2 && config.switchParents !== 3) {
    throw new RangeError("Quantidade de pais do cruzamento deve ser 2 ou 3.");
  }
  if (!Number.isFinite(config.maxMemoryMiB) || config.maxMemoryMiB < 4 || config.maxMemoryMiB > 512) {
    throw new RangeError("Orçamento de memória deve estar entre 4 e 512 MiB.");
  }
}

export function prepareEpiEstimate(
  problem: EpiWorkerRequest & { type: "prepare" } extends { problem: infer P } ? P : never,
  config: EpiTrainingConfig,
): { spec: EpiCompiledUserSpec; estimate: EpiPreparedEstimate } {
  validateEpiConfig(config);
  const spec = createUserProblemSpec(problem);
  const B = config.basisType === "ts" ? config.basisUnits * (spec.d + 1) : config.basisUnits + 1;
  const Nval = Math.min(256, Math.max(64, Math.floor(config.collocationPoints / 2)));
  const estimatedBytes = estimateMeshfreeBytes({
    d: spec.d,
    m: spec.m,
    N: config.collocationPoints,
    B,
    P: config.policies,
    Nval,
  });
  const maxMemoryBytes = Math.floor(config.maxMemoryMiB * 1024 * 1024);
  const estimate: EpiPreparedEstimate = {
    valid: true,
    problemSpecHash: computeSpecHash(spec),
    d: spec.d,
    m: spec.m,
    basisDim: B,
    estimatedBytes,
    maxMemoryBytes,
    withinMemoryBudget: estimatedBytes <= maxMemoryBytes,
    nonNegativeStageCostVerified: canEstablishNonNegativeStageCost(spec),
    wgslExprCount: spec.compiled ? spec.d + 1 : 0,
    costKind: spec.costKind ?? "expression",
  };
  return { spec, estimate };
}

function normalizeEpisode(
  originIndex: number,
  initialState: readonly number[],
  mode: EpiWorkbenchSelectorMode,
  dt: number,
  ep: EpiEpisodeResult,
  elapsedMs: number,
): EpiNormalizedRun {
  const trace = ep.trace ?? [];
  const states: number[][] = [];
  const actions: number[][] = [];
  const times: number[] = [];
  const actorTimeline: string[] = [];
  const regionTimeline: number[] = [];
  const switchSteps: number[] = [];
  const violatedSet = new Set<string>();

  if (trace.length > 0) {
    states.push(Array.from(trace[0].x));
    times.push(0);
    for (let i = 0; i < trace.length; i++) {
      const entry = trace[i];
      actions.push(Array.from(entry.u));
      states.push(Array.from(entry.next));
      times.push((i + 1) * dt);
      actorTimeline.push(entry.actor);
      regionTimeline.push(entry.region);
      if (i > 0 && entry.actor !== trace[i - 1].actor) {
        switchSteps.push(i);
      }
      if (Array.isArray(entry.violatedConstraints)) {
        for (const item of entry.violatedConstraints) violatedSet.add(String(item));
      }
    }
  } else {
    states.push(Array.from(initialState));
    times.push(0);
  }
  if (ep.status === "exit") violatedSet.add("domain_bounds");
  if (ep.status === "invalid") violatedSet.add(ep.reason ?? "numerical_failure");

  return {
    originIndex,
    initialState: Array.from(initialState),
    mode,
    status: ep.status,
    reason: ep.reason,
    outcomeClass: ep.outcomeClass,
    arrived: ep.status === "arrived",
    cost: typeof ep.cost === "number" && Number.isFinite(ep.cost) ? ep.cost : null,
    arrivalCost: typeof ep.arrivalCost === "number" && Number.isFinite(ep.arrivalCost) ? ep.arrivalCost : null,
    stayCost: typeof ep.stayCost === "number" && Number.isFinite(ep.stayCost) ? ep.stayCost : null,
    steps: ep.steps,
    stayStrict: ep.stayStrict ?? null,
    stayTolerated: ep.stayTolerated ?? null,
    asymptoticInvarianceCertified: ep.asymptoticInvarianceCertified === true,
    initialChanged: ep.initialChanged === true,
    switches: ep.switches ?? 0,
    controlTotalVariation: ep.controlTotalVariation ?? 0,
    periodsIntegrated: ep.periodsIntegrated ?? 0,
    periodsSavedByReuse: ep.periodsSavedByReuse ?? 0,
    continuationsReused: ep.continuationsReused ?? 0,
    earlyPrunes: ep.earlyPrunes ?? 0,
    dynamicsEvaluations: ep.dynamicsEvaluations ?? 0,
    criticCalls: ep.criticCalls ?? 0,
    confirmationsAccepted: ep.confirmationsAccepted ?? 0,
    confirmationsRejected: ep.confirmationsRejected ?? 0,
    elapsedMs,
    times,
    states,
    actions,
    actorTimeline,
    regionTimeline,
    switchSteps,
    violatedConstraints: Array.from(violatedSet),
  };
}

function runSingleModeSimulation(
  archive: EpiFrozenArchive,
  criticsW: Float32Array,
  config: EpiTrainingConfig,
  mode: EpiWorkbenchSelectorMode,
  initialStates: readonly (readonly number[])[],
  recordDetailedTrace = false,
): EpiSimulationSummary {
  if (!EPI_WORKBENCH_ALLOWED_SELECTORS.includes(mode)) {
    throw new RangeError(`Seletor '${String(mode)}' não permitido na bancada.`);
  }
  const dt = archive.spec.dt;
  const simOpts: Record<string, unknown> = {
    substeps: config.substeps,
    precision: "f64",
    tieTol: config.tieTol,
    permanenceMode: config.permanenceMode,
    staySteps: config.staySteps,
    stayLevel: config.stayLevel,
    stayCostInclusion: config.stayCostInclusion,
    criticsW: criticsW.length > 0 ? criticsW : null,
    topK: config.criticConfirmTopK,
    recordTrace: true,
    recordDetailedTrace,
  };
  const runs: EpiNormalizedRun[] = [];
  const tAll0 = performance.now();
  for (let i = 0; i < initialStates.length; i++) {
    const x0 = initialStates[i];
    const t0 = performance.now();
    const ep =
      mode === "switch_screen"
        ? simulateCriticEpisode(archive, criticsW, x0, "switch_screen", simOpts)
        : simulateClosedLoopEpisode(archive, x0, mode, simOpts);
    const dtMs = performance.now() - t0;
    runs.push(normalizeEpisode(i, x0, mode, dt, ep, dtMs));
  }
  const elapsedMs = performance.now() - tAll0;
  const arrived = runs.filter((r) => r.arrived);
  const arrivedCosts = arrived.map((r) => r.cost).filter((c): c is number => c !== null);
  const arrivalCosts = arrived.map((r) => r.arrivalCost).filter((c): c is number => c !== null);
  const mean = (arr: readonly number[]) =>
    arr.length > 0 ? arr.reduce((a, b) => a + b, 0) / arr.length : null;
  return {
    mode,
    totalOrigins: runs.length,
    arrivedCount: arrived.length,
    stayStrictCount: runs.filter((r) => r.stayStrict === true).length,
    stayToleratedCount: runs.filter((r) => r.stayTolerated === true).length,
    violationCount: runs.filter((r) => r.violatedConstraints.length > 0).length,
    meanCostArrived: mean(arrivedCosts),
    meanArrivalCostArrived: mean(arrivalCosts),
    meanStepsArrived: mean(arrived.map((r) => r.steps)),
    totalSwitches: runs.reduce((acc, r) => acc + r.switches, 0),
    totalInitialChanges: runs.reduce((acc, r) => acc + (r.initialChanged ? 1 : 0), 0),
    totalPeriodsIntegrated: runs.reduce((acc, r) => acc + r.periodsIntegrated, 0),
    totalPeriodsSaved: runs.reduce((acc, r) => acc + r.periodsSavedByReuse, 0),
    elapsedMs,
    runs,
  };
}

async function computeSha256Hex(bytes: Uint8Array): Promise<string> {
  const copy = new Uint8Array(bytes.byteLength);
  copy.set(bytes);
  const digest = await crypto.subtle.digest("SHA-256", copy);
  return Array.from(new Uint8Array(digest), (b) => b.toString(16).padStart(2, "0")).join("");
}

function classifyError(error: unknown): {
  code: Extract<EpiWorkerResponse, { type: "error" }>["code"];
  message: string;
  detail?: string;
} {
  if (error instanceof DOMException && error.name === "AbortError") {
    return { code: "CANCELLED", message: "Operação EPI cancelada pelo usuário." };
  }
  const msg = error instanceof Error ? error.message : String(error);
  if (/abort|cancel/i.test(msg)) {
    return { code: "CANCELLED", message: "Operação EPI cancelada pelo usuário." };
  }
  if (/device\s*lost|dispositivo.*perdido/i.test(msg)) {
    return {
      code: "DEVICE_LOST",
      message: "O dispositivo WebGPU foi perdido durante a execução. Tente reduzir o orçamento ou treinar novamente.",
      detail: msg,
    };
  }
  if (/orçamento de memória|memory budget|maxMemory/i.test(msg)) {
    return { code: "MEMORY_LIMIT", message: msg };
  }
  if (error instanceof RangeError || error instanceof TypeError || /inválid|unsupported|dimens|alvo|domínio/i.test(msg)) {
    return { code: "VALIDATION_ERROR", message: msg };
  }
  return { code: "INTERNAL_ERROR", message: msg };
}

function isBellmanSelectorMode(mode: EpiWorkbenchSelectorMode): boolean {
  return (
    mode === "bellman_switch" ||
    mode === "regional_bellman_switch" ||
    mode === "value_switch"
  );
}

function runBellmanModeSimulation(
  bellmanArchive: Record<string, unknown>,
  config: EpiTrainingConfig,
  mode: EpiWorkbenchSelectorMode,
  initialStates: readonly (readonly number[])[],
): EpiSimulationSummary {
  const bellmanMode: EpiBellmanGatingMode =
    mode === "champ" ? "champion" : (mode as EpiBellmanGatingMode);
  const spec = bellmanArchive.spec as EpiCompiledUserSpec;
  const dt = spec.dt;
  const staySteps = config.permanenceMode === "arrival_with_stay" ? config.staySteps : 0;
  const t0 = performance.now();
  const runs: EpiNormalizedRun[] = [];

  for (let i = 0; i < initialStates.length; i++) {
    const x0 = Float64Array.from(initialStates[i]);
    const ep = simulateBellmanMoeEpisode(bellmanArchive, x0, bellmanMode, {
      envelopeScope: "global",
      substeps: config.substeps,
      precision: "f64",
      staySteps,
      stayTolFactor: 1.05,
      stayObjectiveMode:
        config.stayCostInclusion === "include_in_objective" ? "include_stay_cost" : "admissibility_only",
      tieTol: config.tieTol,
      recordTrace: true,
    }) as Record<string, unknown>;

    const rawTrace = (ep.trace as Array<Record<string, unknown>>) ?? [];
    const times: number[] = [0];
    const states: number[][] = [Array.from(x0)];
    const actions: number[][] = [];
    const actorTimeline: string[] = [];
    const regionTimeline: number[] = [];
    const switchSteps: number[] = [];
    let prevActorId: string | null = null;
    for (let k = 0; k < rawTrace.length; k++) {
      const tr = rawTrace[k];
      times.push((k + 1) * dt);
      states.push(Array.from((tr.nextState as number[]) ?? x0));
      actions.push(Array.from((tr.action as number[]) ?? []));
      const aid = String(tr.actorId ?? "C");
      actorTimeline.push(aid);
      regionTimeline.push(Number(tr.region ?? 0));
      if (prevActorId !== null && aid !== prevActorId) switchSteps.push(k);
      prevActorId = aid;
    }

    const counters = (ep.counters as Record<string, number>) ?? {};
    const phys = Number(ep.physicalCost);
    runs.push({
      originIndex: i,
      initialState: Array.from(x0),
      mode,
      status: String(ep.status ?? "timeout"),
      reason: null,
      outcomeClass: String(ep.outcome ?? ep.status ?? "timeout"),
      arrived: ep.arrived === true,
      cost: Number.isFinite(phys) ? phys : null,
      arrivalCost: Number.isFinite(phys) ? phys : null,
      stayCost: 0,
      steps: Number(ep.steps ?? 0),
      stayStrict: typeof ep.stayStrict === "boolean" ? ep.stayStrict : null,
      stayTolerated: typeof ep.stayTolerated === "boolean" ? ep.stayTolerated : null,
      asymptoticInvarianceCertified: false,
      initialChanged: ep.initialSelectionChanged === true,
      switches: Number(ep.subsequentSwitchCount ?? 0),
      controlTotalVariation: Number(ep.controlTV ?? 0),
      periodsIntegrated: Number(counters.bellmanTransitions ?? 0),
      periodsSavedByReuse: 0,
      continuationsReused: 0,
      earlyPrunes: 0,
      dynamicsEvaluations: Number(counters.bellmanTransitions ?? 0) * 4 * config.substeps,
      criticCalls: Number(counters.criticEvaluations ?? 0),
      confirmationsAccepted: 0,
      confirmationsRejected: 0,
      elapsedMs: Number(ep.totalMs ?? 0),
      times,
      states,
      actions,
      actorTimeline,
      regionTimeline,
      switchSteps,
      violatedConstraints:
        ep.status === "out_of_domain"
          ? ["domain_exit"]
          : ep.status === "numeric_failure"
            ? ["numeric_failure"]
            : [],
    });
  }

  const arrivedRuns = runs.filter((r) => r.arrived && r.cost !== null);
  const meanCostArrived =
    arrivedRuns.length > 0
      ? arrivedRuns.reduce((acc, r) => acc + (r.cost ?? 0), 0) / arrivedRuns.length
      : null;
  const meanStepsArrived =
    arrivedRuns.length > 0
      ? arrivedRuns.reduce((acc, r) => acc + r.steps, 0) / arrivedRuns.length
      : null;

  return {
    mode,
    totalOrigins: runs.length,
    arrivedCount: arrivedRuns.length,
    stayStrictCount: runs.filter((r) => r.stayStrict === true).length,
    stayToleratedCount: runs.filter((r) => r.stayTolerated === true).length,
    violationCount: runs.filter((r) => r.violatedConstraints.length > 0).length,
    meanCostArrived,
    meanArrivalCostArrived: meanCostArrived,
    meanStepsArrived,
    totalSwitches: runs.reduce((acc, r) => acc + r.switches, 0),
    totalInitialChanges: runs.reduce((acc, r) => acc + (r.initialChanged ? 1 : 0), 0),
    totalPeriodsIntegrated: runs.reduce((acc, r) => acc + r.periodsIntegrated, 0),
    totalPeriodsSaved: 0,
    elapsedMs: performance.now() - t0,
    runs,
  };
}

function runGridEpiSimulation(
  controller: Record<string, unknown>,
  config: EpiTrainingConfig,
  initialStates: readonly (readonly number[])[],
): EpiSimulationSummary {
  const t0 = performance.now();
  const staySteps = config.permanenceMode === "arrival_with_stay" ? config.staySteps : 0;
  const runs: EpiNormalizedRun[] = [];
  for (let i = 0; i < initialStates.length; i++) {
    const x0 = Float64Array.from(initialStates[i]);
    const ep = simulateGridEpiEpisode(controller, x0, {
      substeps: config.substeps,
      staySteps,
      stayTolFactor: 1.05,
      stayObjectiveMode:
        config.stayCostInclusion === "include_in_objective" ? "include_stay_cost" : "admissibility_only",
    }) as Record<string, unknown>;
    const states = (ep.states as number[][]) ?? [Array.from(x0)];
    const actions = (ep.actions as number[][]) ?? [];
    const times = (ep.times as number[]) ?? [0];
    const costVal = typeof ep.cost === "number" && Number.isFinite(ep.cost) ? ep.cost : null;
    runs.push({
      originIndex: i,
      initialState: Array.from(x0),
      mode: "champ",
      status: String(ep.status ?? "timeout"),
      reason: null,
      outcomeClass: String(ep.outcome ?? ep.status ?? "timeout"),
      arrived: ep.arrived === true,
      cost: costVal,
      arrivalCost: costVal,
      stayCost: 0,
      steps: Number(ep.steps ?? 0),
      stayStrict: typeof ep.stayStrict === "boolean" ? ep.stayStrict : null,
      stayTolerated: typeof ep.stayTolerated === "boolean" ? ep.stayTolerated : null,
      asymptoticInvarianceCertified: false,
      initialChanged: false,
      switches: 0,
      controlTotalVariation: Number(ep.controlTotalVariation ?? 0),
      periodsIntegrated: Number(ep.steps ?? 0),
      periodsSavedByReuse: 0,
      continuationsReused: 0,
      earlyPrunes: 0,
      dynamicsEvaluations: Number(ep.steps ?? 0) * 4 * config.substeps,
      criticCalls: 0,
      confirmationsAccepted: 0,
      confirmationsRejected: 0,
      elapsedMs: Number(ep.elapsedMs ?? 0),
      times,
      states,
      actions,
      actorTimeline: actions.map(() => "Grid"),
      regionTimeline: actions.map(() => 0),
      switchSteps: [],
      violatedConstraints: Array.isArray(ep.violatedConstraints)
        ? (ep.violatedConstraints as string[])
        : [],
    });
  }
  const arrivedRuns = runs.filter((r) => r.arrived && r.cost !== null);
  const meanCostArrived =
    arrivedRuns.length > 0
      ? arrivedRuns.reduce((acc, r) => acc + (r.cost ?? 0), 0) / arrivedRuns.length
      : null;
  const meanStepsArrived =
    arrivedRuns.length > 0
      ? arrivedRuns.reduce((acc, r) => acc + r.steps, 0) / arrivedRuns.length
      : null;
  return {
    mode: "champ",
    totalOrigins: runs.length,
    arrivedCount: arrivedRuns.length,
    stayStrictCount: runs.filter((r) => r.stayStrict === true).length,
    stayToleratedCount: runs.filter((r) => r.stayTolerated === true).length,
    violationCount: runs.filter((r) => r.violatedConstraints.length > 0).length,
    meanCostArrived,
    meanArrivalCostArrived: meanCostArrived,
    meanStepsArrived,
    totalSwitches: 0,
    totalInitialChanges: 0,
    totalPeriodsIntegrated: runs.reduce((acc, r) => acc + r.periodsIntegrated, 0),
    totalPeriodsSaved: 0,
    elapsedMs: performance.now() - t0,
    runs,
  };
}

export async function handleEpiWorkerRequest(
  request: EpiWorkerRequest,
  deps: EpiWorkerDependencies = {},
): Promise<EpiWorkerResponse> {
  const reqId = request.requestId;
  if (request.type === "cancel") {
    const targetId = request.targetRequestId;
    if (targetId) {
      activeControllers.get(targetId)?.abort();
      activeControllers.delete(targetId);
    } else {
      for (const ctrl of activeControllers.values()) ctrl.abort();
      activeControllers.clear();
    }
    return {
      type: "error",
      requestId: reqId,
      code: "CANCELLED",
      message: "Cancelamento solicitado.",
    };
  }

  const controller = new AbortController();
  activeControllers.set(reqId, controller);
  const onExternalAbort = () => controller.abort();
  deps.signal?.addEventListener("abort", onExternalAbort, { once: true });

  const emitProgress = (msg: Omit<EpiProgressNotification, "type" | "requestId">) => {
    deps.emitProgress?.({ type: "progress", requestId: reqId, ...msg });
  };

  try {
    if (request.type === "probe") {
      const diagnostic = await probeEpiDevice({ ...deps, signal: controller.signal });
      return { type: "result", requestId: reqId, operation: "probe", payload: diagnostic };
    }

    if (request.type === "prepare") {
      const { estimate } = prepareEpiEstimate(request.problem, request.config);
      return { type: "result", requestId: reqId, operation: "prepare", payload: estimate };
    }

    if (request.type === "train") {
      emitProgress({
        stage: "compiling",
        generation: 0,
        totalGenerations: request.config.generations,
        elapsedMs: 0,
        accepted: false,
        championPhysicalCost: Number.NaN,
        championHarmonicCost: Number.NaN,
        championArrivalRate: 0,
        message: "Compilando sistema do usuário (AST → WGSL) e verificando dispositivo WebGPU…",
      });

      const { spec, estimate } = prepareEpiEstimate(request.problem, request.config);

      // WP-EPI-28: EPI em Malha (Uniforme e Adaptativa, d = 1..3, Bellman 1 passo, 0 rollouts no treino)
      if (request.config.gridConfig) {
        const gc = request.config.gridConfig;
        const deviceDiag = await probeEpiDevice({ ...deps, signal: controller.signal });
        const gridRes = (await solveGridEPI({
          userProblem: spec,
          gridKind: gc.gridKind,
          nodesPerAxis: gc.nodesPerAxis,
          policies: request.config.policies,
          generations: request.config.generations,
          evalSweeps: request.config.evalSweeps,
          mutationRate: request.config.mutationRate,
          mutationSigma: request.config.mutationSigma,
          nSwitchParents: request.config.switchParents,
          seed: request.config.seed,
          substeps: request.config.substeps,
          adaptiveTolerance: gc.adaptiveTolerance ?? 0.02,
          maxRefinements: gc.maxRefinements ?? 2,
          maxMemoryBytes: Math.floor(request.config.maxMemoryMiB * 1024 * 1024),
          signal: controller.signal,
          onProgress: (prog: Record<string, unknown>) => {
            emitProgress({
              stage: "training",
              generation: Number(prog.generation ?? 0),
              totalGenerations: Number(prog.totalGenerations ?? request.config.generations),
              elapsedMs: Number(prog.elapsedMs ?? 0),
              accepted: prog.accepted === true,
              championPhysicalCost: Number(prog.championPhysicalCost ?? Number.NaN),
              championHarmonicCost: Number(prog.championHarmonicCost ?? Number.NaN),
              championArrivalRate: 0,
              message: String(prog.message ?? "Treinando EPI em malha…"),
            });
          },
        })) as Record<string, unknown>;

        if (controller.signal.aborted) {
          throw new DOMException("Cancelado", "AbortError");
        }

        const ctrl = gridRes.controller as Record<string, unknown>;
        const serializedGridController = serializeGridEpiController(ctrl);
        const simulation = runGridEpiSimulation(ctrl, request.config, request.initialStates);
        const rawHistory = (gridRes.history as Array<Record<string, unknown>>) ?? [];
        const normalizedHistory = rawHistory.map((h, idx) => ({
          gen: Number(h.gen ?? idx + 1),
          bestMeanV: Number(h.bestMeanV ?? 1),
          champMeanV: Number(h.champMeanV ?? 1),
          champMeanPhys: Number(h.champMeanPhys ?? Number.NaN),
          champArrival: simulation.totalOrigins > 0 ? simulation.arrivedCount / simulation.totalOrigins : 0,
          accepted: h.accepted === true,
        }));
        const axes = (ctrl.axes as Float64Array[]) ?? [];
        const totalNodes = Number(ctrl.totalNodes ?? 0);
        const stubArchive = {
          schema: ARCHIVE_SCHEMA,
          specHash: estimate.problemSpecHash,
          basisHash: "grid",
          actorCount: 1,
          regionCount: 1,
          actorIds: ["Grid"],
          leader: [0],
        } as unknown as EpiSerializedArchive;

        const bundle: EpiTrainedBundle = {
          problemSpecHash: estimate.problemSpecHash,
          serializedArchive: stubArchive,
          serializedGridController,
          criticsW: [],
          trainingSummary: {
            kernelVersion: `${String(ctrl.kernelVersion)} (${gc.gridKind})`,
            basisType: request.config.basisType,
            d: spec.d,
            m: spec.m,
            H: totalNodes,
            B: totalNodes,
            N: totalNodes,
            P: request.config.policies,
            K: request.config.evalSweeps,
            G: rawHistory.length,
            elapsedMs: Number(gridRes.totalMs ?? 0),
            archiveBuildMs: 0,
            criticFitMs: 0,
            estimatedBytes: Number(gridRes.estimatedBytes ?? 0),
            acceptedGenerations: Number(gridRes.acceptedGenerations ?? 0),
            champMeanV: Number(gridRes.eliteMeanHarmonic ?? Number.NaN),
            champMeanPhys: simulation.meanCostArrived ?? Number.NaN,
            champArrivalRate:
              simulation.totalOrigins > 0 ? simulation.arrivedCount / simulation.totalOrigins : 0,
            actorCount: 1,
            actorIds: ["Grid"],
            regionCount: 1,
            regionLeaders: [0],
            rejectedCandidateCount: 0,
            nonNegativeStageCostVerified: estimate.nonNegativeStageCostVerified,
            history: normalizedHistory,
            bellmanDiagnostics: {
              evaluationMode: "fitted_bellman",
              criticTrainingSource: "fitted_bellman",
              parameterDeltaInf: Number(gridRes.lastParamDeltaInf ?? 0),
              policyBellmanResidualRms: Number(gridRes.eliteResidualRms ?? 0),
              popBellmanResidualRms: Number(gridRes.lastPopResidualRms ?? 0),
              trainingFullRollouts: 0,
              gatingFullRollouts: 0,
            },
            gridSummary: {
              gridKind: gc.gridKind,
              totalNodes,
              axisLengths: axes.map((a) => a.length),
              refinementStages: (ctrl.refinementStages as Record<string, unknown>[]) ?? [],
            },
          },
          simulation,
          device: deviceDiag,
        };
        return { type: "result", requestId: reqId, operation: "train", payload: bundle };
      }

      if (!estimate.withinMemoryBudget) {
        return {
          type: "error",
          requestId: reqId,
          code: "MEMORY_LIMIT",
          message: `Alocação estimada (${(estimate.estimatedBytes / 1048576).toFixed(2)} MiB) excede o orçamento configurado (${request.config.maxMemoryMiB} MiB). Reduza políticas (P), funções de base (H) ou pontos de colocação (N).`,
        };
      }

      const deviceDiag = await probeEpiDevice({ ...deps, signal: controller.signal });
      if (!deviceDiag.available) {
        return {
          type: "error",
          requestId: reqId,
          code: "WEBGPU_UNAVAILABLE",
          message: deviceDiag.message,
          detail: deviceDiag.reason ?? undefined,
        };
      }

      const gpu =
        deps.gpu ??
        (globalThis.navigator as unknown as { gpu?: EpiWorkerDependencies["gpu"] } | undefined)?.gpu;
      const adapter = await gpu?.requestAdapter?.();
      if (!adapter || typeof adapter.requestDevice !== "function") {
        return {
          type: "error",
          requestId: reqId,
          code: "WEBGPU_UNAVAILABLE",
          message: "Não foi possível obter um adaptador WebGPU para o treinamento EPI.",
        };
      }

      const device = await adapter.requestDevice();
      let deviceLostReason: string | null = null;
      const lostPromise = device.lost
        ? device.lost.then((info) => {
            if (!controller.signal.aborted && info?.reason !== "destroyed") {
              deviceLostReason = info?.message || info?.reason || "device_lost";
              controller.abort();
            }
          })
        : Promise.resolve();
      void lostPromise;

      try {
        const validationPoints = Math.min(256, Math.max(64, Math.floor(request.config.collocationPoints / 2)));

        if (request.config.evaluationMode === "fitted_bellman") {
          const bellmanRes = (await solveBellmanEPI(device, {
            userProblem: spec,
            basisType: request.config.basisType,
            hiddenUnits: request.config.basisUnits,
            collocationPoints: request.config.collocationPoints,
            validationPoints,
            policies: request.config.policies,
            evalSweeps: request.config.evalSweeps,
            generations: request.config.generations,
            ridge: request.config.ridge,
            rate: request.config.mutationRate,
            sigma: request.config.mutationSigma,
            nSwitchParents: request.config.switchParents,
            seed: request.config.seed,
            substeps: request.config.substeps,
            precision: "f64",
            signal: controller.signal,
            onProgress: (prog: Record<string, unknown>) => {
              emitProgress({
                stage: "training",
                generation: Number(prog.generation ?? 0),
                totalGenerations: Number(prog.totalGenerations ?? request.config.generations),
                elapsedMs: Number(prog.elapsedMs ?? 0),
                accepted: prog.accepted === true,
                championPhysicalCost: Number(prog.incMeanPhysical ?? Number.NaN),
                championHarmonicCost: Number(prog.incMeanHarmonic ?? Number.NaN),
                championArrivalRate: 0,
                message: `Bellman FPE Geração ${prog.generation}/${prog.totalGenerations} · Vbar: ${
                  Number.isFinite(Number(prog.incMeanHarmonic)) ? Number(prog.incMeanHarmonic).toFixed(4) : "—"
                } · 0 rollouts no treino`,
              });
            },
          })) as Record<string, unknown>;

          if (deviceLostReason) {
            throw new Error(`Device lost during EPI training: ${deviceLostReason}`);
          }
          if (controller.signal.aborted) {
            throw new DOMException("Cancelado", "AbortError");
          }

          const selectionCount = Math.min(256, Math.max(64, request.config.collocationPoints));
          const selectionStates = sampleUserStates(spec, selectionCount, request.config.seed + 7919).physicalF64;
          const tArch0 = performance.now();
          const bellmanArchive = buildBellmanFrozenArchive({
            spec,
            basis: bellmanRes.basis,
            finalTheta: bellmanRes.finalTheta,
            finalW: bellmanRes.finalWF64,
            archiveSnapshot: bellmanRes.archiveSnapshot,
            selectionStates,
            selectionCount,
            maxRegions: request.config.maxRegions,
            minOccupancy: Math.max(4, Math.floor(selectionCount / (request.config.maxRegions * 4))),
            maxSpecialists: request.config.maxSpecialists,
            ridge: request.config.ridge,
            evalSweeps: request.config.evalSweeps,
            substeps: request.config.substeps,
            precision: "f64",
          }) as Record<string, unknown>;
          const archiveBuildMs = performance.now() - tArch0;

          const serializedBellmanArchive = serializeBellmanArchive(bellmanArchive);
          const compatArchive = adaptBellmanArchiveForRolloutReference(bellmanArchive);
          const serializedArchive = serializeArchive(compatArchive);
          const criticsWF32 = bellmanArchive.criticsW as Float32Array;
          const activeSel: EpiWorkbenchSelectorMode =
            request.config.selectorMode === "switch_screen" ? "bellman_switch" : request.config.selectorMode;

          const simulation = isBellmanSelectorMode(activeSel)
            ? runBellmanModeSimulation(bellmanArchive, request.config, activeSel, request.initialStates)
            : runSingleModeSimulation(compatArchive, criticsWF32, request.config, activeSel, request.initialStates, false);

          const rawHistory = (bellmanRes.history as Array<Record<string, unknown>>) ?? [];
          const normalizedHistory = rawHistory.map((h, idx) => ({
            gen: typeof h.generation === "number" ? h.generation : idx + 1,
            bestMeanV: Number(h.champFitnessHarmonic ?? h.incMeanHarmonic ?? 1),
            champMeanV: Number(h.champFitnessHarmonic ?? h.incMeanHarmonic ?? 1),
            champMeanPhys: Number(h.champRecoveredPhysical ?? h.incMeanPhysical ?? Number.NaN),
            champArrival: 0,
            accepted: h.accepted === true,
          }));

          const counters = (bellmanRes.counters as Record<string, number>) ?? {};
          const finalRes = bellmanRes.finalBellmanResidual as { rms?: number } | null;
          const finalPopRes = bellmanRes.finalPopBellmanResidual as { rms?: number } | null;
          const lastEntry = rawHistory.at(-1);

          const bundle: EpiTrainedBundle = {
            problemSpecHash: estimate.problemSpecHash,
            serializedArchive,
            serializedBellmanArchive,
            criticsW: Array.from(criticsWF32),
            trainingSummary: {
              kernelVersion: `${String(bellmanRes.kernelVersion)} (${String(bellmanRes.dynamicSource)})`,
              basisType: request.config.basisType,
              d: spec.d,
              m: spec.m,
              H: request.config.basisUnits,
              B: Number(bellmanRes.B ?? 0),
              N: request.config.collocationPoints,
              P: request.config.policies,
              K: request.config.evalSweeps,
              G: request.config.generations,
              elapsedMs: Number(bellmanRes.totalMs ?? 0),
              archiveBuildMs,
              criticFitMs: 0,
              estimatedBytes: Number(bellmanRes.estimatedBytes ?? 0),
              acceptedGenerations: Number(bellmanRes.acceptedGenerations ?? 0),
              champMeanV: Number(bellmanRes.finalFitnessHarmonic ?? Number.NaN),
              champMeanPhys: Number(bellmanRes.finalRecoveredPhysical ?? Number.NaN),
              champArrivalRate:
                simulation.totalOrigins > 0 ? simulation.arrivedCount / simulation.totalOrigins : 0,
              actorCount: Number(bellmanArchive.actorCount ?? 1),
              actorIds: Array.from((bellmanArchive.actorIds as string[]) ?? ["C"]),
              regionCount: Number(bellmanArchive.regionCount ?? 1),
              regionLeaders: Array.from((bellmanArchive.leader as Int32Array) ?? []),
              rejectedCandidateCount: Number(
                ((bellmanArchive.diagnostics as Record<string, unknown>)?.rejectedCandidates as unknown[])?.length ?? 0,
              ),
              nonNegativeStageCostVerified: estimate.nonNegativeStageCostVerified,
              history: normalizedHistory,
              bellmanDiagnostics: {
                evaluationMode: "fitted_bellman",
                criticTrainingSource: "fitted_bellman",
                parameterDeltaInf:
                  typeof lastEntry?.parameterDeltaInf === "number" ? lastEntry.parameterDeltaInf : null,
                policyBellmanResidualRms: typeof finalRes?.rms === "number" ? finalRes.rms : null,
                popBellmanResidualRms: typeof finalPopRes?.rms === "number" ? finalPopRes.rms : null,
                trainingFullRollouts: Number(counters.training_full_rollouts ?? 0),
                gatingFullRollouts: 0,
              },
            },
            simulation,
            device: deviceDiag,
          };
          return { type: "result", requestId: reqId, operation: "train", payload: bundle };
        }

        const solveResult = await solveMeshfreeEPI(device, {
          userProblem: spec,
          basisType: request.config.basisType,
          hiddenUnits: request.config.basisUnits,
          collocationPoints: request.config.collocationPoints,
          validationPoints,
          policies: request.config.policies,
          evalSweeps: request.config.evalSweeps,
          generations: request.config.generations,
          ridge: request.config.ridge,
          rate: request.config.mutationRate,
          sigma: request.config.mutationSigma,
          nSwitchParents: request.config.switchParents,
          acceptanceMetric: request.config.acceptanceMetric,
          budgetBytes: estimate.maxMemoryBytes,
          seed: request.config.seed,
          captureArchiveSnapshot: true,
          signal: controller.signal,
          onProgress: (prog) => {
            const arrivalRate =
              prog.validationPoints > 0 ? prog.incArrivals / prog.validationPoints : 0;
            emitProgress({
              stage: "training",
              generation: prog.generation,
              totalGenerations: prog.totalGenerations,
              elapsedMs: prog.elapsedMs,
              accepted: prog.accepted,
              championPhysicalCost: prog.incMeanPhysical,
              championHarmonicCost: prog.incMeanHarmonic,
              championArrivalRate: arrivalRate,
              message: `Geração ${prog.generation}/${prog.totalGenerations} · J campeã: ${
                Number.isFinite(prog.incMeanPhysical) ? prog.incMeanPhysical.toFixed(4) : "—"
              } · chegadas: ${(arrivalRate * 100).toFixed(1)}%${prog.accepted ? " (melhoria aceita)" : ""}`,
            });
          },
        });

        if (deviceLostReason) {
          throw new Error(`Device lost during EPI training: ${deviceLostReason}`);
        }
        if (controller.signal.aborted) {
          throw new DOMException("Cancelado", "AbortError");
        }

        if (solveResult.dynamicSource !== "user_ast_wgsl") {
          throw new Error("Violação de integridade: kernel de treinamento não recebeu a dinâmica AST → WGSL do usuário.");
        }

        const champMeanPhys = solveResult.finalIncumbentAudit?.meanPhysical ?? Number.NaN;
        const champMeanV = solveResult.finalIncumbentAudit?.meanHarmonic ?? Number.NaN;
        const champArrivalRate =
          solveResult.validationPoints > 0
            ? (solveResult.finalIncumbentAudit?.arrivals ?? 0) / solveResult.validationPoints
            : 0;

        emitProgress({
          stage: "archiving",
          generation: request.config.generations,
          totalGenerations: request.config.generations,
          elapsedMs: solveResult.totalMs,
          accepted: true,
          championPhysicalCost: champMeanPhys,
          championHarmonicCost: champMeanV,
          championArrivalRate: champArrivalRate,
          message: "Construindo arquivo congelado de especialistas e regiões…",
        });

        const selectionCount = Math.min(256, Math.max(64, request.config.collocationPoints));
        const selectionStates = sampleUserStates(spec, selectionCount, request.config.seed + 7919).physicalF64;
        const tArch0 = performance.now();
        const archive = buildFrozenArchive({
          spec,
          basis: solveResult.basis,
          finalTheta: solveResult.finalTheta,
          archiveSnapshot: solveResult.archiveSnapshot as Record<string, unknown>,
          selectionStates,
          selectionCount,
          maxRegions: request.config.maxRegions,
          minOccupancy: Math.max(4, Math.floor(selectionCount / (request.config.maxRegions * 4))),
          maxSpecialists: request.config.maxSpecialists,
          substeps: request.config.substeps,
          captureRejectedWeights: request.captureResearch === true,
        });
        const archiveBuildMs = performance.now() - tArch0;

        emitProgress({
          stage: "critics",
          generation: request.config.generations,
          totalGenerations: request.config.generations,
          elapsedMs: solveResult.totalMs + archiveBuildMs,
          accepted: true,
          championPhysicalCost: champMeanPhys,
          championHarmonicCost: champMeanV,
          championArrivalRate: champArrivalRate,
          message: "Ajustando críticos FP32 do arquivo de especialistas…",
        });

        const criticCount = Math.min(256, request.config.collocationPoints);
        const criticStates = sampleUserStates(spec, criticCount, request.config.seed + 15485).physicalF64;
        const criticFit = fitArchiveCriticsFP32(
          archive,
          criticStates,
          criticCount,
          { ridge: request.config.ridge, substeps: request.config.substeps },
        );

        emitProgress({
          stage: "simulating",
          generation: request.config.generations,
          totalGenerations: request.config.generations,
          elapsedMs: solveResult.totalMs + archiveBuildMs + criticFit.criticFitMs,
          accepted: true,
          championPhysicalCost: champMeanPhys,
          championHarmonicCost: champMeanV,
          championArrivalRate: champArrivalRate,
          message: `Simulando em malha fechada (${request.config.selectorMode})…`,
        });

        const simulation = runSingleModeSimulation(
          archive,
          criticFit.wPacked,
          request.config,
          request.config.selectorMode,
          request.initialStates,
          false,
        );

        const normalizedHistory = solveResult.history.map((h, idx) => ({
          gen: typeof h.generation === "number" ? h.generation : typeof h.gen === "number" ? h.gen : idx + 1,
          bestMeanV: h.incMeanHarmonic,
          champMeanV: h.incMeanHarmonic,
          champMeanPhys: h.incMeanPhysical,
          champArrival:
            solveResult.validationPoints > 0 && typeof h.incArrivals === "number"
              ? h.incArrivals / solveResult.validationPoints
              : 0,
          accepted: h.accepted === true,
        }));

        const serializedArchive = serializeArchive(archive);
        const bundle: EpiTrainedBundle = {
          problemSpecHash: estimate.problemSpecHash,
          serializedArchive,
          criticsW: Array.from(criticFit.wPacked),
          trainingSummary: {
            kernelVersion: `${solveResult.kernelVersion} (${solveResult.dynamicSource})`,
            basisType: solveResult.basisType,
            d: solveResult.d,
            m: solveResult.m,
            H: request.config.basisUnits,
            B: solveResult.B,
            N: solveResult.collocationPoints,
            P: solveResult.policies,
            K: solveResult.evalSweeps,
            G: solveResult.generations,
            elapsedMs: solveResult.totalMs,
            archiveBuildMs,
            criticFitMs: criticFit.criticFitMs,
            estimatedBytes: solveResult.estimatedBytes,
            acceptedGenerations: solveResult.acceptedGenerations,
            champMeanV,
            champMeanPhys,
            champArrivalRate,
            actorCount: archive.actorCount,
            actorIds: Array.from(archive.actorIds),
            regionCount: archive.regionCount,
            regionLeaders: Array.from(archive.leader ?? []),
            rejectedCandidateCount: archive.diagnostics?.rejectedCandidates?.length ?? 0,
            nonNegativeStageCostVerified: estimate.nonNegativeStageCostVerified,
            history: normalizedHistory,
          },
          simulation,
          device: deviceDiag,
          ...(request.captureResearch && solveResult.archiveSnapshot
            ? {
                researchCapture: {
                  finalTheta: Array.from(solveResult.finalTheta),
                  lastEvaluatedTheta: Array.from(solveResult.archiveSnapshot.lastEvaluatedTheta),
                  lastEvaluatedW: Array.from(solveResult.archiveSnapshot.lastEvaluatedW),
                  champHistory: solveResult.archiveSnapshot.historicalChampionThetas.map((t, i) => ({
                    index: i,
                    length: t.length,
                  })),
                  archiveSnapshot: solveResult.archiveSnapshot,
                  selectionStates: Array.from(selectionStates),
                  selectionCount,
                },
              }
            : {}),
        };

        return { type: "result", requestId: reqId, operation: "train", payload: bundle };
      } finally {
        try {
          device.destroy?.();
        } catch {
          /* liberação best-effort */
        }
      }
    }

    if (request.type === "simulate") {
      if (request.serializedGridController) {
        const ctrl = deserializeGridEpiController(request.serializedGridController);
        const summary = runGridEpiSimulation(ctrl, request.config, request.initialStates);
        return { type: "result", requestId: reqId, operation: "simulate", payload: summary };
      }
      validateEpiConfig({ ...request.config, selectorMode: request.selectorMode });
      if (isBellmanSelectorMode(request.selectorMode)) {
        if (!request.serializedBellmanArchive) {
          throw new RangeError(
            `O seletor "${request.selectorMode}" exige um controlador treinado em modo Bellman projetado (fitted_bellman). Críticos de regressão por rollout não podem ser usados no gating Bellman.`,
          );
        }
        const bellmanArchive = deserializeBellmanArchive(request.serializedBellmanArchive);
        const summary = runBellmanModeSimulation(
          bellmanArchive,
          request.config,
          request.selectorMode,
          request.initialStates,
        );
        return { type: "result", requestId: reqId, operation: "simulate", payload: summary };
      }
      const archive = deserializeArchive(request.serializedArchive as Record<string, unknown>);
      const criticsW = Float32Array.from(request.criticsW);
      const summary = runSingleModeSimulation(
        archive,
        criticsW,
        request.config,
        request.selectorMode,
        request.initialStates,
        request.recordDetailedTrace === true,
      );
      return { type: "result", requestId: reqId, operation: "simulate", payload: summary };
    }

    if (request.type === "compare_selectors") {
      const archive = deserializeArchive(request.serializedArchive as Record<string, unknown>);
      const bellmanArchive = request.serializedBellmanArchive
        ? deserializeBellmanArchive(request.serializedBellmanArchive)
        : null;
      const criticsW = Float32Array.from(request.criticsW);
      const modesToRun = request.modes.filter((m) => EPI_WORKBENCH_ALLOWED_SELECTORS.includes(m));
      if (modesToRun.length === 0) {
        throw new RangeError("Nenhum seletor permitido foi selecionado para comparação.");
      }
      const t0 = performance.now();
      const summaries = new Map<EpiWorkbenchSelectorMode, EpiSimulationSummary>();
      for (const mode of modesToRun) {
        if (isBellmanSelectorMode(mode)) {
          if (!bellmanArchive) {
            throw new RangeError(
              `O seletor "${mode}" exige arquivo Bellman (fitted_bellman).`,
            );
          }
          summaries.set(mode, runBellmanModeSimulation(bellmanArchive, request.config, mode, request.initialStates));
        } else {
          summaries.set(mode, runSingleModeSimulation(archive, criticsW, request.config, mode, request.initialStates, false));
        }
      }
      const champSummary =
        summaries.get("champ") ??
        runSingleModeSimulation(archive, criticsW, request.config, "champ", request.initialStates, false);
      const entries: EpiSelectorComparisonEntry[] = modesToRun.map((mode) => {
        const s = summaries.get(mode)!;
        // Ganho calculado somente sobre o conjunto comparável de partidas em que ambos chegaram
        let pairedChampSum = 0;
        let pairedModeSum = 0;
        let pairedCount = 0;
        for (let i = 0; i < s.runs.length; i++) {
          const cRun = champSummary.runs[i];
          const mRun = s.runs[i];
          if (cRun?.arrived && mRun?.arrived && cRun.cost !== null && mRun.cost !== null) {
            pairedChampSum += cRun.cost;
            pairedModeSum += mRun.cost;
            pairedCount += 1;
          }
        }
        const deltaVsChampionPct =
          pairedCount > 0 && pairedChampSum > 0
            ? ((pairedModeSum - pairedChampSum) / pairedChampSum) * 100
            : null;
        return {
          mode,
          arrivedCount: s.arrivedCount,
          stayStrictCount: s.stayStrictCount,
          violationCount: s.violationCount,
          meanCostArrived: s.meanCostArrived,
          meanStepsArrived: s.meanStepsArrived,
          totalSwitches: s.totalSwitches,
          totalInitialChanges: s.totalInitialChanges,
          elapsedMs: s.elapsedMs,
          deltaVsChampionPct,
          costByOrigin: s.runs.map((r) => r.cost),
          statusByOrigin: s.runs.map((r) => r.status),
        };
      });
      const result: EpiSelectorComparisonResult = {
        totalOrigins: request.initialStates.length,
        initialStates: request.initialStates.map((row) => Array.from(row)),
        entries,
        elapsedMs: performance.now() - t0,
      };
      return { type: "result", requestId: reqId, operation: "compare_selectors", payload: result };
    }

    if (request.type === "export_scientific") {
      const archive = deserializeArchive(request.serializedArchive as Record<string, unknown>);
      const criticsW = Float32Array.from(request.criticsW);
      const testCount = request.initialStates.length;
      const stateDim = archive.spec.d;
      const flatTest = new Float64Array(testCount * stateDim);
      for (let i = 0; i < testCount; i++) {
        for (let k = 0; k < stateDim; k++) {
          flatTest[i * stateDim + k] = request.initialStates[i][k];
        }
      }
      const problemSlug = String(archive.spec.id || archive.problemId || "epi_user").replace(/[^a-zA-Z0-9_-]+/g, "_");
      if (request.format === "v1_json") {
        const payload = buildScientificExport({
          archive,
          criticsW,
          testStates: flatTest,
          testCount,
          modes: ["champ", "fixed", "memory", "switch_opt", "switch_screen"],
          metadata: {
            source: "controllab_workbench_preview",
            device: request.device,
            trainingSummary: request.trainingSummary,
            ...(request.provenance ?? {}),
          },
        });
        const bytes = new TextEncoder().encode(JSON.stringify(payload, null, 2));
        const sha256 = await computeSha256Hex(bytes);
        const result: EpiExportResult = {
          format: "v1_json",
          filename: `${problemSlug}_epi_scientific_v1.json`,
          mediaType: "application/json",
          bytes,
          sha256,
        };
        return { type: "result", requestId: reqId, operation: "export_scientific", payload: result };
      }

      const researchExport = buildDetailedResearchExport({
        archive,
        criticsW,
        testStates: flatTest,
        testCount,
        modes: ["champ", "fixed", "memory", "switch_opt", "switch_screen"],
        detailOriginIndices: Array.from({ length: Math.min(testCount, 16) }, (_, i) => i),
        permanenceMode: request.config.permanenceMode,
        staySteps: request.config.staySteps,
        stayLevel: request.config.stayLevel,
        stayCostInclusion: request.config.stayCostInclusion,
        hyperparameters: { ...request.config },
        provenance: {
          source: "controllab_workbench_preview",
          kernelVersion: request.trainingSummary.kernelVersion,
          hardware: request.device.adapterSummary ?? null,
          deviceClassification: request.device.classification,
          campaignId: "workbench-preview-epi26",
          ...(request.provenance ?? {}),
        },
      });
      const zip = await buildResearchExportZip(researchExport);
      const result: EpiExportResult = {
        format: "v2_zip",
        filename: `${problemSlug}_epi_research_v2.zip`,
        mediaType: "application/zip",
        bytes: zip.zipBytes,
        sha256: zip.zipSha256,
      };
      return { type: "result", requestId: reqId, operation: "export_scientific", payload: result };
    }

    return {
      type: "error",
      requestId: reqId,
      code: "VALIDATION_ERROR",
      message: "Operação EPI desconhecida.",
    };
  } catch (error) {
    const classified = classifyError(error);
    return {
      type: "error",
      requestId: reqId,
      code: classified.code,
      message: classified.message,
      detail: classified.detail,
    };
  } finally {
    deps.signal?.removeEventListener("abort", onExternalAbort);
    activeControllers.delete(reqId);
  }
}

// Registra listener somente dentro de um Dedicated Web Worker real.
const isDedicatedWorkerGlobal =
  typeof self !== "undefined" &&
  (Object.prototype.toString.call(globalThis) === "[object DedicatedWorkerGlobalScope]" ||
    globalThis.constructor?.name === "DedicatedWorkerGlobalScope");

if (isDedicatedWorkerGlobal) {
  self.addEventListener("message", (event: MessageEvent<EpiWorkerRequest>) => {
    const req = event.data;
    if (!req || typeof req !== "object" || typeof req.requestId !== "string") return;
    void handleEpiWorkerRequest(req, {
      isDedicatedWorker: true,
      emitProgress: (progressMsg: EpiProgressNotification) => {
        self.postMessage(progressMsg satisfies EpiWorkerOutboundMessage);
      },
    }).then((response) => {
      if (
        response.type === "result" &&
        response.operation === "export_scientific" &&
        response.payload.bytes instanceof Uint8Array
      ) {
        self.postMessage(response satisfies EpiWorkerOutboundMessage, [response.payload.bytes.buffer]);
      } else {
        self.postMessage(response satisfies EpiWorkerOutboundMessage);
      }
    });
  });
}
