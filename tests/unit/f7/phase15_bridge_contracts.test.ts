/**
 * F7 unit & CPython bridge round-trip tests for Phase 15 (WP-PH15-02):
 * - Typed RPC contracts & client methods for all 25 operations (13 new + 12 legacy)
 * - Reference resolution (resolvePayloadReferences / materializePayloadReferences)
 * - MockWorkerAdapter parity, conservative maturity, and ADR-013 passivity
 * - Real CPython bridge round-trip across Identification, Frequency SISO,
 *   Statespace, Core/IO (interconnect, CSV, passive .pvm LTI extraction),
 *   and TS Unmeasured Observer LMI + simulation.
 */
import test from "node:test";
import assert from "node:assert/strict";

import {
  type ControlLabEngineClient,
} from "../../../web/bridge/client.ts";
import { MockWorkerAdapter } from "../../../web/bridge/mock_adapter.ts";
import { PyodideEngineClient } from "../../../web/bridge/pyodide_client.ts";
import { ControlLabBridgeError } from "../../../web/bridge/protocol.ts";
import {
  IndexedDBProjectStore,
  InMemoryIDBFactory,
} from "../../../web/storage/indexeddb_store.ts";
import { WorkerModelStore } from "../../../web/worker/model_store.ts";
import {
  materializePayloadReferences,
  resolvePayloadReferences,
} from "../../../web/worker/payload_references.ts";
import { createMessageChannelWorkerTransport } from "../../../web/worker/pyodide_worker.ts";
import { cpythonLoader } from "./cpython_runtime.mjs";

function makeMockClient(dbName: string): MockWorkerAdapter {
  return new MockWorkerAdapter({
    store: new IndexedDBProjectStore({
      idbFactory: new InMemoryIDBFactory(),
      dbName,
    }),
    latencyMs: 0,
  });
}

function makeCpythonClient(dbName: string): PyodideEngineClient {
  return new PyodideEngineClient({
    storeOptions: {
      idbFactory: new InMemoryIDBFactory(),
      dbName,
    },
    workerFactory: () =>
      createMessageChannelWorkerTransport({
        pyodideLoader: cpythonLoader,
      }),
  });
}

function encodeUtf8Base64(text: string): string {
  const bytes = new TextEncoder().encode(text);
  let binary = "";
  for (let i = 0; i < bytes.length; i += 1) {
    binary += String.fromCharCode(bytes[i]);
  }
  return btoa(binary);
}

function decodeUtf8Base64(b64: string): string {
  const binary = atob(b64);
  const bytes = new Uint8Array(binary.length);
  for (let i = 0; i < binary.length; i += 1) {
    bytes[i] = binary.charCodeAt(i);
  }
  return new TextDecoder().decode(bytes);
}

function makeSimpleStateSpace(id: string, revision = 0, dt: number | null = null): Record<string, unknown> {
  return {
    kind: "StateSpace",
    schema_version: "1.0.0",
    id,
    revision,
    matrices: {
      A: { shape: [2, 2], dtype: "float64", order: "C", data: [0.0, 1.0, -2.0, -3.0] },
      B: { shape: [2, 1], dtype: "float64", order: "C", data: [0.0, 1.0] },
      C: { shape: [1, 2], dtype: "float64", order: "C", data: [1.0, 0.0] },
      D: { shape: [1, 1], dtype: "float64", order: "C", data: [0.0] },
    },
    dt,
    state_names: ["x1", "x2"],
    input_names: ["u1"],
    output_names: ["y1"],
    units: { time: "s", states: ["", ""], inputs: [""], outputs: [""] },
    provenance: { source: "phase15_f7_test" },
  };
}

function makeSimpleTf(id: string, revision = 0): Record<string, unknown> {
  return {
    kind: "TransferFunction",
    schema_version: "1.0.0",
    id,
    revision,
    dt: null,
    variable: "s",
    poly_order: "descending",
    input_names: ["u1"],
    output_names: ["y1"],
    num: [[{ shape: [1], dtype: "float64", order: "C", data: [1.0] }]],
    den: [[{ shape: [3], dtype: "float64", order: "C", data: [1.0, 2.0, 1.0] }]],
    units: { time: "s", inputs: [""], outputs: [""] },
    warnings: [],
    provenance: { source: "phase15_f7_test" },
  };
}

function makeSimpleDataset(id: string, revision = 0): Record<string, unknown> {
  const n = 120;
  const t: number[] = [];
  const u: number[] = [];
  const y: number[] = [];
  let state = 7;
  let yPrev = 0.0;
  for (let k = 0; k < n; k += 1) {
    state = (state * 1103515245 + 12345) & 0x7fffffff;
    const uk = ((state >> 16) & 1) === 0 ? 1.0 : -1.0;
    const yk = 0.7 * yPrev + 0.3 * (k > 0 ? u[k - 1] : 0.0);
    t.push(Number((k * 0.1).toFixed(4)));
    u.push(uk);
    y.push(yk);
    yPrev = yk;
  }
  return {
    kind: "Dataset",
    schema_version: "1.0.0",
    id,
    revision,
    dt: 0.1,
    t: { shape: [n], dtype: "float64", order: "C", data: t },
    u: { shape: [n, 1], dtype: "float64", order: "C", data: u },
    y: { shape: [n, 1], dtype: "float64", order: "C", data: y },
    input_names: ["u1"],
    output_names: ["y1"],
  };
}

