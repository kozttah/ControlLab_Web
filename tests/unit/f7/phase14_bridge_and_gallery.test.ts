/**
 * F7 unit & CPython bridge round-trip tests for Phase 14:
 * - Typed TS/PDC .pvm export contracts (TPMT, FEMT, feedforward, integral, discrete)
 * - Typed Identification diagnostics contracts & MockWorkerAdapter parity
 * - Strictly passive Didactic Gallery .ctrlab loader (ADR-013)
 */
import test from "node:test";
import assert from "node:assert/strict";

import {
  type ControlLabEngineClient,
  type ExportPvmDiagnostics,
  type ExportPvmRpcResponse,
  type ExportTsPdcPvmPayload,
  type IdentificationDiagnosticsSummary,
  type InformationCriteriaDiagnostics,
  type PersistenceOfExcitationDiagnostics,
  type ResidualConfidenceDiagnostics,
  type TsPdcExportScenario,
} from "../../../web/bridge/client.ts";
import { MockWorkerAdapter } from "../../../web/bridge/mock_adapter.ts";
import { PyodideEngineClient } from "../../../web/bridge/pyodide_client.ts";
import {
  ControlLabBridgeError,
  RPC_API_VERSION,
  sha256Hex,
} from "../../../web/bridge/protocol.ts";
import {
  DEFAULT_MAX_GALLERY_CTRLAB_BYTES,
  EXAMPLE_PROJECT_CATALOG,
  EXAMPLE_PROJECT_IDS,
  getExampleProjectDescriptor,
  hasValidZipMagicHeader,
  isExampleProjectId,
  loadGalleryExampleProject,
  resolveGalleryExampleUrl,
  type GalleryFetchResponseLike,
  type PassiveCtrlabImportInput,
} from "../../../web/storage/example_gallery.ts";
import {
  IndexedDBProjectStore,
  InMemoryIDBFactory,
} from "../../../web/storage/indexeddb_store.ts";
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

function makeFakeZipBytes(payloadText = "passive-ctrlab-placeholder"): Uint8Array {
  const body = new TextEncoder().encode(payloadText);
  const out = new Uint8Array(4 + body.length);
  out[0] = 0x50;
  out[1] = 0x4b;
  out[2] = 0x03;
  out[3] = 0x04;
  out.set(body, 4);
  return out;
}

function makeFetchResponse(
  bytes: Uint8Array,
  options?: { ok?: boolean; status?: number; contentLength?: string | null },
): GalleryFetchResponseLike {
  const ok = options?.ok ?? true;
  const status = options?.status ?? (ok ? 200 : 404);
  const contentLength =
    options?.contentLength !== undefined ? options.contentLength : String(bytes.byteLength);
  return {
    ok,
    status,
    statusText: ok ? "OK" : "Error",
    headers: {
      get(name: string): string | null {
        if (name.toLowerCase() === "content-length") {
          return contentLength;
        }
        return null;
      },
    },
    async arrayBuffer(): Promise<ArrayBuffer> {
      const copy = new Uint8Array(bytes.byteLength);
      copy.set(bytes);
      return copy.buffer;
    },
  };
}

function makePdcControllerDto(
  id: string,
  revision: number,
  tsModel: Record<string, unknown>,
  gains: number[][][],
): Record<string, unknown> {
  const spec = tsModel.membership_spec as {
    version: string;
    premise_variables: string[];
  };
  return {
    kind: "PDCController",
    schema_version: "1.0.0",
    id,
    revision,
    feedback_sign: "negative",
    K_i: gains.map((k) => ({
      shape: [k.length, k[0].length],
      dtype: "float64",
      order: "C",
      data: k.flat(),
    })),
    membership_ref: {
      model_id: String(tsModel.id),
      model_revision: Number(tsModel.revision),
      membership_version: String(spec.version),
    },
    measurement_requirements: {
      required_premise_variables: [...spec.premise_variables],
      allowed_ts_kinds: ["ts_measured"],
      requires_full_state: true,
    },
    dt: (tsModel.dt as number | null | undefined) ?? null,
    state_coordinates: tsModel.state_names as string[],
    provenance: { source: "phase14_f7_test" },
  };
}

