/** F7 transport, exact refs, cancellation and archive checks against the independent F9 fixture. */
import { readFileSync } from "node:fs";
import assert from "node:assert/strict";
import test from "node:test";

import { MockWorkerAdapter } from "../../../web/bridge/mock_adapter.ts";
import {
  EXPERIMENT_OPERATIONS, RPC_API_VERSION, sha256Hex,
  type ExperimentDefinitionDto, type RpcRequest, type RpcResponse,
} from "../../../web/bridge/protocol.ts";
import { PyodideEngineClient } from "../../../web/bridge/pyodide_client.ts";
import { IndexedDBProjectStore, InMemoryIDBFactory } from "../../../web/storage/indexeddb_store.ts";
import { materializePayloadReferences } from "../../../web/worker/payload_references.ts";
import { WorkerModelStore } from "../../../web/worker/model_store.ts";
import { createMessageChannelWorkerTransport } from "../../../web/worker/pyodide_worker.ts";
import { cpythonLoader } from "./cpython_runtime.mjs";

const project = "phase-16-worker";
const tensor = (shape: number[], data: number[]) => ({ shape, dtype: "float64", order: "C", data });
const mat = (v: number) => tensor([1, 1], [v]);
const names = { state_names: ["x"], input_names: ["u"], output_names: ["y"] };
const plant = {
  ...names, kind: "StateSpace", schema_version: "1.0.0", id: "plant", revision: 2, dt: 1,
  matrices: { A: mat(0.5), B: mat(1), C: mat(1), D: mat(0) },
  units: { time: "s", states: ["y"], inputs: ["u"], outputs: ["y"] },
  provenance: { source: "independent test fixture" },
};
const newer = { ...plant, revision: 3, matrices: { ...plant.matrices, A: mat(0.95) } };
const explant = { ...plant, id: "variant", revision: 1, matrices: { ...plant.matrices, B: mat(2) } };
const ref = <K extends string>(o: { id: string; revision: number }, kind: K) =>
  ({ id: o.id, revision: o.revision, kind });
const controller = (id: string, gain: number) => ({
  id, revision: 1, kind: "DynamicController", schema_version: "1.0.0", dt: 1,
  feedback_sign: "negative", interconnection_scheme: "error_feedback",
  Ac: tensor([0, 0], []), Bc: tensor([0, 1], []), Cc: tensor([1, 0], []), Dc: mat(gain),
  initial_state: tensor([0], []), state_names: [], ports: {
    inputs: [{ name: "e", role: "error", size: 1 }],
    outputs: [{ name: "u", role: "u", size: 1 }],
  },
  provenance: { source: "independent test fixture" },
});
const a = controller("p025", 0.25);
const b = controller("p05", 0.5);
const definition: ExperimentDefinitionDto = {
  id: "comparison", revision: 1, kind: "ExperimentDefinition", schema_version: "1.0.0", dt: 1,
  n_steps: 3, metrics_version: "1.0.0", units: { output: "y", input: "u" },
  plant_ref: ref(plant, "StateSpace"),
  controller_refs: [ref(a, "DynamicController"), ref(b, "DynamicController")],
  scenarios: [{ id: "nominal", x0: [0], reference: { initial: 0, final: 1, index: 0 },
    requirements: [{ metric: "peak_u", sense: "upper", limit: 0.26, tolerance: 0 }] }],
};
const fromOracle = readFileSync("contracts/fixtures/phase16/scalar-cases.json", "utf8");
const checksum = readFileSync("contracts/fixtures/phase16/checksums.sha256", "utf8").split(/\s+/u)[0];
assert.equal(sha256Hex(fromOracle), checksum);
const oracle = JSON.parse(fromOracle).cases;
const responseFixture = {
  experiment: definition,
  result: {
    id: "fixture-result", revision: 1, kind: "ExperimentResult", schema_version: "1.0.0",
    definition_ref: ref(definition, "ExperimentDefinition"), engine_version: "independent F9 analytic fixture",
    metrics_version: "1.0.0",
    cells: [a, b].map((item, i) => {
      const { series, metrics } = oracle[i];
      return {
        scenario_id: "nominal", plant_ref: definition.plant_ref, controller_ref: ref(item, "DynamicController"),
        status: "success", series, metrics: {
          iae: metrics.iae, peak_u: metrics.peak_u, peak_v: metrics.peak_v,
          overshoot_percent: metrics.overshoot_pct, settling_time: metrics.settling_s,
        },
        diagnostics: [], requirements: [{
          metric: "peak_u", status: i === 0 ? "met" : "not_met", value: metrics.peak_u,
          reason: "independent hand-worked sample",
        }],
      };
    }),
  },
};

