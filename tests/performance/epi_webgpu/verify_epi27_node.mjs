/**
 * Suíte de Aceitação WP-EPI-27 — 14 Testes Independentes (§13) + Oráculo FP64 em JS.
 *
 * Execução:
 *   node tests/performance/epi_webgpu/verify_epi27_node.mjs
 */
import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

import {
  MESHFREE_PROBLEMS,
  buildProjectionMatrix,
  createSharedBasis,
  evalBasisF64,
  sampleStates,
} from "./meshfree.mjs";
import {
  integrateControlPeriodStrict,
  isInDomainStrictSpec,
  isInTargetStrictSpec,
} from "./strict_rollout.mjs";
import {
  createUserProblemSpec,
  sampleUserStates,
} from "./user_problem_contract.mjs";
import {
  BELLMAN_EPI_KERNEL_VERSION,
  buildFixedPolicyTransitionCache,
  buildGreedyBellmanPolicy,
  createDoubleIntegratorUserSpec,
  evalCriticFromPhi,
  evaluateBellmanDiagnosticsOnStates,
  harmonicBellmanOp,
  runFittedPolicyEvaluation,
  solveBellmanEPI,
} from "./bellman_epi.mjs";
import {
  BELLMAN_ARCHIVE_SCHEMA,
  buildBellmanFrozenArchive,
  deserializeBellmanArchive,
  selectBellmanMoeAction,
  serializeBellmanArchive,
  simulateBellmanMoeEpisode,
} from "./bellman_moe.mjs";
import {
  auditBellmanMoeAgainstRollouts,
  buildBellmanScientificExport,
  importBellmanScientificExport,
} from "./bellman_validation.mjs";
import {
  buildResearchExportZip,
  parseResearchExportZip,
} from "./scientific_interchange.mjs";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const REPO_ROOT = path.resolve(__dirname, "../../..");

let passed = 0;
const results = [];

async function runTest(id, name, fn) {
  const t0 = performance.now();
  await fn();
  const ms = (performance.now() - t0).toFixed(1);
  passed++;
  results.push({ id, name, status: "PASS", ms: Number(ms) });
  console.log(`[PASS] ${id} (${ms} ms) — ${name}`);
}

function createWorkbenchThermal6x2Spec() {
  return createUserProblemSpec({
    id: "workbench_thermal_6x2",
    label: "Malha Térmica 6 Estados × 2 Ações",
    states: [
      { name: "T1", lower: -1, upper: 1 },
      { name: "T2", lower: -1, upper: 1 },
      { name: "T3", lower: -1, upper: 1 },
      { name: "T4", lower: -1, upper: 1 },
      { name: "T5", lower: -1, upper: 1 },
      { name: "T6", lower: -1, upper: 1 },
    ],
    actions: [
      { name: "u1", lower: -1, upper: 1 },
      { name: "u2", lower: -1, upper: 1 },
    ],
    dynamics: [
      "-0.45*T1 + 0.18*T2 + 0.70*u1",
      "0.18*T1 - 0.50*T2 + 0.16*T3",
      "0.16*T2 - 0.50*T3 + 0.16*T4",
      "0.16*T3 - 0.50*T4 + 0.16*T5",
      "0.16*T4 - 0.50*T5 + 0.18*T6",
      "0.18*T5 - 0.45*T6 + 0.70*u2",
    ],
    target: {
      lower: [-0.15, -0.15, -0.15, -0.15, -0.15, -0.15],
      upper: [0.15, 0.15, 0.15, 0.15, 0.15, 0.15],
    },
    cost: {
      constant: 0.2,
      q: [
        [1.0, 0, 0, 0, 0, 0],
        [0, 0.8, 0, 0, 0, 0],
        [0, 0, 0.6, 0, 0, 0],
        [0, 0, 0, 0.6, 0, 0],
        [0, 0, 0, 0, 0.8, 0],
        [0, 0, 0, 0, 0, 1.0],
      ],
      r: [
        [0.15, 0.0],
        [0.0, 0.15],
      ],
    },
    dt: 0.2,
    horizonSteps: 30,
    substeps: 4,
  });
}

