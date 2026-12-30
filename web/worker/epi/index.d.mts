/**
 * Declarações TypeScript estritas para o motor compartilhado EPI WebGPU (`web/worker/epi/index.mjs`).
 */

export type EpiBasisType = "elm" | "ts";
export type EpiAcceptanceMetric = "both" | "physical" | "harmonic";
export type EpiWorkbenchSelectorMode =
  | "champ"
  | "fixed"
  | "memory"
  | "switch"
  | "switch_opt"
  | "switch_screen"
  | "bellman_switch"
  | "regional_bellman_switch"
  | "value_switch";
export type EpiPermanenceMode = "arrival_only" | "arrival_with_stay";
export type EpiStayLevel = "strict" | "tolerated";
export type EpiStayCostInclusion = "admissibility_only" | "include_in_objective";

export interface EpiVariableSpec {
  readonly name: string;
  readonly lower: number;
  readonly upper: number;
  readonly unit?: string;
}

export interface EpiQuadraticCostSpec {
  readonly constant: number;
  readonly state_weights?: readonly number[];
  readonly q?: readonly (readonly number[])[];
  readonly action_matrix?: readonly (readonly number[])[];
  readonly r?: readonly (readonly number[])[];
  readonly state_reference?: readonly number[];
  readonly action_reference?: readonly number[];
}

export interface EpiUserProblemInput {
  readonly id?: string;
  readonly label?: string;
  readonly states: readonly EpiVariableSpec[];
  readonly actions: readonly EpiVariableSpec[];
  readonly dynamics: readonly string[];
  readonly target: {
    readonly lower: readonly number[];
    readonly upper: readonly number[];
  };
  readonly cost?: string | EpiQuadraticCostSpec | null;
  readonly dt: number;
  readonly horizonSteps: number;
  readonly substeps?: number;
  readonly cMax?: number;
  readonly staySteps?: number;
  readonly stayTol?: number;
  readonly costGuaranteedNonNegative?: boolean;
}

export interface EpiCompiledUserSpec {
  readonly contractVersion: string;
  readonly id: string;
  readonly label: string;
  readonly d: number;
  readonly m: number;
  readonly dt: number;
  readonly horizonSteps: number;
  readonly substeps: number;
  readonly cMax: number;
  readonly staySteps: number;
  readonly stayTol: number;
  readonly stateNames: readonly string[];
  readonly actionNames: readonly string[];
  readonly stateLower: Float64Array;
  readonly stateUpper: Float64Array;
  readonly actionLower: Float64Array;
  readonly actionUpper: Float64Array;
  readonly targetLower: Float64Array;
  readonly targetUpper: Float64Array;
  readonly costExpr: string;
  readonly costKind: string;
  readonly costGuaranteedNonNegative?: boolean;
  readonly dynamics: readonly string[];
  readonly compiled: {
    readonly wgslFunctions: string;
    readonly exprCount: number;
  };
  readonly [key: string]: unknown;
}

export interface EpiAdapterSummary {
  readonly vendor: string;
  readonly architecture: string;
  readonly device: string;
  readonly description: string;
}

export interface EpiCapabilityProbe {
  readonly available: boolean;
  readonly reason: string | null;
  readonly isSoftwareAdapter: boolean | null;
  readonly isUnidentifiedAdapter?: boolean;
  readonly fallbackAdapter: boolean | null;
  readonly fallbackRequired: boolean;
  readonly adapterSummary: EpiAdapterSummary | null;
}

export interface EpiGenerationProgress {
  readonly stage: string;
  readonly generation: number;
  readonly totalGenerations: number;
  readonly elapsedMs: number;
  readonly accepted: boolean;
  readonly acceptMode?: string;
  readonly incArrivals: number;
  readonly validationPoints: number;
  readonly incMeanPhysical: number;
  readonly incMeanHarmonic: number;
  readonly acceptedGenerations: number;
}

export interface EpiHistoryEntry {
  readonly gen: number;
  readonly bestMeanV: number;
  readonly champMeanV: number;
  readonly champMeanPhys: number;
  readonly champArrival: number;
  readonly accepted: boolean;
}

export interface EpiRawHistoryEntry {
  readonly generation?: number;
  readonly gen?: number;
  readonly accepted: boolean;
  readonly incMeanHarmonic: number;
  readonly incMeanPhysical: number;
  readonly incArrivals?: number;
  readonly [key: string]: unknown;
}

