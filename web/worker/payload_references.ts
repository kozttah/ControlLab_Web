/** Explicit transport aliases. Scientific validation remains in Python. */
import { ControlLabBridgeError, EXPERIMENT_OPERATIONS, isPlainObject } from "../bridge/protocol.ts";
import type { RpcRequest } from "../bridge/protocol.ts";
import { assertArchivedExperimentPayload } from "../storage/experiment_revisions.ts";
import type { WorkerModelStore } from "./model_store.ts";

interface SourceGroup {
  target: string;
  inline: readonly string[];
  refs: readonly string[];
  kinds: readonly string[];
  competingRaw?: readonly string[];
}

const MODELS = ["StateSpace", "TransferFunction", "IdentifiedModel"];
// Serialized discriminants, not the Python class name TSStateSpace.
const TS_MODELS = ["ts_measured", "polytopic_uncertain", "ts_partially_observed"];
const REUSABLE = [...MODELS, ...TS_MODELS];
const dataset: SourceGroup = { target: "dataset", inline: ["dataset"], refs: ["dataset_ref"], kinds: ["Dataset"], competingRaw: ["u", "y", "t"] };
const validation: SourceGroup = { target: "val_dataset", inline: ["val_dataset"], refs: ["val_dataset_ref"], kinds: ["Dataset"] };
const plant: SourceGroup = { target: "plant", inline: ["plant", "model"], refs: ["plant_ref", "model_ref"], kinds: ["StateSpace", "TransferFunction"] };

const PLANT_OPERATIONS = new Set([
  "statespace.design_lqr", "statespace.design_lqi", "statespace.design_pole_placement",
  "statespace.design_observer", "statespace.design_kalman", "statespace.design_lqg",
  "statespace.analyze", "statespace.check_pbh", "statespace.gramians",
  "statespace.solve_care", "statespace.solve_dare", "statespace.solve_lyapunov",
  "statespace.discretize_zoh", "statespace.simulate_lti",
  "frequency.eval_response", "frequency.bode", "frequency.stability_margins",
  "frequency.root_locus", "frequency.step_response", "frequency.singular_values",
  "frequency.design_pid", "frequency.tune_siso", "frequency.design_lead", "frequency.design_lag", "frequency.design_lead_lag",
  "mimo.singular_values", "mimo.rga", "mimo.sensitivity",
  "mimo.design_decoupler", "mimo.simulate_closed_loop", "mimo.design_hinf",
  "io.export_pvm",
]);

const INTERCONNECT_CONTROLLERS = [
  "StateSpace",
  "TransferFunction",
  "StateFeedbackController",
  "ObserverController",
  "DynamicController",
  "PDCController",
  "FuzzySystem",
  "IdentifiedModel",
];

