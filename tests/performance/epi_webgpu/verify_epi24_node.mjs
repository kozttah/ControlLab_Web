/**
 * Verificação determinística em Node.js para WP-EPI-24:
 *  1. Rejeições explícitas do contrato `epi-user-problem/1.0` (point_lqr, alvo fora do domínio,
 *     nominal_action fora dos limites, limites invertidos, custo negativo, conflito userProblem+problem).
 *  2. Correspondência exata físico <-> normalizado para sistemas assimétricos fora da origem.
 *  3. Comparação com referências FP64 MANUAIS INDEPENDENTES (sem reusar o compilador AST):
 *     - Caso A: coupled_6x2 reconstruído via AST vs equações manuais;
 *     - Caso B: workbench_thermal_6x2 (6 zonas não lineares) vs equações manuais da bancada;
 *     - Caso C: sistema 4x2 assimétrico com equilíbrio fora da origem vs equações manuais;
 *     - Caso D: custo de tempo mínimo e custo quadrático estruturado vs equações manuais;
 *     - Caso E: dois sistemas 4x2 com mesma dimensão e parâmetros dinâmicos distintos.
 *  4. Intercâmbio científico `epi-mono-scientific-export/1`: exportação, round-trip exato,
 *     preservação FP32/IEEE-754 hex e rejeição fail-closed de adulteração.
 */
import assert from "node:assert/strict";
import { MESHFREE_PROBLEMS, createSharedBasis, solveMeshfreeEPI } from "./meshfree.mjs";
import {
  USER_PROBLEM_CONTRACT_VERSION,
  createUserProblemSpec,
  normalizeState,
  denormalizeState,
  normalizeAction,
  denormalizeAction,
  sampleUserStates,
  buildUserInitialTheta,
  buildUserMeshfreeCommonWGSL,
  serializeUserProblemSpec,
  deserializeUserProblemSpec,
  builtinSpecToUserAstProblem,
  createWorkbenchThermalProblem,
} from "./user_problem_contract.mjs";
import {
  evalPolicyForSpec,
  integrateControlPeriodStrict,
  evaluateTrajectoryStrict,
} from "./strict_rollout.mjs";
import { buildFrozenArchive } from "./mono_archive.mjs";
import { fitArchiveCriticsFP32 } from "./critic_selector.mjs";
import { runEpiPreviewSession, probeEpiPreviewCapability } from "./workbench_preview_session.mjs";
import {
  SCIENTIFIC_EXPORT_SCHEMA,
  float32ToHex,
  hexToFloat32,
  buildScientificExport,
  importScientificExport,
  verifyScientificExportEquivalence,
} from "./scientific_interchange.mjs";

// =========================================================================
// 1. Rejeições explícitas do contrato epi-user-problem/1.0
// =========================================================================
let rejectedCount = 0;
const expectThrows = (fn, label) => {
  let threw = false;
  try {
    fn();
  } catch (e) {
    threw = true;
    assert(e instanceof RangeError, `${label} deveria lançar RangeError, lançou ${e?.constructor?.name}`);
  }
  assert(threw, `Deveria rejeitar: ${label}`);
  rejectedCount++;
};

const base2D = {
  name: "base_2d",
  states: [
    { name: "x1", lower: -2, upper: 4 },
    { name: "x2", lower: -1, upper: 5 },
  ],
  actions: [{ name: "u1", lower: -1, upper: 3 }],
  dynamics: ["-0.5*(x1-1) + x2 - 2", "-0.6*(x2-2) + u1 - 1"],
  target: { lower: [0.5, 1.5], upper: [1.5, 2.5] },
  cost: "0.5 + 0.2*(x1-1)^2 + 0.1*(u1-1)^2",
  dt: 0.1,
  horizonSteps: 40,
  nominal_action: [1.0],
};