export interface EpiSolveResult {
  readonly problem: string;
  readonly dynamicSource: "user_ast_wgsl" | "builtin_chain";
  readonly userWgslCommonHash?: string | null;
  readonly basisType: EpiBasisType;
  readonly d: number;
  readonly m: number;
  readonly B: number;
  readonly collocationPoints: number;
  readonly validationPoints: number;
  readonly policies: number;
  readonly evalSweeps: number;
  readonly generations: number;
  readonly kernelVersion: string;
  readonly totalMs: number;
  readonly estimatedBytes: number;
  readonly acceptedGenerations: number;
  readonly rejectedGenerations: number;
  readonly finalIncumbentAudit: {
    readonly meanHarmonic: number;
    readonly meanPhysical: number;
    readonly arrivals: number;
    readonly [key: string]: unknown;
  };
  readonly history: readonly EpiRawHistoryEntry[];
  readonly basis: Record<string, unknown>;
  readonly initialTheta: Float32Array;
  readonly finalTheta: Float32Array;
  readonly archiveSnapshot?: {
    readonly lastEvaluatedTheta: Float32Array;
    readonly lastEvaluatedW: Float32Array;
    readonly historicalChampionThetas: readonly Float32Array[];
    readonly [key: string]: unknown;
  };
  readonly [key: string]: unknown;
}

export interface EpiFrozenArchive {
  readonly schema: string;
  readonly problemId?: string;
  readonly specHash: string;
  readonly basisHash: string;
  readonly d?: number;
  readonly m?: number;
  readonly B?: number;
  readonly actorCount: number;
  readonly actorIds: readonly string[];
  readonly regionCount: number;
  readonly leader: Int32Array | readonly number[];
  readonly spec: EpiCompiledUserSpec;
  readonly basis: Record<string, unknown>;
  readonly diagnostics?: {
    readonly rejectedCandidates?: readonly Record<string, unknown>[];
    readonly [key: string]: unknown;
  };
  readonly [key: string]: unknown;
}

export interface EpiSerializedArchive {
  readonly schema: string;
  readonly problemId?: string;
  readonly specHash: string;
  readonly basisHash: string;
  readonly actorCount: number;
  readonly actorIds: readonly string[];
  readonly regionCount: number;
  readonly leader: readonly number[];
  readonly diagnostics?: Record<string, unknown>;
  readonly [key: string]: unknown;
}

export interface EpiTraceStep {
  readonly step: number;
  readonly region: number;
  readonly actor: string;
  readonly queries: number;
  readonly gap: number | null;
  readonly remainingAfter?: number;
  readonly x: readonly number[];
  readonly u: readonly number[];
  readonly g: number;
  readonly next: readonly number[];
  readonly [key: string]: unknown;
}

export interface EpiEpisodeResult {
  readonly mode: string;
  readonly status: string;
  readonly reason: string | null;
  readonly cost: number | null;
  readonly arrivalCost: number | null;
  readonly stayCost: number | null;
  readonly harmonicCost: number;
  readonly steps: number;
  readonly queries: number;
  readonly criticCalls?: number;
  readonly stayStrict: boolean | null;
  readonly stayTolerated: boolean | null;
  readonly outcomeClass: string;
  readonly asymptoticInvarianceCertified?: boolean;
  readonly initialChanged: boolean;
  readonly switches: number;
  readonly confirmationsTriggered?: number;
  readonly confirmationsAccepted?: number;
  readonly confirmationsRejected?: number;
  readonly controlTotalVariation?: number;
  readonly periodsIntegrated?: number;
  readonly periodsSavedByReuse?: number;
  readonly dynamicsEvaluations?: number;
  readonly continuationsReused?: number;
  readonly earlyPrunes?: number;
  readonly policySequence: readonly string[];
  readonly trace?: readonly EpiTraceStep[];
  readonly stepLatenciesMs?: readonly number[];
  readonly [key: string]: unknown;
}