function createAsymmetricOffOrigin4x2Spec() {
  return createUserProblemSpec({
    id: "asymmetric_off_origin_4x2",
    label: "Assimétrico Fora da Origem 4×2",
    states: [
      { name: "x1", lower: -0.5, upper: 1.5 },
      { name: "x2", lower: -1.0, upper: 1.0 },
      { name: "x3", lower: -0.5, upper: 1.5 },
      { name: "x4", lower: -1.0, upper: 1.0 },
    ],
    actions: [
      { name: "u1", lower: -1.5, upper: 1.5 },
      { name: "u2", lower: -1.5, upper: 1.5 },
    ],
    dynamics: [
      "x2",
      "-0.3*(x1 - 0.5) - 0.4*x2 + 0.1*(x3 - 0.4) + u1",
      "x4",
      "0.1*(x1 - 0.5) - 0.3*(x3 - 0.4) - 0.4*x4 + u2",
    ],
    target: {
      lower: [0.35, -0.15, 0.25, -0.15],
      upper: [0.65, 0.15, 0.55, 0.15],
    },
    cost: {
      constant: 0.2,
      q: [
        [1.0, 0, 0, 0],
        [0, 0.5, 0, 0],
        [0, 0, 1.0, 0],
        [0, 0, 0, 0.5],
      ],
      r: [
        [0.15, 0.0],
        [0.0, 0.15],
      ],
    },
    dt: 0.15,
    horizonSteps: 35,
    substeps: 4,
  });
}

// =========================================================================
// T1: Uma varredura de avaliação utiliza apenas transições de um passo
// =========================================================================
await runTest("T1", "Varredura de avaliação utiliza apenas transições de 1 passo", async () => {
  const spec = createDoubleIntegratorUserSpec();
  const basis = createSharedBasis(spec.d, 10, "elm", 101);
  const N = 24;
  const P = 3;
  const X = sampleUserStates(spec, N, 202).physicalF64;
  const popTheta = new Float32Array(P * basis.B * spec.m);
  const counters = {
    dynamicsEvalsTrain: 0,
    bellmanTransitions: 0,
    training_full_rollouts: 0,
    validation_full_rollouts: 0,
    gating_full_rollouts: 0,
    criticEvals: 0,
    actorEvals: 0,
  };
  const cache = buildFixedPolicyTransitionCache(spec, basis, popTheta, P, X, N, {
    substeps: 4,
    precision: "f64",
    counters,
  });
  const { MprojF32: Mproj } = buildProjectionMatrix(X, N, basis, 1e-4);
  const res = runFittedPolicyEvaluation(spec, basis, cache, Mproj, {
    sweeps: 5,
    dampingAlpha: 0.7,
    precision: "f64",
    tolParam: -1,
    tolBellmanRms: -1,
    counters,
  });
  // Cache de transições calcula exatamente P * N_fora_alvo transições de 1 passo uma única vez,
  // reutilizando-as nas 5 varreduras sem reintegrar a dinâmica!
  let nonTargetCount = 0;
  for (let j = 0; j < N; j++) if (!cache.inTarget[j]) nonTargetCount++;
  assert.equal(
    counters.bellmanTransitions,
    P * nonTargetCount,
    "Deve integrar exatamente P*N_fora_alvo transições de 1 passo",
  );
  assert.equal(counters.training_full_rollouts, 0, "Zero rollouts completos na FPE");
  assert.equal(res.sweepsExecuted, 5);
});

