/**
 * Verificação independente do motor EPI em Malha (Uniforme e Adaptativa) — WP-EPI-28.
 *
 * Uso:
 *   node tests/performance/epi_webgpu/verify_epi28_grid_node.mjs
 */
import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

import { createUserProblemSpec } from "./user_problem_contract.mjs";
import { createDoubleIntegratorUserSpec } from "./bellman_epi.mjs";
import {
  GRID_EPI_CONTROLLER_SCHEMA,
  buildUniformAxis,
  computeStrides,
  deserializeGridEpiController,
  interpScalarGridND,
  serializeGridEpiController,
  simulateGridEpiEpisode,
  solveGridEPI,
} from "./grid_epi.mjs";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const REPO_ROOT = path.resolve(__dirname, "../../..");

let passed = 0;
async function runTest(id, name, fn) {
  const t0 = performance.now();
  await fn();
  const ms = (performance.now() - t0).toFixed(1);
  passed++;
  console.log(`[PASS] ${id} (${ms} ms) — ${name}`);
}

function create1DProblem() {
  return createUserProblemSpec({
    id: "scalar_1d_ast",
    label: "Integrador Escalar 1D",
    states: [{ name: "x", lower: -1.0, upper: 1.0 }],
    actions: [{ name: "u", lower: -1.0, upper: 1.0 }],
    dynamics: ["-0.2*x + u"],
    target: { lower: [-0.1], upper: [0.1] },
    cost: { constant: 0.2, q: [[1.0]], r: [[0.1]] },
    dt: 0.15,
    horizonSteps: 30,
    substeps: 4,
  });
}

function create3DProblem() {
  return createUserProblemSpec({
    id: "custom_3d_ast",
    label: "Sistema Acoplado 3D Personalizado",
    states: [
      { name: "x1", lower: -1.0, upper: 1.0 },
      { name: "x2", lower: -1.0, upper: 1.0 },
      { name: "x3", lower: -1.0, upper: 1.0 },
    ],
    actions: [
      { name: "u1", lower: -1.0, upper: 1.0 },
      { name: "u2", lower: -1.0, upper: 1.0 },
    ],
    dynamics: ["-0.4*x1 + 0.2*x2 + u1", "-0.4*x2 + 0.2*x3 + 0.5*u1", "-0.4*x3 + u2"],
    target: { lower: [-0.2, -0.2, -0.2], upper: [0.2, 0.2, 0.2] },
    cost: {
      constant: 0.2,
      q: [
        [1, 0, 0],
        [0, 1, 0],
        [0, 0, 1],
      ],
      r: [
        [0.15, 0],
        [0, 0.15],
      ],
    },
    dt: 0.2,
    horizonSteps: 30,
    substeps: 4,
  });
}

await runTest("G1", "grid_epi.mjs não importa nem invoca evaluateTrajectoryStrict", async () => {
  const src = fs.readFileSync(path.join(REPO_ROOT, "web/worker/epi/grid_epi.mjs"), "utf8");
  assert.ok(!src.includes("evaluateTrajectoryStrict("));
  assert.ok(!src.includes("simulateClosedLoopEpisode("));
});

await runTest("G2", "Interpolação multilinear 1D/2D/3D reproduz funções afins exatamente (erro < 1e-14)", async () => {
  // 2D: f(x, y) = 0.2 + 0.3*x - 0.15*y + 0.1*x*y
  const ax = [buildUniformAxis(-1, 1, 5), buildUniformAxis(-2, 2, 7)];
  const { strides, totalNodes } = computeStrides(ax);
  const vals = new Float64Array(totalNodes);
  for (let i = 0; i < ax[0].length; i++) {
    for (let j = 0; j < ax[1].length; j++) {
      const x = ax[0][i];
      const y = ax[1][j];
      vals[i * strides[0] + j] = 0.2 + 0.3 * x - 0.15 * y + 0.1 * x * y;
    }
  }
  const got = interpScalarGridND(ax, strides, vals, [0.37, -0.83]);
  const exp = 0.2 + 0.3 * 0.37 - 0.15 * -0.83 + 0.1 * 0.37 * -0.83;
  assert.ok(Math.abs(got - exp) < 1e-14, `2D interp err: ${Math.abs(got - exp)}`);

  // 3D: f(x, y, z) = 0.1 + 0.2*x - 0.3*y + 0.4*z
  const ax3 = [buildUniformAxis(-1, 1, 4), buildUniformAxis(-1, 1, 4), buildUniformAxis(-1, 1, 4)];
  const g3 = computeStrides(ax3);
  const v3 = new Float64Array(g3.totalNodes);
  for (let i = 0; i < 4; i++) {
    for (let j = 0; j < 4; j++) {
      for (let k = 0; k < 4; k++) {
        v3[i * g3.strides[0] + j * g3.strides[1] + k] =
          0.1 + 0.2 * ax3[0][i] - 0.3 * ax3[1][j] + 0.4 * ax3[2][k];
      }
    }
  }
  const got3 = interpScalarGridND(ax3, g3.strides, v3, [0.25, -0.6, 0.71]);
  const exp3 = 0.1 + 0.2 * 0.25 - 0.3 * -0.6 + 0.4 * 0.71;
  assert.ok(Math.abs(got3 - exp3) < 1e-14, `3D interp err: ${Math.abs(got3 - exp3)}`);
});