test("F7-PH14-01 MockWorkerAdapter: typed io.export_pvm supports TS/PDC TPMT/FEMT/feedforward/integral/discrete & linear", async () => {
  const client = makeMockClient("f7_ph14_mock_pvm");
  try {
    const caps = await client.init();
    assert.ok(caps.operations.includes("io.export_pvm"));
    assert.ok(caps.operations.includes("io.import_ctrlab"));

    const tpmtPlant = {
      kind: "ts_measured",
      schema_version: "1.0.0",
      id: "ts-tpmt-1",
      revision: 1,
      dt: null,
      membership_spec: { representation_kind: "tpmt_interpolated" },
    };
    const pdcCtrl = {
      kind: "PDCController",
      schema_version: "1.0.0",
      id: "pdc-1",
      revision: 1,
    };
    await client.registerObject("proj-pvm", "ts-tpmt-1", 1, tpmtPlant, { kind: "ts_measured" });
    await client.registerObject("proj-pvm", "pdc-1", 1, pdcCtrl, { kind: "PDCController" });

    const ffScenario: TsPdcExportScenario = {
      initial_state: [0.2, 0.0],
      tracking_mode: "feedforward",
      reference: [0.5],
      reference_step_time: 0.25,
      feedforward_gain: [[1.2]],
      duration: 5,
    };
    const ffPayload: ExportTsPdcPvmPayload = {
      runtime_profile: "ts_pdc",
      plant_ref: { id: "ts-tpmt-1", revision: 1 },
      controller_ref: { id: "pdc-1", revision: 1 },
      scenario: ffScenario,
      name: "TPMT Feedforward",
    };

    const ffResp: ExportPvmRpcResponse = await client.exportPvm(
      { request_id: "req-pvm-ff", project_id: "proj-pvm", project_revision: 1 },
      ffPayload,
    );
    assert.equal(ffResp.status, "warning");
    assert.ok(ffResp.result);
    assert.ok(ffResp.result.bytes_base64.length > 0);
    assert.equal(ffResp.result.media_type, "application/json");
    const ffDiag: ExportPvmDiagnostics = ffResp.diagnostics;
    assert.equal(ffDiag.runtime_profile, "ts_pdc");
    assert.equal(ffDiag.representation_kind, "tpmt_interpolated");
    assert.equal(ffDiag.time_domain, "continuous");
    assert.equal(ffDiag.dt, null);
    assert.equal(ffDiag.tracking_mode, "feedforward");
    assert.equal(ffDiag.code_executed, false);
    assert.equal(ffDiag.external_pathview_verified, false);
    assert.ok(typeof ffDiag.code_preview === "string" && ffDiag.code_preview.includes("tpmt_interpolated"));

    // Discrete FEMT with integral tracking
    const femtDiscretePlant = {
      kind: "ts_measured",
      schema_version: "1.0.0",
      id: "ts-femt-d",
      revision: 2,
      dt: 0.05,
      membership_spec: { representation_kind: "femt_simplicial" },
    };
    const integralResp = await client.exportPvm(
      { request_id: "req-pvm-int", project_id: "proj-pvm", project_revision: 2 },
      {
        runtime_profile: "ts_pdc",
        plant: femtDiscretePlant,
        controller: pdcCtrl,
        scenario: {
          initial_state: [0.1],
          tracking_mode: "integral",
          reference: [0.3],
          integral_gains: [[0.5]],
          integral_initial_state: [0.0],
        },
      },
    );
    assert.equal(integralResp.status, "warning");
    assert.equal(integralResp.diagnostics.representation_kind, "femt_simplicial");
    assert.equal(integralResp.diagnostics.time_domain, "discrete");
    assert.equal(integralResp.diagnostics.dt, 0.05);
    assert.equal(integralResp.diagnostics.tracking_mode, "integral");

    // Backward-compatible linear official export
    const linearResp = await client.exportPvm(
      { request_id: "req-pvm-lin", project_id: "proj-pvm", project_revision: 3 },
      {
        plant: { kind: "StateSpace", id: "ss-1", revision: 1, dt: null },
      },
    );
    assert.equal(linearResp.status, "warning");
    assert.equal(linearResp.diagnostics.runtime_profile, "official");
    assert.equal(linearResp.diagnostics.time_domain, "continuous");
  } finally {
    client.dispose();
  }
});