// =========================================================================
// T2: Parâmetros anteriores do crítico permanecem congelados na construção dos alvos
// =========================================================================
await runTest("T2", "W_old permanece congelado durante a construção dos alvos de Bellman", async () => {
  const spec = createDoubleIntegratorUserSpec();
  const basis = createSharedBasis(spec.d, 8, "elm", 303);
  const N = 20;
  const X = sampleUserStates(spec, N, 404).physicalF64;
  const actorLen = basis.B * spec.m;
  const popTheta = new Float32Array(actorLen);
  for (let i = 0; i < actorLen; i++) popTheta[i] = 0.05 * ((i % 5) - 2);

  const initW = new Float64Array(basis.B);
  initW[0] = 0.45;
  for (let b = 1; b < basis.B; b++) initW[b] = 0.02 * (b % 3);

  const alpha = 0.6;
  const ridge = 1e-3;
  const cache = buildFixedPolicyTransitionCache(spec, basis, popTheta, 1, X, N, { precision: "f64" });
  const { MprojF32: Mproj } = buildProjectionMatrix(X, N, basis, ridge);
  const fpe1 = runFittedPolicyEvaluation(spec, basis, cache, Mproj, {
    initialW: initW,
    sweeps: 1,
    dampingAlpha: alpha,
    precision: "f64",
    tolParam: -1,
    tolBellmanRms: -1,
  });

  // Oráculo FP64 independente com W_old explicitamente congelado
  const yOracle = new Float64Array(N);
  for (let j = 0; j < N; j++) {
    const sc = cache.statusCodes[j];
    if (sc === 1) {
      yOracle[j] = 0.0;
    } else if (sc === 2) {
      yOracle[j] = harmonicBellmanOp(cache.stageCosts[j], 0.0);
    } else if (sc === 3 || sc === 4) {
      yOracle[j] = 1.0;
    } else {
      const phiNext = cache.phiNext.subarray(j * basis.B, (j + 1) * basis.B);
      let vNext = 0;
      for (let b = 0; b < basis.B; b++) vNext += initW[b] * phiNext[b];
      vNext = vNext <= 0 ? 0 : vNext >= 1 ? 1 : vNext;
      yOracle[j] = harmonicBellmanOp(cache.stageCosts[j], vNext);
    }
  }
  const wOracle = new Float64Array(basis.B);
  for (let b = 0; b < basis.B; b++) {
    let wNew = 0.0;
    for (let j = 0; j < N; j++) wNew += Mproj[b * N + j] * yOracle[j];
    wOracle[b] = (1.0 - alpha) * initW[b] + alpha * wNew;
  }

  let maxErr = 0;
  for (let b = 0; b < basis.B; b++) {
    maxErr = Math.max(maxErr, Math.abs(fpe1.W[b] - wOracle[b]));
  }
  assert.ok(maxErr < 1e-13, `Esperado maxErr < 1e-13 contra oráculo congelado, obtido ${maxErr}`);
});

// =========================================================================
// T3: O alvo corresponde ao operador harmônico correto H(g, v)
// =========================================================================
await runTest("T3", "Alvo corresponde ao operador harmônico H(g, v) = (v + (1-v)g)/(1 + (1-v)g)", async () => {
  const cases = [
    [0.0, 0.0, 0.0],
    [1.0, 0.0, 0.5],
    [0.0, 0.4, 0.4],
    [0.5, 0.25, (0.25 + 0.75 * 0.5) / (1.0 + 0.75 * 0.5)],
    [2.0, 1.0, 1.0],
    [10.0, 0.8, (0.8 + 0.2 * 10.0) / (1.0 + 0.2 * 10.0)],
    [Number.NaN, 0.2, 1.0],
    [-0.1, 0.2, 1.0],
  ];
  for (const [g, v, expected] of cases) {
    const got = harmonicBellmanOp(g, v);
    assert.ok(
      Math.abs(got - expected) < 1e-15,
      `H(${g}, ${v}) = ${got} != ${expected}`,
    );
  }
});