await runTest("G3", "EPI Malha Uniforme 1D personalizado converge e chega ao alvo (0 rollouts no treino)", async () => {
  const res = await solveGridEPI({
    userProblem: create1DProblem(),
    gridKind: "uniform",
    nodesPerAxis: [21],
    policies: 8,
    generations: 4,
    evalSweeps: 16,
    seed: 101,
  });
  assert.equal(res.counters.training_full_rollouts, 0);
  assert.equal(res.controller.gridKind, "uniform");
  assert.equal(res.controller.totalNodes, 21);
  const ep = simulateGridEpiEpisode(res.controller, [0.8]);
  assert.equal(ep.arrived, true, `1D uniforme deveria chegar (status=${ep.status})`);
  assert.ok(ep.cost !== null && ep.cost < 2.0);
});

await runTest("G4", "EPI Malha Uniforme vs Adaptativa 2D (Integrador Duplo AST) com refinamento e round-trip", async () => {
  const spec = createDoubleIntegratorUserSpec();
  const uni = await solveGridEPI({
    userProblem: spec,
    gridKind: "uniform",
    nodesPerAxis: [11, 11],
    policies: 10,
    generations: 5,
    evalSweeps: 18,
    seed: 202,
  });
  assert.equal(uni.counters.training_full_rollouts, 0);
  assert.equal(uni.controller.totalNodes, 121);

  const adap = await solveGridEPI({
    userProblem: spec,
    gridKind: "adaptive",
    nodesPerAxis: [7, 7],
    policies: 10,
    generations: 6,
    evalSweeps: 18,
    adaptiveTolerance: 0.02,
    maxRefinements: 2,
    seed: 202,
  });
  assert.equal(adap.counters.training_full_rollouts, 0);
  assert.equal(adap.controller.gridKind, "adaptive");
  assert.ok(
    adap.controller.refinementStages.length >= 2,
    "Adaptativa deve executar múltiplos estágios de refinamento",
  );
  assert.ok(
    adap.controller.totalNodes > 49,
    `Adaptativa deve aumentar os nós acima de 49 (obtido ${adap.controller.totalNodes})`,
  );

  // Round-trip JSON bit-exato
  const ser = serializeGridEpiController(adap.controller);
  assert.equal(ser.schema, GRID_EPI_CONTROLLER_SCHEMA);
  const restored = deserializeGridEpiController(JSON.parse(JSON.stringify(ser)));
  const ep1 = simulateGridEpiEpisode(adap.controller, [0.6, -0.2]);
  const ep2 = simulateGridEpiEpisode(restored, [0.6, -0.2]);
  assert.equal(ep1.arrived, true, `2D adaptativa deveria chegar (status=${ep1.status})`);
  assert.equal(ep1.cost, ep2.cost, "Round-trip deve reproduzir exatamente o custo");
  assert.equal(ep1.steps, ep2.steps);
});

await runTest("G5", "EPI Malha Adaptativa 3D personalizado (2 ações) funciona dentro do orçamento", async () => {
  const res = await solveGridEPI({
    userProblem: create3DProblem(),
    gridKind: "adaptive",
    nodesPerAxis: [5, 5, 5],
    policies: 8,
    generations: 4,
    evalSweeps: 14,
    adaptiveTolerance: 0.03,
    maxRefinements: 1,
    seed: 303,
  });
  assert.equal(res.counters.training_full_rollouts, 0);
  assert.equal(res.controller.d, 3);
  assert.ok(res.controller.totalNodes >= 125);
  const ep = simulateGridEpiEpisode(res.controller, [0.7, -0.5, 0.6]);
  assert.equal(ep.arrived, true, `3D adaptativa deveria chegar (status=${ep.status})`);
});

console.log(`\nResumo WP-EPI-28 Malha Uniforme/Adaptativa: ${passed}/5 blocos PASS.`);