function context(revision: number, projectId = project) {
  return { request_id: `request-${projectId}-${revision}`, project_id: projectId, project_revision: revision };
}
async function registerSources(client: MockWorkerAdapter | PyodideEngineClient) {
  for (const source of [plant, newer, explant, a, b]) {
    await client.registerObject(project, source.id, source.revision, source);
  }
}

test("Phase 16 only freezes archived source revisions in persistent storage and Worker cache", async () => {
  const worker = new WorkerModelStore();
  const store = new IndexedDBProjectStore({ dbName: "phase16-source-freeze", idbFactory: new InMemoryIDBFactory() });
  const config: ExperimentDefinitionDto = { ...definition, scenarios: [
    ...definition.scenarios, { ...definition.scenarios[0], id: "variant", plant_ref: ref(explant, "StateSpace") },
  ] };
  const main = [plant, explant, a, b];
  const changed = (source: typeof main[number]) => ({ ...source, provenance: { source: "changed" } });
  for (const source of main) {
    worker.put(project, source.id, source.revision, source);
    await store.putObject(project, source.id, source.revision, source);
  }
  // Legacy callers can still overwrite when the reference is not used by an archive.
  worker.put(project, newer.id, newer.revision, newer);
  worker.put(project, newer.id, newer.revision, changed(newer));
  await store.putObject(project, newer.id, newer.revision, newer);
  await store.putObject(project, newer.id, newer.revision, changed(newer));
  worker.put(project, config.id, config.revision, config);
  await store.putObject(project, config.id, config.revision, config);
  for (const source of main) {
    assert.throws(() => worker.put(project, source.id, source.revision, changed(source)), /imutável/);
    await assert.rejects(store.putObject(project, source.id, source.revision, changed(source)), /imutável/);
    await assert.rejects(store.validateObjectRegistration(project, source.id, source.revision, changed(source)), /imutável/);
    worker.put(project, source.id, source.revision, structuredClone(source));
    await store.putObject(project, source.id, source.revision, structuredClone(source));
    const next = { ...changed(source), revision: source.revision + 2 };
    worker.put(project, next.id, next.revision, next);
    await store.putObject(project, next.id, next.revision, next);
    worker.put("other", source.id, source.revision, source);
    worker.put("other", source.id, source.revision, changed(source));
    await store.putObject("other", source.id, source.revision, source);
    await store.putObject("other", source.id, source.revision, changed(source));
  }
  await assert.rejects(store.commitProjectRevision({
    project_id: project, project_revision: 1, objects: [
      { object_id: a.id, revision: a.revision, value: changed(a) },
    ],
  }), /imutável/);
  assert.deepEqual((await store.getObject(project, a.id, a.revision))?.value, a);
  assert.deepEqual(worker.get(project, a.id, a.revision)?.value, a);
  assert.equal(worker.delete(project, a.id, a.revision), false);
  const replayRequest = { project_id: project, operation: EXPERIMENT_OPERATIONS.run };
  const replayData = { experiment: config, plants: [plant, explant], controllers: [a, b] };
  const forged = { ...replayData, plants: [plant, changed(explant)] };
  assert.deepEqual(materializePayloadReferences(replayRequest, replayData, worker), replayData);
  assert.throws(() => materializePayloadReferences(replayRequest, forged, worker), /não coincide/);
  await assert.rejects(store.validateExperimentReplay(project, forged), /não coincide/);
  await assert.rejects(store.validateExperimentReplay(project, {
    ...replayData, experiment: { ...config, n_steps: 37 },
  }), /imutável/);
  assert.deepEqual(materializePayloadReferences({ ...replayRequest, project_id: "other" }, forged, worker), forged);
  await store.validateExperimentReplay("other", forged);

  const lru = new WorkerModelStore({ maxEntries: 3 });
  lru.put(project, plant.id, plant.revision, plant);
  lru.put(project, config.id, config.revision, config);
  lru.put(project, newer.id, newer.revision, newer);
  lru.get(project, config.id, config.revision); // Definition retained: source cannot be evicted before it.
  lru.put("other", a.id, a.revision, a);
  assert.equal(lru.has(project, plant.id, plant.revision), true);
  assert.equal(lru.has(project, config.id, config.revision), true);
  assert.equal(lru.has(project, newer.id, newer.revision), false);
});

