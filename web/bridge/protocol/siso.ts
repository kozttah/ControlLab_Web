/** Contratos de síntese de compensadores SISO. */
import type {
  FeedbackSign,
  ObjectRef,
} from "./envelope.ts";

export interface DesignPidPayload {
  plant?: Record<string, unknown>;
  plant_ref?: ObjectRef;
  model?: Record<string, unknown>;
  model_ref?: ObjectRef;
  Kp?: number | null;
  kp?: number | null;
  Ki?: number;
  ki?: number;
  Kd?: number;
  kd?: number;
  N?: number;
  n?: number;
  derivative_filter_n?: number;
  target_bandwidth?: number | null;
  wc?: number | null;
  omega_gc?: number | null;
  target_omega_gc?: number | null;
  target_phase_margin_deg?: number;
  phase_margin_deg?: number;
  feedback_sign?: FeedbackSign;
}

export interface DesignLeadPayload {
  plant?: Record<string, unknown>;
  plant_ref?: ObjectRef;
  model?: Record<string, unknown>;
  model_ref?: ObjectRef;
  target_phase_margin_deg?: number;
  phase_margin_deg?: number;
  target_omega_gc?: number | null;
  wc?: number | null;
  omega_gc?: number | null;
  dc_gain_boost?: number;
  safety_margin_deg?: number;
  feedback_sign?: FeedbackSign;
}

export interface DesignLagPayload {
  plant?: Record<string, unknown>;
  plant_ref?: ObjectRef;
  model?: Record<string, unknown>;
  model_ref?: ObjectRef;
  target_phase_margin_deg?: number;
  phase_margin_deg?: number;
  dc_gain_boost?: number;
  safety_margin_deg?: number;
  zero_decade_offset?: number;
  feedback_sign?: FeedbackSign;
}

export interface DesignLeadLagPayload {
  plant?: Record<string, unknown>;
  plant_ref?: ObjectRef;
  model?: Record<string, unknown>;
  model_ref?: ObjectRef;
  mode?: "lead_lag" | "lead" | "lag" | (string & {});
  target_phase_margin_deg?: number;
  phase_margin_deg?: number;
  target_omega_gc?: number | null;
  wc?: number | null;
  omega_gc?: number | null;
  dc_gain_boost?: number;
  feedback_sign?: FeedbackSign;
}

export interface SisoCompensatorDesignResult extends Record<string, unknown> {
  controller: Record<string, unknown>;
  parameters?: Record<string, unknown>;
  open_loop?: Record<string, unknown> | null;
  closed_loop?: Record<string, unknown> | null;
  margins?: Record<string, unknown> | null;
  achieved_phase_margin_deg?: number | null;
  achieved_gain_margin_db?: number | null;
  achieved_omega_gc?: number | null;
}
