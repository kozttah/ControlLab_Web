/** Interface guards for the guided ARX-to-experiment path; never fits or converts a model. */
import { computeCanonicalSha256, ControlLabBridgeError, isPlainObject } from "../bridge/protocol.ts";
import type { CanonicalObjectRef } from "./typed_workspace.ts";

export interface GuidedArxFit {
  ref: CanonicalObjectRef;
  model: Record<string, unknown>;
  trainRef: CanonicalObjectRef;
  holdoutRef: CanonicalObjectRef;
  dt: number;
  order: { na: number; nb: number; nk: number };
}

type EligibleArxFit = { fit: GuidedArxFit; reason: null } | { fit: null; reason: string };

function isPositiveInteger(value: unknown): value is number {
  return typeof value === "number" && Number.isSafeInteger(value) && value > 0;
}

function isDiscretePeriod(value: unknown): value is number {
  return typeof value === "number" && Number.isFinite(value) && value > 0;
}

function readRef(value: unknown): CanonicalObjectRef | null {
  return isPlainObject(value) &&
    typeof value.id === "string" &&
    value.id.trim() !== "" &&
    typeof value.revision === "number" &&
    Number.isSafeInteger(value.revision) &&
    value.revision >= 0
    ? { id: value.id, revision: value.revision }
    : null;
}

export function equalArxRefs(a: CanonicalObjectRef | null, b: CanonicalObjectRef | null): boolean {
  return a !== null && b !== null && a.id === b.id && a.revision === b.revision;
}

function timeBounds(dataset: Record<string, unknown>): readonly [number, number] | null {
  const data = isPlainObject(dataset.t) && Array.isArray(dataset.t.data) ? dataset.t.data : [];
  const start = data[0];
  const end = data.at(-1);
  return typeof start === "number" && Number.isFinite(start) &&
    typeof end === "number" && Number.isFinite(end) && end > start ? [start, end] : null;
}

/** The guided recipe expects two chronological partitions, not a second fitting pass. */
export function confirmArxHoldout(
  train: Record<string, unknown>,
  holdout: Record<string, unknown>,
  dt: number,
): string | null {
  const trainBounds = timeBounds(train);
  const holdoutBounds = timeBounds(holdout);
  if (train.kind !== "Dataset" || holdout.kind !== "Dataset" ||
      !readRef(train) || !readRef(holdout) || equalArxRefs(readRef(train), readRef(holdout)) ||
      !trainBounds || !holdoutBounds || trainBounds[1] >= holdoutBounds[0]) {
    return "Separe treino e holdout em dois trechos cronológicos sem sobreposição.";
  }
  if (train.dt !== dt || holdout.dt !== dt) {
    return "Treino, holdout e modelo precisam ter o mesmo período de amostragem.";
  }
  return null;
}

export function readGuidedArxFit(
  result: Record<string, unknown> | null | undefined,
  train: Record<string, unknown> | null,
  holdout: Record<string, unknown> | null,
  detrend: unknown,
): EligibleArxFit {
  const model = result?.identified_model;
  const p = result?.parameters;
  const ref = readRef(model);
  if (!isPlainObject(model) || model.kind !== "IdentifiedModel" || !ref ||
      model.algorithm !== "ARX_QR_SVD" || !isPlainObject(p)) {
    return { fit: null, reason: "Estime um ARX para preparar a comparação." };
  }
  const inner = model.model;
  if (!isPlainObject(inner) || inner.kind !== "TransferFunction" ||
      !isDiscretePeriod(inner.dt) || !Array.isArray(inner.input_names) ||
      inner.input_names.length !== 1 || !Array.isArray(inner.output_names) ||
      inner.output_names.length !== 1 ||
      !isPositiveInteger(p.na) || !isPositiveInteger(p.nb) || !isPositiveInteger(p.nk)) {
    return { fit: null, reason: "O roteiro usa ARX SISO discreto com atraso nk ≥ 1." };
  }
  if (detrend !== "none") {
    return { fit: null, reason: "Para este roteiro, estime o ARX sem remoção de tendência." };
  }
  const trainRef = readRef(train);
  const holdoutRef = readRef(holdout);
  if (!train || !holdout || !trainRef || !holdoutRef) {
    return { fit: null, reason: "Particione os dados em treino e holdout antes de estimar." };
  }
  const incompatibility = confirmArxHoldout(train, holdout, inner.dt);
  if (incompatibility) return { fit: null, reason: incompatibility };
  // F4 records the exact revision of the training dataset and the holdout ID.
  // The view holds the exact holdout revision sent in the fit request.
  const metrics = isPlainObject(model.metrics) ? model.metrics : null;
  const partitions = isPlainObject(model.partitions) ? model.partitions : null;
  if (!equalArxRefs(trainRef, readRef(model.dataset_ref)) ||
      partitions?.validation_dataset_id !== holdoutRef.id ||
      !isPlainObject(metrics?.validation)) {
    return { fit: null, reason: "Estime usando o treino e o holdout selecionados neste roteiro." };
  }
  return {
    fit: {
      ref, model, trainRef, holdoutRef, dt: inner.dt,
      order: { na: p.na, nb: p.nb, nk: p.nk },
    },
    reason: null,
  };
}

export function requireValidatedArxResult(
  result: Record<string, unknown>,
  fit: GuidedArxFit,
): Record<string, unknown> {
  const model = result.updated_identified_model;
  const validatedRef = readRef(model);
  if (!isPlainObject(model) || model.kind !== "IdentifiedModel" || !validatedRef ||
      validatedRef.id !== fit.ref.id || validatedRef.revision !== fit.ref.revision + 1 ||
      model.algorithm !== "ARX_QR_SVD" || !isPlainObject(model.model) ||
      computeCanonicalSha256(model.model) !== computeCanonicalSha256(fit.model.model) ||
      !equalArxRefs(readRef(model.dataset_ref), fit.trainRef) ||
      !isPlainObject(result.validation_metrics) ||
      result.validation_metrics.partition !== "validation") {
    throw new ControlLabBridgeError(
      "VALIDATION_ERROR", "A validação não retornou a revisão esperada deste ARX para o holdout.",
    );
  }
  return model;
}

export function requireExperimentPlant(
  plant: Record<string, unknown>,
  dt: number,
): void {
  const d = isPlainObject(plant.matrices) ? plant.matrices.D : null;
  if (plant.kind !== "StateSpace" || plant.dt !== dt ||
      !isPlainObject(d) || !Array.isArray(d.shape) ||
      d.shape.length !== 2 || d.shape[0] !== 1 || d.shape[1] !== 1 ||
      !Array.isArray(d.data) || d.data.length !== 1 || d.data[0] !== 0) {
    throw new ControlLabBridgeError(
      "UNSUPPORTED_MODEL", "O ensaio requer planta SISO discreta estritamente própria com o mesmo Tₛ.",
    );
  }
}