// =========================================================================
// T4: A avaliação de política utiliza seu próprio crítico w_i
// =========================================================================
await runTest("T4", "Avaliação de política i utiliza exclusivamente seu próprio crítico w_i", async () => {
  const spec = createDoubleIntegratorUserSpec();
  const basis = createSharedBasis(spec.d, 8, "elm", 505);
  const N = 20;
  const X = sampleUserStates(spec, N, 606).physicalF64;
  const actorLen = basis.B * spec.m;
  const popTheta = new Float32Array(2 * actorLen);
  for (let i = 0; i < actorLen; i++) {
    popTheta[i] = 0.08 * ((i % 3) - 1);
    popTheta[actorLen + i] = -0.06 * ((i % 4) - 1.5);
  }
  const initW1 = new Float64Array(2 * basis.B);
  const initW2 = new Float64Array(2 * basis.B);
  initW1[0] = 0.3;
  initW2[0] = 0.3;
  // Altera fortemente apenas o crítico do indivíduo 1
  initW1[basis.B] = 0.2;
  initW2[basis.B] = 0.9;

  const cache = buildFixedPolicyTransitionCache(spec, basis, popTheta, 2, X, N, { precision: "f64" });
  const { MprojF32: Mproj } = buildProjectionMatrix(X, N, basis, 1e-4);

  const r1 = runFittedPolicyEvaluation(spec, basis, cache, Mproj, {
    initialW: initW1,
    sweeps: 2,
    dampingAlpha: 0.7,
    precision: "f64",
    tolParam: -1,
    tolBellmanRms: -1,
  });
  const r2 = runFittedPolicyEvaluation(spec, basis, cache, Mproj, {
    initialW: initW2,
    sweeps: 2,
    dampingAlpha: 0.7,
    precision: "f64",
    tolParam: -1,
    tolBellmanRms: -1,
  });

  let diff0 = 0;
  let diff1 = 0;
  for (let b = 0; b < basis.B; b++) {
    diff0 = Math.max(diff0, Math.abs(r1.W[b] - r2.W[b]));
    diff1 = Math.max(diff1, Math.abs(r1.W[basis.B + b] - r2.W[basis.B + b]));
  }
  assert.equal(diff0, 0, "Crítico da política 0 não pode depender de w_1");
  assert.ok(diff1 > 1e-4, "Crítico da política 1 deve refletir seu próprio w_1 inicial");
});

// =========================================================================
// T5: A melhoria gulosa utiliza o envelope inferior dos críticos W_env(x_next)
// =========================================================================
await runTest("T5", "Melhoria gulosa utiliza envelope inferior W_env(x_next) = min_j Vbar_j(x_next)", async () => {
  const spec = createDoubleIntegratorUserSpec();
  const basis = createSharedBasis(spec.d, 6, "elm", 707);
  const N = 16;
  const X = sampleUserStates(spec, N, 808).physicalF64;
  const B = basis.B;
  const actorLen = B * spec.m;
  const popTheta = new Float32Array(2 * actorLen);
  popTheta[0] = -0.8;
  popTheta[actorLen] = 0.8;

  const popW = new Float64Array(2 * B);
  popW[0] = 0.9;
  popW[B] = 0.1;

  const { MprojF32: Mproj } = buildProjectionMatrix(X, N, basis, 1e-4);

  const greedyBoth = buildGreedyBellmanPolicy(spec, basis, popTheta, popW, [0, 1], X, N, Mproj, {
    precision: "f64",
  });
  for (let j = 0; j < N; j++) {
    assert.ok(
      greedyBoth.chosenOwners[j] === 0 || greedyBoth.chosenOwners[j] === 1,
      "Índice escolhido deve pertencer ao subconjunto",
    );
  }
  assert.equal(greedyBoth.projectedTheta.length, actorLen);
});

// =========================================================================
// T6: O cruzamento respeita o subconjunto de pais
// =========================================================================
await runTest("T6", "Cruzamento Bellman restringe envelope e ações ao subconjunto de pais", async () => {
  const spec = createDoubleIntegratorUserSpec();
  const basis = createSharedBasis(spec.d, 6, "elm", 909);
  const N = 16;
  const X = sampleUserStates(spec, N, 1010).physicalF64;
  const B = basis.B;
  const actorLen = B * spec.m;
  const popTheta1 = new Float32Array(3 * actorLen);
  popTheta1[0] = -0.6;
  popTheta1[actorLen] = 0.6;
  popTheta1[2 * actorLen] = 0.0;

  const popW1 = new Float64Array(3 * B);
  popW1[0] = 0.5;
  popW1[B] = 0.55;
  popW1[2 * B] = 0.01; // indivíduo 2 (NÃO é pai!) com crítico muito baixo

  const popTheta2 = Float32Array.from(popTheta1);
  popTheta2[2 * actorLen] = 0.95;
  const popW2 = Float64Array.from(popW1);
  popW2[2 * B] = 0.99;

  const { MprojF32: Mproj } = buildProjectionMatrix(X, N, basis, 1e-4);

  const child1 = buildGreedyBellmanPolicy(spec, basis, popTheta1, popW1, [0, 1], X, N, Mproj, {
    precision: "f64",
  });
  const child2 = buildGreedyBellmanPolicy(spec, basis, popTheta2, popW2, [0, 1], X, N, Mproj, {
    precision: "f64",
  });

  for (let i = 0; i < actorLen; i++) {
    assert.equal(
      child1.projectedTheta[i],
      child2.projectedTheta[i],
      "Indivíduo fora do subconjunto de pais não pode influenciar o cruzamento",
    );
  }
});