test("F7-PH15-01 MockWorkerAdapter: all 25 Phase 15 typed client methods succeed with conservative maturity", async () => {
  const client = makeMockClient("f7_ph15_mock_all25");
  try {
    const caps = await client.init();
    const expectedPhase15Ops = [
      "identification.select_model_order",
      "identification.preprocess_dataset",
      "identification.split_train_validation",
      "identification.check_persistence_of_excitation",
      "identification.generate_prbs",
      "frequency.design_pid",
      "frequency.design_lead",
      "frequency.design_lag",
      "frequency.design_lead_lag",
      "io.extract_lti_from_pvm",
      "io.dataset_to_csv",
      "io.import_pvm",
      "core.interconnect",
      "optimization.ts_unmeasured_observer_lmi",
      "fuzzy.derive_ts_unmeasured_observer_spec",
      "fuzzy.simulate_ts_unmeasured_observer",
      "statespace.design_pole_placement",
      "statespace.design_lqi",
      "statespace.design_kalman",
      "statespace.discretize_zoh",
      "statespace.check_pbh",
      "statespace.gramians",
      "statespace.solve_care",
      "statespace.solve_dare",
      "statespace.solve_lyapunov",
      "statespace.solve_sylvester",
    ];
    for (const op of expectedPhase15Ops) {
      assert.ok(caps.operations.includes(op), `Missing operation ${op} in MockWorkerAdapter capabilities`);
      assert.equal(caps.maturity[op], "beta", `Expected conservative beta maturity for ${op}`);
    }

    const projectId = "proj-ph15-mock";
    let rev = 1;
    const ctx = (tag: string) => ({
      request_id: `req-${tag}`,
      project_id: projectId,
      project_revision: rev++,
    });

    const plant = makeSimpleStateSpace("ss-plant", 0);
    const tfPlant = makeSimpleTf("tf-plant", 0);
    const ds = makeSimpleDataset("ds-main", 0);
    const ctrl = {
      kind: "StateFeedbackController",
      schema_version: "1.0.0",
      id: "ctrl-fb",
      revision: 0,
      K: { shape: [1, 2], dtype: "float64", order: "C", data: [1.0, 1.0] },
    };
    const tsModel = {
      kind: "ts_partially_observed",
      schema_version: "1.0.0",
      id: "ts-obs",
      revision: 0,
      dt: null,
    };

    await client.registerObject(projectId, "ss-plant", 0, plant, { kind: "StateSpace" });
    await client.registerObject(projectId, "tf-plant", 0, tfPlant, { kind: "TransferFunction" });
    await client.registerObject(projectId, "ds-main", 0, ds, { kind: "Dataset" });
    await client.registerObject(projectId, "ctrl-fb", 0, ctrl, { kind: "StateFeedbackController" });
    await client.registerObject(projectId, "ts-obs", 0, tsModel, { kind: "ts_partially_observed" });

    // 1–5: Identification
    const prbs = await client.generatePrbs(ctx("prbs"), { n_samples: 64, dt: 0.1, seed: 42 });
    assert.equal(prbs.status, "success");
    assert.equal(prbs.result?.n_samples, 64);

    const pe = await client.checkPersistenceOfExcitation(ctx("pe"), {
      dataset_ref: { id: "ds-main", revision: 0 },
      order: 4,
    });
    assert.equal(pe.status, "success");
    assert.equal(pe.result?.is_persistently_exciting, true);

    const pre = await client.preprocessDataset(ctx("pre"), {
      dataset_ref: { id: "ds-main", revision: 0 },
      detrend_mode: "mean",
      normalize: true,
    });
    assert.equal(pre.status, "success");
    assert.ok(pre.result?.dataset);

    const split = await client.splitTrainValidation(ctx("split"), {
      dataset_ref: { id: "ds-main", revision: 0 },
      train_ratio: 0.7,
    });
    assert.equal(split.status, "success");
    assert.ok(split.result?.train_dataset && split.result?.val_dataset);

    const sel = await client.selectModelOrder(ctx("sel"), {
      train_dataset_ref: { id: "ds-main", revision: 0 },
      family: "arx",
      criterion: "bic",
    });
    assert.equal(sel.status, "success");
    assert.ok(Array.isArray(sel.result?.candidates) && sel.result.candidates.length > 0);

    // 6–9: Frequency SISO
    const pid = await client.designPid(ctx("pid"), { plant_ref: { id: "tf-plant", revision: 0 }, target_phase_margin_deg: 60 });
    assert.equal(pid.status, "success");
    assert.ok(pid.result?.controller);

    const lead = await client.designLead(ctx("lead"), { plant_ref: { id: "tf-plant", revision: 0 }, target_phase_margin_deg: 55 });
    assert.equal(lead.status, "success");
    assert.ok(lead.result?.controller);

    const lag = await client.designLag(ctx("lag"), { plant_ref: { id: "tf-plant", revision: 0 }, dc_gain_boost: 5 });
    assert.equal(lag.status, "success");
    assert.ok(lag.result?.controller);

    const leadLag = await client.designLeadLag(ctx("leadlag"), { plant_ref: { id: "tf-plant", revision: 0 }, mode: "lead_lag" });
    assert.equal(leadLag.status, "success");
    assert.ok(leadLag.result?.controller);

    // 10–19: Statespace legacy
    const pp = await client.designPolePlacement(ctx("pp"), { plant_ref: { id: "ss-plant", revision: 0 }, poles: [-2, -3] });
    assert.equal(pp.status, "success");
    assert.ok(pp.result?.K);

    const lqi = await client.designLqi(ctx("lqi"), {
      plant_ref: { id: "ss-plant", revision: 0 },
      Q: [[1, 0], [0, 1]],
      R: [[1]],
    });
    assert.equal(lqi.status, "success");
    assert.ok(lqi.result?.K);

    const kal = await client.designKalman(ctx("kalman"), {
      plant_ref: { id: "ss-plant", revision: 0 },
      Qn: [[0.1, 0], [0, 0.1]],
      Rn: [[0.01]],
    });
    assert.equal(kal.status, "success");
    assert.ok(kal.result?.L);

    const zoh = await client.discretizeZoh(ctx("zoh"), { plant_ref: { id: "ss-plant", revision: 0 }, dt: 0.05 });
    assert.equal(zoh.status, "success");
    assert.equal(zoh.result?.dt, 0.05);

    const pbh = await client.checkPbh(ctx("pbh"), { plant_ref: { id: "ss-plant", revision: 0 } });
    assert.equal(pbh.status, "success");
    assert.equal(pbh.result?.controllable, true);

    const gram = await client.computeGramians(ctx("gram"), { plant_ref: { id: "ss-plant", revision: 0 }, kind: "both" });
    assert.equal(gram.status, "success");
    assert.ok(gram.result?.Wc && gram.result?.Wo);

    const care = await client.solveCare(ctx("care"), {
      plant_ref: { id: "ss-plant", revision: 0 },
      Q: [[1, 0], [0, 1]],
      R: [[1]],
    });
    assert.equal(care.status, "success");
    assert.ok(care.result?.P);

    const dare = await client.solveDare(ctx("dare"), {
      A: [[0.9, 0.1], [0.0, 0.8]],
      B: [[0.0], [1.0]],
      Q: [[1, 0], [0, 1]],
      R: [[1]],
    });
    assert.equal(dare.status, "success");
    assert.ok(dare.result?.P);

    const lyap = await client.solveLyapunov(ctx("lyap"), {
      plant_ref: { id: "ss-plant", revision: 0 },
      Q: [[1, 0], [0, 1]],
    });
    assert.equal(lyap.status, "success");
    assert.ok(lyap.result?.P || lyap.result?.X);

    const sylv = await client.solveSylvester(ctx("sylv"), {
      A: [[-2, 0], [0, -3]],
      B: [[-1, 0], [0, -4]],
      Q: [[1, 0], [0, 1]],
    });
    assert.equal(sylv.status, "success");
    assert.ok(sylv.result?.X);

    // 20–23: Core / IO (strictly passive ADR-013 on PVM)
    const inter = await client.interconnectModels(ctx("inter"), {
      plant_ref: { id: "ss-plant", revision: 0 },
      controller_ref: { id: "ctrl-fb", revision: 0 },
      sign_convention: "negative",
    });
    assert.equal(inter.status, "success");
    assert.ok(inter.result?.closed_loop);

    const pvmB64 = encodeUtf8Base64(JSON.stringify({ version: "1.0.0", metadata: { name: "test" }, graph: { nodes: [], connections: [] }, codeContext: { code: "" } }));
    const impPvm = await client.importPvm(ctx("imppvm"), { bytes_base64: pvmB64 });
    assert.equal(impPvm.status, "success");
    assert.equal(impPvm.result?.code_executed, false);
    assert.equal(impPvm.assumptions.code_executed, false);

    const extPvm = await client.extractLtiFromPvm(ctx("extpvm"), { bytes_base64: pvmB64 });
    assert.equal(extPvm.status, "success");
    assert.equal(extPvm.result?.code_executed, false);
    assert.equal(extPvm.assumptions.code_executed, false);
    assert.ok(extPvm.result?.model);

    const csv = await client.datasetToCsv(ctx("csv"), { dataset_ref: { id: "ds-main", revision: 0 } });
    assert.equal(csv.status, "success");
    assert.ok(typeof csv.result?.csv_text === "string" && csv.result.csv_text.includes("t,u1,y1"));

    // 24–26: TS Unmeasured Observer (spec derivation + LMI + simulation)
    const spec = await client.deriveTsUnmeasuredObserverSpec(ctx("tsspec"), {
      ts_model_ref: { id: "ts-obs", revision: 0 },
      method: "dmvt_nonlinearity",
    });
    assert.equal(spec.status, "success");
    assert.equal(spec.result?.method, "dmvt_nonlinearity");
    assert.equal(spec.result?.n_measured_rules, 2);
    assert.equal(spec.result?.code_executed, false);

    const lmi = await client.solveTsUnmeasuredObserverLmi(ctx("tslmi"), {
      ts_model_ref: { id: "ts-obs", revision: 0 },
      alpha: 0.2,
    });
    assert.equal(lmi.status, "success");
    assert.equal(lmi.result?.solved, true);
    assert.ok(Array.isArray(lmi.result?.L_i));
    assert.equal(lmi.result?.observer_controller?.kind, "DynamicController");
    assert.equal(lmi.result?.observer_controller?.interconnection_scheme, "observer_based");
    assert.ok(lmi.result?.observer_controller_ref);

    const sim = await client.simulateTsUnmeasuredObserver(ctx("tssim"), {
      ts_model_ref: { id: "ts-obs", revision: 0 },
      observer_gains: [[[3.0], [2.0]], [[3.5], [2.2]]],
      x0: [1.0, 0.0],
      x_hat0: [0.0, 0.0],
      t_span: [0.0, 2.0],
      dt: 0.05,
    });
    assert.equal(sim.status, "success");
    assert.equal(sim.result?.converged, true);
    assert.ok(Array.isArray(sim.result?.error_norm));
  } finally {
    client.dispose();
  }
});