export const USER_PROBLEM_CONTRACT_VERSION: string;
export const MESHFREE_KERNEL_VERSION: string;
export const MESHFREE_USER_AST_KERNEL_VERSION: string;
export const ARCHIVE_SCHEMA: string;
export const SCIENTIFIC_EXPORT_SCHEMA: string;
export const SCIENTIFIC_RESEARCH_EXPORT_SCHEMA: string;
export const SELECTOR_MODES: readonly string[];
export const ALL_EXACT_SELECTOR_MODES: readonly string[];
export const RECOMMENDED_WORKBENCH_SELECTORS: readonly string[];
export const CRITIC_MODES: readonly string[];
export const PRECISION_LABELS: Readonly<Record<string, string>>;

export function compileUserSystemToWGSL(input: {
  readonly stateNames: readonly string[];
  readonly actionNames: readonly string[];
  readonly dynamics: readonly string[];
  readonly costExpr: string;
  readonly targetLower: readonly number[];
  readonly targetUpper: readonly number[];
  readonly stateLower: readonly number[];
  readonly stateUpper: readonly number[];
  readonly actionLower: readonly number[];
  readonly actionUpper: readonly number[];
}): { readonly wgslFunctions: string; readonly exprCount: number };

export function createUserProblemSpec(input: EpiUserProblemInput): EpiCompiledUserSpec;
export function isUserAstSpec(spec: unknown): boolean;
export function sampleUserStates(
  spec: EpiCompiledUserSpec,
  count: number,
  seed: number,
  bound?: number,
): { readonly physicalF64: Float64Array; readonly normalizedF32: Float32Array };
export function serializeUserProblemSpec(spec: EpiCompiledUserSpec): Record<string, unknown>;
export function deserializeUserProblemSpec(obj: Record<string, unknown>): EpiCompiledUserSpec;

export function estimateMeshfreeBytes(params: {
  readonly d: number;
  readonly m: number;
  readonly N: number;
  readonly B: number;
  readonly P: number;
  readonly Nval: number;
}): number;

export function solveMeshfreeEPI(
  device: unknown,
  opts: {
    readonly problem?: string | null;
    readonly userProblem?: EpiCompiledUserSpec | EpiUserProblemInput | null;
    readonly basisType?: EpiBasisType;
    readonly hiddenUnits?: number;
    readonly collocationPoints?: number;
    readonly validationPoints?: number;
    readonly policies?: number;
    readonly evalSweeps?: number;
    readonly generations?: number;
    readonly ridge?: number;
    readonly rate?: number;
    readonly sigma?: number;
    readonly nSwitchParents?: number;
    readonly acceptanceMetric?: EpiAcceptanceMetric;
    readonly budgetBytes?: number;
    readonly seed?: number;
    readonly captureArchiveSnapshot?: boolean;
    readonly signal?: AbortSignal | null;
    readonly onProgress?: (progress: EpiGenerationProgress) => void;
  },
): Promise<EpiSolveResult>;

export function canEstablishNonNegativeStageCost(spec: EpiCompiledUserSpec): boolean;
export function computeSpecHash(spec: EpiCompiledUserSpec): string;
export function computeBasisHash(basis: Record<string, unknown>): string;
export function computeActorThetaHash(theta: Float32Array): string;

export function buildFrozenArchive(opts: {
  readonly spec: EpiCompiledUserSpec;
  readonly basis: Record<string, unknown>;
  readonly finalTheta: Float32Array;
  readonly archiveSnapshot: Record<string, unknown>;
  readonly selectionStates: Float64Array | Float32Array;
  readonly selectionCount: number;
  readonly maxRegions?: number;
  readonly minOccupancy?: number;
  readonly maxSpecialists?: number;
  readonly substeps?: number;
  readonly precision?: string;
  readonly captureRejectedWeights?: boolean;
}): EpiFrozenArchive;

export function serializeArchive(archive: EpiFrozenArchive): EpiSerializedArchive;
export function deserializeArchive(jsonObj: Record<string, unknown>): EpiFrozenArchive;

export function simulateClosedLoopEpisode(
  archive: EpiFrozenArchive,
  x0: Float64Array | Float32Array | readonly number[],
  mode?: string,
  opts?: Record<string, unknown>,
): EpiEpisodeResult;

export function evaluateArchiveModes(
  archive: EpiFrozenArchive,
  testStates: Float64Array | Float32Array,
  count: number,
  opts?: Record<string, unknown>,
): Record<string, unknown>;