function sources(operation: string, payload: Record<string, unknown>): readonly SourceGroup[] {
  if (operation === "io.export_pvm" && payload.runtime_profile === "ts_pdc") {
    return [
      { target: "plant", inline: ["plant"], refs: ["plant_ref"], kinds: ["ts_measured"] },
      { target: "controller", inline: ["controller"], refs: ["controller_ref"], kinds: ["PDCController"] },
    ];
  }
  if (["statespace.inspect_closed_loop", "statespace.simulate_closed_loop", "statespace.export_closed_loop_pvm"].includes(operation)) {
    return [
      { target: "plant", inline: ["plant"], refs: ["plant_ref"], kinds: ["StateSpace", "TransferFunction", ...TS_MODELS] },
      { target: "controller", inline: ["controller"], refs: ["controller_ref"],
        kinds: ["DynamicController", "StateFeedbackController", "NonlinearDynamicController"] },
    ];
  }
  if (operation === "io.dataset_to_csv") {
    return [{ target: "dataset", inline: ["dataset"], refs: ["dataset_ref"], kinds: ["Dataset"] }];
  }
  if (operation === "core.compose_pdc_observer") {
    return [
      { target: "pdc", inline: ["pdc"], refs: ["pdc_ref"], kinds: ["PDCController"] },
      { target: "observer", inline: ["observer"], refs: ["observer_ref"], kinds: ["DynamicController"] },
    ];
  }
  if (operation === "core.reuse_model") {
    return [{ target: "model", inline: ["model"], refs: ["model_ref"], kinds: REUSABLE }];
  }
  if (operation === "fuzzy.export_ts_derivation_script") {
    return [{ target: "model", inline: ["model"], refs: ["model_ref"], kinds: TS_MODELS }];
  }
  if ([
    "fuzzy.derive_ts_unmeasured_observer_spec",
    "optimization.ts_unmeasured_observer_lmi",
    "fuzzy.simulate_ts_unmeasured_observer",
  ].includes(operation)) {
    return [{
      target: "ts_model",
      inline: ["ts_model", "plant", "model"],
      refs: ["ts_model_ref", "plant_ref", "model_ref"],
      kinds: TS_MODELS,
      competingRaw: ["A_vertices", "C_vertices"],
    }];
  }
  if (["core.interconnect", "core.validate_interconnection"].includes(operation)) {
    return [
      { target: "plant", inline: ["plant"], refs: ["plant_ref"], kinds: ["StateSpace", "TransferFunction", ...TS_MODELS] },
      { target: "controller", inline: ["controller"], refs: ["controller_ref"], kinds: INTERCONNECT_CONTROLLERS },
    ];
  }
  if (["fuzzy.evaluate", "fuzzy.evaluate_surface", "fuzzy.export_fml"].includes(operation)) {
    return [{ target: "system", inline: ["system", "plant", "model"], refs: ["system_ref", "plant_ref", "model_ref"], kinds: ["FuzzySystem"] }];
  }
  if (["identification.fit_arx", "identification.fit_oe", "identification.fit_subspace"].includes(operation)) {
    return [dataset, validation];
  }
  if (["identification.preprocess_dataset", "identification.split_train_validation"].includes(operation)) {
    return [dataset];
  }
  if (operation === "identification.check_persistence_of_excitation") {
    return [{ target: "dataset", inline: ["dataset"], refs: ["dataset_ref"], kinds: ["Dataset"], competingRaw: ["u"] }];
  }
  if (operation === "identification.select_model_order") {
    return [
      {
        target: "dataset",
        inline: ["dataset", "train_dataset"],
        refs: ["dataset_ref", "train_dataset_ref"],
        kinds: ["Dataset"],
        competingRaw: ["u", "y", "t"],
      },
      validation,
    ];
  }
  if (operation === "identification.validate_model") {
    return [
      { target: "model", inline: ["model", "plant"], refs: ["model_ref", "plant_ref"], kinds: MODELS },
      { target: "val_dataset", inline: ["val_dataset", "dataset"], refs: ["val_dataset_ref", "dataset_ref"], kinds: ["Dataset"] },
      { target: "train_dataset", inline: ["train_dataset"], refs: ["train_dataset_ref"], kinds: ["Dataset"] },
    ];
  }
  if (["optimization.solve", "optimization.verify", "optimization.export_cvxpy", "optimization.export_yalmip"].includes(operation)) {
    const template = typeof payload.template === "string" ? payload.template.trim().toLowerCase() : "";
    if (template === "ts_pdc_stabilization") {
      return [{ target: "ts_model", inline: ["ts_model", "plant"], refs: ["ts_model_ref", "plant_ref"], kinds: TS_MODELS }];
    }
    if (["quadratic_stabilization", "continuous_stabilization", "decay_rate", "lqr_lmi", "regional_pole_placement"].includes(template)) {
      return [{ ...plant, kinds: ["StateSpace"], competingRaw: ["A", "B", "C", "D"] }];
    }
    return [];
  }
  if (operation === "mimo.sensitivity" || operation === "mimo.nyquist_generalized") {
    return [
      plant,
      { target: "controller", inline: ["controller"], refs: ["controller_ref"], kinds: ["StateSpace", "TransferFunction", "DynamicController"] },
    ];
  }
  if (operation === "mimo.simulate_closed_loop") {
    return [
      plant,
      { target: "decoupler", inline: ["decoupler"], refs: ["decoupler_ref"], kinds: ["StateSpace", "TransferFunction"] },
      { target: "controller", inline: ["controller"], refs: ["controller_ref"], kinds: ["StateSpace", "TransferFunction", "DynamicController"] },
    ];
  }
  if (operation === "mimo.analyze_uncertainty" || operation === "mimo.synthesize_uncertainty") {
    const sources: SourceGroup[] = [{ target: "plant", inline: ["plant"], refs: ["plant_ref"], kinds: ["StateSpace"] }];
    if (operation === "mimo.analyze_uncertainty") {
      sources.push({ target: "controller", inline: ["controller"], refs: ["controller_ref"],
        kinds: ["StateSpace", "DynamicController"] });
    }
    return sources;
  }
  if (!PLANT_OPERATIONS.has(operation)) return [];
  return [operation.startsWith("statespace.")
    ? { ...plant, kinds: ["StateSpace"], competingRaw: ["A", "B", "C", "D"] }
    : plant];
}

