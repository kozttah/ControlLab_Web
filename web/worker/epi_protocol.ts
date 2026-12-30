/**
 * Protocolo tipado do Worker dedicado EPI WebGPU (F7 — WP-EPI-26).
 *
 * Isolado do contrato RPC Pyodide/WASM (`web/bridge/protocol.ts`) e dos
 * kernels de aceleração WebGPU dos métodos tradicionais.
 */

import type {
  EpiAcceptanceMetric,
  EpiAdapterSummary,
  EpiBasisType,
  EpiHistoryEntry,
  EpiPermanenceMode,
  EpiSerializedArchive,
  EpiStayCostInclusion,
  EpiStayLevel,
  EpiUserProblemInput,
  EpiWorkbenchSelectorMode,
} from "./epi/index.mjs";

export const EPI_WORKER_PROTOCOL_VERSION = "epi-worker/1.0" as const;

export const EPI_WORKBENCH_ALLOWED_SELECTORS: readonly EpiWorkbenchSelectorMode[] = [
  "champ",
  "fixed",
  "memory",
  "switch_opt",
  "switch_screen",
  "bellman_switch",
  "regional_bellman_switch",
  "value_switch",
];

export type EpiWorkbenchEvaluationMode = "fitted_bellman" | "epi16_rollout_audit";

export interface EpiBellmanDiagnostics {
  readonly evaluationMode: EpiWorkbenchEvaluationMode;
  readonly criticTrainingSource: "fitted_bellman" | "rollout_regression";
  readonly parameterDeltaInf: number | null;
  readonly policyBellmanResidualRms: number | null;
  readonly popBellmanResidualRms: number | null;
  readonly trainingFullRollouts: number;
  readonly gatingFullRollouts: number;
}

export interface EpiGridTrainingConfig {
  readonly gridKind: "uniform" | "adaptive";
  readonly nodesPerAxis?: readonly number[];
  readonly adaptiveTolerance?: number;
  readonly maxRefinements?: number;
}

export interface EpiGridSummary {
  readonly gridKind: "uniform" | "adaptive";
  readonly totalNodes: number;
  readonly axisLengths: readonly number[];
  readonly refinementStages: readonly Record<string, unknown>[];
}

export interface EpiTrainingConfig {
  readonly evaluationMode?: EpiWorkbenchEvaluationMode;
  readonly gridConfig?: EpiGridTrainingConfig;
  readonly basisType: EpiBasisType;
  readonly policies: number;
  readonly generations: number;
  readonly basisUnits: number;
  readonly collocationPoints: number;
  readonly seed: number;
  readonly selectorMode: EpiWorkbenchSelectorMode;
  readonly evalSweeps: number;
  readonly ridge: number;
  readonly mutationRate: number;
  readonly mutationSigma: number;
  readonly switchParents: 2 | 3;
  readonly acceptanceMetric: EpiAcceptanceMetric;
  readonly maxSpecialists: number;
  readonly maxRegions: number;
  readonly tieTol: number;
  readonly maxMemoryMiB: number;
  readonly permanenceMode: EpiPermanenceMode;
  readonly staySteps: number;
  readonly stayLevel: EpiStayLevel;
  readonly stayCostInclusion: EpiStayCostInclusion;
  readonly criticConfirmTopK: number;
  readonly substeps: number;
}

export const DEFAULT_EPI_TRAINING_CONFIG: EpiTrainingConfig = {
  evaluationMode: "epi16_rollout_audit",
  basisType: "elm",
  policies: 16,
  generations: 8,
  basisUnits: 24,
  collocationPoints: 384,
  seed: 12345,
  selectorMode: "fixed",
  evalSweeps: 12,
  ridge: 1e-3,
  mutationRate: 0.2,
  mutationSigma: 0.25,
  switchParents: 2,
  acceptanceMetric: "both",
  maxSpecialists: 8,
  maxRegions: 8,
  tieTol: 1e-13,
  maxMemoryMiB: 64,
  permanenceMode: "arrival_only",
  staySteps: 6,
  stayLevel: "strict",
  stayCostInclusion: "admissibility_only",
  criticConfirmTopK: 2,
  substeps: 4,
};

export interface EpiDeviceDiagnostic {
  readonly available: boolean;
  readonly classification: "physical" | "software_emulated" | "unidentified" | "unavailable";
  readonly reason: string | null;
  readonly message: string;
  readonly isSoftwareAdapter: boolean | null;
  readonly fallbackAdapter: boolean | null;
  readonly adapterSummary: EpiAdapterSummary | null;
  readonly computeProbePassed: boolean;
}