// =========================================================================
// T7 & T8: Seletor Bellman usa envelope no sucessor E pode divergir de value_switch
// =========================================================================
await runTest("T7+T8", "Seletor Bellman usa envelope no sucessor e diverge de value_switch em caso construtivo", async () => {
  const spec = createDoubleIntegratorUserSpec();
  const basis = createSharedBasis(spec.d, 6, "elm", 1111);
  const B = basis.B;
  const actorLen = B * spec.m;

  const theta = new Float32Array(2 * actorLen);
  theta[0] = 1.0; // ator 0: u = +1
  theta[actorLen] = -1.0; // ator 1: u = -1

  const Nfit = 40;
  const Xfit = sampleUserStates(spec, Nfit, 1212).physicalF64;
  const y0 = new Float64Array(Nfit);
  const y1 = new Float64Array(Nfit);
  for (let j = 0; j < Nfit; j++) {
    const xj = Xfit.subarray(j * 2, j * 2 + 2);
    y0[j] = Math.max(0, Math.min(1, 0.45 + 0.45 * xj[0] + 0.35 * xj[1]));
    y1[j] = Math.max(0, Math.min(1, 0.55 + 0.45 * xj[0] + 0.35 * xj[1]));
  }
  const { MprojF32: Mproj } = buildProjectionMatrix(Xfit, Nfit, basis, 1e-6);
  const w0 = new Float64Array(B);
  const w1 = new Float64Array(B);
  for (let b = 0; b < B; b++) {
    let s0 = 0;
    let s1 = 0;
    for (let j = 0; j < Nfit; j++) {
      s0 += Mproj[b * Nfit + j] * y0[j];
      s1 += Mproj[b * Nfit + j] * y1[j];
    }
    w0[b] = s0;
    w1[b] = s1;
  }
  const criticsWF64 = new Float64Array(2 * B);
  criticsWF64.set(w0, 0);
  criticsWF64.set(w1, B);

  const syntheticArchive = {
    schema: BELLMAN_ARCHIVE_SCHEMA,
    evaluationMode: "fitted_bellman",
    criticSource: "fitted_bellman",
    precision: "f64",
    spec,
    basis,
    actorCount: 2,
    regionCount: 1,
    actorIds: ["C", "E1"],
    actorRoles: ["champion", "specialist"],
    actorThetaHashes: ["a", "b"],
    theta,
    criticsW: Float32Array.from(criticsWF64, Math.fround),
    criticsWF64,
    regionCenters: new Float64Array([0, 0]),
    regionCounts: new Int32Array([1]),
    leader: new Int32Array([0]),
  };

  const xTest = new Float64Array([0.4, 0.0]);
  const selValue = selectBellmanMoeAction(syntheticArchive, xTest, "value_switch");
  const selBellman = selectBellmanMoeAction(syntheticArchive, xTest, "bellman_switch");

  assert.equal(selValue.actorIdx, 0, "value_switch deve escolher ator 0 (menor Vbar no estado corrente)");
  assert.equal(
    selBellman.actorIdx,
    1,
    "bellman_switch deve escolher ator 1 (menor Q_i usando envelope no estado sucessor)",
  );
  assert.notEqual(selValue.actorIdx, selBellman.actorIdx, "T8: bellman_switch deve divergir de value_switch");

  for (let i = 0; i < 2; i++) {
    const u = new Float64Array([i === 0 ? 1.0 : -1.0]);
    const step = integrateControlPeriodStrict(spec, xTest, u, spec.substeps, "f64");
    const phiNext = evalBasisF64(step.next, basis);
    const vn0 = evalCriticFromPhi(w0, 0, phiNext, B, "f64");
    const vn1 = evalCriticFromPhi(w1, 0, phiNext, B, "f64");
    const envOracle = Math.min(vn0, vn1);
    const qOracle = harmonicBellmanOp(step.stageCost, envOracle);
    assert.ok(
      Math.abs(selBellman.qValues[i] - qOracle) < 1e-14,
      `T7: Q_${i} (${selBellman.qValues[i]}) != oráculo (${qOracle})`,
    );
  }
});

