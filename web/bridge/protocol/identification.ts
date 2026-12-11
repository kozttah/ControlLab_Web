/** Contratos e diagnósticos das operações de identificação. */
import type {
  MatrixInput,
  ObjectRef,
  VectorInput,
} from "./envelope.ts";

export interface InformationCriteriaDiagnostics {
  aic: number | null;
  aicc: number | null;
  bic: number | null;
  mdl: number | null;
  fpe: number | null;
  rss: number | null;
  n_params: number;
  n_eff: number;
  n_parameters?: number;
  n_effective_samples?: number;
  noise_variance?: number | number[];
}

export interface PersistenceOfExcitationDiagnostics {
  is_persistently_exciting: boolean;
  order: number;
  numerical_rank: number;
  max_order_satisfied: number;
  condition_number: number;
  covariance_eigenvalues: number[];
  rank_rtol: number;
  n_inputs?: number;
  n_effective_samples?: number;
  expected_rank?: number;
  rank_raw?: number;
  rank_dynamic?: number;
  rank_deficient?: boolean;
  condition_raw?: number;
  condition_dynamic?: number;
  singular_values_raw?: number[];
  singular_values_dynamic?: number[];
  channel_std?: number[];
  is_constant_channel?: boolean[];
  short_series_fallback?: boolean;
}

export interface ResidualConfidenceDiagnostics {
  autocorr?: number[] | number[][];
  crosscorr?: number[] | number[][][];
  conf_95?: number | null;
  conf_99?: number | null;
  ljung_box_q: number | null;
  ljung_box_pvalue?: number | null;
  ljung_box_p_value?: number | null;
  ljung_box_df?: number;
  autocorr_exceeding_95_lags?: number[] | number[][];
  autocorr_exceeding_95_fraction: number | null;
  crosscorr_exceeding_95_lags?: number[] | number[][][];
  crosscorr_exceeding_95_fraction: number | null;
  whiteness_passed: boolean;
  independence_passed: boolean;
  n_effective_samples?: number;
  max_lag?: number;
  lags?: number[];
  cross_lags?: number[];
  confidence_bounds?: {
    bound_95: number;
    bound_99: number;
    [key: string]: number;
  };
  autocorrelation?: number[] | number[][];
  autocorrelation_per_output?: number[][];
  crosscorrelation_u_e?: number[] | number[][][];
  crosscorrelation_matrix?: number[][][];
  max_abs_autocorr_nonzero_lag?: number | null;
  max_abs_crosscorr?: number | null;
  whiteness_within_95_fraction?: number | null;
  whiteness_within_99_fraction?: number | null;
  uncorrelated_input_within_95_fraction?: number | null;
  uncorrelated_input_within_99_fraction?: number | null;
  bound_95?: number | null;
  bound_99?: number | null;
}

export interface IdentificationFitMetrics {
  evaluation_mode?: "one_step_prediction" | "free_simulation" | string;
  fit_percent: number | null;
  r2: number | null;
  rmse: number | null;
  nrmse: number | null;
  fit_per_channel?: Array<number | null>;
}

export interface IdentificationPartitionMetrics {
  partition?: "train" | "validation" | string;
  n_samples?: number;
  one_step_prediction: IdentificationFitMetrics;
  free_simulation: IdentificationFitMetrics;
}

export interface IdentificationReadinessChecks {
  stable: boolean;
  pe_satisfied: boolean;
  whiteness_passed: boolean;
  independence_passed: boolean;
  has_validation: boolean;
}

export interface IdentificationDiagnosticsSummary {
  family?: string;
  stable: boolean;
  pe_satisfied: boolean;
  whiteness_passed: boolean;
  independence_passed: boolean;
  has_validation: boolean;
  ready_for_publication: boolean;
  train?: IdentificationPartitionMetrics | null;
  validation?: IdentificationPartitionMetrics | null;
  train_metrics?: IdentificationPartitionMetrics | null;
  val_metrics?: IdentificationPartitionMetrics | null;
  information_criteria?: InformationCriteriaDiagnostics | null;
  persistence_of_excitation?: Partial<PersistenceOfExcitationDiagnostics> | null;
  residuals?: {
    train: ResidualConfidenceDiagnostics | null;
    validation: ResidualConfidenceDiagnostics | null;
  };
  stability?: {
    is_stable: boolean;
    spectral_radius: number | null;
  };
  readiness?: {
    ready_for_publication: boolean;
    checks: IdentificationReadinessChecks;
  };
}

export interface SelectModelOrderCandidates {
  na_range?: number[];
  nb_range?: number[];
  nf_range?: number[];
  nk_range?: number[];
  order_range?: number[];
}