test("Authoritative object commits refresh legacy same-revision and new refs in the Worker", async () => {
  const client = new PyodideEngineClient({
    storeOptions: { dbName: "phase16-committed-refresh", idbFactory: new InMemoryIDBFactory() },
    workerFactory: () => createMessageChannelWorkerTransport({ pyodideLoader: cpythonLoader }),
  });
  const stage = (item: Record<string, unknown> & { id: string; revision: number }) =>
    ({ object_id: item.id, revision: item.revision, value: item });
  const corrected = { ...plant, matrices: { ...plant.matrices, B: mat(3) } };
  const bad = { ...plant, matrices: { ...plant.matrices, B: mat(7) } };
  const phaseDefinition = { ...definition, id: "archive-before-plant-alphabetically" };
  try {
    await client.init();
    // Warm only the old plant; no getObject between commit and scientific RPC.
    await client.registerObject(project, plant.id, plant.revision, plant);
    const workerId = (await client.getWorkerStats()).worker_id;
    await client.commitProject(project, 1, { objects: [corrected, a, b, phaseDefinition].map(stage) });
    assert.equal((await client.getWorkerStats()).worker_id, workerId);
    const referenceOnly = await client.runExperiment(context(2), { experiment: phaseDefinition });
    assert.equal(referenceOnly.status, "success", JSON.stringify(referenceOnly.error));
    assert.equal(referenceOnly.result?.result.cells[0].series?.y[1], 0.75);
    assert.deepEqual(await client.getObject(project, plant.id, plant.revision), corrected);

    // An archive protects this source now; failed IDB batch must not touch RAM.
    const dropped = { ...explant, id: "rolled-back" };
    await assert.rejects(client.commitProject(project, 2, { objects: [stage(dropped), stage(bad)] }), /imutável/);
    assert.equal(await client.getObject(project, dropped.id, dropped.revision), null);
    assert.deepEqual(await client.getObject(project, plant.id, plant.revision), corrected);
    const good = await client.runExperiment(context(3), { experiment: phaseDefinition });
    assert.equal(good.status, "success");
    assert.equal(good.result?.result.cells[0].series?.y[1], 0.75);
  } finally {
    client.dispose();
  }
});

test("Phase 16 Worker/CPython uses exact historical refs and produces the same scientific cells as direct Python", async () => {
  const db = new InMemoryIDBFactory();
  const client = new PyodideEngineClient({
    storeOptions: { dbName: "phase16-cpython", idbFactory: db },
    workerFactory: () => createMessageChannelWorkerTransport({ pyodideLoader: cpythonLoader }),
  });
  const seen: string[] = [];
  const off = client.subscribeExperimentProgress(e => seen.push(e.progress.stage));
  try {
    const caps = await client.init();
    assert.equal(caps.maturity[EXPERIMENT_OPERATIONS.run], "beta");
    const pi = await client.buildExperimentPi(context(1), { kp: 0.25, ki: 0.1, dt: 1 });
    assert.equal(pi.status, "success", JSON.stringify(pi.error));
    assert.equal(pi.result?.controller.kind, "DynamicController");
    await registerSources(client);

    const runContext = context(2);
    const computed = await client.runExperiment(runContext, { experiment: definition });
    assert.equal(computed.status, "success", JSON.stringify(computed.error));
    const result = computed.result!.result;
    assert.deepEqual(result.cells.map(x => x.series?.y), oracle.slice(0, 2).map((item: { series: { y: number[] } }) => item.series.y));
    assert.deepEqual(seen, ["validating", "computing", "completed"]);
    assert.equal(await client.getObject(project, result.id, result.revision), null, "a run never starts an archive implicitly");

    // Direct CPython dispatcher call: no JS Worker, no reference materializer.
    const { pyodide } = await cpythonLoader({ indexURL: "", packages: [] });
    const direct = pyodide.pyimport!("control_lab.core.rpc") as { dispatch: (proxy: unknown) => RpcResponse };
    const inline = { experiment: definition, plants: [plant], controllers: [a, b] };
    const proxy = pyodide.toPy!({ ...runContext, api_version: RPC_API_VERSION,
      operation: EXPERIMENT_OPERATIONS.run, timeout_policy: { hard_timeout_ms: 30000 },
      options: {}, payload: inline });
    const directReply = direct.dispatch(proxy);
    proxy.destroy();
    assert.equal(directReply.status, "success");
    assert.deepEqual(result.cells, (directReply.result?.result as { cells: unknown }).cells);

    await client.registerObject(project, definition.id, definition.revision, definition);
    await client.registerObject(project, result.id, result.revision, result);
    await client.commitProject(project, 3);
    const snapshot = await client.exportProject(project);
    assert.equal(snapshot.objects.find(x => x.object_id === result.id)?.kind, "ExperimentResult");
    await client.resetWorker("phase-16-recovery");
    assert.deepEqual(await client.getObject(project, result.id, result.revision), result);
    assert.deepEqual(await client.getObject(project, definition.id, definition.revision), definition);
    await assert.rejects(
      client.registerObject(project, definition.id, definition.revision, { ...definition, n_steps: 9 }),
      /imutável/i,
    );
    await assert.rejects(client.registerObject(project, plant.id, plant.revision,
      { ...plant, matrices: newer.matrices }, { persistToIndexedDB: false }), /imutável/);
    assert.deepEqual(await client.getObject(project, plant.id, plant.revision), plant);
    const mismatchedInline = await client.runExperiment(context(4), {
      experiment: definition, plants: [{ ...plant, matrices: newer.matrices }], controllers: [a, b],
    });
    assert.equal(mismatchedInline.error?.code, "VALIDATION_ERROR");
    assert.match(mismatchedInline.error?.message ?? "", /não coincide/);
    const replay = await client.runExperiment(context(5), { experiment: definition });
    assert.deepEqual(replay.result?.result.cells, result.cells);
    assert.notEqual(replay.result?.result.id, result.id);
    const foreign = await client.runExperiment(context(6, "another-project"), { experiment: definition });
    assert.equal(foreign.error?.code, "VALIDATION_ERROR");
  } finally {
    off();
    client.dispose();
  }
});