// Rejeitar point_lqr explicitamente
expectThrows(
  () => createUserProblemSpec({ ...base2D, target: { kind: "point_lqr", state: [1, 2] } }),
  "target.kind === 'point_lqr'"
);
// Rejeitar alvo fora do domínio físico
expectThrows(
  () => createUserProblemSpec({ ...base2D, target: { lower: [-3, 1.5], upper: [1.5, 2.5] } }),
  "alvo fora do domínio"
);
// Rejeitar nominal_action fora dos limites físicos
expectThrows(
  () => createUserProblemSpec({ ...base2D, nominal_action: [4.5] }),
  "nominal_action fora dos limites"
);
// Rejeitar limites invertidos
expectThrows(
  () =>
    createUserProblemSpec({
      ...base2D,
      states: [
        { name: "x1", lower: 5, upper: 2 },
        { name: "x2", lower: -1, upper: 5 },
      ],
    }),
  "limites de estado invertidos"
);
// Rejeitar custo negativo no ponto nominal
expectThrows(
  () => createUserProblemSpec({ ...base2D, cost: "-0.5 + 0.1*x1^2" }),
  "custo negativo no ponto nominal"
);
// Rejeitar diagonal negativa em custo quadrático (R-3)
expectThrows(
  () =>
    createUserProblemSpec({
      ...base2D,
      cost: { constant: 1.0, q: [[-0.2, 0], [0, 0.1]], r: [[0.1]] },
    }),
  "diagonal Q negativa"
);
// Rejeitar d > 20
expectThrows(
  () =>
    createUserProblemSpec({
      ...base2D,
      states: Array.from({ length: 21 }, (_, i) => ({ name: `x${i + 1}`, lower: -1, upper: 1 })),
      dynamics: Array.from({ length: 21 }, (_, i) => `-x${i + 1}`),
      target: { lower: new Array(21).fill(-0.2), upper: new Array(21).fill(0.2) },
    }),
  "d > 20"
);

// Verificar classificação de adaptador sem metadados (B-2)
const mockUnidentifiedGpu = {
  async requestAdapter() {
    return { info: { vendor: "", architecture: "", device: "", description: "" } };
  },
};
const unidProbePermissive = await probeEpiPreviewCapability({
  gpu: mockUnidentifiedGpu,
  requirePhysicalGpu: false,
});
assert.equal(unidProbePermissive.available, true);
assert.equal(unidProbePermissive.isUnidentifiedAdapter, true);
assert.equal(unidProbePermissive.reason, "adapter_unidentified_not_verified_physical");
const unidProbeStrict = await probeEpiPreviewCapability({
  gpu: mockUnidentifiedGpu,
  requirePhysicalGpu: true,
});
assert.equal(unidProbeStrict.available, false);
assert.equal(unidProbeStrict.reason, "adapter_unidentified");

// Guarda anti-fallback silencioso (Teste G) em runEpiPreviewSession e solveMeshfreeEPI
let conflictSessionRejected = false;
try {
  await runEpiPreviewSession({ problem: "coupled_6x2", userProblem: base2D });
} catch (e) {
  conflictSessionRejected = e instanceof RangeError;
}
assert(conflictSessionRejected, "runEpiPreviewSession deve rejeitar problem + userProblem simultâneos");

let conflictSolveRejected = false;
try {
  await solveMeshfreeEPI(null, { problem: "coupled_6x2", userProblem: base2D });
} catch (e) {
  conflictSolveRejected = e instanceof RangeError;
}
assert(conflictSolveRejected, "solveMeshfreeEPI deve rejeitar problem + userProblem simultâneos");