export interface SelectModelOrderPayload {
  dataset?: Record<string, unknown>;
  dataset_ref?: ObjectRef;
  train_dataset?: Record<string, unknown>;
  train_dataset_ref?: ObjectRef;
  val_dataset?: Record<string, unknown>;
  val_dataset_ref?: ObjectRef;
  u?: VectorInput | MatrixInput;
  y?: VectorInput | MatrixInput;
  t?: VectorInput;
  dt?: number | null;
  train_ratio?: number;
  family?: "arx" | "oe" | "subspace" | (string & {});
  criterion?: "aic" | "aicc" | "bic" | "fpe" | "mdl" | "val_fit" | (string & {});
  subspace_method?: "moesp" | "n4sid" | (string & {});
  candidates?: number[] | SelectModelOrderCandidates;
  orders?: number[];
  na_range?: number[];
  nb_range?: number[];
  nf_range?: number[];
  nk_range?: number[];
  order_range?: number[];
  horizon?: number | null;
  allow_irregular_sampling?: boolean;
  seed?: number | null;
}

export interface SelectModelOrderResult extends Record<string, unknown> {
  family?: string;
  criterion?: string;
  best_order?: Record<string, unknown> | number | null;
  best_criterion_value?: number | null;
  best_identified_model?: Record<string, unknown> | null;
  best_parameters?: Record<string, unknown> | null;
  recommended?: Record<string, unknown> | null;
  best_candidate?: Record<string, unknown> | null;
  best_model?: Record<string, unknown> | null;
  candidates?: Array<Record<string, unknown>>;
  table?: Array<Record<string, unknown>>;
}

export interface PreprocessDatasetPayload {
  dataset?: Record<string, unknown>;
  dataset_ref?: ObjectRef;
  u?: VectorInput | MatrixInput;
  y?: VectorInput | MatrixInput;
  t?: VectorInput;
  dt?: number | null;
  detrend_mode?: "none" | "mean" | "linear" | (string & {});
  detrend?: "none" | "mean" | "linear" | (string & {});
  normalize?: boolean;
  standardize?: boolean;
  fit_stats?: Record<string, unknown> | null;
  stats?: Record<string, unknown> | null;
  preprocessing_info?: Record<string, unknown> | null;
  allow_irregular_sampling?: boolean;
}

export interface PreprocessDatasetResult extends Record<string, unknown> {
  dataset: Record<string, unknown>;
  dataset_ref?: ObjectRef;
  preprocessing_info: Record<string, unknown>;
  stats?: Record<string, unknown>;
  fit_stats?: Record<string, unknown>;
}

export interface SplitTrainValidationPayload {
  dataset?: Record<string, unknown>;
  dataset_ref?: ObjectRef;
  u?: VectorInput | MatrixInput;
  y?: VectorInput | MatrixInput;
  t?: VectorInput;
  dt?: number | null;
  train_ratio?: number;
  train_fraction?: number;
  n_train?: number | null;
  n_val?: number | null;
  detrend_mode?: "none" | "mean" | "linear" | (string & {});
  detrend?: "none" | "mean" | "linear" | (string & {});
  normalize?: boolean;
  standardize?: boolean;
  allow_irregular_sampling?: boolean;
}

export interface SplitTrainValidationResult extends Record<string, unknown> {
  train_dataset: Record<string, unknown>;
  val_dataset: Record<string, unknown>;
  train_dataset_ref?: ObjectRef;
  val_dataset_ref?: ObjectRef;
  split_metadata: Record<string, unknown>;
  split_info?: Record<string, unknown>;
  preprocessing_info: Record<string, unknown>;
  fit_stats?: Record<string, unknown>;
}

export interface CheckPersistenceOfExcitationPayload {
  dataset?: Record<string, unknown>;
  dataset_ref?: ObjectRef;
  u?: VectorInput | MatrixInput;
  order: number;
  rank_rtol?: number;
  rtol?: number;
  cond_warn_threshold?: number;
}

export interface CheckPersistenceOfExcitationResult
  extends PersistenceOfExcitationDiagnostics, Record<string, unknown> {}

export interface GeneratePrbsPayload {
  n_samples: number;
  dt?: number;
  register_length?: number;
  register_bits?: number;
  order?: number;
  clock_divider?: number;
  clock_period?: number;
  levels?: [number, number];
  amplitude?: number;
  n_channels?: number;
  seed?: number | null;
  dataset_id?: string;
}

export interface GeneratePrbsResult extends Record<string, unknown> {
  u: number[] | number[][];
  t: number[];
  dt: number;
  n_samples: number;
  n_channels: number;
  register_length: number;
  clock_divider: number;
  levels: [number, number];
  seed: number | null;
  dataset: Record<string, unknown>;
  dataset_ref: ObjectRef;
}