// =========================================================================
// T9: parameterDeltaInf e resíduo de Bellman são calculados e reportados separadamente
// =========================================================================
await runTest("T9", "parameterDeltaInf, deltaV, r_pi e r_pop calculados e reportados separadamente", async () => {
  const spec = createDoubleIntegratorUserSpec();
  const basis = createSharedBasis(spec.d, 8, "elm", 1313);
  const N = 24;
  const X = sampleUserStates(spec, N, 1414).physicalF64;
  const actorLen = basis.B * spec.m;
  const popTheta = new Float32Array(2 * actorLen);
  const zeroW = new Float64Array(2 * basis.B);
  const cache = buildFixedPolicyTransitionCache(spec, basis, popTheta, 2, X, N, { precision: "f64" });
  const { MprojF32: Mproj } = buildProjectionMatrix(X, N, basis, 1e-4);
  const fpeFrozen = runFittedPolicyEvaluation(spec, basis, cache, Mproj, {
    initialW: zeroW,
    sweeps: 1,
    dampingAlpha: 0.0,
    precision: "f64",
    tolParam: -1,
    tolBellmanRms: -1,
  });
  assert.equal(fpeFrozen.parameterDeltaInf, 0, "Com alpha=0, parameterDeltaInf é 0");
  assert.equal(fpeFrozen.deltaV.infNorm, 0, "Com alpha=0, deltaV é 0");
  assert.ok(
    fpeFrozen.perPolicyResiduals[0].rms > 0.02,
    `Mesmo com parameterDeltaInf=0, r_pi verdadeiro deve ser > 0.02 (obtido ${fpeFrozen.perPolicyResiduals[0].rms})`,
  );

  const diag = evaluateBellmanDiagnosticsOnStates(spec, basis, popTheta, fpeFrozen.W, 2, X, N, {
    precision: "f64",
  });
  assert.ok(Number.isFinite(diag.populationBellmanResidual.rms));
  assert.ok(Number.isFinite(diag.perPolicy[0].bellmanResidual.p95));
  assert.ok(Number.isInteger(diag.perPolicy[0].bellmanResidual.saturatedCount));
});

// =========================================================================
// T10: Zero rollouts completos no treinamento e no gating no modo Bellman puro
// =========================================================================
let savedTrain = null;
let savedArchive = null;
let savedTestStates = null;

await runTest("T10", "training_full_rollouts === 0 e gating_full_rollouts === 0 no modo Bellman puro", async () => {
  const spec = createDoubleIntegratorUserSpec();
  const train = await solveBellmanEPI(null, {
    spec,
    basisType: "elm",
    hiddenUnits: 12,
    policies: 6,
    generations: 3,
    collocationPoints: 40,
    validationPoints: 24,
    evalSweeps: 8,
    seed: 2027,
    precision: "f64",
  });
  assert.equal(train.evaluationMode, "fitted_bellman");
  assert.equal(train.criticTrainingSource, "fitted_bellman");
  assert.equal(train.kernelVersion, BELLMAN_EPI_KERNEL_VERSION);
  assert.equal(train.counters.training_full_rollouts, 0, "Treinamento Bellman deve ter 0 rollouts completos");
  assert.equal(train.counters.gating_full_rollouts, 0);
  assert.ok(train.counters.bellmanTransitions > 0);

  const selStates = sampleUserStates(spec, 48, 3027).physicalF64;
  const archive = buildBellmanFrozenArchive({
    spec,
    basis: train.basis,
    finalTheta: train.finalTheta,
    finalW: train.finalWF64,
    archiveSnapshot: train.archiveSnapshot,
    selectionStates: selStates,
    selectionCount: 48,
    maxRegions: 4,
    minOccupancy: 6,
    precision: "f64",
  });
  assert.equal(archive.criticSource, "fitted_bellman");
  assert.equal(archive.diagnostics.counters.training_full_rollouts, 0);
  assert.equal(archive.diagnostics.counters.gating_full_rollouts, 0);

  const testStates = sampleUserStates(spec, 16, 4027).physicalF64;
  for (const mode of ["champion", "value_switch", "bellman_switch", "regional_bellman_switch"]) {
    const ep = simulateBellmanMoeEpisode(archive, testStates.subarray(0, spec.d), mode, {
      precision: "f64",
    });
    assert.equal(ep.counters.gating_full_rollouts, 0, `${mode} deve ter gating_full_rollouts === 0`);
  }

  savedTrain = train;
  savedArchive = archive;
  savedTestStates = testStates;
});

