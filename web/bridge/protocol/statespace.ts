/** Contratos de projeto e análise no espaço de estados. */
import type {
  FeedbackSign,
  MatrixInput,
  ObjectRef,
  VectorInput,
} from "./envelope.ts";
import type {
  ComplexVectorPair,
  RealTensor,
} from "./tensors.ts";

export type PolesInput =
  | ComplexVectorPair
  | number[]
  | Array<{ real: number; imag?: number }>;

export interface DesignPolePlacementPayload {
  plant?: Record<string, unknown>;
  plant_ref?: ObjectRef;
  model?: Record<string, unknown>;
  model_ref?: ObjectRef;
  A?: MatrixInput;
  B?: MatrixInput;
  dt?: number | null;
  poles: PolesInput;
  feedback_sign?: FeedbackSign;
  reference_map?: MatrixInput | string | null;
  method?: "YT" | "KNV0" | (string & {});
  tol?: number;
}

export interface DesignPolePlacementResult extends Record<string, unknown> {
  K?: RealTensor | number[][];
  controller?: Record<string, unknown>;
  closed_loop?: Record<string, unknown>;
  closed_loop_poles?: ComplexVectorPair;
  feedback_sign?: FeedbackSign;
}

export interface DesignLqiPayload {
  plant?: Record<string, unknown>;
  plant_ref?: ObjectRef;
  model?: Record<string, unknown>;
  model_ref?: ObjectRef;
  Q: MatrixInput;
  R: MatrixInput;
  Q_i?: MatrixInput | null;
  output_indices?: number[] | null;
  x0?: VectorInput | null;
  xi0?: VectorInput | null;
  feedback_sign?: FeedbackSign;
  integral_dt_scaled?: boolean;
  tol?: number;
}

export interface DesignLqiResult extends Record<string, unknown> {
  K?: RealTensor | number[][];
  K_x?: RealTensor | number[][];
  K_i?: RealTensor | number[][];
  P?: RealTensor | number[][];
  closed_loop_poles?: ComplexVectorPair;
  controller?: Record<string, unknown>;
  augmented_plant?: Record<string, unknown>;
}

export interface DesignKalmanPayload {
  plant?: Record<string, unknown>;
  plant_ref?: ObjectRef;
  model?: Record<string, unknown>;
  model_ref?: ObjectRef;
  A?: MatrixInput;
  C?: MatrixInput;
  dt?: number | null;
  Qn: MatrixInput;
  Rn: MatrixInput;
  G?: MatrixInput | null;
  tol?: number;
}

export interface DesignKalmanResult extends Record<string, unknown> {
  L?: RealTensor | number[][];
  P?: RealTensor | number[][];
  observer_poles?: ComplexVectorPair;
  observer?: Record<string, unknown>;
}

export interface DiscretizeZohPayload {
  plant?: Record<string, unknown>;
  plant_ref?: ObjectRef;
  model?: Record<string, unknown>;
  model_ref?: ObjectRef;
  dt: number;
  tol?: number;
}

export interface DiscretizeZohResult extends Record<string, unknown> {
  discrete_plant?: Record<string, unknown>;
  model?: Record<string, unknown>;
  Ad?: RealTensor | number[][];
  Bd?: RealTensor | number[][];
  dt?: number;
}

export interface CheckPbhPayload {
  plant?: Record<string, unknown>;
  plant_ref?: ObjectRef;
  model?: Record<string, unknown>;
  model_ref?: ObjectRef;
  A?: MatrixInput;
  B?: MatrixInput;
  C?: MatrixInput;
  dt?: number | null;
  tol?: number;
  stab_tol?: number;
}

export interface CheckPbhResult extends Record<string, unknown> {
  controllable?: boolean;
  stabilizable?: boolean;
  observable?: boolean;
  detectable?: boolean;
  modes?: Array<Record<string, unknown>>;
  open_loop_poles?: ComplexVectorPair;
}

export interface ComputeGramiansPayload {
  plant?: Record<string, unknown>;
  plant_ref?: ObjectRef;
  model?: Record<string, unknown>;
  model_ref?: ObjectRef;
  A?: MatrixInput;
  B?: MatrixInput;
  C?: MatrixInput;
  dt?: number | null;
  kind?: "controllability" | "observability" | "both";
  tol?: number;
}

export interface ComputeGramiansResult extends Record<string, unknown> {
  Wc?: RealTensor | number[][] | null;
  Wo?: RealTensor | number[][] | null;
  hankel_singular_values?: RealTensor | number[] | null;
}

export interface SolveCarePayload {
  plant?: Record<string, unknown>;
  plant_ref?: ObjectRef;
  model?: Record<string, unknown>;
  model_ref?: ObjectRef;
  A?: MatrixInput;
  B?: MatrixInput;
  dt?: number | null;
  Q: MatrixInput;
  R: MatrixInput;
  x0?: VectorInput | null;
  check_hypotheses?: boolean;
  tol?: number;
}

export type SolveDarePayload = SolveCarePayload;

export interface SolveRiccatiResult extends Record<string, unknown> {
  P?: RealTensor | number[][];
  K?: RealTensor | number[][];
  closed_loop_poles?: ComplexVectorPair;
  optimal_cost?: number | null;
  rCARE?: number;
  rDARE?: number;
  symmetry_error?: number;
}

export interface SolveLyapunovPayload {
  plant?: Record<string, unknown>;
  plant_ref?: ObjectRef;
  model?: Record<string, unknown>;
  model_ref?: ObjectRef;
  A?: MatrixInput;
  dt?: number | null;
  Q: MatrixInput;
  domain?: "continuous" | "discrete" | null;
  require_symmetric?: boolean;
  tol?: number;
}

export interface SolveLyapunovResult extends Record<string, unknown> {
  X?: RealTensor | number[][];
  P?: RealTensor | number[][];
  residual_rel?: number;
  symmetry_error?: number;
}

export interface SolveSylvesterPayload {
  A: MatrixInput;
  B: MatrixInput;
  Q: MatrixInput;
  add_q?: boolean;
  tol?: number;
}

export interface SolveSylvesterResult extends Record<string, unknown> {
  X?: RealTensor | number[][];
  residual_rel?: number;
}
