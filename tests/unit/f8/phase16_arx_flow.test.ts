import assert from "node:assert/strict";
import test from "node:test";
import {
  confirmArxHoldout, readGuidedArxFit, requireExperimentPlant, requireValidatedArxResult,
} from "../../../web/features/experiment_arx_flow.ts";

const train = { kind: "Dataset", id: "prbs-tr", revision: 0, dt: 0.5, t: { data: [0, 0.5, 1] } };
const val = { kind: "Dataset", id: "prbs-va", revision: 3, dt: 0.5, t: { data: [1.5, 2, 2.5] } };
const fitResult = () => ({
  parameters: { na: 2, nb: 1, nk: 1 },
  identified_model: {
    kind: "IdentifiedModel", algorithm: "ARX_QR_SVD", id: "arx", revision: 0,
    dataset_ref: { id: train.id, revision: train.revision },
    model: { kind: "TransferFunction", dt: 0.5, input_names: ["u"], output_names: ["y"],
      den: [[{ data: [1, -0.2, 0.1] }]], num: [[{ data: [0.4, 0.2] }]] },
    partitions: { validation_dataset_id: val.id },
    metrics: { train: {}, validation: {} },
  },
});

test("guided ARX: usable zero-revision fit preserves order, common Ts and exact part revisions", () => {
  const { fit, reason } = readGuidedArxFit(fitResult(), train, val, "none");
  assert.equal(reason, null);
  assert.ok(fit);
  assert.deepEqual(fit.ref, { id: "arx", revision: 0 });
  assert.deepEqual(fit.trainRef, { id: train.id, revision: 0 });
  assert.deepEqual(fit.holdoutRef, { id: val.id, revision: 3 });
  assert.equal(fit.dt, 0.5);
  assert.deepEqual(fit.order, { na: 2, nb: 1, nk: 1 });
});

test("guided ARX: same or overlapping datasets, wrong sampling and missing holdout fail closed", () => {
  assert.match(confirmArxHoldout(train, train, 0.5) ?? "", /sem sobreposição/);
  assert.match(confirmArxHoldout(train, { ...val, t: { data: [1, 1.5, 2] } }, 0.5) ?? "", /sem sobreposição/);
  assert.match(confirmArxHoldout(train, { ...val, dt: 0.25 }, 0.5) ?? "", /mesmo período/);
  assert.match(readGuidedArxFit(fitResult(), train, null, "none").reason ?? "", /Particione/);
  const wrongTrainRevision = { ...train, revision: 4 };
  assert.match(readGuidedArxFit(fitResult(), wrongTrainRevision, val, "none").reason ?? "", /selecionados/);
  const wrongHoldout = { ...val, id: "prbs-other" };
  assert.match(readGuidedArxFit(fitResult(), train, wrongHoldout, "none").reason ?? "", /selecionados/);
});

test("guided ARX: exclude nk=0, MIMO and detrended fits from the initial recipe", () => {
  assert.match(readGuidedArxFit(fitResult(), train, val, "mean").reason ?? "", /sem remoção/);
  const advanced = fitResult();
  advanced.parameters.nk = 0;
  assert.match(readGuidedArxFit(advanced, train, val, "none").reason ?? "", /nk ≥ 1/);
  const mimo = fitResult();
  mimo.identified_model.model.input_names.push("u2");
  assert.match(readGuidedArxFit(mimo, train, val, "none").reason ?? "", /SISO/);
});

test("guided ARX: only accept validation evolution without refitting and exact strict-proper plant", () => {
  const initial = fitResult();
  const { fit } = readGuidedArxFit(initial, train, val, "none");
  assert.ok(fit);
  const model = { ...initial.identified_model, revision: 1 };
  const result = { updated_identified_model: model, validation_metrics: { partition: "validation" } };
  assert.equal(requireValidatedArxResult(result, fit), model);
  assert.throws(() => requireValidatedArxResult({ ...result,
    updated_identified_model: { ...model, revision: 2 },
  }, fit), /revisão esperada/);
  assert.throws(() => requireValidatedArxResult({ ...result,
    updated_identified_model: { ...model, model: { ...model.model, num: [[{ data: [0.1] }]] } },
  }, fit), /revisão esperada/);
  assert.throws(() => requireValidatedArxResult({ ...result,
    validation_metrics: { partition: "train" },
  }, fit), /holdout/);
  const plant = { kind: "StateSpace", dt: 0.5, matrices: { D: { shape: [1, 1], data: [0] } } };
  assert.doesNotThrow(() => requireExperimentPlant(plant, 0.5));
  assert.throws(() => requireExperimentPlant({ ...plant, dt: 0.6 }, 0.5), /mesmo Tₛ/);
  assert.throws(() => requireExperimentPlant({ ...plant, matrices: { D: { shape: [1, 1], data: [1e-9] } } }, 0.5), /estritamente própria/);
});
