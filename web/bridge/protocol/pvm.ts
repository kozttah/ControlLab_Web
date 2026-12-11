/** Contratos de interoperabilidade PVM. */
import type {
  ObjectRef,
  RpcResponse,
} from "./envelope.ts";

export const PVM_RUNTIME_PROFILES = ["official", "legacy_numeric", "ts_pdc"] as const;

export type PvmRuntimeProfile = (typeof PVM_RUNTIME_PROFILES)[number];

export const TS_PDC_TRACKING_MODES = ["regulation", "feedforward", "integral"] as const;

export type TsPdcTrackingMode = (typeof TS_PDC_TRACKING_MODES)[number];

export const PVM_TIME_DOMAINS = ["continuous", "discrete"] as const;

export type PvmTimeDomain = (typeof PVM_TIME_DOMAINS)[number];

export type TsPdcRepresentationKind =
  | "sector_nonlinearity"
  | "tpmt_interpolated"
  | "tpmt"
  | "femt_simplicial"
  | (string & {});

export interface PvmReferenceSignalSpec {
  type?: "constant" | "step" | "zero" | string;
  value: number | number[];
  step_time?: number;
  names?: string[];
}

export interface PvmSimulationSettingsOverride {
  duration?: number | string;
  dt?: number | string;
  solver?: string;
  adaptive?: boolean;
  atol?: number | string;
  rtol?: number | string;
  ftol?: number | string;
  dt_min?: number | string;
  dt_max?: number | string;
  ghostTraces?: number;
  plotResults?: boolean;
}

export interface TsPdcExportScenario extends PvmSimulationSettingsOverride {
  initial_state?: number[];
  x0?: number[];
  sign_convention?: "negative" | "positive";
  simulationSettings?: PvmSimulationSettingsOverride;
  created_at?: string;
  modified_at?: string;
  tracking_mode?: TsPdcTrackingMode;
  reference?: number[] | number | PvmReferenceSignalSpec;
  reference_step_time?: number;
  feedforward_gain?: number[][];
  N_bar?: number[][];
  integral_gains?: number[][] | number[][][];
  integral_gain?: number[][] | number[][][];
  integral_initial_state?: number[];
}

export interface ExportPvmBasePayload {
  plant?: Record<string, unknown>;
  plant_ref?: ObjectRef;
  controller?: Record<string, unknown> | null;
  controller_ref?: ObjectRef;
  scenario?: Record<string, unknown>;
  name?: string;
  target_spec_version?: string;
  runtime_profile?: PvmRuntimeProfile;
}

export interface ExportTsPdcPvmPayload {
  runtime_profile: "ts_pdc";
  plant?: Record<string, unknown>;
  plant_ref?: ObjectRef;
  controller?: Record<string, unknown>;
  controller_ref?: ObjectRef;
  scenario: TsPdcExportScenario;
  name?: string;
  target_spec_version?: string;
}

export type ExportPvmPayload = ExportTsPdcPvmPayload | ExportPvmBasePayload;

export interface ExportPvmFileResult extends Record<string, unknown> {
  bytes_base64: string;
  size_bytes: number;
  sha256: string;
  media_type: string;
}

export interface ExportPvmDiagnostics extends Record<string, unknown> {
  external_pathview_verified?: boolean;
  validation_gate?: string;
  validation_scope?: string;
  block_registry_version?: string;
  runtime_profile?: PvmRuntimeProfile | string;
  adapter_profile?: string;
  interconnection_kind?: string;
  representation_kind?: TsPdcRepresentationKind;
  time_domain?: PvmTimeDomain;
  dt?: number | null;
  tracking_mode?: TsPdcTrackingMode;
  feedback_sign?: "negative" | "positive" | string;
  code_preview?: string;
  pathview_target_version?: string;
  pathsim_target_version?: string;
  code_executed?: boolean;
}

export interface ExportPvmRpcResponse extends RpcResponse {
  result: ExportPvmFileResult | null;
  diagnostics: ExportPvmDiagnostics;
}

export interface ImportPvmPayload {
  bytes_base64: string;
}

export interface ImportPvmResult extends Record<string, unknown> {
  pvm?: Record<string, unknown>;
  metadata?: Record<string, unknown>;
  graph?: Record<string, unknown>;
  code_executed: false;
  has_code_context?: boolean;
  sha256?: string;
}

export interface ExtractLtiFromPvmPayload {
  pvm?: Record<string, unknown> | string;
  bytes_base64?: string;
}

export interface ExtractLtiFromPvmResult extends Record<string, unknown> {
  model: Record<string, unknown>;
  model_ref: ObjectRef;
  code_executed: false;
  n_states: number;
  n_inputs: number;
  n_outputs: number;
  dt: number | null;
  source_name: string;
}
