import assert from "node:assert/strict";
import test from "node:test";
import { materializePayloadReferences } from "../../../web/worker/payload_references.ts";
import { WorkerModelStore } from "../../../web/worker/model_store.ts";

test("MIMO robustness uses pinned LTI sources from the requesting project only", async () => {
  const store = new WorkerModelStore();
  const ref = { id: "g", revision: 1, kind: "StateSpace" };
  const k = { id: "k", revision: 2, kind: "DynamicController" };
  const unsupported = { ...k, id: "nonlinear", kind: "NonlinearDynamicController" };
  for (const project of ["a", "b"]) {
    for (const obj of [ref, k, unsupported]) {
      store.put(project, obj.id, obj.revision, { ...obj, note: project });
    }
  }
  store.put("a", ref.id, 3, { ...ref, revision: 3, note: "new" });
  const base = { plant_ref: ref, topology: "output_multiplicative", weight_gain: 0.3, profile_version: 1 };
  const analysis = { ...base, controller_ref: k };
  const resolve = (project_id: string, payload = analysis, operation = "mimo.analyze_uncertainty") =>
    materializePayloadReferences({ operation, project_id }, payload, store);
  const [a, b] = await Promise.all([Promise.resolve().then(() => resolve("a")), Promise.resolve().then(() => resolve("b"))]);
  assert.deepEqual(a.plant, { ...ref, note: "a" });
  assert.deepEqual(a.controller, { ...k, note: "a" });
  assert.deepEqual(b.plant, { ...ref, note: "b" });
  assert.deepEqual(b.controller, { ...k, note: "b" });
  assert.equal(a.topology, base.topology);
  assert.equal(a.weight_gain, base.weight_gain);
  assert.throws(() => resolve("other"), /não encontrado/);
  assert.throws(() => resolve("a", { ...analysis, controller_ref: { ...k, revision: 1 } }), /não encontrado/);
  assert.throws(() => resolve("a", { ...analysis, controller_ref: unsupported }), /recebido NonlinearDynamicController/);
  assert.throws(() => resolve("a", { ...analysis, plant: ref } as typeof analysis), /simultâneas/);
  const synthesis = materializePayloadReferences(
    { operation: "mimo.synthesize_uncertainty", project_id: "a" }, base, store,
  );
  assert.deepEqual(synthesis.plant, a.plant);
  assert.equal(synthesis.controller, undefined);
  assert.deepEqual(analysis.plant_ref, ref);
  assert.deepEqual(analysis.controller_ref, k);
});
