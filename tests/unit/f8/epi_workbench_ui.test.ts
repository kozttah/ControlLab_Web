import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import { test } from "node:test";
import { fileURLToPath } from "node:url";

import {
  DEFAULT_EPI_TRAINING_CONFIG,
  type EpiDeviceDiagnostic,
} from "../../../web/worker/epi_protocol.ts";
import {
  importScientificExport,
  serializeArchive,
  type EpiUserProblemInput,
} from "../../../web/worker/epi/index.mjs";
import {
  computeEpiProblemHash,
  describeEpiSelector,
  EPI_SELECTOR_OPTIONS,
  EPI_WORKBENCH_RECORD_SCHEMA,
  extractEpiRecordFromCtrlabResult,
  isEpiRecordStale,
  validateEpiWorkbenchRecord,
  type EpiWorkbenchRecord,
} from "../../../web/features/optimal_control/epi_record.ts";

const REPO_ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "../../..");

function makeSampleRecord(): EpiWorkbenchRecord {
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
  const problem: EpiUserProblemInput = {
    id: "workbench_thermal_6x2",
    label: "Rede térmica 6D",
    states: Array.from({ length: 6 }, (_, i) => ({
      name: `x${i + 1}`,
      lower: -1,
      upper: 1,
    })),
    actions: [
      { name: "u1", lower: -1, upper: 1 },
      { name: "u2", lower: -1, upper: 1 },
    ],
    dynamics: Array.from({ length: 6 }, (_, i) => {
      const prev = (i + 5) % 6;
      const next = (i + 1) % 6;
      const act = i === 0 ? "+1.6*u1" : i === 3 ? "+1.6*u2" : "";
      return `0.9*(x${prev + 1}-x${i + 1})+0.9*(x${next + 1}-x${i + 1})-0.2*x${i + 1}${act}`;
    }),
    target: {
      lower: [-0.18, -0.18, -0.18, -0.18, -0.18, -0.18],
      upper: [0.18, 0.18, 0.18, 0.18, 0.18, 0.18],
    },
    cost: null,
    dt: 0.2,
    horizonSteps: 18,
    substeps: 4,
  };
  const device: EpiDeviceDiagnostic = {
    available: true,
    classification: "software_emulated",
    reason: null,
    message: "Emulado",
    isSoftwareAdapter: true,
    fallbackAdapter: true,
    adapterSummary: { vendor: "google", architecture: "", device: "", description: "SwiftShader" },
    computeProbePassed: true,
  };
  return {
    schema: EPI_WORKBENCH_RECORD_SCHEMA,
    experimental: true,
    production_enabled: false,
    savedAt: "2026-12-26T23:00:00.000Z",
    problem,
    problemSpecHash: computeEpiProblemHash(problem),
    config: DEFAULT_EPI_TRAINING_CONFIG,
    selectorMode: "fixed",
    initialStates: [[0.10, 0.65, 0.55, 0.08, 0.45, 0.60]],
    serializedArchive,
    criticsW: Array.from(imported.criticsW),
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
      elapsedMs: 320,
      archiveBuildMs: 12,
      criticFitMs: 8,
      estimatedBytes: 1048576,
      acceptedGenerations: 4,
      champMeanV: 0.31,
      champMeanPhys: 0.49,
      champArrivalRate: 1.0,
      actorCount: serializedArchive.actorCount,
      actorIds: serializedArchive.actorIds,
      regionCount: serializedArchive.regionCount,
      regionLeaders: serializedArchive.leader,
      rejectedCandidateCount: 2,
      nonNegativeStageCostVerified: true,
      history: [
        { gen: 1, bestMeanV: 0.4, champMeanV: 0.4, champMeanPhys: 0.65, champArrival: 0.9, accepted: true },
        { gen: 2, bestMeanV: 0.31, champMeanV: 0.31, champMeanPhys: 0.49, champArrival: 1.0, accepted: true },
      ],
    },
    device,
  };
}

test("seletores da bancada usam 'fixed' como padrão econômico e nunca expõem críticos puros", () => {
  assert.equal(DEFAULT_EPI_TRAINING_CONFIG.selectorMode, "fixed");
  assert.equal(EPI_SELECTOR_OPTIONS[0].value, "fixed");
  const values = EPI_SELECTOR_OPTIONS.map((o) => o.value);
  assert.deepEqual(values, [
    "fixed",
    "champ",
    "memory",
    "switch_opt",
    "switch_screen",
    "bellman_switch",
    "regional_bellman_switch",
    "value_switch",
  ]);
  assert.equal(values.some((v) => v.includes("critic")), false);
  for (const opt of EPI_SELECTOR_OPTIONS) {
    assert.ok(describeEpiSelector(opt.value).description.length > 20);
  }
});