test("F7-PH15-02 resolvePayloadReferences: resolves all Phase 15 reference keys and rejects conflicts", () => {
  assert.equal(resolvePayloadReferences, materializePayloadReferences);

  const store = new WorkerModelStore();
  const projectId = "proj-ref-15";
  const ds = makeSimpleDataset("ds-tr", 1);
  const dsVal = makeSimpleDataset("ds-va", 2);
  const ss = makeSimpleStateSpace("ss-1", 0);
  const tf = makeSimpleTf("tf-1", 0);
  const ctrl = { kind: "StateFeedbackController", schema_version: "1.0.0", id: "k-1", revision: 0 };
  const ts = { kind: "ts_partially_observed", schema_version: "1.0.0", id: "ts-1", revision: 1 };

  store.put(projectId, "ds-tr", 1, ds, { kind: "Dataset" });
  store.put(projectId, "ds-va", 2, dsVal, { kind: "Dataset" });
  store.put(projectId, "ss-1", 0, ss, { kind: "StateSpace" });
  store.put(projectId, "tf-1", 0, tf, { kind: "TransferFunction" });
  store.put(projectId, "k-1", 0, ctrl, { kind: "StateFeedbackController" });
  store.put(projectId, "ts-1", 1, ts, { kind: "ts_partially_observed" });

  // select_model_order with train_dataset_ref + val_dataset_ref
  const rSel = resolvePayloadReferences(
    { operation: "identification.select_model_order", project_id: projectId },
    { train_dataset_ref: { id: "ds-tr", revision: 1 }, val_dataset_ref: { id: "ds-va", revision: 2 }, family: "arx" },
    store,
  );
  assert.deepEqual(rSel.dataset, ds);
  assert.deepEqual(rSel.val_dataset, dsVal);
  assert.equal("train_dataset_ref" in rSel, false);
  assert.equal("val_dataset_ref" in rSel, false);

  // preprocess_dataset, split_train_validation, check_persistence_of_excitation, io.dataset_to_csv
  for (const op of [
    "identification.preprocess_dataset",
    "identification.split_train_validation",
    "identification.check_persistence_of_excitation",
    "io.dataset_to_csv",
  ]) {
    const res = resolvePayloadReferences(
      { operation: op, project_id: projectId },
      { dataset_ref: { id: "ds-tr", revision: 1 } },
      store,
    );
    assert.deepEqual(res.dataset, ds);
    assert.equal("dataset_ref" in res, false);
  }

  // frequency.design_* with plant_ref and model_ref
  for (const op of [
    "frequency.design_pid",
    "frequency.design_lead",
    "frequency.design_lag",
    "frequency.design_lead_lag",
  ]) {
    const res = resolvePayloadReferences(
      { operation: op, project_id: projectId },
      { model_ref: { id: "tf-1", revision: 0 } },
      store,
    );
    assert.deepEqual(res.plant, tf);
    assert.equal("model_ref" in res, false);
  }

  // core.interconnect with BOTH plant_ref and controller_ref
  const rInter = resolvePayloadReferences(
    { operation: "core.interconnect", project_id: projectId },
    { plant_ref: { id: "ss-1", revision: 0 }, controller_ref: { id: "k-1", revision: 0 } },
    store,
  );
  assert.deepEqual(rInter.plant, ss);
  assert.deepEqual(rInter.controller, ctrl);
  assert.equal("plant_ref" in rInter, false);
  assert.equal("controller_ref" in rInter, false);

  // TS unmeasured observer with ts_model_ref / plant_ref / model_ref
  for (const op of [
    "fuzzy.derive_ts_unmeasured_observer_spec",
    "optimization.ts_unmeasured_observer_lmi",
    "fuzzy.simulate_ts_unmeasured_observer",
  ]) {
    for (const refKey of ["ts_model_ref", "plant_ref", "model_ref"] as const) {
      const res = resolvePayloadReferences(
        { operation: op, project_id: projectId },
        { [refKey]: { id: "ts-1", revision: 1 } },
        store,
      );
      assert.deepEqual(res.ts_model, ts);
      assert.equal(refKey in res, false);
    }
  }

  // user_defined delta_A_vertices coexists cleanly with ts_model_ref
  const rSpecUser = resolvePayloadReferences(
    { operation: "fuzzy.derive_ts_unmeasured_observer_spec", project_id: projectId },
    {
      ts_model_ref: { id: "ts-1", revision: 1 },
      method: "user_defined",
      delta_A_vertices: [[[0, 0], [0, 0.1]]],
    },
    store,
  );
  assert.deepEqual(rSpecUser.ts_model, ts);
  assert.equal(rSpecUser.method, "user_defined");

  // Conflict rejection: ts_model_ref + A_vertices simultaneously
  for (const op of [
    "fuzzy.derive_ts_unmeasured_observer_spec",
    "optimization.ts_unmeasured_observer_lmi",
  ]) {
    assert.throws(
      () =>
        resolvePayloadReferences(
          { operation: op, project_id: projectId },
          { ts_model_ref: { id: "ts-1", revision: 1 }, A_vertices: [[[-1]]] },
          store,
        ),
      (err: unknown) => err instanceof ControlLabBridgeError && err.code === "VALIDATION_ERROR",
    );
  }
});

