/** Passive wire types for the stationary Python/Pyodide control bench. */
import { isPlainObject } from "./json.ts";
import type { RpcResponse, TypedRpcResponse } from "./envelope.ts";

export const OPTIMAL_CONTROL_OPERATIONS = {
  prepare: "optimal_control.prepare",
  solve: "optimal_control.solve",
  rollout: "optimal_control.rollout",
  valueView: "optimal_control.value_view",
} as const;

export const MESHLESS_OPERATIONS = {
  prepare: "optimal_control.meshless_prepare",
  train: "optimal_control.meshless_train",
  diagnose: "optimal_control.meshless_diagnose",
  valueView: "optimal_control.meshless_value_view",
  rollout: "optimal_control.meshless_rollout",
} as const;
export const MESHLESS_WEBGPU_OPERATIONS = {
  prepare: "optimal_control.meshless_webgpu_prepare",
  train: "optimal_control.meshless_webgpu_train",
} as const;
export const MESHLESS_TRAINING_LIMITS = {
  legacyMaxActions: 4,
  directMaxActions: 8,
  directBlockSizes: [1, 5],
} as const;

export const MESHLESS_ACTOR_LOSS_LIMITS = {
  maxEpochs: 256,
  maxHorizon: 64,
  terms: ["r", "b", "c", "d", "e"],
} as const;

export interface MeshlessActorLossStageDto {
  epochs?: number;
  weights?: Partial<Record<typeof MESHLESS_ACTOR_LOSS_LIMITS.terms[number], number>>;
}

export interface MeshlessActorLossDto {
  pretrain?: MeshlessActorLossStageDto;
  refinement?: MeshlessActorLossStageDto;
  horizon?: number;
  sigma?: number;
}

export interface MeshlessCriticRefitDto {
  critic_config_hash: string;
  critic_weights_hash: string;
  critic: unknown;
}

export type MeshlessTrainingPhaseDto = "critic" | "actor";

/** The second stage consumes the snapshot from a successful first stage. */
export type MeshlessStagedTrainingPayloadDto<Problem = Record<string, unknown>> =
  | { problem: Problem; phase: "critic"; weights?: never }
  | { problem: Problem; phase: "actor"; weights: MeshlessCriticRefitDto };

export interface MeshlessTrainingMethodDto {
  training_method?: "gpi" | "direct_gpi" | "harmonic_vi";
  actor_loss?: MeshlessActorLossDto;
}

/** Return the first malformed transport field. F1 owns semantic combinations. */
export function invalidMeshlessActorLossField(value: unknown): string | undefined {
  if (!isPlainObject(value)) return "actor_loss";
  const { maxEpochs, maxHorizon, terms } = MESHLESS_ACTOR_LOSS_LIMITS;
  if (Object.keys(value).some(key => !["pretrain", "refinement", "horizon", "sigma"].includes(key))) {
    return "actor_loss";
  }
  if (Object.hasOwn(value, "horizon") && (!natural(value.horizon) || value.horizon < 1 || value.horizon > maxHorizon)) {
    return "actor_loss.horizon";
  }
  if (Object.hasOwn(value, "sigma") && (!nonnegative(value.sigma) || value.sigma === 0)) {
    return "actor_loss.sigma";
  }
  for (const stageName of ["pretrain", "refinement"] as const) {
    if (!Object.hasOwn(value, stageName)) continue;
    const stage = value[stageName];
    const field = `actor_loss.${stageName}`;
    if (!isPlainObject(stage) || Object.keys(stage).some(key => key !== "epochs" && key !== "weights")) return field;
    if (Object.hasOwn(stage, "epochs") && (!natural(stage.epochs) || stage.epochs > maxEpochs)) return `${field}.epochs`;
    if (!Object.hasOwn(stage, "weights")) continue;
    if (!isPlainObject(stage.weights)) return `${field}.weights`;
    for (const [term, weight] of Object.entries(stage.weights)) {
      if (!terms.some(allowed => allowed === term) || !nonnegative(weight)) return `${field}.weights.${term}`;
    }
  }
  return undefined;
}