export function fitArchiveCriticsFP32(
  archive: EpiFrozenArchive,
  collocationStates: Float64Array | Float32Array,
  collocationCount: number,
  opts?: Record<string, unknown>,
): {
  readonly wPacked: Float32Array;
  readonly criticFitMs: number;
  readonly [key: string]: unknown;
};

export function simulateCriticEpisode(
  archive: EpiFrozenArchive,
  wPacked: Float32Array,
  x0: Float64Array | Float32Array | readonly number[],
  mode?: string,
  opts?: Record<string, unknown>,
): EpiEpisodeResult;

export function evaluateCriticModes(
  archive: EpiFrozenArchive,
  wPacked: Float32Array,
  testStates: Float32Array,
  count: number,
  exactEval?: Record<string, unknown> | null,
  opts?: Record<string, unknown>,
): Record<string, unknown>;

export function summarizeModeEpisodes(
  episodes: readonly EpiEpisodeResult[],
  opts?: Record<string, unknown>,
): Record<string, unknown>;

export function describeExecutionPrecision(info?: Record<string, unknown>): Record<string, unknown>;

export function buildScientificExport(opts: Record<string, unknown>): Record<string, unknown>;
export function importScientificExport(jsonObj: Record<string, unknown>): Record<string, unknown>;
export function buildDetailedResearchExport(opts: Record<string, unknown>): Record<string, unknown>;
export function importDetailedResearchExport(jsonObj: Record<string, unknown>): Record<string, unknown>;
export function buildResearchExportZip(
  researchExport: Record<string, unknown>,
  opts?: { readonly extraFiles?: Record<string, string | Uint8Array> },
): Promise<{
  readonly zipBytes: Uint8Array;
  readonly zipSha256: string;
  readonly manifest: Record<string, unknown>;
  readonly memberCount: number;
}>;
export function parseResearchExportZip(
  zipBytes: Uint8Array,
): Promise<{
  readonly manifest: Record<string, unknown>;
  readonly researchExport: Record<string, unknown>;
  readonly imported: Record<string, unknown>;
  readonly files: Record<string, Uint8Array>;
}>;

export function isSoftwareAdapterInfo(
  adapterInfo: Partial<EpiAdapterSummary> | null | undefined,
  isFallbackFlag?: boolean | null,
): boolean;

export function probeEpiPreviewCapability(opts?: {
  readonly gpu?: unknown;
  readonly signal?: AbortSignal | null;
  readonly requirePhysicalGpu?: boolean;
}): Promise<EpiCapabilityProbe>;

export type EpiEvaluationMode = "fitted_bellman" | "rollout_regression";
export type EpiBellmanGatingMode =
  | "champion"
  | "value_switch"
  | "bellman_switch"
  | "regional_bellman_switch";
export type EpiBellmanEnvelopeScope = "global" | "regional";

export const BELLMAN_EPI_KERNEL_VERSION: string;
export const EVALUATION_MODES: readonly EpiEvaluationMode[];
export const BELLMAN_ARCHIVE_SCHEMA: string;
export const BELLMAN_GATING_MODES: readonly EpiBellmanGatingMode[];
export const ENVELOPE_SCOPES: readonly EpiBellmanEnvelopeScope[];
export const BELLMAN_SCIENTIFIC_EXPORT_SCHEMA: string;

