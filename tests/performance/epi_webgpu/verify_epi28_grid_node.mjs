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

await runTest("G6", "EPI Malha Uniforme 4D/5D (interpolação multilinear exata, treino sem rollouts e bloqueio adaptativa 4D)", async () => {
  // 4D multilinear exactness: f(x0,x1,x2,x3) = 0.1 + 0.2*x0 - 0.15*x1 + 0.3*x2 - 0.25*x3 + 0.05*x0*x3
  const ax4 = [
    buildUniformAxis(-1, 1, 3),
    buildUniformAxis(-1, 1, 3),
    buildUniformAxis(-1, 1, 3),
    buildUniformAxis(-1, 1, 3),
  ];
  const g4 = computeStrides(ax4);
  const v4 = new Float64Array(g4.totalNodes);
  for (let i0 = 0; i0 < 3; i0++) {
    for (let i1 = 0; i1 < 3; i1++) {
      for (let i2 = 0; i2 < 3; i2++) {
        for (let i3 = 0; i3 < 3; i3++) {
          const idx =
            i0 * g4.strides[0] + i1 * g4.strides[1] + i2 * g4.strides[2] + i3 * g4.strides[3];
          v4[idx] =
            0.1 +
            0.2 * ax4[0][i0] -
            0.15 * ax4[1][i1] +
            0.3 * ax4[2][i2] -
            0.25 * ax4[3][i3] +
            0.05 * ax4[0][i0] * ax4[3][i3];
        }
      }
    }
  }
  const pt4 = [0.33, -0.41, 0.72, -0.19];
  const got4 = interpScalarGridND(ax4, g4.strides, v4, pt4);
  const exp4 = 0.1 + 0.2 * pt4[0] - 0.15 * pt4[1] + 0.3 * pt4[2] - 0.25 * pt4[3] + 0.05 * pt4[0] * pt4[3];
  assert.ok(Math.abs(got4 - exp4) < 1e-14, `4D interp err: ${Math.abs(got4 - exp4)}`);

  // 5D multilinear exactness: f(x) = 0.05 + sum c_k x_k
  const ax5 = Array.from({ length: 5 }, () => buildUniformAxis(-1, 1, 3));
  const g5 = computeStrides(ax5);
  const v5 = new Float64Array(g5.totalNodes);
  const c5 = [0.12, -0.18, 0.24, -0.09, 0.31];
  for (let idx = 0; idx < g5.totalNodes; idx++) {
    let rem = idx;
    let val = 0.05;
    for (let k = 0; k < 5; k++) {
      const ik = Math.floor(rem / g5.strides[k]);
      rem -= ik * g5.strides[k];
      val += c5[k] * ax5[k][ik];
    }
    v5[idx] = val;
  }
  const pt5 = [0.21, -0.63, 0.44, -0.12, 0.87];
  const got5 = interpScalarGridND(ax5, g5.strides, v5, pt5);
  const exp5 = 0.05 + c5.reduce((s, ck, k) => s + ck * pt5[k], 0);
  assert.ok(Math.abs(got5 - exp5) < 1e-14, `5D interp err: ${Math.abs(got5 - exp5)}`);

  // 4D uniform grid EPI (5^4 = 625 nós)
  const spec4 = createUserProblemSpec({
    id: "custom_4d_ast",
    label: "Sistema Linear 4D Personalizado",
    states: [
      { name: "x1", lower: -1, upper: 1 },
      { name: "x2", lower: -1, upper: 1 },
      { name: "x3", lower: -1, upper: 1 },
      { name: "x4", lower: -1, upper: 1 },
    ],
    actions: [
      { name: "u1", lower: -1, upper: 1 },
      { name: "u2", lower: -1, upper: 1 },
    ],
    dynamics: [
      "-0.5*x1 + 0.1*x2 + u1",
      "-0.5*x2 + 0.1*x3 + 0.5*u1",
      "-0.5*x3 + 0.1*x4 + u2",
      "-0.5*x4 + 0.5*u2",
    ],
    target: { lower: [-0.25, -0.25, -0.25, -0.25], upper: [0.25, 0.25, 0.25, 0.25] },
    cost: {
      constant: 0.2,
      q: [
        [1, 0, 0, 0],
        [0, 1, 0, 0],
        [0, 0, 1, 0],
        [0, 0, 0, 1],
      ],
      r: [
        [0.1, 0],
        [0, 0.1],
      ],
    },
    dt: 0.2,
    horizonSteps: 25,
    substeps: 2,
  });
  const res4 = await solveGridEPI({
    userProblem: spec4,
    gridKind: "uniform",
    nodesPerAxis: [5, 5, 5, 5],
    policies: 6,
    generations: 3,
    evalSweeps: 10,
    seed: 404,
  });
  assert.equal(res4.counters.training_full_rollouts, 0);
  assert.equal(res4.controller.d, 4);
  assert.equal(res4.controller.totalNodes, 625);
  const ser4 = serializeGridEpiController(res4.controller);
  const restored4 = deserializeGridEpiController(JSON.parse(JSON.stringify(ser4)));
  const ep4a = simulateGridEpiEpisode(res4.controller, [0.6, -0.5, 0.5, -0.4]);
  const ep4b = simulateGridEpiEpisode(restored4, [0.6, -0.5, 0.5, -0.4]);
  assert.equal(ep4a.cost, ep4b.cost);
  assert.equal(ep4a.arrived, true, `4D uniforme deveria chegar (status=${ep4a.status})`);

  // Adaptive grid on 4D must reject with RangeError
  await assert.rejects(
    () =>
      solveGridEPI({
        userProblem: spec4,
        gridKind: "adaptive",
        nodesPerAxis: [3, 3, 3, 3],
        policies: 4,
        generations: 2,
        evalSweeps: 6,
        seed: 404,
      }),
    RangeError,
  );

  // 5D uniform grid EPI (3^5 = 243 nós)
  const spec5 = createUserProblemSpec({
    id: "custom_5d_ast",
    label: "Sistema Linear 5D Personalizado",
    states: [
      { name: "x1", lower: -1, upper: 1 },
      { name: "x2", lower: -1, upper: 1 },
      { name: "x3", lower: -1, upper: 1 },
      { name: "x4", lower: -1, upper: 1 },
      { name: "x5", lower: -1, upper: 1 },
    ],
    actions: [
      { name: "u1", lower: -1, upper: 1 },
      { name: "u2", lower: -1, upper: 1 },
    ],
    dynamics: [
      "-0.6*x1 + u1",
      "-0.6*x2 + 0.5*u1",
      "-0.6*x3 + u2",
      "-0.6*x4 + 0.5*u2",
      "-0.6*x5 + 0.3*u1 + 0.3*u2",
    ],
    target: {
      lower: [-0.25, -0.25, -0.25, -0.25, -0.25],
      upper: [0.25, 0.25, 0.25, 0.25, 0.25],
    },
    cost: {
      constant: 0.2,
      q: [
        [1, 0, 0, 0, 0],
        [0, 1, 0, 0, 0],
        [0, 0, 1, 0, 0],
        [0, 0, 0, 1, 0],
        [0, 0, 0, 0, 1],
      ],
      r: [
        [0.1, 0],
        [0, 0.1],
      ],
    },
    dt: 0.2,
    horizonSteps: 25,
    substeps: 2,
  });
  const res5 = await solveGridEPI({
    userProblem: spec5,
    gridKind: "uniform",
    nodesPerAxis: [3, 3, 3, 3, 3],
    policies: 6,
    generations: 3,
    evalSweeps: 8,
    seed: 505,
  });
  assert.equal(res5.counters.training_full_rollouts, 0);
  assert.equal(res5.controller.d, 5);
  assert.equal(res5.controller.totalNodes, 243);
  const ep5 = simulateGridEpiEpisode(res5.controller, [0.5, -0.4, 0.5, -0.4, 0.3]);
  assert.equal(ep5.arrived, true, `5D uniforme deveria chegar (status=${ep5.status})`);
});

console.log(`\nResumo WP-EPI-28 Malha Uniforme/Adaptativa: ${passed}/6 blocos PASS.`);