test("validação passiva de registro EPI aceita round-trip íntegro e rejeita adulterações", () => {
  const valid = makeSampleRecord();
  const parsed = validateEpiWorkbenchRecord(structuredClone(valid));
  assert.ok(parsed !== null);
  assert.equal(parsed.experimental, true);
  assert.equal(parsed.production_enabled, false);
  assert.equal(parsed.problemSpecHash, valid.problemSpecHash);

  // WP-EPI-27: preserva serializedBellmanArchive válido e recusa adulteração de criticSource
  const withBellman = {
    ...structuredClone(valid),
    serializedBellmanArchive: {
      schema: "epi-bellman-moe-archive/1",
      criticSource: "fitted_bellman",
      actorCount: 2,
    },
  };
  const parsedBellman = validateEpiWorkbenchRecord(withBellman);
  assert.ok(parsedBellman !== null);
  assert.equal(parsedBellman.serializedBellmanArchive?.schema, "epi-bellman-moe-archive/1");
  assert.equal(parsedBellman.serializedBellmanArchive?.criticSource, "fitted_bellman");

  const tamperedBellman = {
    ...structuredClone(valid),
    serializedBellmanArchive: {
      schema: "epi-bellman-moe-archive/1",
      criticSource: "rollout_regression",
    },
  };
  assert.equal(validateEpiWorkbenchRecord(tamperedBellman), null);

  // WP-EPI-28: preserva serializedGridController válido e rejeita schema inválido
  const withGrid = {
    ...structuredClone(valid),
    serializedGridController: {
      schema: "epi-grid-controller/1",
      gridKind: "adaptive",
      totalNodes: 81,
    },
  };
  const parsedGrid = validateEpiWorkbenchRecord(withGrid);
  assert.ok(parsedGrid !== null);
  assert.equal(parsedGrid.serializedGridController?.schema, "epi-grid-controller/1");
  assert.equal(
    validateEpiWorkbenchRecord({
      ...structuredClone(valid),
      serializedGridController: { schema: "invalid-schema" },
    }),
    null,
  );

  // Extração a partir da estrutura artifacts retornada por io.import_ctrlab
  const restored = extractEpiRecordFromCtrlabResult({
    artifacts: {
      "exports/epi_control.json": {
        content: JSON.stringify(valid),
      },
    },
  });
  assert.ok(restored !== undefined);
  assert.equal(restored.problemSpecHash, valid.problemSpecHash);

  // Adulteração de hash deve ser rejeitada
  const tamperedHash = { ...valid, problemSpecHash: "00000000" };
  assert.equal(validateEpiWorkbenchRecord(tamperedHash), null);

  // Seletor de crítico puro deve ser rejeitado
  const forbiddenSelector = { ...valid, selectorMode: "switch_critic" };
  assert.equal(validateEpiWorkbenchRecord(forbiddenSelector), null);

  // NaN em críticos deve ser rejeitado
  const badCritics = { ...valid, criticsW: [Number.NaN] };
  assert.equal(validateEpiWorkbenchRecord(badCritics), null);
});

test("detector de obsolescência bloqueia reutilização silenciosa após alteração no problema", () => {
  const record = makeSampleRecord();
  const unchanged = isEpiRecordStale(record, record.problem);
  assert.equal(unchanged.stale, false);
  assert.equal(unchanged.reason, null);

  // Alterar dinâmica
  const editedDynamics: EpiUserProblemInput = {
    ...record.problem,
    dynamics: record.problem.dynamics.map((eq, i) => (i === 0 ? `${eq} - 0.1*x1` : eq)),
  };
  const staleDyn = isEpiRecordStale(record, editedDynamics);
  assert.equal(staleDyn.stale, true);
  assert.match(staleDyn.reason ?? "", /alterada após o treinamento/i);

  // Alterar caixa-alvo
  const editedTarget: EpiUserProblemInput = {
    ...record.problem,
    target: {
      lower: record.problem.target.lower.map((v) => v * 0.5),
      upper: record.problem.target.upper.map((v) => v * 0.5),
    },
  };
  assert.equal(isEpiRecordStale(record, editedTarget).stale, true);

  // Alterar passo dt
  const editedDt: EpiUserProblemInput = {
    ...record.problem,
    dt: 0.1,
  };
  assert.equal(isEpiRecordStale(record, editedDt).stale, true);
});