test("F7-PH15-03 CPython round-trip: Identification pipeline + CSV + Frequency SISO design", async () => {
  const client: ControlLabEngineClient & PyodideEngineClient = makeCpythonClient(
    "f7_ph15_cpython_id_freq",
  );
  try {
    await client.init();
    const projectId = "proj-ph15-id-freq";
    let rev = 1;
    const ctx = (tag: string) => ({
      request_id: `req-${tag}`,
      project_id: projectId,
      project_revision: rev++,
    });

    // 1. generate_prbs -> check_persistence_of_excitation
    const prbsResp = await client.generatePrbs(ctx("prbs"), {
      n_samples: 180,
      dt: 0.1,
      register_length: 7,
      seed: 123,
      dataset_id: "prbs_ph15",
    });
    assert.equal(prbsResp.status, "success", JSON.stringify(prbsResp.error));
    assert.ok(prbsResp.result && Array.isArray(prbsResp.result.u));
    const uPrbs = prbsResp.result.u as number[];
    assert.equal(uPrbs.length, 180);

    const peResp = await client.checkPersistenceOfExcitation(ctx("pe"), {
      u: uPrbs,
      order: 4,
    });
    assert.ok(
      peResp.status === "success" || peResp.status === "warning",
      JSON.stringify(peResp.error),
    );
    assert.equal(peResp.result?.is_persistently_exciting, true);

    // Build synthetic 1st-order ARX output from PRBS
    const ySyn: number[] = [];
    let yPrev = 0.0;
    for (let k = 0; k < uPrbs.length; k += 1) {
      const yk = 0.72 * yPrev + 0.28 * (k > 0 ? uPrbs[k - 1] : 0.0);
      ySyn.push(yk);
      yPrev = yk;
    }

    // 2. preprocess_dataset -> split_train_validation -> select_model_order -> dataset_to_csv
    const preResp = await client.preprocessDataset(ctx("pre"), {
      u: uPrbs,
      y: ySyn,
      dt: 0.1,
      detrend_mode: "mean",
      normalize: false,
    });
    assert.equal(preResp.status, "success", JSON.stringify(preResp.error));
    assert.ok(preResp.result?.dataset);

    const splitResp = await client.splitTrainValidation(ctx("split"), {
      dataset: preResp.result.dataset,
      train_ratio: 0.7,
    });
    assert.equal(splitResp.status, "success", JSON.stringify(splitResp.error));
    assert.ok(splitResp.result?.train_dataset && splitResp.result?.val_dataset);

    const selResp = await client.selectModelOrder(ctx("sel"), {
      train_dataset: splitResp.result.train_dataset,
      val_dataset: splitResp.result.val_dataset,
      family: "arx",
      criterion: "bic",
      na_range: [1, 2],
      nb_range: [1, 2],
      nk_range: [1],
    });
    assert.ok(
      selResp.status === "success" || selResp.status === "warning",
      JSON.stringify(selResp.error),
    );
    assert.ok(selResp.result && selResp.result.best_order && Array.isArray(selResp.result.candidates));

    const csvResp = await client.datasetToCsv(ctx("csv"), {
      dataset: splitResp.result.train_dataset,
      delimiter: ",",
      include_metadata_comments: true,
    });
    assert.equal(csvResp.status, "success", JSON.stringify(csvResp.error));
    assert.ok(csvResp.result && csvResp.result.csv_text.includes("t,u"));
    assert.equal(csvResp.result.media_type, "text/csv; charset=utf-8");

    // 3. Frequency SISO compensator design: design_pid & design_lead
    const tfPlant = makeSimpleTf("tf-ph15", 0);
    await client.registerObject(projectId, "tf-ph15", 0, tfPlant, { kind: "TransferFunction" });

    const pidResp = await client.designPid(ctx("pid"), {
      plant_ref: { id: "tf-ph15", revision: 0 },
      target_bandwidth: 2.0,
      target_phase_margin_deg: 60.0,
    });
    assert.ok(
      pidResp.status === "success" || pidResp.status === "warning",
      JSON.stringify(pidResp.error),
    );
    assert.ok(pidResp.result?.controller);

    const leadResp = await client.designLead(ctx("lead"), {
      plant_ref: { id: "tf-ph15", revision: 0 },
      target_phase_margin_deg: 55.0,
      target_omega_gc: 2.0,
    });
    assert.ok(
      leadResp.status === "success" || leadResp.status === "warning",
      JSON.stringify(leadResp.error),
    );
    assert.ok(leadResp.result?.controller);
  } finally {
    client.dispose();
  }
});

