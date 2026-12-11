/** Contratos de identificação e avaliação fuzzy e de observador TS. */
import type {
  FeedbackSign,
  MatrixInput,
  ObjectRef,
  VectorInput,
} from "./envelope.ts";

export interface FuzzySystemRef {
  id: string;
  revision: number;
}

export interface FuzzyFitAnfisPayload {
  X: number[][];
  y: number[] | number[][];
  n_mfs?: number | number[];
  mf_type?: string | string[];
  input_names?: string[];
  output_name?: string;
  output_names?: string[];
  max_epochs?: number;
  learning_rate?: number;
  validation_split?: number;
  X_val?: number[][];
  y_val?: number[] | number[][];
  early_stopping_patience?: number;
  seed?: number;
  rcond?: number;
}

export interface FuzzyEvaluateSurfacePayload {
  system?: Record<string, unknown>;
  system_ref?: FuzzySystemRef;
  input_axes?: string[];
  fixed_inputs?: Record<string, number>;
  output_name?: string;
  n_points?: number;
  grid_resolution?: number;
}

export type TsUnmeasuredObserverMethod =
  | "dmvt_nonlinearity"
  | "gradient_factorization"
  | "user_defined";

export interface DeriveTsUnmeasuredObserverSpecPayload {
  ts_model?: Record<string, unknown>;
  ts_model_ref?: ObjectRef;
  plant?: Record<string, unknown>;
  plant_ref?: ObjectRef;
  model?: Record<string, unknown>;
  model_ref?: ObjectRef;
  method?: TsUnmeasuredObserverMethod;
  delta_A_vertices?: number[][][];
  delta_C_vertices?: number[][][];
  measured_indices?: number[];
  max_sector_vertices?: number;
  n_sample_points?: number;
  [key: string]: unknown;
}

export interface DeriveTsUnmeasuredObserverSpecResult extends Record<string, unknown> {
  method: TsUnmeasuredObserverMethod;
  measured_A_vertices: number[][][];
  measured_C_vertices: number[][][];
  measured_B_vertices: number[][][] | null;
  Am_vertices: number[][][];
  Cm_vertices: number[][][];
  delta_A_vertices: number[][][];
  delta_C_vertices: number[][][];
  n_states: number;
  n_outputs: number;
  n_plant_rules: number;
  n_measured_rules: number;
  n_perturbations: number;
  measured_indices: number[];
  unmeasured_indices: number[];
  measured_premises: string[];
  unmeasured_premises: string[];
  references: string[];
  ts_model_ref: ObjectRef;
  code_executed: boolean;
  [key: string]: unknown;
}

export interface TsUnmeasuredObserverLmiPayload {
  ts_model?: Record<string, unknown>;
  ts_model_ref?: ObjectRef;
  plant?: Record<string, unknown>;
  plant_ref?: ObjectRef;
  model?: Record<string, unknown>;
  model_ref?: ObjectRef;
  A_vertices?: MatrixInput[];
  C_vertices?: MatrixInput[];
  B_vertices?: MatrixInput[];
  jacobian_min?: MatrixInput;
  jacobian_max?: MatrixInput;
  output_jacobian_min?: MatrixInput;
  output_jacobian_max?: MatrixInput;
  delta_A_vertices?: MatrixInput[];
  delta_C_vertices?: MatrixInput[];
  lipschitz_bound?: number;
  gamma?: number;
  alpha?: number;
  decay_rate?: number;
  eps_lmi?: number;
  eps_p?: number;
  method?: TsUnmeasuredObserverMethod;
  measured_indices?: number[];
  observer_id?: string;
  max_sector_vertices?: number;
  n_sample_points?: number;
  solve?: boolean;
  backend?: string;
  solver_options?: Record<string, unknown>;
  tolerances?: Record<string, unknown>;
}

export interface TsUnmeasuredObserverLmiResult extends Record<string, unknown> {
  solved: boolean;
  problem: Record<string, unknown>;
  solution?: Record<string, unknown>;
  verification?: Record<string, unknown>;
  certificate_status?: string;
  audit_feasibility?: string;
  P?: number[][];
  L_i?: number[][][];
  observer_gains_L?: number[][][];
  P_min_eigenvalue?: number;
  n_rules: number;
  n_measured_rules?: number;
  n_states: number;
  n_outputs: number;
  alpha: number;
  method: TsUnmeasuredObserverMethod | (string & {});
  observer_controller?: Record<string, unknown>;
  observer_controller_ref?: ObjectRef;
  measured_A_vertices?: number[][][];
  measured_C_vertices?: number[][][];
  delta_A_vertices?: number[][][];
  delta_C_vertices?: number[][][];
  measured_premises?: string[];
  unmeasured_premises?: string[];
}

export interface SimulateTsUnmeasuredObserverPayload {
  ts_model?: Record<string, unknown>;
  ts_model_ref?: ObjectRef;
  plant?: Record<string, unknown>;
  plant_ref?: ObjectRef;
  model?: Record<string, unknown>;
  model_ref?: ObjectRef;
  A_vertices?: MatrixInput[];
  C_vertices?: MatrixInput[];
  B_vertices?: MatrixInput[];
  jacobian_min?: MatrixInput;
  jacobian_max?: MatrixInput;
  output_jacobian_min?: MatrixInput;
  output_jacobian_max?: MatrixInput;
  delta_A_vertices?: MatrixInput[];
  delta_C_vertices?: MatrixInput[];
  method?: TsUnmeasuredObserverMethod;
  measured_indices?: number[];
  observer_gains?: MatrixInput[];
  observer_gains_L?: MatrixInput[];
  L_i?: MatrixInput[];
  x0: VectorInput;
  x_hat0: VectorInput;
  t_span?: [number, number];
  t_eval?: VectorInput;
  dt?: number;
  convergence_tol?: number;
  premise_weights?: VectorInput;
  controller_gains?: MatrixInput[];
  K_i?: MatrixInput[];
  feedback_sign?: FeedbackSign;
  u?: number | VectorInput | MatrixInput;
}

export interface SimulateTsUnmeasuredObserverResult extends Record<string, unknown> {
  t: number[];
  x: number[][];
  x_hat: number[][];
  e: number[][];
  error: number[][];
  error_norm: number[];
  y: number[][];
  u: number[][];
  max_final_error: number;
  initial_error_norm: number;
  max_error_norm: number;
  converged: boolean;
  n_steps: number;
}
