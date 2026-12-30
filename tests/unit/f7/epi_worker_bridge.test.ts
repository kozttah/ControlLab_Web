import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import { test } from "node:test";
import { fileURLToPath } from "node:url";

import {
  DEFAULT_EPI_TRAINING_CONFIG,
  EPI_WORKBENCH_ALLOWED_SELECTORS,
} from "../../../web/worker/epi_protocol.ts";
import {
  handleEpiWorkerRequest,
  prepareEpiEstimate,
  probeEpiDevice,
  validateEpiConfig,
} from "../../../web/worker/epi_worker.ts";
import { EpiClientError, EpiWebGpuClient } from "../../../web/bridge/epi_client.ts";
import {
  importScientificExport,
  parseResearchExportZip,
  serializeArchive,
  type EpiUserProblemInput,
} from "../../../web/worker/epi/index.mjs";

const REPO_ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "../../..");

const CUSTOM_4D_PROBLEM: EpiUserProblemInput = {
  id: "custom_nonlinear_4x2",
  label: "Sistema não linear personalizado 4D",
  states: [
    { name: "z1", lower: -1, upper: 1 },
    { name: "z2", lower: -1, upper: 1 },
    { name: "z3", lower: -1, upper: 1 },
    { name: "z4", lower: -1, upper: 1 },
  ],
  actions: [
    { name: "v1", lower: -1, upper: 1 },
    { name: "v2", lower: -1, upper: 1 },
  ],
  dynamics: [
    "-0.3*z1 + 0.5*z2 + 1.2*v1",
    "-0.4*z2 + 0.25*z3 - 0.1*z2^3",
    "-0.35*z3 + 0.5*z4 + 1.2*v2",
    "-0.5*z4 + 0.2*z1",
  ],
  target: {
    lower: [-0.2, -0.2, -0.2, -0.2],
    upper: [0.2, 0.2, 0.2, 0.2],
  },
  cost: {
    constant: 0.25,
    q: [
      [1.0, 0, 0, 0],
      [0, 0.8, 0, 0],
      [0, 0, 1.0, 0],
      [0, 0, 0, 0.8],
    ],
    r: [
      [0.2, 0.0],
      [0.0, 0.2],
    ],
  },
  dt: 0.2,
  horizonSteps: 25,
  substeps: 4,
};