// =========================================================================
// 2. Correspondência físico <-> normalizado para sistema assimétrico fora da origem
// =========================================================================
const asymSpec = createUserProblemSpec({
  name: "asymmetric_off_origin_4x2",
  states: [
    { name: "x1", lower: 2, upper: 10, unit: "m" },
    { name: "x2", lower: -4, upper: 8, unit: "m/s" },
    { name: "x3", lower: 1, upper: 7, unit: "m" },
    { name: "x4", lower: -3, upper: 5, unit: "m/s" },
  ],
  actions: [
    { name: "u1", lower: -2, upper: 6, unit: "N" },
    { name: "u2", lower: 0, upper: 8, unit: "N" },
  ],
  dynamics: [
    "-0.6*(x1 - 6) + 0.5*(x2 - 2) + 0.1*sin(x3 - 4)",
    "-0.7*(x2 - 2) + 0.4*(u1 - 2)",
    "-0.5*(x3 - 4) + 0.5*(x4 - 1) + 0.1*sin(x1 - 6)",
    "-0.6*(x4 - 1) + 0.4*(u2 - 4)",
  ],
  target: {
    lower: [5.2, 1.2, 3.2, 0.2],
    upper: [6.8, 2.8, 4.8, 1.8],
  },
  cost: {
    constant: 0.3,
    q: [
      [0.25, 0, 0, 0],
      [0, 0.25, 0, 0],
      [0, 0, 0.25, 0],
      [0, 0, 0, 0.25],
    ],
    r: [
      [0.15, 0],
      [0, 0.15],
    ],
    state_reference: [6, 2, 4, 1],
    action_reference: [2, 4],
  },
  dt: 0.15,
  horizonSteps: 60,
  substeps: 4,
  nominal_action: [2, 4],
});

assert.equal(asymSpec.contractVersion, USER_PROBLEM_CONTRACT_VERSION);
const xEq = new Float64Array([6, 2, 4, 1]);
const zEq = normalizeState(asymSpec, xEq);
const xEqBack = denormalizeState(asymSpec, zEq);
for (let k = 0; k < 4; k++) {
  assert(Math.abs(xEqBack[k] - xEq[k]) < 1e-14, `Round-trip estado [${k}]`);
}
const uEq = new Float64Array([2, 4]);
const aEq = normalizeAction(asymSpec, uEq);
const uEqBack = denormalizeAction(asymSpec, aEq, "f64");
for (let c = 0; c < 2; c++) {
  assert(Math.abs(uEqBack[c] - uEq[c]) < 1e-14, `Round-trip ação [${c}]`);
}
// Equilíbrio fora da origem deve ter derivada nula e custo igual à constante 0.3
const rhsEq = asymSpec.evalRhsF64(xEq, uEq);
for (let k = 0; k < 4; k++) assert(Math.abs(rhsEq[k]) < 1e-14);
assert(Math.abs(asymSpec.evalCostRateF64(xEq, uEq) - 0.3) < 1e-14);

// =========================================================================
// 3. Comparação com referências FP64 MANUAIS INDEPENDENTES (Casos A, B, C, D, E)
// =========================================================================
function rk4ManualPeriod(rhsFn, costFn, x0, u, dt, substeps) {
  const d = x0.length;
  const h = dt / substeps;
  const x = Float64Array.from(x0);
  const r0 = costFn(x, u);
  const tmp = new Float64Array(d);
  for (let s = 0; s < substeps; s++) {
    const k1 = rhsFn(x, u);
    for (let i = 0; i < d; i++) tmp[i] = x[i] + 0.5 * h * k1[i];
    const k2 = rhsFn(tmp, u);
    for (let i = 0; i < d; i++) tmp[i] = x[i] + 0.5 * h * k2[i];
    const k3 = rhsFn(tmp, u);
    for (let i = 0; i < d; i++) tmp[i] = x[i] + h * k3[i];
    const k4 = rhsFn(tmp, u);
    for (let i = 0; i < d; i++) x[i] += (h / 6) * (k1[i] + 2 * k2[i] + 2 * k3[i] + k4[i]);
  }
  const r1 = costFn(x, u);
  return { next: x, stageCost: 0.5 * dt * (r0 + r1) };
}

// Caso A: coupled_6x2 reconstruído via AST vs referência manual independente
const coupledAst = builtinSpecToUserAstProblem(MESHFREE_PROBLEMS.coupled_6x2);
const manualCoupledRhs = (x, u) =>
  Float64Array.from([
    -0.55 * x[0] + 0.55 * x[1] + 0.12 * Math.sin(x[3]),
    -0.55 * x[1] + 0.55 * x[2],
    -0.55 * x[2] + u[0],
    -0.55 * x[3] + 0.55 * x[4] + 0.12 * Math.sin(x[0]),
    -0.55 * x[4] + 0.55 * x[5],
    -0.55 * x[5] + u[1],
  ]);