export interface EpiPreparedEstimate {
  readonly valid: boolean;
  readonly problemSpecHash: string;
  readonly d: number;
  readonly m: number;
  readonly basisDim: number;
  readonly estimatedBytes: number;
  readonly maxMemoryBytes: number;
  readonly withinMemoryBudget: boolean;
  readonly nonNegativeStageCostVerified: boolean;
  readonly wgslExprCount: number;
  readonly costKind: string;
}

export interface EpiNormalizedRun {
  readonly originIndex: number;
  readonly initialState: readonly number[];
  readonly mode: EpiWorkbenchSelectorMode;
  readonly status: string;
  readonly reason: string | null;
  readonly outcomeClass: string;
  readonly arrived: boolean;
  readonly cost: number | null;
  readonly arrivalCost: number | null;
  readonly stayCost: number | null;
  readonly steps: number;
  readonly stayStrict: boolean | null;
  readonly stayTolerated: boolean | null;
  readonly asymptoticInvarianceCertified: boolean;
  readonly initialChanged: boolean;
  readonly switches: number;
  readonly controlTotalVariation: number;
  readonly periodsIntegrated: number;
  readonly periodsSavedByReuse: number;
  readonly continuationsReused: number;
  readonly earlyPrunes: number;
  readonly dynamicsEvaluations: number;
  readonly criticCalls: number;
  readonly confirmationsAccepted: number;
  readonly confirmationsRejected: number;
  readonly elapsedMs: number;
  readonly times: readonly number[];
  readonly states: readonly (readonly number[])[];
  readonly actions: readonly (readonly number[])[];
  readonly actorTimeline: readonly string[];
  readonly regionTimeline: readonly number[];
  readonly switchSteps: readonly number[];
  readonly violatedConstraints: readonly string[];
}

export interface EpiSimulationSummary {
  readonly mode: EpiWorkbenchSelectorMode;
  readonly totalOrigins: number;
  readonly arrivedCount: number;
  readonly stayStrictCount: number;
  readonly stayToleratedCount: number;
  readonly violationCount: number;
  readonly meanCostArrived: number | null;
  readonly meanArrivalCostArrived: number | null;
  readonly meanStepsArrived: number | null;
  readonly totalSwitches: number;
  readonly totalInitialChanges: number;
  readonly totalPeriodsIntegrated: number;
  readonly totalPeriodsSaved: number;
  readonly elapsedMs: number;
  readonly runs: readonly EpiNormalizedRun[];
}

export interface EpiSelectorComparisonEntry {
  readonly mode: EpiWorkbenchSelectorMode;
  readonly arrivedCount: number;
  readonly stayStrictCount: number;
  readonly violationCount: number;
  readonly meanCostArrived: number | null;
  readonly meanStepsArrived: number | null;
  readonly totalSwitches: number;
  readonly totalInitialChanges: number;
  readonly elapsedMs: number;
  readonly deltaVsChampionPct: number | null;
  readonly costByOrigin: readonly (number | null)[];
  readonly statusByOrigin: readonly string[];
}

export interface EpiSelectorComparisonResult {
  readonly totalOrigins: number;
  readonly initialStates: readonly (readonly number[])[];
  readonly entries: readonly EpiSelectorComparisonEntry[];
  readonly elapsedMs: number;
}

export interface EpiTrainingSummary {
  readonly kernelVersion: string;
  readonly basisType: EpiBasisType;
  readonly d: number;
  readonly m: number;
  readonly H: number;
  readonly B: number;
  readonly N: number;
  readonly P: number;
  readonly K: number;
  readonly G: number;
  readonly elapsedMs: number;
  readonly archiveBuildMs: number;
  readonly criticFitMs: number;
  readonly estimatedBytes: number;
  readonly acceptedGenerations: number;
  readonly champMeanV: number;
  readonly champMeanPhys: number;
  readonly champArrivalRate: number;
  readonly actorCount: number;
  readonly actorIds: readonly string[];
  readonly regionCount: number;
  readonly regionLeaders: readonly number[];
  readonly rejectedCandidateCount: number;
  readonly nonNegativeStageCostVerified: boolean;
  readonly history: readonly EpiHistoryEntry[];
  readonly bellmanDiagnostics?: EpiBellmanDiagnostics;
  readonly gridSummary?: EpiGridSummary;
}