test("Phase 16 Worker/CPython keeps candidate-major cells and the correct variant when one candidate fails", async () => {
  const client = new PyodideEngineClient({
    storeOptions: { dbName: "phase16-partial", idbFactory: new InMemoryIDBFactory() },
    workerFactory: () => createMessageChannelWorkerTransport({ pyodideLoader: cpythonLoader }),
  });
  try {
    await client.init();
    await registerSources(client);
    const unstable = controller("overflowing", 1e308);
    await client.registerObject(project, unstable.id, unstable.revision, unstable);
    const config: ExperimentDefinitionDto = {
      ...definition, controller_refs: [ref(a, "DynamicController"), ref(unstable, "DynamicController")],
      scenarios: [definition.scenarios[0], { ...definition.scenarios[0],
        id: "variant", plant_ref: ref(explant, "StateSpace") }],
    };
    const res = await client.runExperiment(context(1), { experiment: config });
    assert.equal(res.status, "warning", JSON.stringify(res.error));
    const cells = res.result!.result.cells;
    assert.deepEqual(cells.map(x => [x.controller_ref.id, x.scenario_id, x.plant_ref.id, x.status]), [
      [a.id, "nominal", plant.id, "success"], [a.id, "variant", explant.id, "success"],
      [unstable.id, "nominal", plant.id, "failure"], [unstable.id, "variant", explant.id, "failure"],
    ]);
    assert.ok(cells.slice(2).every(c => c.series === null && c.metrics === null));
  } finally { client.dispose(); }
});

test("Phase 16 Mock uses a pinned independent fixture, refuses unknown input, and cancels a superseded batch", async () => {
  const entry = {
    fixture_id: "manual-f9-pairs", data: {
      operation: EXPERIMENT_OPERATIONS.run, payload: { experiment: definition, plants: [plant], controllers: [a, b] },
      expected: responseFixture,
    },
  };
  const rawJson = JSON.stringify(entry);
  const client = new MockWorkerAdapter({
    latencyMs: 60, storeOptions: { idbFactory: new InMemoryIDBFactory(), dbName: "phase16-fixture" },
    experimentFixtures: { [entry.fixture_id]: { rawJson, expectedSha256: sha256Hex(rawJson) } },
  });
  const stages: string[] = [];
  const off = client.subscribeExperimentProgress(e => stages.push(e.request_id + ":" + e.progress.stage));
  try {
    await registerSources(client);
    const old1 = client.runExperiment(context(1), { experiment: definition }, { commitOnSuccess: true });
    await new Promise(resolve => setTimeout(resolve, 8));
    const response = await client.runExperiment(context(2), { experiment: definition });
    assert.equal(response.status, "success", JSON.stringify(response.error));
    assert.equal(response.diagnostics.fixture_only, true);
    assert.deepEqual(response.result, responseFixture);
    const old = await old1;
    assert.equal(old.status, "failure");
    assert.equal(old.result, null);
    assert.equal(client.getCommittedRevision(project), -1);
    assert.ok(!stages.includes(context(1).request_id + ":completed"));
    const unsupported = await client.runExperiment(context(3), { experiment: { ...definition, n_steps: 4 } });
    assert.equal(unsupported.error?.code, "SOLVER_UNAVAILABLE");
    assert.equal(unsupported.result, null);
  } finally { off(); client.dispose(); }
});