const manualCoupledCost = (x, u) => {
  let x2 = 0, u2 = 0;
  for (let i = 0; i < 6; i++) x2 += x[i] * x[i];
  for (let c = 0; c < 2; c++) u2 += u[c] * u[c];
  return 0.4 + 0.35 * (x2 / 6) + 0.2 * (u2 / 2);
};
const xA = new Float64Array([0.42, -0.31, 0.57, -0.25, 0.61, -0.18]);
const uA = new Float64Array([-0.4, 0.35]);
const stepAstA = integrateControlPeriodStrict(coupledAst, xA, uA, 4, "f64");
const stepManA = rk4ManualPeriod(manualCoupledRhs, manualCoupledCost, xA, uA, coupledAst.dt, 4);
let maxDiffA = Math.abs(stepAstA.stageCost - stepManA.stageCost);
for (let i = 0; i < 6; i++) maxDiffA = Math.max(maxDiffA, Math.abs(stepAstA.next[i] - stepManA.next[i]));
assert(maxDiffA < 1e-14, `Caso A divergiu da referência manual: ${maxDiffA}`);

// Caso B: workbench_thermal_6x2 vs equações manuais da bancada (meshlessThermalExample)
const thermalSpec = createWorkbenchThermalProblem();
const cond = [0.85, 1.1, 0.92, 0.72, 1.2, 1.0];
const leak = [0.20, 0.16, 0.24, 0.14, 0.22, 0.18];
const manualThermalRhs = (x, u) => {
  const out = new Float64Array(6);
  for (let i = 0; i < 6; i++) {
    const prev = (i + 5) % 6;
    const next = (i + 1) % 6;
    const left = x[prev] - x[i];
    const right = x[next] - x[i];
    const act = i === 0 ? 1.6 * u[0] : i === 3 ? 1.6 * u[1] : 0;
    out[i] = cond[prev] * left + cond[i] * right + 0.16 * (left ** 3 + right ** 3) - leak[i] * x[i] + act;
  }
  return out;
};
const manualThermalCost = (x, u) => {
  let x2 = 0;
  for (let i = 0; i < 6; i++) x2 += x[i] * x[i];
  return 0.5 + 0.35 * (x2 / 6) + 0.15 * ((u[0] * u[0] + u[1] * u[1]) / 2);
};
const xB = Float64Array.from(thermalSpec.initialStates[0]);
const uB = new Float64Array([-0.55, 0.3]);
const stepAstB = integrateControlPeriodStrict(thermalSpec, xB, uB, 4, "f64");
const stepManB = rk4ManualPeriod(manualThermalRhs, manualThermalCost, xB, uB, thermalSpec.dt, 4);
let maxDiffB = Math.abs(stepAstB.stageCost - stepManB.stageCost);
for (let i = 0; i < 6; i++) maxDiffB = Math.max(maxDiffB, Math.abs(stepAstB.next[i] - stepManB.next[i]));
assert(maxDiffB < 1e-14, `Caso B divergiu da referência manual: ${maxDiffB}`);

// Caso C: sistema assimétrico fora da origem vs referência manual
const manualAsymRhs = (x, u) =>
  Float64Array.from([
    -0.6 * (x[0] - 6) + 0.5 * (x[1] - 2) + 0.1 * Math.sin(x[2] - 4),
    -0.7 * (x[1] - 2) + 0.4 * (u[0] - 2),
    -0.5 * (x[2] - 4) + 0.5 * (x[3] - 1) + 0.1 * Math.sin(x[0] - 6),
    -0.6 * (x[3] - 1) + 0.4 * (u[1] - 4),
  ]);
