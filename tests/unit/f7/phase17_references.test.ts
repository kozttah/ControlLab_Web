import assert from "node:assert/strict";
import test from "node:test";
import { materializePayloadReferences } from "../../../web/worker/payload_references.ts";
import { WorkerModelStore } from "../../../web/worker/model_store.ts";

const scope = "phase17-project";
const plant = { id: "plant", kind: "StateSpace", revision: 1, dt: null };
const later = { ...plant, revision: 2, dt: 0.1 };
const controller = { id: "controller", kind: "DynamicController", revision: 1, dt: null };
const nonlinear = { ...controller, id: "pdc-observer", kind: "NonlinearDynamicController" };
const ref = ({ id, revision, kind }: typeof plant | typeof nonlinear) => ({ id, revision, kind });

test("Phase 17 Worker materializes only pinned project refs and leaves options untouched", () => {
  const worker = new WorkerModelStore();
  for (const x of [plant, later, controller, nonlinear]) worker.put(scope, x.id, x.revision, x);
  const payload = { plant_ref: ref(plant), controller_ref: ref(controller), n_steps: 20, reference: 1 };
  const resolved = materializePayloadReferences({ operation: "statespace.simulate_closed_loop", project_id: scope }, payload, worker);
  assert.deepEqual(resolved, { plant, controller, n_steps: 20, reference: 1 });
  const exported = materializePayloadReferences({
    operation: "statespace.export_closed_loop_pvm", project_id: scope,
  }, payload, worker);
  assert.deepEqual(exported, resolved);
  assert.deepEqual(payload.plant_ref, ref(plant));
  assert.notEqual(resolved.plant, plant);
  assert.throws(() => materializePayloadReferences({
    operation: "statespace.inspect_closed_loop", project_id: "other",
  }, payload, worker), /não encontrado/);
  assert.throws(() => materializePayloadReferences({
    operation: "statespace.inspect_closed_loop", project_id: scope,
  }, { ...payload, plant_ref: { ...ref(plant), kind: "TransferFunction" } }, worker), /tipo diferente/);
  assert.throws(() => materializePayloadReferences({
    operation: "statespace.inspect_closed_loop", project_id: scope,
  }, { ...payload, plant }, worker), /simultâneas/);
  const pdc = materializePayloadReferences({
    operation: "statespace.inspect_closed_loop", project_id: scope,
  }, { controller_ref: ref(nonlinear) }, worker);
  assert.deepEqual(pdc, { controller: nonlinear });
  const tune = materializePayloadReferences({
    operation: "frequency.tune_siso", project_id: scope,
  }, { plant_ref: { id: plant.id, revision: plant.revision }, method: "manual" }, worker);
  assert.deepEqual(tune, { plant, method: "manual" });
});