function invalid(field: string, message: string): never {
  throw new ControlLabBridgeError("VALIDATION_ERROR", message, {
    parameters: { ref_field: field },
    next_step: "Forneça uma única fonte canônica ou registre a identidade/revisão exata no mesmo projeto.",
  });
}

/** Nested refs here belong only to the frozen experiment definition, never provenance. */
function materializeExperimentSources(
  projectId: string,
  payload: Record<string, unknown>,
  store: WorkerModelStore,
): Record<string, unknown> {
  const definition = payload.experiment;
  if (!isPlainObject(definition) || definition.kind !== "ExperimentDefinition") {
    invalid("experiment", "Um ExperimentDefinition canônico é obrigatório.");
  }
  if (!Array.isArray(definition.scenarios) || definition.scenarios.length < 1 || definition.scenarios.length > 3 ||
      !Array.isArray(definition.controller_refs) || definition.controller_refs.length !== 2) {
    invalid("experiment", "O ensaio exige dois candidatos e de um a três cenários.");
  }
  if (typeof definition.id === "string" && definition.id && typeof definition.revision === "number" &&
      Number.isSafeInteger(definition.revision) && definition.revision >= 0) {
    const archived = store.peek(projectId, definition.id, definition.revision);
    if (archived?.kind === "ExperimentDefinition") {
      assertArchivedExperimentPayload(payload, archived, store.listEntries(projectId));
    }
  }
  const plantRefs = [definition.plant_ref];
  for (const scenario of definition.scenarios) {
    if (!isPlainObject(scenario)) invalid("scenarios", "Cenário inválido no ensaio.");
    if (Object.hasOwn(scenario, "plant_ref")) plantRefs.push(scenario.plant_ref);
  }
  const resolved = structuredClone(payload);
  for (const [key, allowedKinds, refs] of [
    ["plants", ["StateSpace", "TransferFunction"], plantRefs],
    ["controllers", ["DynamicController"], definition.controller_refs],
  ] as const) {
    if (Object.hasOwn(payload, key)) continue;
    const kinds: readonly string[] = allowedKinds;
    const entries: Record<string, unknown>[] = [];
    const seen = new Set<string>();
    for (const ref of refs) {
      if (!isPlainObject(ref) || Object.keys(ref).length !== 3 ||
          !Object.hasOwn(ref, "kind") || typeof ref.kind !== "string" || !kinds.includes(ref.kind) || !Object.hasOwn(ref, "id") ||
          typeof ref.id !== "string" || ref.id.trim().length === 0 || !Object.hasOwn(ref, "revision") ||
          typeof ref.revision !== "number" || !Number.isSafeInteger(ref.revision) || ref.revision < 0) {
        invalid(key, `Referência do ensaio exige somente {kind: ${kinds.join(" ou ")}, id, revision}.`);
      }
      const identity = JSON.stringify([ref.kind, ref.id, ref.revision]);
      if (seen.has(identity)) continue;
      seen.add(identity);
      const entry = store.get(projectId, ref.id, ref.revision);
      if (!entry || entry.project_id !== projectId || entry.object_id !== ref.id ||
          entry.revision !== ref.revision || entry.value.id !== ref.id ||
          entry.value.revision !== ref.revision || entry.kind !== entry.value.kind) {
        invalid(key, `Revisão ${ref.id}#${ref.revision} não está registrada no projeto do ensaio.`);
      }
      if (entry.kind !== ref.kind) {
        throw new ControlLabBridgeError("UNSUPPORTED_MODEL", `O ensaio exige ${ref.kind}, recebido ${entry.kind}.`);
      }
      entries.push(structuredClone(entry.value));
    }
    resolved[key] = entries;
  }
  return resolved;
}