export const MESHLESS_BATTERY_ACTION_LIMITS = {
  maxJointActions: 81,
  defaultActionPoints: 3,
  actionPoints: [3, 5],
} as const;

export interface MeshlessBatteryActionSelectionDto {
  action_selection?: "actor" | "enumeration";
  action_points?: typeof MESHLESS_BATTERY_ACTION_LIMITS.actionPoints[number];
}

export const MESHLESS_ARCHITECTURE_LIMITS = {
  maxHiddenLayers: 3,
  maxHiddenWidth: 128,
  defaultHiddenLayers: [32, 32],
} as const;

/** Optional only for older projects; Python owns the legacy-default expansion. */
export interface MeshlessNetworkArchitectureDto {
  actor_hidden_layers?: number[];
  critic_hidden_layers?: number[];
}

export function isMeshlessHiddenLayers(value: unknown): value is number[] {
  if (!Array.isArray(value) || value.length < 1 || value.length > MESHLESS_ARCHITECTURE_LIMITS.maxHiddenLayers) {
    return false;
  }
  // Index explicitly so a sparse array cannot evade validation.
  for (let i = 0; i < value.length; ++i) {
    const width: unknown = value[i];
    if (typeof width !== "number" || !Number.isInteger(width) || width < 1 ||
        width > MESHLESS_ARCHITECTURE_LIMITS.maxHiddenWidth) return false;
  }
  return true;
}
type MeshlessOperation = typeof MESHLESS_OPERATIONS[keyof typeof MESHLESS_OPERATIONS] |
  typeof MESHLESS_WEBGPU_OPERATIONS[keyof typeof MESHLESS_WEBGPU_OPERATIONS];
export type MeshlessProgress = { kind: "meshless_train" | "meshless_diagnose"; completed: number; total: number };
export interface MeshlessProgressEvent { request_id: string; progress: MeshlessProgress; }
export function isMeshlessOperation(operation: string): operation is MeshlessOperation {
  return operation === MESHLESS_OPERATIONS.prepare || operation === MESHLESS_OPERATIONS.train ||
    operation === MESHLESS_OPERATIONS.diagnose || operation === MESHLESS_OPERATIONS.valueView ||
    operation === MESHLESS_OPERATIONS.rollout || operation === MESHLESS_WEBGPU_OPERATIONS.prepare || operation === MESHLESS_WEBGPU_OPERATIONS.train;
}
export function parseMeshlessProgress(value: unknown, operation: string): MeshlessProgress | undefined {
  if (!isPlainObject(value)) return undefined;
  const {kind, completed, total} = value;
  if ((kind === "meshless_train" && (operation === MESHLESS_OPERATIONS.train || operation === MESHLESS_WEBGPU_OPERATIONS.train) ||
    kind === "meshless_diagnose" && (operation === MESHLESS_OPERATIONS.diagnose || operation === MESHLESS_OPERATIONS.train)) &&
    natural(completed) && natural(total) && total > 0 && completed <= total) {
    return {kind, completed, total};
  }
  return undefined;
}

export type OptimalControlOperation = typeof OPTIMAL_CONTROL_OPERATIONS[keyof typeof OPTIMAL_CONTROL_OPERATIONS] | MeshlessOperation;

export function isOptimalControlOperation(operation: string): operation is OptimalControlOperation {
  return operation === OPTIMAL_CONTROL_OPERATIONS.prepare || operation === OPTIMAL_CONTROL_OPERATIONS.solve ||
    operation === OPTIMAL_CONTROL_OPERATIONS.rollout || operation === OPTIMAL_CONTROL_OPERATIONS.valueView ||
    isMeshlessOperation(operation);
}

export interface OptimalControlVariableDto { name: string; lower: number; upper: number; unit?: string; }
export interface OptimalControlBoxTargetDto { lower: number[]; upper: number[]; }
export interface OptimalControlPointLqrTargetDto {
  kind: "point_lqr";
  point: number[];
  constant_references?: string[];
  terminal_value?: "zero" | "quadratic";
  use_local_lqr?: boolean;
}
/** Numerically verified terminal-region evidence as supplied by the Python engine. */
export interface OptimalControlPointLqrEvidenceDto {
  x: number[];
  u: number[];
  active: number[];
  a: number[][];
  b: number[][];
  p: number[][];
  k: number[][];
  rho: number;
  dynamics_residual: number;
  map_residual: number;
  riccati_residual: number;
  spectral_radius: number;
  verification: Readonly<Record<string, unknown>>;
}
export type OptimalControlTargetDto = OptimalControlBoxTargetDto | OptimalControlPointLqrTargetDto;