const manualAsymCost = (x, u) =>
  0.3 +
  0.25 * ((x[0] - 6) ** 2 + (x[1] - 2) ** 2 + (x[2] - 4) ** 2 + (x[3] - 1) ** 2) +
  0.15 * ((u[0] - 2) ** 2 + (u[1] - 4) ** 2);
const xC = new Float64Array([8.2, -1.3, 2.4, 3.6]);
const uC = new Float64Array([0.5, 5.5]);
const stepAstC = integrateControlPeriodStrict(asymSpec, xC, uC, 4, "f64");
const stepManC = rk4ManualPeriod(manualAsymRhs, manualAsymCost, xC, uC, asymSpec.dt, 4);
let maxDiffC = Math.abs(stepAstC.stageCost - stepManC.stageCost);
for (let i = 0; i < 4; i++) maxDiffC = Math.max(maxDiffC, Math.abs(stepAstC.next[i] - stepManC.next[i]));
assert(maxDiffC < 1e-14, `Caso C divergiu da referência manual: ${maxDiffC}`);

// Caso D: custo de tempo mínimo vs custo quadrático no térmico
const thermalMinTime = createWorkbenchThermalProblem({ cost: null });
assert.equal(thermalMinTime.costKind, "minimum_time");
assert.equal(thermalMinTime.evalCostRateF64(xB, uB), 1.0);
assert(Math.abs(integrateControlPeriodStrict(thermalMinTime, xB, uB, 4, "f64").stageCost - thermalMinTime.dt) < 1e-14);

// Caso E: dois sistemas com mesma dimensão (4x2) e parâmetros dinâmicos distintos
const makeParam4x2 = (name, damp, coup, gain) =>
  createUserProblemSpec({
    name,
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
      `-${damp}*x1 + ${coup}*x2 + 0.1*sin(x3)`,
      `-${damp}*x2 + ${gain}*u1`,
      `-${damp}*x3 + ${coup}*x4 + 0.1*sin(x1)`,
      `-${damp}*x4 + ${gain}*u2`,
    ],
    target: { lower: [-0.2, -0.2, -0.2, -0.2], upper: [0.2, 0.2, 0.2, 0.2] },
    cost: "0.4 + 0.3*(x1^2+x2^2+x3^2+x4^2)/4 + 0.2*(u1^2+u2^2)/2",
    dt: 0.12,
    horizonSteps: 60,
  });
const specE1 = makeParam4x2("param_slow_4x2", 0.35, 0.2, 0.6);
const specE2 = makeParam4x2("param_fast_4x2", 1.1, 0.7, 1.4);
const wgslE1 = buildUserMeshfreeCommonWGSL(specE1);
const wgslE2 = buildUserMeshfreeCommonWGSL(specE2);
assert.notEqual(wgslE1, wgslE2, "WGSL de E1 e E2 devem diferir");
const xE = new Float64Array([0.5, -0.4, 0.3, -0.6]);
const uE = new Float64Array([-0.3, 0.5]);
const rE1 = specE1.evalRhsF64(xE, uE);
const rE2 = specE2.evalRhsF64(xE, uE);
let maxDeltaE = 0;
for (let i = 0; i < 4; i++) maxDeltaE = Math.max(maxDeltaE, Math.abs(rE1[i] - rE2[i]));
assert(maxDeltaE > 0.5, `E1 e E2 devem ter derivadas bem distintas: ${maxDeltaE}`);

// Serialização / desserialização de userSpec
const roundtripSpec = deserializeUserProblemSpec(JSON.parse(JSON.stringify(serializeUserProblemSpec(asymSpec))));
const rtStep = integrateControlPeriodStrict(roundtripSpec, xC, uC, 4, "f64");
for (let i = 0; i < 4; i++) assert(Math.abs(rtStep.next[i] - stepAstC.next[i]) < 1e-15);