/** Resolves only known top-level aliases, never arbitrary provenance/user fields.
 * Preflight all source groups before any lookup. The caller's input and stored
 * DTOs remain unchanged; the scientific result is never registered here.
 */
export function materializePayloadReferences(
  request: Pick<RpcRequest, "operation" | "project_id">,
  payload: Record<string, unknown>,
  store: WorkerModelStore,
): Record<string, unknown> {
  if (request.operation === EXPERIMENT_OPERATIONS.run) {
    return materializeExperimentSources(request.project_id, payload, store);
  }
  const groups = sources(request.operation, payload);
  const allowTypedRef = ["frequency.tune_siso", "statespace.inspect_closed_loop",
    "statespace.simulate_closed_loop", "statespace.export_closed_loop_pvm",
    "mimo.analyze_uncertainty", "mimo.synthesize_uncertainty"].includes(request.operation);
  for (const group of groups) {
    const supplied = [...group.inline, ...group.refs].filter(key => Object.hasOwn(payload, key));
    if (supplied.length > 1) invalid(group.target, `Fontes simultâneas/ambíguas: ${supplied.join(", ")}.`);
    if (supplied.length === 1 && group.competingRaw?.some(key => Object.hasOwn(payload, key))) {
      invalid(group.target, `Fonte ${supplied[0]} simultânea a dados/matrizes inline.`);
    }
  }
  const resolved = structuredClone(payload);
  for (const group of groups) {
    const inline = group.inline.find(key => Object.hasOwn(payload, key));
    if (inline !== undefined) {
      resolved[group.target] = resolved[inline];
      if (inline !== group.target) delete resolved[inline];
      continue;
    }
    const field = group.refs.find(key => Object.hasOwn(payload, key));
    if (field === undefined) continue;
    const ref = payload[field];
    const suppliedKind = allowTypedRef && isPlainObject(ref) && Object.hasOwn(ref, "kind");
    if (!isPlainObject(ref) || Object.keys(ref).length !== (suppliedKind ? 3 : 2) ||
        (suppliedKind && (typeof ref.kind !== "string" || !ref.kind)) ||
        !Object.hasOwn(ref, "id") || !Object.hasOwn(ref, "revision") ||
        typeof ref.id !== "string" || ref.id.trim().length === 0 ||
        typeof ref.revision !== "number" || !Number.isSafeInteger(ref.revision) || ref.revision < 0) {
      invalid(field, `${field} exige id, revisão não negativa${allowTypedRef ? " e tipo opcional" : ""}.`);
    }
    const entry = store.get(request.project_id, ref.id, ref.revision);
    if (!entry) invalid(field, `${field} não encontrado no projeto e revisão solicitados.`);
    if (entry.project_id !== request.project_id || entry.object_id !== ref.id ||
        entry.revision !== ref.revision || entry.value.id !== ref.id ||
        entry.value.revision !== ref.revision || entry.kind !== entry.value.kind) {
      invalid(field, `${field} diverge da identidade/revisão/tipo do objeto armazenado.`);
    }
    if (suppliedKind && ref.kind !== entry.kind) {
      invalid(field, `${field} declara um tipo diferente do objeto registrado.`);
    }
    if (!group.kinds.includes(entry.kind)) {
      throw new ControlLabBridgeError("UNSUPPORTED_MODEL", `${field} requer ${group.kinds.join("/")}, recebido ${entry.kind}.`, {
        parameters: { ref_field: field, kind: entry.kind },
      });
    }
    resolved[group.target] = structuredClone(entry.value);
    delete resolved[field];
  }
  return resolved;
}

export const resolvePayloadReferences = materializePayloadReferences;