test("F7-PH15-04 CPython round-trip: Statespace parity, core.interconnect, passive PVM LTI extraction & TS Unmeasured Observer", async () => {
  const client: ControlLabEngineClient & PyodideEngineClient = makeCpythonClient(
    "f7_ph15_cpython_ss_io_ts",
  );
  try {
    await client.init();
    const projectId = "proj-ph15-ss-io-ts";
    let rev = 1;
    const ctx = (tag: string) => ({
      request_id: `req-${tag}`,
      project_id: projectId,
      project_revision: rev++,
    });

    const ssPlant = makeSimpleStateSpace("ss-ph15", 0);
    await client.registerObject(projectId, "ss-ph15", 0, ssPlant, { kind: "StateSpace" });

    // 1. Statespace: design_pole_placement, design_lqi, check_pbh, gramians, solve_care, discretize_zoh
    const ppResp = await client.designPolePlacement(ctx("pp"), {
      plant_ref: { id: "ss-ph15", revision: 0 },
      poles: [-3.0, -4.0],
    });
    assert.equal(ppResp.status, "success", JSON.stringify(ppResp.error));
    assert.ok(ppResp.result?.K || ppResp.result?.controller);

    const lqiResp = await client.designLqi(ctx("lqi"), {
      plant_ref: { id: "ss-ph15", revision: 0 },
      Q: [[1.0, 0.0], [0.0, 1.0]],
      R: [[1.0]],
      Q_i: [[1.0]],
    });
    assert.equal(lqiResp.status, "success", JSON.stringify(lqiResp.error));
    assert.ok(lqiResp.result?.K || lqiResp.result?.K_x);

    const pbhResp = await client.checkPbh(ctx("pbh"), {
      plant_ref: { id: "ss-ph15", revision: 0 },
    });
    assert.equal(pbhResp.status, "success", JSON.stringify(pbhResp.error));
    assert.equal(pbhResp.result?.controllable, true);
    assert.equal(pbhResp.result?.observable, true);

    const gramResp = await client.computeGramians(ctx("gram"), {
      plant_ref: { id: "ss-ph15", revision: 0 },
      kind: "both",
    });
    assert.equal(gramResp.status, "success", JSON.stringify(gramResp.error));
    assert.ok(gramResp.result?.Wc && gramResp.result?.Wo);

    const careResp = await client.solveCare(ctx("care"), {
      plant_ref: { id: "ss-ph15", revision: 0 },
      Q: [[1.0, 0.0], [0.0, 1.0]],
      R: [[1.0]],
    });
    assert.equal(careResp.status, "success", JSON.stringify(careResp.error));
    assert.ok(careResp.result?.P);

    const zohResp = await client.discretizeZoh(ctx("zoh"), {
      plant_ref: { id: "ss-ph15", revision: 0 },
      dt: 0.05,
    });
    assert.equal(zohResp.status, "success", JSON.stringify(zohResp.error));
    assert.ok(zohResp.result?.discrete_plant || zohResp.result?.model || zohResp.result?.Ad);

    // 2. core.interconnect with controller from pole placement
    const ppController = ppResp.result?.controller as Record<string, unknown>;
    assert.ok(ppController, "Expected controller DTO from pole placement");
    await client.registerObject(
      projectId,
      String(ppController.id),
      Number(ppController.revision ?? 0),
      ppController,
      { kind: String(ppController.kind) },
    );
    const interResp = await client.interconnectModels(ctx("inter"), {
      plant_ref: { id: "ss-ph15", revision: 0 },
      controller_ref: { id: String(ppController.id), revision: Number(ppController.revision ?? 0) },
      sign_convention: "negative",
    });
    assert.equal(interResp.status, "success", JSON.stringify(interResp.error));
    assert.ok(interResp.result?.closed_loop);

    // 3. io.export_pvm -> io.extract_lti_from_pvm (with ADR-013 passive check)
    const expPvm = await client.exportPvm(ctx("exppvm"), {
      plant_ref: { id: "ss-ph15", revision: 0 },
      name: "Phase15 LTI Roundtrip",
    });
    assert.ok(expPvm.result && expPvm.result.bytes_base64.length > 0);

    // Inject untrusted codeContext.code into PVM JSON to prove ADR-013 passive extraction never executes it
    const pvmObj = JSON.parse(decodeUtf8Base64(expPvm.result.bytes_base64)) as Record<string, unknown>;
    pvmObj.codeContext = { code: "raise RuntimeError('MUST_NEVER_EXECUTE_ADR_013')" };
    const poisonedB64 = encodeUtf8Base64(JSON.stringify(pvmObj));

    const extResp = await client.extractLtiFromPvm(ctx("extpvm"), {
      bytes_base64: poisonedB64,
    });
    assert.equal(extResp.status, "warning", JSON.stringify(extResp.error));
    assert.ok(extResp.result);
    assert.equal(extResp.result.code_executed, false);
    assert.equal(extResp.assumptions.code_executed, false);
    assert.equal(extResp.diagnostics.code_executed, false);
    assert.equal(extResp.result.n_states, 2);
    assert.equal(extResp.result.n_inputs, 1);
    assert.equal(extResp.result.n_outputs, 1);

    // 4. TS Unmeasured Observer LMI + simulation
    const aVerts = [
      [[-1.0, 1.0], [-2.0, -2.5]],
      [[-1.2, 1.0], [-1.8, -2.2]],
    ];
    const cVerts = [
      [[1.0, 0.0]],
      [[1.0, 0.0]],
    ];
    const lmiResp = await client.solveTsUnmeasuredObserverLmi(ctx("tslmi"), {
      A_vertices: aVerts,
      C_vertices: cVerts,
      lipschitz_bound: 0.1,
      alpha: 0.1,
      solve: true,
    });
    assert.ok(
      lmiResp.status === "success" || lmiResp.status === "warning",
      JSON.stringify(lmiResp.error),
    );
    assert.ok(lmiResp.result && lmiResp.result.solved === true);
    assert.ok(Array.isArray(lmiResp.result.L_i) && lmiResp.result.L_i.length === 2);

    const simResp = await client.simulateTsUnmeasuredObserver(ctx("tssim"), {
      A_vertices: aVerts,
      C_vertices: cVerts,
      observer_gains: lmiResp.result.L_i,
      x0: [0.8, -0.4],
      x_hat0: [0.0, 0.0],
      t_span: [0.0, 4.0],
      dt: 0.05,
    });
    assert.equal(simResp.status, "success", JSON.stringify(simResp.error));
    assert.ok(simResp.result);
    assert.equal(simResp.assumptions.code_executed, false);
    assert.ok(simResp.result.max_final_error < simResp.result.initial_error_norm);
  } finally {
    client.dispose();
  }
});