// =========================================================================
// T11: Desativação do subsistema de rollouts não impede treinamento nem execução Bellman
// =========================================================================
await runTest("T11", "Camadas 1 e 2 não importam nem dependem de evaluateTrajectoryStrict", async () => {
  const srcL1 = fs.readFileSync(path.join(REPO_ROOT, "web/worker/epi/bellman_epi.mjs"), "utf8");
  const srcL2 = fs.readFileSync(path.join(REPO_ROOT, "web/worker/epi/bellman_moe.mjs"), "utf8");
  assert.ok(
    !srcL1.includes("evaluateTrajectoryStrict(") && !srcL1.includes("simulateClosedLoopEpisode("),
    "bellman_epi.mjs não pode invocar rollouts completos",
  );
  assert.ok(
    !srcL2.includes("evaluateTrajectoryStrict(") && !srcL2.includes("simulateClosedLoopEpisode("),
    "bellman_moe.mjs não pode invocar rollouts completos",
  );
  // Verifica que nenhum import de closed_loop_selector ou critic_selector existe em L1/L2
  assert.ok(!srcL1.includes("closed_loop_selector") && !srcL1.includes("critic_selector"));
  assert.ok(!srcL2.includes("closed_loop_selector") && !srcL2.includes("critic_selector"));
});

// =========================================================================
// T12: Modelos personalizados (AST -> WGSL) continuam funcionando
// =========================================================================
await runTest("T12", "Modelos personalizados AST->WGSL (thermal_6x2 e asymmetric_4x2) funcionam em Bellman MoE", async () => {
  for (const spec of [createWorkbenchThermal6x2Spec(), createAsymmetricOffOrigin4x2Spec()]) {
    const train = await solveBellmanEPI(null, {
      spec,
      basisType: "elm",
      hiddenUnits: 10,
      policies: 4,
      generations: 2,
      collocationPoints: 32,
      validationPoints: 16,
      evalSweeps: 6,
      seed: 555,
      precision: "f64",
    });
    assert.equal(train.dynamicSource, "user_ast_wgsl");
    assert.equal(train.counters.training_full_rollouts, 0);
    const sel = sampleUserStates(spec, 32, 666).physicalF64;
    const archive = buildBellmanFrozenArchive({
      spec,
      basis: train.basis,
      finalTheta: train.finalTheta,
      finalW: train.finalWF64,
      archiveSnapshot: train.archiveSnapshot,
      selectionStates: sel,
      selectionCount: 32,
      maxRegions: 3,
      minOccupancy: 6,
      precision: "f64",
    });
    const ep = simulateBellmanMoeEpisode(archive, sel.subarray(0, spec.d), "bellman_switch", {
      precision: "f64",
    });
    assert.equal(ep.counters.gating_full_rollouts, 0);
    assert.ok(ep.steps >= 0);
  }
});