export function harmonicBellmanOp(g: number, v: number): number;
export function createDoubleIntegratorUserSpec(opts?: Record<string, unknown>): EpiCompiledUserSpec;
export function evalCriticFromPhi(
  w: Float32Array | Float64Array,
  wOffset: number,
  phi: Float32Array | Float64Array,
  B: number,
  precision?: string,
): number;
export function buildFixedPolicyTransitionCache(
  spec: Record<string, unknown>,
  basis: Record<string, unknown>,
  popTheta: Float32Array,
  X: Float64Array,
  N: number,
  opts?: Record<string, unknown>,
): Record<string, unknown>;
export function runFittedPolicyEvaluation(
  spec: Record<string, unknown>,
  basis: Record<string, unknown>,
  popTheta: Float32Array,
  X: Float64Array,
  N: number,
  opts?: Record<string, unknown>,
): Record<string, unknown>;
export function evaluateBellmanDiagnosticsOnStates(
  spec: Record<string, unknown>,
  basis: Record<string, unknown>,
  popTheta: Float32Array,
  popW: Float32Array | Float64Array,
  states: Float64Array,
  count: number,
  opts?: Record<string, unknown>,
): Record<string, unknown>;
export function buildGreedyBellmanPolicy(
  spec: Record<string, unknown>,
  basis: Record<string, unknown>,
  popTheta: Float32Array,
  popW: Float32Array | Float64Array,
  subsetIndices: readonly number[],
  X: Float64Array,
  N: number,
  Mproj: Float64Array,
  opts?: Record<string, unknown>,
): Record<string, unknown>;
export function solveBellmanEPI(
  device: unknown,
  opts: Record<string, unknown>,
): Promise<Record<string, unknown>>;
export function buildBellmanFrozenArchive(opts: Record<string, unknown>): Record<string, unknown>;
export function selectBellmanMoeAction(
  archive: Record<string, unknown>,
  x: Float64Array | readonly number[],
  mode?: EpiBellmanGatingMode,
  state?: Record<string, unknown> | null,
  opts?: Record<string, unknown>,
): Record<string, unknown>;
export function simulateBellmanMoeEpisode(
  archive: Record<string, unknown>,
  x0: Float64Array | readonly number[],
  mode?: EpiBellmanGatingMode,
  opts?: Record<string, unknown>,
): Record<string, unknown>;
export function serializeBellmanArchive(archive: Record<string, unknown>): Record<string, unknown>;
export function deserializeBellmanArchive(jsonObj: Record<string, unknown>): Record<string, unknown>;
export function adaptBellmanArchiveForRolloutReference(
  archive: Record<string, unknown>,
): EpiFrozenArchive;
export function auditBellmanMoeAgainstRollouts(
  archive: Record<string, unknown>,
  testStates: Float64Array,
  testCount: number,
  opts?: Record<string, unknown>,
): Record<string, unknown>;
export function buildBellmanScientificExport(opts: Record<string, unknown>): Record<string, unknown>;
export function importBellmanScientificExport(
  payload: Record<string, unknown>,
): Record<string, unknown>;

export type EpiGridKind = "uniform" | "adaptive";
export const GRID_EPI_KERNEL_VERSION: string;
export const GRID_EPI_CONTROLLER_SCHEMA: string;
export const GRID_EPI_MAX_DIM: number;
export const GRID_EPI_ADAPTIVE_MAX_DIM: number;
export const GRID_EPI_MAX_NODES: number;

export function buildUniformAxis(lo: number, hi: number, count: number): Float64Array;
export function computeStrides(axes: readonly Float64Array[]): {
  readonly strides: Int32Array;
  readonly totalNodes: number;
};
export function estimateGridEpiBytes(opts: {
  readonly totalNodes: number;
  readonly policies: number;
  readonly m: number;
  readonly d: number;
}): number;
export function interpScalarGridND(
  axes: readonly Float64Array[],
  strides: Int32Array,
  values: Float64Array,
  x: Float64Array | readonly number[],
  valueOffset?: number,
): number;
export function interpPolicyGridND(
  axes: readonly Float64Array[],
  strides: Int32Array,
  actions: Float32Array,
  spec: EpiCompiledUserSpec,
  x: Float64Array | readonly number[],
  policyOffset?: number,
): Float64Array;
export function prolongGridPopulation(
  oldAxes: readonly Float64Array[],
  newAxes: readonly Float64Array[],
  oldPop: Float32Array,
  policies: number,
  spec: EpiCompiledUserSpec,
): Float32Array;
export function refineAdaptiveAxesND(
  axes: readonly Float64Array[],
  strides: Int32Array,
  eliteValues: Float64Array,
  nodeResiduals: Float64Array,
  opts?: Record<string, unknown>,
): Record<string, unknown>;
export function solveGridEPI(opts: Record<string, unknown>): Promise<Record<string, unknown>>;
export function simulateGridEpiEpisode(
  controller: Record<string, unknown>,
  x0: Float64Array | readonly number[],
  opts?: Record<string, unknown>,
): Record<string, unknown>;
export function serializeGridEpiController(
  controller: Record<string, unknown>,
): Record<string, unknown>;
export function deserializeGridEpiController(
  jsonObj: Record<string, unknown>,
): Record<string, unknown>;