export interface EpiTrainedBundle {
  readonly problemSpecHash: string;
  readonly serializedArchive: EpiSerializedArchive;
  readonly serializedBellmanArchive?: Record<string, unknown>;
  readonly serializedGridController?: Record<string, unknown>;
  readonly criticsW: readonly number[];
  readonly trainingSummary: EpiTrainingSummary;
  readonly simulation: EpiSimulationSummary;
  readonly device: EpiDeviceDiagnostic;
  readonly researchCapture?: {
    readonly finalTheta: readonly number[];
    readonly lastEvaluatedTheta: readonly number[];
    readonly lastEvaluatedW: readonly number[];
    readonly champHistory: readonly Record<string, unknown>[];
    readonly archiveSnapshot: Record<string, unknown> | null;
    readonly selectionStates: readonly number[];
    readonly selectionCount: number;
  };
}

export interface EpiProgressNotification {
  readonly type: "progress";
  readonly requestId: string;
  readonly stage: "compiling" | "training" | "archiving" | "critics" | "simulating";
  readonly generation: number;
  readonly totalGenerations: number;
  readonly elapsedMs: number;
  readonly accepted: boolean;
  readonly championPhysicalCost: number;
  readonly championHarmonicCost: number;
  readonly championArrivalRate: number;
  readonly message: string;
}

export type EpiWorkerRequest =
  | { readonly type: "probe"; readonly requestId: string }
  | {
      readonly type: "prepare";
      readonly requestId: string;
      readonly problem: EpiUserProblemInput;
      readonly config: EpiTrainingConfig;
    }
  | {
      readonly type: "train";
      readonly requestId: string;
      readonly problem: EpiUserProblemInput;
      readonly config: EpiTrainingConfig;
      readonly initialStates: readonly (readonly number[])[];
      readonly captureResearch?: boolean;
    }
  | {
      readonly type: "simulate";
      readonly requestId: string;
      readonly serializedArchive: EpiSerializedArchive;
      readonly serializedBellmanArchive?: Record<string, unknown>;
      readonly serializedGridController?: Record<string, unknown>;
      readonly criticsW: readonly number[];
      readonly config: EpiTrainingConfig;
      readonly selectorMode: EpiWorkbenchSelectorMode;
      readonly initialStates: readonly (readonly number[])[];
      readonly recordDetailedTrace?: boolean;
    }
  | {
      readonly type: "compare_selectors";
      readonly requestId: string;
      readonly serializedArchive: EpiSerializedArchive;
      readonly serializedBellmanArchive?: Record<string, unknown>;
      readonly criticsW: readonly number[];
      readonly config: EpiTrainingConfig;
      readonly modes: readonly EpiWorkbenchSelectorMode[];
      readonly initialStates: readonly (readonly number[])[];
    }
  | {
      readonly type: "export_scientific";
      readonly requestId: string;
      readonly format: "v1_json" | "v2_zip";
      readonly serializedArchive: EpiSerializedArchive;
      readonly criticsW: readonly number[];
      readonly config: EpiTrainingConfig;
      readonly initialStates: readonly (readonly number[])[];
      readonly trainingSummary: EpiTrainingSummary;
      readonly device: EpiDeviceDiagnostic;
      readonly provenance?: Record<string, unknown>;
    }
  | { readonly type: "cancel"; readonly requestId: string; readonly targetRequestId?: string };

export interface EpiExportResult {
  readonly format: "v1_json" | "v2_zip";
  readonly filename: string;
  readonly mediaType: string;
  readonly bytes: Uint8Array;
  readonly sha256: string;
}

export type EpiWorkerResponse =
  | {
      readonly type: "result";
      readonly requestId: string;
      readonly operation: "probe";
      readonly payload: EpiDeviceDiagnostic;
    }
  | {
      readonly type: "result";
      readonly requestId: string;
      readonly operation: "prepare";
      readonly payload: EpiPreparedEstimate;
    }
  | {
      readonly type: "result";
      readonly requestId: string;
      readonly operation: "train";
      readonly payload: EpiTrainedBundle;
    }
  | {
      readonly type: "result";
      readonly requestId: string;
      readonly operation: "simulate";
      readonly payload: EpiSimulationSummary;
    }
  | {
      readonly type: "result";
      readonly requestId: string;
      readonly operation: "compare_selectors";
      readonly payload: EpiSelectorComparisonResult;
    }
  | {
      readonly type: "result";
      readonly requestId: string;
      readonly operation: "export_scientific";
      readonly payload: EpiExportResult;
    }
  | {
      readonly type: "error";
      readonly requestId: string;
      readonly code:
        | "WEBGPU_UNAVAILABLE"
        | "DEVICE_LOST"
        | "MEMORY_LIMIT"
        | "CANCELLED"
        | "VALIDATION_ERROR"
        | "INTERNAL_ERROR";
      readonly message: string;
      readonly detail?: string;
    };

export type EpiWorkerOutboundMessage = EpiWorkerResponse | EpiProgressNotification;