test("F7-PH15-05 MockWorkerAdapter: deriveTsUnmeasuredObserverSpec 3-mode parity and error rejections", async () => {
  const client = makeMockClient("f7_ph15_mock_ts_obs_spec");
  try {
    await client.init();
    const projectId = "proj-ph15-ts-obs-mock";
    let rev = 1;
    const ctx = (tag: string) => ({
      request_id: `req-${tag}`,
      project_id: projectId,
      project_revision: rev++,
    });

    const tsPart = {
      kind: "ts_partially_observed",
      schema_version: "1.0.0",
      id: "ts-4r",
      revision: 0,
      dt: null,
      vertices: [{}, {}, {}, {}],
      premise_availability: {
        mode: "partially_observed",
        measured_premises: ["z1"],
        unmeasured_premises: ["z2"],
        estimator_required_for_pdc: true,
      },
    };
    const tsPoly = {
      kind: "polytopic_uncertain",
      schema_version: "1.0.0",
      id: "ts-poly",
      revision: 0,
      dt: null,
    };

    await client.registerObject(projectId, "ts-4r", 0, tsPart, { kind: "ts_partially_observed" });
    await client.registerObject(projectId, "ts-poly", 0, tsPoly, { kind: "polytopic_uncertain" });

    // 1. All 3 supported methods succeed with structured spec + LMI DynamicController parity
    for (const method of ["dmvt_nonlinearity", "gradient_factorization", "user_defined"] as const) {
      const extra =
        method === "user_defined"
          ? {
              delta_A_vertices: [
                [[0.0, 0.0], [0.0, -0.2]],
                [[0.0, 0.0], [0.0, 0.2]],
              ],
            }
          : {};
      const specResp = await client.deriveTsUnmeasuredObserverSpec(ctx(`spec-${method}`), {
        ts_model_ref: { id: "ts-4r", revision: 0 },
        method,
        ...extra,
      });
      assert.equal(specResp.status, "success");
      assert.ok(specResp.result);
      assert.equal(specResp.result.method, method);
      assert.equal(specResp.result.n_plant_rules, 4);
      assert.equal(specResp.result.n_measured_rules, 2);
      assert.equal(specResp.result.measured_A_vertices.length, 2);
      assert.deepEqual(specResp.result.Am_vertices, specResp.result.measured_A_vertices);
      assert.deepEqual(specResp.result.Cm_vertices, specResp.result.measured_C_vertices);
      assert.deepEqual(specResp.result.measured_premises, ["z1"]);
      assert.deepEqual(specResp.result.unmeasured_premises, ["z2"]);
      assert.deepEqual(specResp.result.ts_model_ref, { id: "ts-4r", revision: 0 });
      assert.equal(specResp.result.code_executed, false);

      const lmiResp = await client.solveTsUnmeasuredObserverLmi(ctx(`lmi-${method}`), {
        ts_model_ref: { id: "ts-4r", revision: 0 },
        method,
        alpha: 0.15,
        observer_id: `obs-${method}`,
        ...extra,
      });
      assert.equal(lmiResp.status, "success");
      assert.ok(lmiResp.result);
      assert.equal(lmiResp.result.method, method);
      assert.equal(lmiResp.result.n_measured_rules, 2);
      assert.ok(Array.isArray(lmiResp.result.measured_A_vertices) && lmiResp.result.measured_A_vertices.length === 2);
      assert.ok(Array.isArray(lmiResp.result.delta_A_vertices) && lmiResp.result.delta_A_vertices.length === 2);
      const obsCtrl = lmiResp.result.observer_controller as Record<string, unknown>;
      assert.ok(obsCtrl);
      assert.equal(obsCtrl.kind, "DynamicController");
      assert.equal(obsCtrl.interconnection_scheme, "observer_based");
      assert.deepEqual(lmiResp.result.observer_controller_ref, { id: `obs-${method}`, revision: 0 });
      const prov = obsCtrl.provenance as Record<string, unknown>;
      assert.ok(prov && typeof prov.ts_observer === "object" && prov.ts_observer !== null);
    }

    // 2. Reject user_defined without delta_A_vertices -> VALIDATION_ERROR
    const badUser = await client.deriveTsUnmeasuredObserverSpec(ctx("bad-user"), {
      ts_model_ref: { id: "ts-4r", revision: 0 },
      method: "user_defined",
    });
    assert.equal(badUser.status, "failure");
    assert.equal(badUser.error?.code, "VALIDATION_ERROR");

    // 3. Reject invalid method -> VALIDATION_ERROR
    const badMethod = await client.deriveTsUnmeasuredObserverSpec(ctx("bad-method"), {
      ts_model_ref: { id: "ts-4r", revision: 0 },
      method: "unknown_mode" as unknown as "dmvt_nonlinearity",
    });
    assert.equal(badMethod.status, "failure");
    assert.equal(badMethod.error?.code, "VALIDATION_ERROR");

    // 4. Reject polytopic_uncertain -> UNSUPPORTED_MODEL
    const badPoly = await client.deriveTsUnmeasuredObserverSpec(ctx("bad-poly"), {
      ts_model_ref: { id: "ts-poly", revision: 0 },
      method: "dmvt_nonlinearity",
    });
    assert.equal(badPoly.status, "failure");
    assert.equal(badPoly.error?.code, "UNSUPPORTED_MODEL");
  } finally {
    client.dispose();
  }
});