test("Phase 16 refuses a mismatched engine response before the archive transaction", async () => {
  const store = new IndexedDBProjectStore({ idbFactory: new InMemoryIDBFactory(), dbName: "phase16-invalid-proof" });
  const entry = {
    fixture_id: "wrong-cell", data: {
      operation: EXPERIMENT_OPERATIONS.run, payload: { experiment: definition, plants: [plant], controllers: [a, b] },
      expected: { ...responseFixture, result: { ...responseFixture.result, cells: [...responseFixture.result.cells].reverse() } },
    },
  };
  const rawJson = JSON.stringify(entry);
  const client = new MockWorkerAdapter({ store,
    experimentFixtures: { [entry.fixture_id]: { rawJson, expectedSha256: sha256Hex(rawJson) } },
  });
  try {
    await registerSources(client);
    const res: RpcResponse = await client.execute({
      ...context(1), api_version: RPC_API_VERSION, operation: EXPERIMENT_OPERATIONS.run,
      timeout_policy: { hard_timeout_ms: 1000 }, options: {}, payload: { experiment: definition },
    } satisfies RpcRequest, { commitOnSuccess: true, experimentId: "unsafe" });
    assert.equal(res.error?.code, "VALIDATION_ERROR");
    assert.equal(res.result, null);
    assert.deepEqual(await store.listExperiments(project), []);
  } finally { client.dispose(); }
});

test("Phase 16 CPython-backed Worker cancellation at validating cannot return or persist a result", async () => {
  const store = new IndexedDBProjectStore({ idbFactory: new InMemoryIDBFactory(), dbName: "phase16-cancel" });
  const client = new PyodideEngineClient({ store,
    workerFactory: () => createMessageChannelWorkerTransport({ pyodideLoader: cpythonLoader }),
  });
  try {
    await client.init();
    await registerSources(client);
    const progress: string[] = [];
    const off = client.subscribeExperimentProgress(e => {
      progress.push(e.progress.stage);
      if (e.progress.stage === "validating") void client.cancel(e.request_id);
    });
    const res = await client.runExperiment(context(1), { experiment: definition }, {
      commitOnSuccess: true, experimentId: "cancelled",
    });
    off();
    assert.equal(res.error?.code, "CANCELLED", JSON.stringify(res.error));
    assert.equal(res.result, null);
    assert.deepEqual(progress, ["validating"]);
    assert.deepEqual(await store.listExperiments(project), []);
  } finally { client.dispose(); }
});

test("Native TF refs are materialized and pinned by original kind and revision", async () => {
  const tf = {
    kind: "TransferFunction", schema_version: "1.0.0", id: "native-tf", revision: 1, dt: 1,
    variable: "z", poly_order: "descending", num: [[tensor([1], [1])]], den: [[tensor([2], [1, -0.5])]],
    units: { time: "s", inputs: ["u"], outputs: ["y"] }, provenance: {},
  };
  const archived = { ...definition, id: "archived-native-tf", plant_ref: ref(tf, "TransferFunction"),
    scenarios: definition.scenarios.map(s => ({ ...s, x0: [] })) };
  const worker = new WorkerModelStore();
  const store = new IndexedDBProjectStore({ dbName: "test-native-tf-pin", idbFactory: new InMemoryIDBFactory() });
  for (const obj of [tf, a, b, archived]) {
    worker.put(project, obj.id, obj.revision, obj);
    await store.putObject(project, obj.id, obj.revision, obj);
  }
  const req = { project_id: project, operation: EXPERIMENT_OPERATIONS.run };
  const replay = { experiment: archived };
  assert.deepEqual(materializePayloadReferences(req, replay, worker).plants, [tf]);
  const changed = { ...tf, num: [[tensor([1], [2])]] };
  assert.throws(() => worker.put(project, tf.id, tf.revision, changed), /imutável/);
  await assert.rejects(store.putObject(project, tf.id, tf.revision, changed), /imutável/);
  const forged = { ...replay, plants: [changed] };
  assert.throws(() => materializePayloadReferences(req, forged, worker), /não coincide/);
  await assert.rejects(store.validateExperimentReplay(project, forged), /não coincide/);
  const other = new WorkerModelStore();
  other.put(project, tf.id, tf.revision, tf);
  assert.throws(() => materializePayloadReferences(req, { experiment: { ...archived,
    plant_ref: ref(tf, "StateSpace") } }, other), /exige StateSpace/);
});
