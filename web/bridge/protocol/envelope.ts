/** Tipos de envelope RPC v1.0 e tipos compartilhados entre famílias. */
import type { RealTensor } from "./tensors.ts";


export const RPC_API_VERSION = "1.0" as const;

export type RpcApiVersion = typeof RPC_API_VERSION;

export const RESULT_STATUSES = [
  "success",
  "warning",
  "inconclusive",
  "failure",
] as const;

export type ResultStatus = (typeof RESULT_STATUSES)[number];

export const ERROR_CATEGORIES = [
  "VALIDATION_ERROR",
  "DIMENSION_MISMATCH",
  "UNSUPPORTED_MODEL",
  "HYPOTHESIS_VIOLATED",
  "NUMERICAL_INCONCLUSIVE",
  "SOLVER_UNAVAILABLE",
  "RESOURCE_LIMIT",
  "CANCELLED",
  "WORKER_RESTARTED",
  "SCHEMA_UNSUPPORTED",
  "IMPORT_UNTRUSTED_CODE",
  "INTERNAL_ERROR",
] as const;

export type ErrorCategory = (typeof ERROR_CATEGORIES)[number];

export const ENGINE_LIFECYCLE_STATES = [
  "uninitialized",
  "loading",
  "ready",
  "error",
  "recovering",
] as const;

export type EngineLifecycleState = (typeof ENGINE_LIFECYCLE_STATES)[number];

export const OPERATION_NAME_RE = /^[a-z][a-z0-9_]*(\.[a-z][a-z0-9_]*)+$/;

export const RESULT_STATUS_SET = new Set<string>(RESULT_STATUSES);

export const ERROR_CATEGORY_SET = new Set<string>(ERROR_CATEGORIES);

export interface WarningItem {
  code: string;
  message: string;
  details?: Record<string, unknown>;
  [key: string]: unknown;
}

export type WarningEntry = string | WarningItem;

export interface TypedError {
  code: ErrorCategory;
  message: string;
  parameters?: Record<string, unknown>;
  next_step?: string;
  details?: Record<string, unknown>;
}

export interface Provenance {
  algorithm: string;
  lib_versions: Record<string, string>;
  seed?: number | null;
  tolerances?: Record<string, unknown>;
  model_revision?: number | null;
  timestamp?: string;
  [key: string]: unknown;
}

export interface TimeoutPolicy {
  hard_timeout_ms: number;
  soft_timeout_ms?: number;
  cancel_on_supersede?: boolean;
  [key: string]: unknown;
}

export interface RpcRequest {
  api_version: RpcApiVersion;
  request_id: string;
  project_id: string;
  project_revision: number;
  operation: string;
  payload: Record<string, unknown>;
  options: Record<string, unknown>;
  timeout_policy: TimeoutPolicy;
}

export interface RpcResponse {
  api_version: RpcApiVersion;
  request_id: string;
  project_id: string;
  project_revision: number;
  status: ResultStatus;
  result: Record<string, unknown> | null;
  assumptions: Record<string, unknown>;
  diagnostics: Record<string, unknown>;
  provenance: Provenance;
  warnings: WarningEntry[];
  error: TypedError | null;
}

export interface ObjectRef {
  id: string;
  revision: number;
}

export type MatrixInput = number[][] | RealTensor;

export type VectorInput = number[] | RealTensor;

export type FeedbackSign = "negative" | "positive";

export interface TypedRpcResponse<
  TResult extends Record<string, unknown> = Record<string, unknown>,
  TDiagnostics extends Record<string, unknown> = Record<string, unknown>,
> extends RpcResponse {
  result: TResult | null;
  diagnostics: TDiagnostics;
}

export type MaturityLevel =
  | "stable"
  | "beta"
  | "experimental"
  | "unavailable_wasm";

export interface CapabilityDescriptor {
  api_version: RpcApiVersion;
  engine_kind: "mock" | "pyodide";
  runtime_id: string;
  operations: string[];
  backends: Record<string, unknown>;
  supports_transferables: boolean;
  supports_cooperative_cancel: boolean;
  offline_ready: boolean;
  max_memory_bytes: number;
  maturity: Record<string, MaturityLevel>;
  lib_versions: Record<string, string>;
}

export interface ExecutionMetrics {
  T_download: number | null;
  T_init_pyodide: number | null;
  T_import_packages: number | null;
  T_first_call: number | null;
  T_warm_call: number | null;
  T_bridge_transfer: number | null;
  call_count: number;
  cold_completed: boolean;
  last_request_id: string | null;
  warm_calls_count: number;
  warm_call_avg_ms: number | null;
}

export interface SolverProgress {
  iter: number;
  max_iters: number;
  gap: number;
  primal_res: number;
  dual_res: number;
  min_eig: number;
  alpha: number;
  elapsed_ms: number;
}

export interface SolverProgressEvent {
  request_id: string;
  progress: SolverProgress;
}