test("F7-PH15-06 CPython round-trip: 4-rule partially observed TS plant (r_m = 2) -> derive spec (3 modes) -> LMI -> simulation", async () => {
  const client: ControlLabEngineClient & PyodideEngineClient = makeCpythonClient(
    "f7_ph15_cpython_ts_obs_4rule",
  );
  try {
    const caps = await client.init();
    assert.ok(caps.operations.includes("fuzzy.derive_ts_unmeasured_observer_spec"));
    assert.equal(caps.maturity["fuzzy.derive_ts_unmeasured_observer_spec"], "beta");

    const projectId = "proj-ph15-ts-obs-4r";
    let rev = 1;
    const ctx = (tag: string) => ({
      request_id: `req-${tag}`,
      project_id: projectId,
      project_revision: rev++,
    });

    // Derive a 4-rule partially observed TS plant: 1 measured premise (z1 = x1) + 1 unmeasured premise (z2 = x2) -> r_m = 2
    const sectorResp = await client.deriveTsSector(ctx("sector-4r"), {
      A_expr: [
        ["-2.0 - 0.3 * z1", "1.0"],
        ["-1.5", "-2.5 + 0.15 * z2"],
      ],
      B_expr: [["0.0"], ["1.0"]],
      C_expr: [["1.0", "0.0"]],
      D_expr: [["0.0"]],
      state_bounds: { x1: [-1.0, 1.0], x2: [-1.0, 1.0] },
      measured_states: { x1: true, x2: false },
      premises: [
        { name: "z1", expression: "x1", measured: true },
        { name: "z2", expression: "x2", measured: false },
      ],
      state_names: ["x1", "x2"],
      input_names: ["u1"],
      output_names: ["y1"],
      model_id: "ts-plant-4r",
    });
    assert.equal(sectorResp.status, "success", JSON.stringify(sectorResp.error));
    assert.ok(sectorResp.result);
    assert.equal(sectorResp.result.kind, "ts_partially_observed");
    assert.equal(sectorResp.result.num_rules, 4);

    const tsPlant = sectorResp.result.ts_state_space as Record<string, unknown>;
    await client.registerObject(projectId, "ts-plant-4r", 0, tsPlant, {
      kind: "ts_partially_observed",
    });

    // 1. deriveTsUnmeasuredObserverSpec across all 3 modes via ts_model_ref
    const specDmvt = await client.deriveTsUnmeasuredObserverSpec(ctx("spec-dmvt"), {
      ts_model_ref: { id: "ts-plant-4r", revision: 0 },
      method: "dmvt_nonlinearity",
    });
    assert.equal(specDmvt.status, "success", JSON.stringify(specDmvt.error));
    assert.ok(specDmvt.result);
    assert.equal(specDmvt.result.method, "dmvt_nonlinearity");
    assert.equal(specDmvt.result.n_plant_rules, 4);
    assert.equal(specDmvt.result.n_measured_rules, 2);
    assert.equal(specDmvt.result.measured_A_vertices.length, 2);
    assert.equal(specDmvt.result.code_executed, false);
    assert.deepEqual(specDmvt.result.measured_indices, [0]);
    assert.deepEqual(specDmvt.result.unmeasured_indices, [1]);

    const specGrad = await client.deriveTsUnmeasuredObserverSpec(ctx("spec-grad"), {
      ts_model_ref: { id: "ts-plant-4r", revision: 0 },
      method: "gradient_factorization",
    });
    assert.equal(specGrad.status, "success", JSON.stringify(specGrad.error));
    assert.ok(specGrad.result);
    assert.equal(specGrad.result.method, "gradient_factorization");
    assert.equal(specGrad.result.n_plant_rules, 4);
    assert.equal(specGrad.result.n_measured_rules, 2);

    const userDeltaA = [
      [[0.0, 0.0], [0.0, -0.3]],
      [[0.0, 0.0], [0.0, 0.3]],
    ];
    const specUser = await client.deriveTsUnmeasuredObserverSpec(ctx("spec-user"), {
      ts_model_ref: { id: "ts-plant-4r", revision: 0 },
      method: "user_defined",
      delta_A_vertices: userDeltaA,
    });
    assert.equal(specUser.status, "success", JSON.stringify(specUser.error));
    assert.ok(specUser.result);
    assert.equal(specUser.result.method, "user_defined");
    assert.equal(specUser.result.n_plant_rules, 4);
    assert.equal(specUser.result.n_measured_rules, 2);
    assert.equal(specUser.result.n_perturbations, 2);

    // Reject user_defined without delta_A_vertices in real CPython
    const badUserCpy = await client.deriveTsUnmeasuredObserverSpec(ctx("spec-user-bad"), {
      ts_model_ref: { id: "ts-plant-4r", revision: 0 },
      method: "user_defined",
    });
    assert.equal(badUserCpy.status, "failure");
    assert.equal(badUserCpy.error?.code, "VALIDATION_ERROR");

    // 2. solveTsUnmeasuredObserverLmi on the 4-rule plant -> r_m = 2 observer gains + DynamicController DTO
    const lmiResp = await client.solveTsUnmeasuredObserverLmi(ctx("lmi-4r"), {
      ts_model_ref: { id: "ts-plant-4r", revision: 0 },
      method: "dmvt_nonlinearity",
      alpha: 0.2,
      observer_id: "obs-4r-dmvt",
      solve: true,
    });
    assert.ok(
      lmiResp.status === "success" || lmiResp.status === "warning",
      JSON.stringify(lmiResp.error),
    );
    assert.ok(lmiResp.result);
    assert.equal(lmiResp.result.solved, true);
    assert.equal(lmiResp.result.n_rules, 2);
    assert.equal(lmiResp.result.n_measured_rules, 2);
    assert.ok(Array.isArray(lmiResp.result.L_i) && lmiResp.result.L_i.length === 2);

    const obsCtrl = lmiResp.result.observer_controller as Record<string, unknown>;
    assert.ok(obsCtrl, "Expected observer_controller DTO in LMI result");
    assert.equal(obsCtrl.kind, "DynamicController");
    assert.equal(obsCtrl.interconnection_scheme, "observer_based");
    assert.deepEqual(lmiResp.result.observer_controller_ref, { id: "obs-4r-dmvt", revision: 0 });
    const prov = obsCtrl.provenance as Record<string, unknown>;
    assert.ok(prov && typeof prov.ts_observer === "object" && prov.ts_observer !== null);

    // 3. simulateTsUnmeasuredObserver on the 4-rule plant with the synthesized r_m = 2 gains -> error converges
    const simResp = await client.simulateTsUnmeasuredObserver(ctx("sim-4r"), {
      ts_model_ref: { id: "ts-plant-4r", revision: 0 },
      method: "dmvt_nonlinearity",
      observer_gains: lmiResp.result.L_i,
      x0: [0.7, -0.6],
      x_hat0: [0.0, 0.0],
      t_span: [0.0, 5.0],
      dt: 0.02,
    });
    assert.equal(simResp.status, "success", JSON.stringify(simResp.error));
    assert.ok(simResp.result);
    assert.equal(simResp.result.converged, true);
    assert.ok(simResp.result.max_final_error < 1e-3);
    assert.ok(simResp.result.max_final_error < simResp.result.initial_error_norm);
  } finally {
    client.dispose();
  }
});