export interface OptimalControlProblemDto<Target extends OptimalControlTargetDto = OptimalControlBoxTargetDto> {
  version?: "1.0";
  states: OptimalControlVariableDto[];
  actions: OptimalControlVariableDto[];
  dynamics: string[];
  target: Target;
  cost?: string | null | { constant: number; state_weights: number[]; action_matrix: number[][] };
  dt: number;
  grid: { kind?: "uniform" | "adaptive"; points: number[]; action_points: number[]; profile?: "desktop" | "mobile" };
  options?: { tolerance?: number; adaptive_tolerance?: number; max_policy_iterations?: number; max_value_iterations?: number; max_refinements?: number | null };
  model_revision?: number;
}
export type OptimalEngineSelectionDto = "python" | "rust_wasm" | "auto";

export interface OptimalStageProvenanceDto {
  stage: string;
  capability: string;
  contract_version: string;
  engine_abi_version: string;
  task_id: string;
  engine_requested: OptimalEngineSelectionDto;
  engine_effective: "python" | "rust_wasm" | "hybrid";
  wasm_available: boolean;
  executed_in_rust: boolean;
  mixed_path: boolean;
  operation_counts: Record<string, number>;
  fallback_reason: string | null;
}

export interface OptimalEngineProvenanceDto {
  contract_version: string;
  engine_abi_version: string;
  task_id: string;
  engine_requested: OptimalEngineSelectionDto;
  engine_effective: "python" | "rust_wasm" | "hybrid";
  wasm_available: boolean;
  execution_verified: boolean;
  executed_in_rust: boolean;
  mixed_path: boolean;
  fallback_reason: string | null;
  operation_counts: Record<string, number>;
  stages: Record<string, OptimalStageProvenanceDto>;
}

export interface OptimalControlProblemPayload<Target extends OptimalControlTargetDto = OptimalControlBoxTargetDto> {
  problem: OptimalControlProblemDto<Target>;
  engine?: OptimalEngineSelectionDto;
}
export interface OptimalControlObservationDto { initial_state: number[]; horizon: number; step?: number; }
export interface OptimalControlRolloutPayload<Target extends OptimalControlTargetDto = OptimalControlBoxTargetDto> extends OptimalControlProblemPayload<Target>, OptimalControlObservationDto { solution_token: string; }

/** Observation RPCs consume the trained policy; they do not select a training engine. */
export type OptimalValueViewModeDto = "section" | "projection";
export interface OptimalValueViewSettingsDto {
  axes: [number, number];
  mode: OptimalValueViewModeDto;
  fixed_state: number[];
}
export interface OptimalControlValueViewPayload<Target extends OptimalControlTargetDto = OptimalControlBoxTargetDto>
  extends OptimalValueViewSettingsDto {
  problem: OptimalControlProblemDto<Target>;
  solution_token: string;
}
export interface MeshlessValueViewPayload<Problem = Record<string, unknown>, Weights = unknown>
  extends OptimalValueViewSettingsDto {
  problem: Problem;
  weights: Weights;
}
export interface MeshlessRolloutPayload<Problem = Record<string, unknown>, Weights = unknown> {
  problem: Problem;
  weights: Weights;
  initial_state: number[];
}
export interface OptimalValueViewResult extends Record<string, unknown> {
  plot: NonNullable<OptimalControlSolveResult["plot"]>;
  axes: [number, number];
  mode: OptimalValueViewModeDto;
  approximate: boolean;
  hidden_samples: number;
}
export interface MeshlessRolloutResult extends Record<string, unknown> {
  trajectory: Record<string, unknown> & { reason: string };
  weights_hash: string;
}
export type OptimalValueViewResponse = TypedRpcResponse<OptimalValueViewResult>;
export type MeshlessRolloutResponse = TypedRpcResponse<MeshlessRolloutResult>;

