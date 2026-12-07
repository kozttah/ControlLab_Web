import assert from "node:assert/strict";
import test from "node:test";

import { MockWorkerAdapter } from "../../../web/bridge/mock_adapter.ts";
import { type ComposePdcObserverPayload, type RealTensor, RPC_API_VERSION } from "../../../web/bridge/protocol.ts";
import { PyodideEngineClient } from "../../../web/bridge/pyodide_client.ts";
import { InMemoryIDBFactory } from "../../../web/storage/indexeddb_store.ts";
import { createMessageChannelWorkerTransport } from "../../../web/worker/pyodide_worker.ts";
import { cpythonLoader } from "./cpython_runtime.mjs";

const operation = "core.compose_pdc_observer";
const projectId = "project-composition";
const tensor = (shape: number[], data: number[]): RealTensor => ({ shape, data, dtype: "float64", order: "C" });
const matrix = (value: number): RealTensor => tensor([1, 1], [value]);

const modelRef = { model_id: "plant", model_revision: 4, membership_version: "1.0.0" };
const pdc = {
  kind: "PDCController",
  schema_version: "1.0.0",
  id: "pdc",
  revision: 2,
  dt: null,
  feedback_sign: "negative",
  K_i: [matrix(6)],
  membership_ref: modelRef,
  measurement_requirements: {
    required_premise_variables: ["z"],
    requires_full_state: true,
    allowed_ts_kinds: ["ts_measured"],
  },
  provenance: { source: "independent-composition-fixture" },
};
const observer = {
  kind: "DynamicController",
  schema_version: "1.0.0",
  id: "observer",
  revision: 3,
  dt: null,
  feedback_sign: "negative",
  interconnection_scheme: "observer_based",
  Ac: matrix(-22),
  Bc: tensor([1, 2], [5, 3]),
  Cc: matrix(1),
  Dc: tensor([1, 2], [0, 0]),
  initial_state: tensor([1], [0]),
  ports: {
    inputs: [{ name: "y", role: "y", size: 1 }, { name: "u", role: "u_ff", size: 1 }],
    outputs: [{ name: "x_hat", role: "aux", size: 1 }],
  },
  provenance: {
    ts_observer: {
      observer_kind: "TSMeasuredObserver",
      plant_ref: { id: "plant", revision: 4 },
      measured_premises: ["z"],
      unmeasured_premises: [],
      measured_A_vertices: [[[-2]]],
      measured_B_vertices: [[[3]]],
      measured_C_vertices: [[[4]]],
      n_measured_rules: 1,
      L_i: [[[5]]],
    },
  },
};
const refs = {
  pdc_ref: { id: pdc.id, revision: pdc.revision },
  observer_ref: { id: observer.id, revision: observer.revision },
} satisfies ComposePdcObserverPayload;

test("05H: CPython-backed Worker resolves exact controller references, preserves passivity and carries the nominal result", async () => {
  const client = new PyodideEngineClient({
    storeOptions: { idbFactory: new InMemoryIDBFactory(), dbName: "cpp-pdc-compose" },
    workerFactory: () => createMessageChannelWorkerTransport({ pyodideLoader: cpythonLoader }),
  });
  let revision = 0;
  const ctx = (project_id = projectId) => ({
    request_id: `compose-${++revision}`, project_id, project_revision: revision,
  });
  const call = (payload: ComposePdcObserverPayload) => client.composePdcObserver(ctx(), payload);
  try {
    const caps = await client.init();
    assert.ok(caps.operations.includes(operation));
    assert.equal(caps.maturity[operation], "beta");
    await client.registerObject(projectId, pdc.id, pdc.revision, pdc, { kind: pdc.kind });
    await client.registerObject(projectId, observer.id, observer.revision, observer, { kind: observer.kind });
    await client.registerObject(projectId, pdc.id, pdc.revision + 1, { ...pdc, revision: pdc.revision + 1, K_i: [matrix(777)] });

    const viaRefs = await call(refs);
    assert.equal(viaRefs.status, "warning", JSON.stringify(viaRefs.error));
    assert.ok(viaRefs.result);
    const c = viaRefs.result.controller;
    // A − LC − BK = −2 − 5·4 − 3·6. No calculation is performed by the bridge.
    assert.deepEqual([c.Ac.data, c.Bc.data, c.Cc.data, c.Dc.data], [[-40], [5], [6], [0]]);
    assert.equal(c.interconnection_scheme, "observer_based");
    assert.equal(c.provenance.ts_observer_pdc_composite.closed_loop_verified, false);
    assert.match(viaRefs.result.separation_warning, /separação/iu);
    assert.equal(await client.getObject(projectId, c.id, c.revision), null);

    const mixed = await call({ pdc: { ...pdc, feedback_sign: "positive" }, observer_ref: refs.observer_ref });
    assert.deepEqual(mixed.result?.controller.Ac.data, [-4]);

    const wrongRev = await call({ ...refs, pdc_ref: { ...refs.pdc_ref, revision: 99 } });
    assert.equal(wrongRev.error?.code, "VALIDATION_ERROR");
    const crossProject = await client.composePdcObserver(ctx("unrelated-project"), refs);
    assert.equal(crossProject.error?.code, "VALIDATION_ERROR");
    const wrongKind = await call({ ...refs, pdc_ref: refs.observer_ref });
    assert.equal(wrongKind.error?.code, "UNSUPPORTED_MODEL");
    const ambiguous = await client.execute({
      ...ctx(), api_version: RPC_API_VERSION, operation, payload: { ...refs, pdc },
      options: {}, timeout_policy: { hard_timeout_ms: 10000 },
    });
    assert.equal(ambiguous.error?.code, "VALIDATION_ERROR");

    assert.deepEqual((await client.getObject(projectId, pdc.id, pdc.revision))?.K_i, [matrix(6)]);
  } finally {
    client.dispose();
  }
});

test("05H: Mock reports beta routing and typed refusal, never a composed controller", async () => {
  const client = new MockWorkerAdapter({ storeOptions: { idbFactory: new InMemoryIDBFactory(), dbName: "mock-pdc-compose" }, latencyMs: 0 });
  let revision = 0;
  const call = (payload: ComposePdcObserverPayload) => client.composePdcObserver(
    { request_id: `mock-${++revision}`, project_id: projectId, project_revision: revision },
    payload,
  );
  try {
    const caps = await client.init();
    assert.ok(caps.operations.includes(operation));
    assert.equal(caps.maturity[operation], "beta");
    await client.registerObject(projectId, pdc.id, pdc.revision, pdc, { kind: pdc.kind });
    await client.registerObject(projectId, observer.id, observer.revision, observer, { kind: observer.kind });
    const valid = await call(refs);
    assert.equal(valid.status, "failure");
    assert.equal(valid.error?.code, "SOLVER_UNAVAILABLE");
    assert.equal(valid.result, null);
    const rejected = await call({ ...refs, pdc_ref: refs.observer_ref });
    assert.equal(rejected.error?.code, "UNSUPPORTED_MODEL");
    assert.equal(rejected.result, null);
  } finally {
    client.dispose();
  }
});