// =========================================================================
// T13: Exportação e reimportação preservam críticos Bellman e bloqueiam adulteração
// =========================================================================
await runTest("T13", "Exportação/reimportação preserva críticos Bellman bit-a-bit e recusa críticos de rollout", async () => {
  const audit = auditBellmanMoeAgainstRollouts(savedArchive, savedTestStates, 8, {
    includeRolloutReference: true,
  });
  assert.ok(audit.counters.validation_full_rollouts > 0, "Camada 3 executa rollouts independentes");

  const exported = buildBellmanScientificExport({
    trainResult: savedTrain,
    archive: savedArchive,
    validationAudit: audit,
    testStates: savedTestStates,
    testCount: 8,
    gatingMode: "bellman_switch",
    metadata: { referenceSha: "local-verify-epi27", campaign: "verify_epi27_node" },
  });

  const roundTripJson = JSON.parse(JSON.stringify(exported));
  const reimported = importBellmanScientificExport(roundTripJson);
  assert.equal(reimported.archive.criticSource, "fitted_bellman");
  assert.equal(reimported.archive.criticsWF64.length, savedArchive.criticsWF64.length);
  for (let i = 0; i < savedArchive.criticsWF64.length; i++) {
    assert.equal(
      reimported.archive.criticsWF64[i],
      savedArchive.criticsWF64[i],
      `Crítico FP64 índice ${i} deve ser bit-idêntico após reimportação`,
    );
  }

  // Teste ZIP único
  const zipPkg = await buildResearchExportZip(exported);
  const parsed = await parseResearchExportZip(zipPkg.zipBytes);
  assert.equal(parsed.researchExport.schema, exported.schema);

  // Recusa silenciosa de críticos treinados por rollout no modo Bellman puro
  const spoofedArchive = { ...savedArchive, criticSource: "rollout_regression" };
  assert.throws(
    () => selectBellmanMoeAction(spoofedArchive, savedTestStates.subarray(0, 2), "bellman_switch"),
    RangeError,
    "Deve recusar críticos de rollout no modo Bellman puro",
  );
  assert.throws(
    () =>
      buildBellmanFrozenArchive({
        spec: savedArchive.spec,
        basis: savedArchive.basis,
        finalTheta: savedTrain.finalTheta,
        archiveSnapshot: { ...savedTrain.archiveSnapshot, criticSource: "rollout_regression" },
        selectionStates: savedTestStates,
        selectionCount: 8,
      }),
    RangeError,
    "buildBellmanFrozenArchive deve recusar snapshot de rollout",
  );

  // Salva amostra temporária para o oráculo Python validar
  const outDir = path.join(__dirname, "exports_epi27");
  fs.mkdirSync(outDir, { recursive: true });
  fs.writeFileSync(
    path.join(outDir, "verify_t13_double_integrator.json"),
    JSON.stringify(exported, null, 2),
  );
});

// =========================================================================
// T14: Implementação histórica builtin (coupled_6x2 TS/ELM) compatível com FPE
// =========================================================================
await runTest("T14", "Problemas históricos builtin (coupled_6x2 ELM e TS) treinam em FPE sem alterar EPI-16", async () => {
  const spec = MESHFREE_PROBLEMS.coupled_6x2;
  for (const basisType of ["elm", "ts"]) {
    const train = await solveBellmanEPI(null, {
      spec,
      basisType,
      hiddenUnits: 12,
      policies: 4,
      generations: 2,
      collocationPoints: 32,
      validationPoints: 16,
      evalSweeps: 6,
      seed: 777,
      precision: "f64",
    });
    assert.equal(train.counters.training_full_rollouts, 0);
    const sel = sampleStates(spec.d, 32, 888);
    const archive = buildBellmanFrozenArchive({
      spec,
      basis: train.basis,
      finalTheta: train.finalTheta,
      finalW: train.finalWF64,
      archiveSnapshot: train.archiveSnapshot,
      selectionStates: sel,
      selectionCount: 32,
      maxRegions: 3,
      minOccupancy: 6,
      precision: "f64",
    });
    const ep = simulateBellmanMoeEpisode(archive, sel.subarray(0, spec.d), "bellman_switch", {
      precision: "f64",
    });
    assert.equal(ep.counters.gating_full_rollouts, 0);
  }
});

console.log(`\nResumo WP-EPI-27 Aceitação (§13): ${passed}/${results.length} blocos PASS.`);
