/** DTOs experimentais e verificação de correspondência dos resultados. */
import type {
  ObjectRef,
  RpcRequest,
  RpcResponse,
} from "./envelope.ts";
import {
  ControlLabBridgeError,
  isPlainObject,
} from "./json.ts";

/** CL-ENS-DIR-001, passive SISO experiment transport. */
export const EXPERIMENT_OPERATIONS = {
  buildPi: "statespace.build_experiment_pi",
  run: "statespace.run_experiment",
} as const;

export const EXPERIMENT_PROGRESS_STAGES = ["validating", "computing", "completed"] as const;

export interface ExperimentProgressEvent {
  request_id: string;
  progress: {
    stage: typeof EXPERIMENT_PROGRESS_STAGES[number];
    elapsed_ms: number;
  };
}

export interface ExperimentObjectRef<K extends string = "StateSpace" | "DynamicController"> extends ObjectRef {
  kind: K;
}

export type ExperimentMetric = "iae" | "peak_u" | "peak_v" | "overshoot_percent" | "settling_time";

export interface ExperimentStep {
  initial: number;
  final: number;
  index: number;
}

export interface ExperimentScenario {
  id: string;
  plant_ref?: ExperimentObjectRef<"StateSpace" | "TransferFunction">;
  x0: number[];
  reference: ExperimentStep;
  disturbance?: ExperimentStep;
  saturation?: { lower: number; upper: number } | null;
  requirements?: Array<{ metric: ExperimentMetric; sense: "upper" | "lower"; limit: number; tolerance: number }>;
  settling_fraction?: number;
  settling_absolute?: number | null;
  settling_window?: number;
}

export interface ExperimentDefinitionDto extends Record<string, unknown> {
  kind: "ExperimentDefinition";
  id: string;
  revision: number;
  schema_version: "1.0.0";
  /** Missing means legacy single-rate discrete. Continuous uses dt only as an output grid. */
  time_domain?: "continuous" | "discrete";
  dt: number;
  n_steps: number;
  plant_ref: ExperimentObjectRef<"StateSpace" | "TransferFunction">;
  controller_refs: [ExperimentObjectRef<"DynamicController">, ExperimentObjectRef<"DynamicController">];
  scenarios: ExperimentScenario[];
  units: { output: string; input: string };
  metrics_version: "1.0.0";
}

export interface ExperimentCell {
  scenario_id: string;
  plant_ref: ExperimentObjectRef<"StateSpace" | "TransferFunction">;
  controller_ref: ExperimentObjectRef<"DynamicController">;
  status: "success" | "failure";
  series: Record<"t" | "r" | "y" | "u" | "v" | "d", number[]> | null;
  metrics: Record<ExperimentMetric, number | null> | null;
  requirements: Array<{
    metric: ExperimentMetric;
    status: "met" | "not_met" | "not_applicable" | "no_result";
    value: number | null;
    reason: string;
  }>;
  diagnostics: Array<{ code: string; message: string }>;
}

export interface ExperimentResultDto extends Record<string, unknown> {
  kind: "ExperimentResult";
  id: string;
  revision: number;
  schema_version: "1.0.0";
  definition_ref: ExperimentObjectRef<"ExperimentDefinition">;
  engine_version: string;
  metrics_version: "1.0.0";
  cells: ExperimentCell[];
}

export interface BuildExperimentPiPayload { kp: number; ki: number; dt: number | null; }

export interface BuildExperimentPiResult extends Record<string, unknown> { controller: Record<string, unknown>; }

export interface RunExperimentPayload {
  experiment: ExperimentDefinitionDto;
  /** If omitted, resolve the exact immutable references in this request's project. */
  plants?: Record<string, unknown>[];
  controllers?: Record<string, unknown>[];
}

export interface RunExperimentResult extends Record<string, unknown> {
  experiment: ExperimentDefinitionDto;
  result: ExperimentResultDto;
}

/** Independent transport check: one cell per input pair; no numerical recomputation. */
export function checkExperimentResponse(request: RpcRequest, response: RpcResponse): void {
  if (request.operation !== EXPERIMENT_OPERATIONS.run || response.status === "failure") return;
  const definition = request.payload.experiment;
  const result = response.result?.result;
  const returnedDefinition = response.result?.experiment;
  const validRef = (value: unknown, expected: unknown): boolean => (
    isPlainObject(value) && isPlainObject(expected) &&
    value.kind === expected.kind && value.id === expected.id && value.revision === expected.revision
  );
  const invalid = (): never => {
    throw new ControlLabBridgeError("VALIDATION_ERROR", "Resultado do ensaio diverge dos candidatos, cenários ou revisões solicitados.");
  };
  if (!isPlainObject(definition) || !isPlainObject(result) || result.kind !== "ExperimentResult" ||
      !validRef(returnedDefinition, definition) || !validRef(result.definition_ref, definition) ||
      !isPlainObject(returnedDefinition) ||
      (returnedDefinition.time_domain ?? "discrete") !== (definition.time_domain ?? "discrete") ||
      returnedDefinition.dt !== definition.dt || returnedDefinition.n_steps !== definition.n_steps ||
      !Array.isArray(definition.controller_refs) || !Array.isArray(definition.scenarios) ||
      !Array.isArray(result.cells) || result.cells.length !== definition.scenarios.length * definition.controller_refs.length) {
    return invalid();
  }
  let index = 0;
  for (const controller of definition.controller_refs) {
    for (const scenario of definition.scenarios) {
      const cell: unknown = result.cells[index++];
      if (!isPlainObject(scenario) || !isPlainObject(cell) || cell.scenario_id !== scenario.id ||
          !validRef(cell.controller_ref, controller) ||
          !validRef(cell.plant_ref, scenario.plant_ref ?? definition.plant_ref) ||
          (cell.status !== "success" && cell.status !== "failure") ||
          (cell.status === "failure" && (cell.series !== null || cell.metrics !== null))) {
        return invalid();
      }
    }
  }
}