export function isOptimalPostTrainingOperation(operation: string): boolean {
  return operation === OPTIMAL_CONTROL_OPERATIONS.valueView || operation === MESHLESS_OPERATIONS.valueView ||
    operation === MESHLESS_OPERATIONS.rollout;
}

export interface OptimalControlSnapshotResult {
  status: "converged" | "partial";
  stop_reason: string;
  nodes: number; actions: number; iterations: number; residual: number;
}
export interface OptimalControlRecordDto<Target extends OptimalControlTargetDto = OptimalControlBoxTargetDto> {
  version: "1.0";
  problem: OptimalControlProblemDto<Target>;
  requires_recalculation: true;
  target_lqr?: OptimalControlPointLqrEvidenceDto | null;
  result?: OptimalControlSnapshotResult;
  observation?: OptimalControlObservationDto;
  engine_selection?: OptimalEngineSelectionDto;
  engine_provenance?: OptimalEngineProvenanceDto;
}
export interface OptimalControlFileFields {
  optimal_control?: OptimalControlRecordDto;
  optimal_control_config_only?: boolean;
}

export interface OptimalControlPolicyProgress {
  iteration: number; value_iterations: number; fixed_residual: number; value_span: number;
  bellman_residual: number; mean_value: number; saturated_fraction: number; changed_actions: number;
  elapsed_seconds: number; level: number;
}
const ADAPTIVE_COPY_KEYS = ["advance_input_bytes", "advance_output_bytes", "howard_input_bytes",
  "howard_output_bytes", "howard_warm_starts"] as const;
const ADAPTIVE_OPERATION_KEYS = ["rust_advance_calls", "rust_howard_solves", "python_transport_tables",
  "python_stencil_transport_tables", "python_howard_solves"] as const;

export interface OptimalControlAdaptiveProgress {
  level: number; nodes: number; cells: number; sampled_defect: number | null;
  mean_value: number; elapsed_seconds: number;
  wasm_copies?: Partial<Record<typeof ADAPTIVE_COPY_KEYS[number], number>>;
  operation_counts?: Partial<Record<typeof ADAPTIVE_OPERATION_KEYS[number], number>>;
}
export type OptimalControlProgress = ({ kind: "policy" } & OptimalControlPolicyProgress) |
  ({ kind: "adaptive" } & OptimalControlAdaptiveProgress);
export interface OptimalControlProgressEvent { request_id: string; progress: OptimalControlProgress; }

export interface OptimalControlPrepareResult<Target extends OptimalControlTargetDto = OptimalControlBoxTargetDto> extends Record<string, unknown> {
  problem: OptimalControlProblemDto<Target>; config_hash: string;
  budget: { nodes: number; actions: number; pairs: number; stencil_width: number; estimated_bytes: number };
  cost_assurance: "time_minimum" | "structured_positive_convex" | "user_declared_not_certified";
  dynamics_is_affine_in_actions: boolean;
  target_lqr?: OptimalControlPointLqrEvidenceDto | null;
}
export type OptimalControlPolicyStatus = "converged" | "value_iteration_limit" | "policy_iteration_limit" | "policy_cycle";
export type OptimalControlAdaptiveStatus = "indicator_tolerance" | "refinement_limit" | "resource_limit" | "mesh_resolution" | "policy_partial" | "numerical_inconclusive";
export interface OptimalControlSolveResult<Target extends OptimalControlTargetDto = OptimalControlBoxTargetDto> extends Record<string, unknown>, OptimalControlSnapshotResult {
  problem: OptimalControlProblemDto<Target>; config_hash: string; solution_token: string | null;
  policy_status: OptimalControlPolicyStatus; adaptive_status: OptimalControlAdaptiveStatus | null;
  history: OptimalControlPolicyProgress[]; history_total: number; history_decimated: boolean;
  adaptive_history: OptimalControlAdaptiveProgress[];
  adaptive_history_total?: number;
  adaptive_history_decimated?: true;
  adaptive_resource_reason?: string;
  adaptive_resource_usage?: Record<string, number>;
  plot: {
    x: number[]; y: number[]; values: number[][];
    mesh: { nodes: number[][]; triangles: number[][]; values?: number[] } | null;
    interpolation?: "mesh_linear" | "sampled";
  } | null;
  workspace_snapshot: OptimalControlRecordDto<Target>;
  target_lqr?: OptimalControlPointLqrEvidenceDto | null;
  engine_provenance?: OptimalEngineProvenanceDto;
}
export interface OptimalControlRolloutResult extends Record<string, unknown> {
  times: number[]; states: number[][]; actions: number[][]; action_indices: number[];
  accumulated_cost: number; initial_value: number | null; stop_reason: string;
  method: string; step: number; hold_period: number; warnings: string[]; detail: string | null;
  target_lqr?: OptimalControlPointLqrEvidenceDto | null;
}
export type OptimalControlPrepareResponse<Target extends OptimalControlTargetDto = OptimalControlBoxTargetDto> =
  TypedRpcResponse<OptimalControlPrepareResult<Target>>;