test("código da aplicação em web/ nunca depende de tests/performance/", () => {
  const filesToCheck = [
    "web/worker/epi/index.mjs",
    "web/worker/epi_protocol.ts",
    "web/worker/epi_worker.ts",
    "web/bridge/epi_client.ts",
    "web/features/optimal_control/epi_record.ts",
    "web/features/optimal_control/epi_panel.ts",
    "web/charts/epi_charts.ts",
  ];
  for (const rel of filesToCheck) {
    const content = fs.readFileSync(path.join(REPO_ROOT, rel), "utf8");
    assert.equal(
      /(?:from|import|require)\s*\(?["'][^"']*tests\/performance/i.test(content),
      false,
      `${rel} não deve importar arquivos de tests/performance/`,
    );
  }
});

test("sonda EPI classifica corretamente dispositivo indisponível, software/SwiftShader, não identificado e físico", async () => {
  const unavailable = await probeEpiDevice({ gpu: undefined, isDedicatedWorker: false });
  assert.equal(unavailable.available, false);
  assert.equal(unavailable.classification, "unavailable");
  assert.match(unavailable.message, /WebGPU/i);
  assert.match(unavailable.message, /não é substituído/i);

  const software = await probeEpiDevice({
    isDedicatedWorker: false,
    gpu: {
      requestAdapter: async () => ({
        isFallbackAdapter: true,
        info: { vendor: "google", description: "SwiftShader WebGPU" },
      }),
    },
  });
  assert.equal(software.available, true);
  assert.equal(software.classification, "software_emulated");
  assert.equal(software.isSoftwareAdapter, true);

  const unidentified = await probeEpiDevice({
    isDedicatedWorker: false,
    gpu: {
      requestAdapter: async () => ({
        info: {},
      }),
    },
  });
  assert.equal(unidentified.available, true);
  assert.equal(unidentified.classification, "unidentified");

  const physical = await probeEpiDevice({
    isDedicatedWorker: false,
    gpu: {
      requestAdapter: async () => ({
        isFallbackAdapter: false,
        info: { vendor: "arm", architecture: "valhall", device: "Mali-G78" },
      }),
    },
  });
  assert.equal(physical.available, true);
  assert.equal(physical.classification, "physical");
  assert.equal(physical.isSoftwareAdapter, false);
});

test("prepareEpiEstimate compila dinâmica AST→WGSL personalizada e respeita orçamento de memória", () => {
  const ok = prepareEpiEstimate(CUSTOM_4D_PROBLEM, DEFAULT_EPI_TRAINING_CONFIG);
  assert.equal(ok.estimate.valid, true);
  assert.equal(ok.estimate.d, 4);
  assert.equal(ok.estimate.m, 2);
  assert.equal(ok.estimate.withinMemoryBudget, true);
  assert.equal(ok.estimate.nonNegativeStageCostVerified, true);
  assert.ok(ok.estimate.wgslExprCount >= 5);

  const tinyBudget = prepareEpiEstimate(CUSTOM_4D_PROBLEM, {
    ...DEFAULT_EPI_TRAINING_CONFIG,
    basisType: "ts",
    policies: 128,
    basisUnits: 128,
    collocationPoints: 4096,
    maxMemoryMiB: 4,
  });
  assert.equal(tinyBudget.estimate.withinMemoryBudget, false);
});

test("validação de configuração rejeita seletores baseados apenas em críticos aproximados", () => {
  assert.equal(EPI_WORKBENCH_ALLOWED_SELECTORS.includes("fixed"), true);
  assert.equal(DEFAULT_EPI_TRAINING_CONFIG.selectorMode, "fixed");
  for (const forbidden of ["memory_critic", "switch_critic"]) {
    assert.throws(
      () =>
        validateEpiConfig({
          ...DEFAULT_EPI_TRAINING_CONFIG,
          selectorMode: forbidden as never,
        }),
      /não permitido/i,
    );
  }
});

test("train retorna WEBGPU_UNAVAILABLE sem substituição silenciosa quando navigator.gpu está ausente", async () => {
  const client = new EpiWebGpuClient({
    inProcessDeps: { gpu: undefined, isDedicatedWorker: false },
  });
  await assert.rejects(
    () =>
      client.train({
        problem: CUSTOM_4D_PROBLEM,
        config: DEFAULT_EPI_TRAINING_CONFIG,
        initialStates: [[0.5, -0.4, 0.3, -0.2]],
      }),
    (error: unknown) => {
      assert.ok(error instanceof EpiClientError);
      assert.equal(error.code, "WEBGPU_UNAVAILABLE");
      assert.match(error.message, /WebGPU/i);
      return true;
    },
  );
  client.dispose();
});

test("simulate, compare_selectors e export_scientific (v1 JSON e v2 ZIP) operam sem retreinamento", async () => {
  const samplePath = path.join(
    REPO_ROOT,
    "tests/performance/epi_webgpu/exports/workbench_thermal_6x2_elm.json",
  );
  const rawJson = JSON.parse(fs.readFileSync(samplePath, "utf8")) as Record<string, unknown>;
  const imported = importScientificExport(rawJson) as {
    archive: Parameters<typeof serializeArchive>[0];
    criticsW: Float32Array;
  };
  const serializedArchive = serializeArchive(imported.archive);
  const criticsW = Array.from(imported.criticsW);
  const initialStates = [
    [0.10, 0.65, 0.55, 0.08, 0.45, 0.60],
    [-0.10, -0.55, -0.62, -0.05, -0.65, -0.45],
  ];

  const client = new EpiWebGpuClient({ inProcessDeps: { isDedicatedWorker: false } });
  const simFixed = await client.simulate({
    serializedArchive,
    criticsW,
    config: DEFAULT_EPI_TRAINING_CONFIG,
    selectorMode: "fixed",
    initialStates,
  });
  assert.equal(simFixed.mode, "fixed");
  assert.equal(simFixed.totalOrigins, 2);
  assert.ok(simFixed.runs[0].states.length > 1);
  assert.ok(simFixed.runs[0].actorTimeline.length >= 1);

  const cmp = await client.compareSelectors({
    serializedArchive,
    criticsW,
    config: DEFAULT_EPI_TRAINING_CONFIG,
    modes: ["champ", "fixed", "memory", "switch_opt", "switch_screen"],
    initialStates,
  });
  assert.equal(cmp.entries.length, 5);
  assert.deepEqual(
    cmp.entries.map((e) => e.mode),
    ["champ", "fixed", "memory", "switch_opt", "switch_screen"],
  );

  // WP-EPI-27 (§9): recusa gating Bellman sobre arquivo treinado por regressão de rollouts
  await assert.rejects(
    () =>
      client.simulate({
        serializedArchive,
        criticsW,
        config: DEFAULT_EPI_TRAINING_CONFIG,
        selectorMode: "bellman_switch",
        initialStates,
      }),
    /Bellman|fitted_bellman/i,
  );

  const expV1 = await client.exportScientific({
    format: "v1_json",
    serializedArchive,
    criticsW,
    config: DEFAULT_EPI_TRAINING_CONFIG,
    initialStates,
    trainingSummary: {
      kernelVersion: "epi24-user-ast-bellman-envelope-v1",
      basisType: "elm",
      d: 6,
      m: 2,
      H: 24,
      B: 25,
      N: 384,
      P: 16,
      K: 12,
      G: 8,
      elapsedMs: 123,
      archiveBuildMs: 15,
      criticFitMs: 8,
      estimatedBytes: 1048576,
      acceptedGenerations: 3,
      champMeanV: 0.3,
      champMeanPhys: 0.49,
      champArrivalRate: 1.0,
      actorCount: serializedArchive.actorCount,
      actorIds: serializedArchive.actorIds,
      regionCount: serializedArchive.regionCount,
      regionLeaders: serializedArchive.leader,
      rejectedCandidateCount: 0,
      nonNegativeStageCostVerified: true,
      history: [],
    },
    device: {
      available: true,
      classification: "software_emulated",
      reason: null,
      message: "test",
      isSoftwareAdapter: true,
      fallbackAdapter: true,
      adapterSummary: null,
      computeProbePassed: true,
    },
  });
  assert.equal(expV1.format, "v1_json");
  assert.equal(expV1.sha256.length, 64);

  const expV2 = await client.exportScientific({
    format: "v2_zip",
    serializedArchive,
    criticsW,
    config: DEFAULT_EPI_TRAINING_CONFIG,
    initialStates,
    trainingSummary: {
      kernelVersion: "epi24-user-ast-bellman-envelope-v1",
      basisType: "elm",
      d: 6,
      m: 2,
      H: 24,
      B: 25,
      N: 384,
      P: 16,
      K: 12,
      G: 8,
      elapsedMs: 123,
      archiveBuildMs: 15,
      criticFitMs: 8,
      estimatedBytes: 1048576,
      acceptedGenerations: 3,
      champMeanV: 0.3,
      champMeanPhys: 0.49,
      champArrivalRate: 1.0,
      actorCount: serializedArchive.actorCount,
      actorIds: serializedArchive.actorIds,
      regionCount: serializedArchive.regionCount,
      regionLeaders: serializedArchive.leader,
      rejectedCandidateCount: 0,
      nonNegativeStageCostVerified: true,
      history: [],
    },
    device: {
      available: true,
      classification: "software_emulated",
      reason: null,
      message: "test",
      isSoftwareAdapter: true,
      fallbackAdapter: true,
      adapterSummary: null,
      computeProbePassed: true,
    },
  });
  assert.equal(expV2.format, "v2_zip");
  const parsedZip = await parseResearchExportZip(expV2.bytes);
  assert.equal(parsedZip.manifest.schema, "epi-research-bundle-zip/1");
  assert.equal(parsedZip.researchExport.schema, "epi-mono-scientific-export/2");

  // Verifica cancelamento via handleEpiWorkerRequest
  const cancelled = await handleEpiWorkerRequest({ type: "cancel", requestId: "c1" });
  assert.equal(cancelled.type, "error");
  assert.equal(cancelled.code, "CANCELLED");
  client.dispose();
});

test("WP-EPI-28: EPI em malha uniforme e adaptativa treina com 0 rollouts e ressimula sem retreinamento", async () => {
  const client = new EpiWebGpuClient({ inProcessDeps: { isDedicatedWorker: false } });
  const problem2D = {
    id: "bridge_double_integrator_2x1",
    label: "Integrador Duplo 2D",
    states: [
      { name: "x1", lower: -1, upper: 1 },
      { name: "x2", lower: -1, upper: 1 },
    ],
    actions: [{ name: "u", lower: -1, upper: 1 }],
    dynamics: ["x2", "u"],
    target: { lower: [-0.15, -0.15], upper: [0.15, 0.15] },
    cost: {
      constant: 0.2,
      q: [
        [1, 0],
        [0, 0.5],
      ],
      r: [[0.2]],
    },
    dt: 0.15,
    horizonSteps: 40,
    substeps: 4,
  };
  const cfg = {
    ...DEFAULT_EPI_TRAINING_CONFIG,
    policies: 8,
    generations: 4,
    evalSweeps: 14,
    gridConfig: {
      gridKind: "adaptive" as const,
      nodesPerAxis: [7, 7],
      adaptiveTolerance: 0.02,
      maxRefinements: 1,
    },
  };
  const bundle = await client.train({
    problem: problem2D,
    config: cfg,
    initialStates: [[0.55, -0.2]],
  });
  assert.equal(bundle.trainingSummary.bellmanDiagnostics?.trainingFullRollouts, 0);
  assert.equal(bundle.trainingSummary.gridSummary?.gridKind, "adaptive");
  assert.ok((bundle.trainingSummary.gridSummary?.totalNodes ?? 0) > 49);
  assert.ok(bundle.serializedGridController !== undefined);
  assert.equal(bundle.simulation.arrivedCount, 1);

  const resim = await client.simulate({
    serializedArchive: bundle.serializedArchive,
    serializedGridController: bundle.serializedGridController,
    criticsW: bundle.criticsW,
    config: cfg,
    selectorMode: "champ",
    initialStates: [[-0.5, 0.2]],
  });
  assert.equal(resim.totalOrigins, 1);
  assert.equal(resim.arrivedCount, 1);
  client.dispose();
});