test("F7-PH14-02 MockWorkerAdapter: identification.* returns typed Phase 14 diagnostics", async () => {
  const client = makeMockClient("f7_ph14_mock_id");
  try {
    const caps = await client.init();
    assert.equal(caps.maturity["identification.fit_arx"], "stable");
    assert.equal(caps.maturity["identification.fit_oe"], "stable");
    assert.equal(caps.maturity["identification.fit_subspace"], "stable");
    assert.equal(caps.maturity["identification.validate_model"], "stable");

    const resp = await client.execute(
      {
        api_version: RPC_API_VERSION,
        request_id: "req-id-arx",
        project_id: "proj-id",
        project_revision: 1,
        operation: "identification.fit_arx",
        payload: {
          dataset: { kind: "Dataset", id: "ds-tr", revision: 0 },
          val_dataset: { kind: "Dataset", id: "ds-va", revision: 0 },
          na: 2,
          nb: 2,
          nk: 1,
        },
        options: {},
        timeout_policy: { hard_timeout_ms: 30_000 },
      },
      { commitOnSuccess: false },
    );

    assert.equal(resp.status, "success");
    const ic = resp.diagnostics.information_criteria as InformationCriteriaDiagnostics;
    const pe = resp.diagnostics.pe_diagnostics as PersistenceOfExcitationDiagnostics;
    const resid = resp.diagnostics.residual_diagnostics as ResidualConfidenceDiagnostics;
    const summary = resp.diagnostics.diagnostics_summary as IdentificationDiagnosticsSummary;

    assert.equal(typeof ic.aic, "number");
    assert.equal(typeof ic.aicc, "number");
    assert.equal(typeof ic.bic, "number");
    assert.equal(typeof ic.mdl, "number");
    assert.equal(typeof ic.fpe, "number");
    assert.equal(typeof ic.rss, "number");
    assert.equal(ic.n_params, 4);
    assert.equal(ic.n_eff, 196);

    assert.equal(pe.is_persistently_exciting, true);
    assert.equal(pe.order, 4);
    assert.equal(pe.numerical_rank, 4);
    assert.equal(pe.max_order_satisfied, 4);
    assert.ok(pe.condition_number > 0);
    assert.ok(Array.isArray(pe.covariance_eigenvalues) && pe.covariance_eigenvalues.length === 4);
    assert.ok(pe.rank_rtol > 0);

    assert.ok(Array.isArray(resid.autocorr));
    assert.ok(Array.isArray(resid.crosscorr));
    assert.equal(typeof resid.conf_95, "number");
    assert.equal(typeof resid.conf_99, "number");
    assert.equal(typeof resid.ljung_box_q, "number");
    assert.equal(typeof resid.ljung_box_pvalue, "number");
    assert.ok(Array.isArray(resid.autocorr_exceeding_95_lags));
    assert.equal(typeof resid.autocorr_exceeding_95_fraction, "number");
    assert.ok(Array.isArray(resid.crosscorr_exceeding_95_lags));
    assert.equal(typeof resid.crosscorr_exceeding_95_fraction, "number");
    assert.equal(resid.whiteness_passed, true);
    assert.equal(resid.independence_passed, true);

    assert.equal(summary.stable, true);
    assert.equal(summary.pe_satisfied, true);
    assert.equal(summary.whiteness_passed, true);
    assert.equal(summary.independence_passed, true);
    assert.equal(summary.has_validation, true);
    assert.equal(summary.ready_for_publication, true);
    assert.ok(summary.train && summary.validation);
    assert.equal(typeof summary.train.one_step_prediction.fit_percent, "number");
    assert.equal(typeof summary.train.one_step_prediction.r2, "number");
    assert.equal(typeof summary.train.one_step_prediction.rmse, "number");
    assert.equal(typeof summary.train.one_step_prediction.nrmse, "number");
    assert.equal(typeof summary.validation.free_simulation.fit_percent, "number");
  } finally {
    client.dispose();
  }
});