export type OptimalControlSolveResponse<Target extends OptimalControlTargetDto = OptimalControlBoxTargetDto> =
  TypedRpcResponse<OptimalControlSolveResult<Target>>;
export type OptimalControlRolloutResponse = TypedRpcResponse<OptimalControlRolloutResult>;

const natural = (value: unknown): value is number => Number.isSafeInteger(value) && (value as number) >= 0;
const nonnegative = (value: unknown): value is number =>
  typeof value === "number" && Number.isFinite(value) && value >= 0;
const harmonic = (value: unknown): value is number => nonnegative(value) && value <= 1;
export const isOptimalControlToken = (value: unknown): value is string =>
  typeof value === "string" && /^[a-f0-9]{48}$/.test(value);

/** Reconstruct the fixed scalar shape; never forward arbitrary Python callback keys. */
export function parseOptimalControlProgress(value: unknown): OptimalControlProgress | undefined {
  if (!isPlainObject(value)) return undefined;
  const { kind, level, mean_value, elapsed_seconds } = value;
  if (!natural(level) || !harmonic(mean_value) || !nonnegative(elapsed_seconds)) return undefined;
  if (kind === "policy") {
    const { iteration, value_iterations, fixed_residual, value_span, bellman_residual, saturated_fraction, changed_actions } = value;
    if (!natural(iteration) || iteration < 1 || iteration > 1000 || !natural(value_iterations) ||
        value_iterations > 100_000 || !harmonic(fixed_residual) || !harmonic(value_span) || !harmonic(bellman_residual) ||
        !harmonic(saturated_fraction) || !natural(changed_actions) || changed_actions > 100_000) return undefined;
    return { kind, level, mean_value, elapsed_seconds, iteration, value_iterations, fixed_residual,
      value_span, bellman_residual, saturated_fraction, changed_actions };
  }
  if (kind === "adaptive") {
    const { nodes, cells, sampled_defect } = value;
    if (!natural(nodes) || nodes < 1 || nodes > 100_000 || !natural(cells) || cells < 1 ||
        cells > 200_000 || !(sampled_defect === null || harmonic(sampled_defect))) return undefined;
    const copy = <T extends string>(row: unknown, keys: readonly T[]): Partial<Record<T, number>> | undefined => {
      if (!isPlainObject(row)) return undefined;
      const out: Partial<Record<T, number>> = {};
      for (const key of keys) {
        const count = row[key];
        if (natural(count)) out[key] = count;
      }
      return out;
    };
    const wasm_copies = copy(value.wasm_copies, ADAPTIVE_COPY_KEYS);
    const operation_counts = copy(value.operation_counts, ADAPTIVE_OPERATION_KEYS);
    return { kind, level, mean_value, elapsed_seconds, nodes, cells, sampled_defect,
      ...(wasm_copies ? { wasm_copies } : {}),
      ...(operation_counts ? { operation_counts } : {}) };
  }
  return undefined;
}

export function optimalControlToken(response: RpcResponse): string | null {
  const result = response.result;
  return result?.policy_status === "converged" && isOptimalControlToken(result.solution_token) &&
    response.status !== "failure" ? result.solution_token : null;
}
