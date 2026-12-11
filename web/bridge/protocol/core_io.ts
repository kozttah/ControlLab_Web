/** Contratos de topologia, controladores compostos, projetos e CSV. */
import type {
  FeedbackSign,
  ObjectRef,
} from "./envelope.ts";
import type { RealTensor } from "./tensors.ts";

export interface ImportCtrlabPayload {
  bytes_base64: string;
}

export interface InterconnectModelsPayload {
  plant?: Record<string, unknown>;
  plant_ref?: ObjectRef;
  controller?: Record<string, unknown>;
  controller_ref?: ObjectRef;
  sign_convention?: FeedbackSign;
  feedback_sign?: FeedbackSign;
  wiring?: Record<string, unknown> | string | null;
  premise_estimator?: Record<string, unknown> | null;
}

export interface InterconnectModelsResult extends Record<string, unknown> {
  closed_loop: Record<string, unknown>;
}

/** Exactly one source per controller. Canonical inline DTOs are validated by F1. */
export type ComposePdcObserverPayload = (
  | { pdc: Record<string, unknown>; pdc_ref?: never }
  | { pdc?: never; pdc_ref: ObjectRef }
) & (
  | { observer: Record<string, unknown>; observer_ref?: never }
  | { observer?: never; observer_ref: ObjectRef }
);

export interface ComposedPdcObserverController extends Record<string, unknown> {
  kind: "DynamicController";
  schema_version: "1.0.0";
  id: string;
  revision: number;
  dt: number | null;
  feedback_sign: FeedbackSign;
  interconnection_scheme: "observer_based";
  Ac: RealTensor;
  Bc: RealTensor;
  Cc: RealTensor;
  Dc: RealTensor;
  initial_state: RealTensor;
  state_names: string[];
  ports: {
    inputs: [{ name: "y"; role: "y"; size: number }];
    outputs: [{ name: "u"; role: "u"; size: number }];
  };
  provenance: Record<string, unknown> & {
    ts_observer_pdc_composite: Record<string, unknown> & {
      nominal_only: true;
      closed_loop_verified: false;
    };
  };
}

export interface ComposePdcObserverResult extends Record<string, unknown> {
  controller: ComposedPdcObserverController;
  separation_warning: string;
}

/** Passive native law; distinct from the optional nominal linear preview. */
export interface NonlinearDynamicControllerDto extends Record<string, unknown> {
  kind: "NonlinearDynamicController";
  schema_version: "1.0.0";
  id: string;
  revision: number;
  profile: "ts_pdc_sector_observer_explicit_v1";
  plant: Record<string, unknown>;
  pdc: Record<string, unknown>;
  observer: Record<string, unknown>;
  provenance: Record<string, unknown>;
}

export interface DatasetToCsvPayload {
  dataset?: Record<string, unknown>;
  dataset_ref?: ObjectRef;
  delimiter?: "," | "\t" | ";" | (string & {});
  include_metadata_comments?: boolean;
  filename?: string;
}

export interface DatasetToCsvResult extends Record<string, unknown> {
  csv_text: string;
  filename: string;
  media_type: string;
  n_samples: number;
  columns: string[];
  delimiter: string;
  include_metadata_comments: boolean;
}