test("F7-PH14-03 CPython bridge round-trip: TPMT feedforward, FEMT integral, and discrete TS/PDC .pvm export + ARX diagnostics", async () => {
  const client: ControlLabEngineClient & PyodideEngineClient = makeCpythonClient(
    "f7_ph14_cpython_roundtrip",
  );
  try {
    await client.init();

    // 1. Derive TPMT TS model and export continuous feedforward .pvm
    const tpmtDerive = await client.deriveTsTpmt(
      {
        request_id: "req-ph14-tpmt-derive",
        project_id: "proj-ph14-cpy",
        project_revision: 1,
      },
      {
        A_expr: [["-1 - 0.5 * x1**2"]],
        B_expr: [["1"]],
        C_expr: [["1"]],
        D_expr: [["0"]],
        state_bounds: { x1: [-1.0, 1.0] },
        measured_states: ["x1"],
        grid_points: { x1: 5 },
        hull_type: "CNO",
        model_id: "ts-ph14-tpmt",
      },
    );
    assert.equal(tpmtDerive.status, "success");
    assert.ok(tpmtDerive.result);
    const tpmtModel = tpmtDerive.result.ts_state_space as Record<string, unknown>;
    const tpmtVerts = tpmtModel.vertices as Array<Record<string, unknown>>;
    const tpmtCtrl = makePdcControllerDto(
      "pdc-ph14-tpmt",
      1,
      tpmtModel,
      tpmtVerts.map(() => [[1.5]]),
    );

    await client.registerObject(
      "proj-ph14-cpy",
      String(tpmtModel.id),
      Number(tpmtModel.revision),
      tpmtModel,
      { kind: "ts_measured" },
    );
    await client.registerObject("proj-ph14-cpy", "pdc-ph14-tpmt", 1, tpmtCtrl, {
      kind: "PDCController",
    });

    const tpmtPvm = await client.exportPvm(
      {
        request_id: "req-ph14-tpmt-pvm",
        project_id: "proj-ph14-cpy",
        project_revision: 2,
      },
      {
        runtime_profile: "ts_pdc",
        plant_ref: { id: String(tpmtModel.id), revision: Number(tpmtModel.revision) },
        controller_ref: { id: "pdc-ph14-tpmt", revision: 1 },
        scenario: {
          initial_state: [0.2],
          tracking_mode: "feedforward",
          reference: [0.5],
          reference_step_time: 0.2,
          feedforward_gain: [[1.0]],
          duration: 3,
        },
        name: "TPMT Feedforward Test",
      },
    );
    assert.equal(tpmtPvm.status, "warning", JSON.stringify(tpmtPvm.error));
    assert.ok(tpmtPvm.result && tpmtPvm.result.size_bytes > 0);
    assert.equal(tpmtPvm.diagnostics.representation_kind, "tpmt_interpolated");
    assert.equal(tpmtPvm.diagnostics.time_domain, "continuous");
    assert.equal(tpmtPvm.diagnostics.dt, null);
    assert.equal(tpmtPvm.diagnostics.tracking_mode, "feedforward");
    assert.equal(tpmtPvm.diagnostics.code_executed, false);
    assert.ok(typeof tpmtPvm.diagnostics.code_preview === "string" && tpmtPvm.diagnostics.code_preview.includes("PDC_NBAR"));

    // 2. Derive FEMT TS model and export continuous integral .pvm
    const femtDerive = await client.deriveTsFemt(
      {
        request_id: "req-ph14-femt-derive",
        project_id: "proj-ph14-cpy",
        project_revision: 3,
      },
      {
        A_expr: [["-1 - 0.5 * x1**2"]],
        B_expr: [["1"]],
        C_expr: [["1"]],
        D_expr: [["0"]],
        state_bounds: { x1: [-1.0, 1.0] },
        measured_states: ["x1"],
        grid_points: { x1: 5 },
        hull_type: "CNO",
        mesh_kind: "kuhn_delaunay",
        model_id: "ts-ph14-femt",
      },
    );
    assert.equal(femtDerive.status, "success", JSON.stringify(femtDerive.error));
    assert.ok(femtDerive.result);
    const femtModel = femtDerive.result.ts_state_space as Record<string, unknown>;
    const femtVerts = femtModel.vertices as Array<Record<string, unknown>>;
    const femtCtrl = makePdcControllerDto(
      "pdc-ph14-femt",
      1,
      femtModel,
      femtVerts.map(() => [[1.2]]),
    );

    const femtPvm = await client.exportPvm(
      {
        request_id: "req-ph14-femt-pvm",
        project_id: "proj-ph14-cpy",
        project_revision: 4,
      },
      {
        runtime_profile: "ts_pdc",
        plant: femtModel,
        controller: femtCtrl,
        scenario: {
          initial_state: [0.1],
          tracking_mode: "integral",
          reference: [0.3],
          integral_gains: [[0.4]],
          integral_initial_state: [0.0],
          duration: 3,
        },
        name: "FEMT Integral Test",
      },
    );
    assert.equal(femtPvm.status, "warning", JSON.stringify(femtPvm.error));
    assert.equal(femtPvm.diagnostics.representation_kind, "femt_simplicial");
    assert.equal(femtPvm.diagnostics.time_domain, "continuous");
    assert.equal(femtPvm.diagnostics.tracking_mode, "integral");
    assert.ok(typeof femtPvm.diagnostics.code_preview === "string" && femtPvm.diagnostics.code_preview.includes("PDC_KI"));

    // 3. Derive discrete sector TS model and export discrete regulation .pvm
    const discDerive = await client.deriveTsSector(
      {
        request_id: "req-ph14-disc-derive",
        project_id: "proj-ph14-cpy",
        project_revision: 5,
      },
      {
        A_expr: [["0.8 - 0.1 * z1"]],
        B_expr: [["0.2"]],
        C_expr: [["1"]],
        D_expr: [["0"]],
        dt: 0.05,
        state_bounds: { x1: [-1.0, 1.0] },
        measured_states: ["x1"],
        premises: [{ name: "z1", expression: "x1**2", measured: true }],
        model_id: "ts-ph14-disc",
      },
    );
    assert.equal(discDerive.status, "success", JSON.stringify(discDerive.error));
    assert.ok(discDerive.result);
    const discModel = discDerive.result.ts_state_space as Record<string, unknown>;
    const discVerts = discModel.vertices as Array<Record<string, unknown>>;
    const discCtrl = makePdcControllerDto(
      "pdc-ph14-disc",
      1,
      discModel,
      discVerts.map(() => [[0.5]]),
    );

    const discPvm = await client.exportPvm(
      {
        request_id: "req-ph14-disc-pvm",
        project_id: "proj-ph14-cpy",
        project_revision: 6,
      },
      {
        runtime_profile: "ts_pdc",
        plant: discModel,
        controller: discCtrl,
        scenario: {
          initial_state: [0.3],
          tracking_mode: "regulation",
          duration: 1.0,
        },
        name: "Discrete TS/PDC Test",
      },
    );
    assert.equal(discPvm.status, "warning", JSON.stringify(discPvm.error));
    assert.equal(discPvm.diagnostics.representation_kind, "sector_nonlinearity");
    assert.equal(discPvm.diagnostics.time_domain, "discrete");
    assert.equal(discPvm.diagnostics.dt, 0.05);
    assert.equal(discPvm.diagnostics.tracking_mode, "regulation");
    assert.ok(typeof discPvm.diagnostics.code_preview === "string" && discPvm.diagnostics.code_preview.includes("PDC_DT"));

    // 4. Real CPython identification.fit_arx Phase 14 diagnostics
    const nTotal = 160;
    const u: number[] = [];
    const y: number[] = [];
    let state = 1;
    let yPrev = 0;
    for (let k = 0; k < nTotal; k += 1) {
      state = (state * 1103515245 + 12345) & 0x7fffffff;
      const uk = ((state >> 16) & 1) === 0 ? 1.0 : -1.0;
      const yk = 0.65 * yPrev + 0.35 * (k > 0 ? u[k - 1] : 0.0);
      u.push(uk);
      y.push(yk);
      yPrev = yk;
    }
    const arxResp = await client.execute(
      {
        api_version: RPC_API_VERSION,
        request_id: "req-ph14-arx-cpy",
        project_id: "proj-ph14-cpy",
        project_revision: 7,
        operation: "identification.fit_arx",
        payload: {
          u: u.slice(0, 110),
          y: y.slice(0, 110),
          dt: 0.1,
          na: 1,
          nb: 1,
          nk: 1,
        },
        options: {},
        timeout_policy: { hard_timeout_ms: 30_000 },
      },
      { commitOnSuccess: false },
    );
    assert.ok(
      arxResp.status === "success" || arxResp.status === "warning",
      JSON.stringify(arxResp.error),
    );
    assert.ok(arxResp.result);
    const diagSummary = arxResp.diagnostics.diagnostics_summary as Record<string, unknown>;
    assert.ok(diagSummary && typeof diagSummary === "object");
    assert.ok(diagSummary.information_criteria);
    assert.ok(diagSummary.persistence_of_excitation);
    assert.ok(diagSummary.readiness);
  } finally {
    client.dispose();
  }
});