// =========================================================================
// 4. Intercâmbio científico `epi-mono-scientific-export/1` (user_ast + builtin)
// =========================================================================
// Teste IEEE-754 hex exato
for (const sample of [-3.1415927, -1e-6, 0, 0.125, 1.0, 42.75]) {
  const fv = Math.fround(sample);
  assert.equal(hexToFloat32(float32ToHex(fv)), fv);
}

const basisAsym = createSharedBasis(asymSpec.d, 12, "elm", 777);
const popThetaAsym = buildUserInitialTheta(asymSpec, basisAsym.B, 8, 777, 1.0);
const champThetaAsym = popThetaAsym.subarray(0, basisAsym.B * asymSpec.m).slice();
const selAsym = sampleUserStates(asymSpec, 48, 888, 0.85).physicalF64;
const tstAsym = sampleUserStates(asymSpec, 8, 999, 0.85).physicalF64;

const arcAsym = buildFrozenArchive({
  spec: asymSpec,
  basis: basisAsym,
  finalTheta: champThetaAsym,
  archiveSnapshot: {
    policies: 8,
    constantTailCount: 2,
    lastEvaluatedTheta: popThetaAsym,
    historicalChampionThetas: [champThetaAsym],
  },
  selectionStates: selAsym,
  selectionCount: 48,
  maxRegions: 4,
  minOccupancy: 4,
  substeps: 4,
  precision: "f64",
});
const { wPacked: critAsym, fitDiagnostics: fitAsym } = fitArchiveCriticsFP32(arcAsym, selAsym, 48, {
  ridge: 1e-3,
  substeps: 4,
  precision: "f64",
});
const sciExportAsym = buildScientificExport({
  archive: arcAsym,
  criticsW: critAsym,
  criticFitDiagnostics: fitAsym,
  referenceStates: tstAsym,
  referenceCount: 8,
  provenance: {
    campaignKind: "unit_test_node",
    referenceSha: "local-test",
    hardwareEnvironment: "node_cpu_unit_test",
  },
});
assert.equal(sciExportAsym.schema, SCIENTIFIC_EXPORT_SCHEMA);
const parsedSciAsym = JSON.parse(JSON.stringify(sciExportAsym));
const eqAsym = verifyScientificExportEquivalence(parsedSciAsym);
assert(eqAsym.passed, `Falha na equivalência científica user_ast: ${JSON.stringify(eqAsym)}`);

// Rejeição fail-closed de adulteração FP32/hex e specHash
const tamperedHex = JSON.parse(JSON.stringify(parsedSciAsym));
tamperedHex.actors.theta.values[0] = Math.fround(tamperedHex.actors.theta.values[0] + 0.25);
let hexTamperRejected = false;
try {
  importScientificExport(tamperedHex);
} catch (e) {
  hexTamperRejected = e instanceof RangeError;
}
assert(hexTamperRejected, "Deve rejeitar inconsistência entre values e ieee754Hex");

const tamperedSpec = JSON.parse(JSON.stringify(parsedSciAsym));
tamperedSpec.system.serializedSpec.dt = 0.99;
let specTamperRejected = false;
try {
  importScientificExport(tamperedSpec);
} catch (e) {
  specTamperRejected = e instanceof RangeError;
}
assert(specTamperRejected, "Deve rejeitar specHash divergente após adulteração de dt");

console.log(
  JSON.stringify(
    {
      status: "PASS",
      package: "WP-EPI-24-node",
      contractRejectionsVerified: rejectedCount,
      conflictGuardsVerified: { conflictSessionRejected, conflictSolveRejected },
      independentF64MaxDiffs: {
        caseA_coupledAstVsManual: maxDiffA,
        caseB_thermalAstVsManual: maxDiffB,
        caseC_asymmetricOffOriginVsManual: maxDiffC,
        caseD_minTimeStageCost: integrateControlPeriodStrict(thermalMinTime, xB, uB, 4, "f64").stageCost,
        caseE_maxRhsDiffBetweenModels: maxDeltaE,
      },
      scientificExportRoundtrip: eqAsym,
      tamperGuards: { hexTamperRejected, specTamperRejected },
    },
    null,
    2
  )
);