test("F7-PH14-04 Passive Gallery Loader: catalog metadata, valid ZIP load (callback & client), and passivity", async () => {
  assert.equal(EXAMPLE_PROJECT_CATALOG.length, 4);
  assert.deepEqual([...EXAMPLE_PROJECT_IDS], [
    "pendulo-ts-pdc",
    "mimo-hinf-2x2",
    "anfis-multi-saida",
    "identificacao-arx-subespacos",
  ]);
  assert.equal(
    getExampleProjectDescriptor("pendulo-ts-pdc")?.path,
    "examples/pendulo_pdc_setor.ctrlab",
  );
  assert.equal(
    getExampleProjectDescriptor("mimo-hinf-2x2")?.path,
    "examples/mimo_hinf_2x2.ctrlab",
  );
  assert.equal(
    getExampleProjectDescriptor("anfis-multi-saida")?.path,
    "examples/anfis_multi_saida.ctrlab",
  );
  assert.equal(
    getExampleProjectDescriptor("identificacao-arx-subespacos")?.path,
    "examples/identificacao_arx_subespacos.ctrlab",
  );
  assert.equal(isExampleProjectId("pendulo-ts-pdc"), true);
  assert.equal(isExampleProjectId("not-in-catalog"), false);

  const zipBytes = makeFakeZipBytes("pendulo-ts-pdc-zip-body");
  const expectedHash = sha256Hex(zipBytes);
  assert.equal(hasValidZipMagicHeader(zipBytes), true);

  // 1. Callback delegation + SHA-256 verification + passivity flags
  let capturedUrl = "";
  let capturedInput: PassiveCtrlabImportInput | null = null;
  const loaded = await loadGalleryExampleProject("pendulo-ts-pdc", {
    baseUrl: "./assets",
    expectedSha256: expectedHash,
    fetchImpl: async (url) => {
      capturedUrl = url;
      return makeFetchResponse(zipBytes);
    },
    importCtrlab: async (input) => {
      capturedInput = input;
      return { imported: true, id: input.descriptor.id };
    },
  });

  assert.equal(capturedUrl, "./assets/examples/pendulo_pdc_setor.ctrlab");
  assert.equal(loaded.descriptor.id, "pendulo-ts-pdc");
  assert.equal(loaded.size_bytes, zipBytes.byteLength);
  assert.equal(loaded.sha256, expectedHash);
  assert.equal(loaded.passive_import, true);
  assert.equal(loaded.code_executed, false);
  assert.deepEqual(loaded.import_result, { imported: true, id: "pendulo-ts-pdc" });
  assert.ok(capturedInput !== null);
  assert.equal((capturedInput as PassiveCtrlabImportInput).passive_import, true);
  assert.equal((capturedInput as PassiveCtrlabImportInput).code_executed, false);

  // 2. Delegation via ControlLabEngineClient (MockWorkerAdapter -> io.import_ctrlab)
  const mockClient = makeMockClient("f7_ph14_gallery_mock");
  try {
    await mockClient.init();
    const viaClient = await loadGalleryExampleProject("mimo-hinf-2x2", {
      fetchImpl: async () => makeFetchResponse(zipBytes),
      client: mockClient,
      projectId: "proj-gallery-mimo",
      projectRevision: 1,
    });
    assert.equal(viaClient.passive_import, true);
    assert.equal(viaClient.code_executed, false);
    assert.equal(viaClient.import_result.status, "success");
    assert.equal(viaClient.import_result.diagnostics.passive_import, true);
    assert.equal(viaClient.import_result.diagnostics.code_executed, false);
  } finally {
    mockClient.dispose();
  }
});

test("F7-PH14-05 Passive Gallery Loader: fail-closed security & validation checks", async () => {
  const validZip = makeFakeZipBytes("valid-zip");

  // Unknown ID
  await assert.rejects(
    () =>
      loadGalleryExampleProject("arbitrary-evil-id", {
        fetchImpl: async () => makeFetchResponse(validZip),
        importCtrlab: async () => ({ ok: true }),
      }),
    (err: unknown) => err instanceof ControlLabBridgeError && err.code === "VALIDATION_ERROR",
  );

  // External URL / traversal baseUrl rejected
  for (const badBase of ["https://evil.example.com", "http://evil.com", "//evil.com", "../secret", "javascript:alert(1)"]) {
    assert.throws(
      () => resolveGalleryExampleUrl("pendulo-ts-pdc", badBase),
      (err: unknown) => err instanceof ControlLabBridgeError && err.code === "VALIDATION_ERROR",
    );
  }

  // Non-ZIP / corrupted magic header rejected
  const notAZip = new TextEncoder().encode("<html><script>alert(1)</script></html>");
  assert.equal(hasValidZipMagicHeader(notAZip), false);
  await assert.rejects(
    () =>
      loadGalleryExampleProject("anfis-multi-saida", {
        fetchImpl: async () => makeFetchResponse(notAZip),
        importCtrlab: async () => ({ ok: true }),
      }),
    (err: unknown) =>
      err instanceof ControlLabBridgeError &&
      err.code === "VALIDATION_ERROR" &&
      err.typedError.parameters?.reason === "invalid_zip_magic",
  );

  // Empty payload rejected
  await assert.rejects(
    () =>
      loadGalleryExampleProject("anfis-multi-saida", {
        fetchImpl: async () => makeFetchResponse(new Uint8Array(0)),
        importCtrlab: async () => ({ ok: true }),
      }),
    (err: unknown) => err instanceof ControlLabBridgeError && err.code === "VALIDATION_ERROR",
  );

  // Oversized payload rejected via Content-Length header
  await assert.rejects(
    () =>
      loadGalleryExampleProject("identificacao-arx-subespacos", {
        maxBytes: 1024,
        fetchImpl: async () =>
          makeFetchResponse(validZip, { contentLength: String(DEFAULT_MAX_GALLERY_CTRLAB_BYTES + 1) }),
        importCtrlab: async () => ({ ok: true }),
      }),
    (err: unknown) => err instanceof ControlLabBridgeError && err.code === "RESOURCE_LIMIT",
  );

  // Oversized payload rejected via actual body size
  const bigZip = makeFakeZipBytes("x".repeat(256));
  await assert.rejects(
    () =>
      loadGalleryExampleProject("identificacao-arx-subespacos", {
        maxBytes: 64,
        fetchImpl: async () => makeFetchResponse(bigZip, { contentLength: null }),
        importCtrlab: async () => ({ ok: true }),
      }),
    (err: unknown) => err instanceof ControlLabBridgeError && err.code === "RESOURCE_LIMIT",
  );

  // SHA-256 mismatch rejected
  await assert.rejects(
    () =>
      loadGalleryExampleProject("pendulo-ts-pdc", {
        expectedSha256: "0".repeat(64),
        fetchImpl: async () => makeFetchResponse(validZip),
        importCtrlab: async () => ({ ok: true }),
      }),
    (err: unknown) => err instanceof ControlLabBridgeError && err.code === "VALIDATION_ERROR",
  );

  // HTTP 404 error handled
  await assert.rejects(
    () =>
      loadGalleryExampleProject("pendulo-ts-pdc", {
        fetchImpl: async () => makeFetchResponse(validZip, { ok: false, status: 404 }),
        importCtrlab: async () => ({ ok: true }),
      }),
    (err: unknown) =>
      err instanceof ControlLabBridgeError &&
      err.code === "INTERNAL_ERROR" &&
      err.typedError.parameters?.http_status === 404,
  );

  // HTTP 413 error handled as RESOURCE_LIMIT
  await assert.rejects(
    () =>
      loadGalleryExampleProject("pendulo-ts-pdc", {
        fetchImpl: async () => makeFetchResponse(validZip, { ok: false, status: 413 }),
        importCtrlab: async () => ({ ok: true }),
      }),
    (err: unknown) => err instanceof ControlLabBridgeError && err.code === "RESOURCE_LIMIT",
  );
});
