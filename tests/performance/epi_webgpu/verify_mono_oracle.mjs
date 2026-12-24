/**
 * Verificador N0 (WP-EPI-17):
 * 1) Reproduz todas as asserções determinísticas do oráculo escalar mono-objetivo
 *    (kozttah/pesquisa @ 71a1c6142db488a1c22bd2027850a25baea196f0).
 * 2) Valida as guardas do adendo do supervisor:
 *    - estado com NaN jamais conta como chegada;
 *    - ação com NaN, Infinity ou dimensão errada jamais conta como chegada;
 *    - teste de horizonte restante em coupled_6x2 partindo de (0.5,...,0.5) com u=0:
 *      não chega em 16 passos (timeout), chega em 80 passos (arrived);
 *    - paridade f32 vs f64 no mesmo modelo.
 */
import assert from "node:assert/strict";
import {
  archive,
  modes,
  names,
  value,
  simulate,
  decide,
  harmonic,
  bellman,
  paired,
  promotes,
  common,
} from "./mono_archive_oracle.mjs";
import {
  MESHFREE_PROBLEMS,
  createSharedBasis,
  evalBasisF64,
  buildInitialTheta,
  evalPolicyF64,
  evaluateTestSetF64,
} from "./meshfree.mjs";
import {
  evaluateTrajectoryStrict,
  isInTargetStrict,
  evalBasisFP32,
  evalPolicyStrictF64,
  evalPolicyStrictF32,
} from "./strict_rollout.mjs";

const close = (a, b, tol = 1e-12) => assert.ok(Math.abs(a - b) <= tol, `${a} != ${b}`);
const eq = (a, b) => assert.deepEqual(a, b);
const label = (ids) => ids.map((i) => names[i]).join("");

// === Parte 1: Oráculo escalar determinístico (paridade com neon_epi_mono/verificar.mjs) ===
eq(archive.champ, 0);
eq(label(archive.local), "BBAAAAAA");
eq(label(archive.withChamp), "BBACCCCC");
[0.9228073248260539, 0.9232320154612289, 0.9228863207738826].forEach((v, k) =>
  close(archive.global[k], v)
);
eq(
  names.map((_, k) => value(k, 2.75)),
  [16.875, 16.625, 17.125]
);
eq(
  names.map((_, k) => value(k, 1.75)),
  [11.375, 9.625, 10.125]
);
eq(value(1, 0.25, 0), Infinity);
eq(value(1, 0.25, 1), 1.375);
eq(simulate(0).trace, []);
eq(simulate(8).trace.at(-1).next, 0);
assert.throws(() => simulate(-1), RangeError);
assert.throws(() => simulate(NaN), RangeError);
eq(decide([1, 0, 1], 1, () => 5), 1);
eq(decide([2, 0], 1, () => 5), 0);
eq(decide([1, 0], 1, () => Infinity), null);
assert.throws(() => decide([0], 0, () => NaN), RangeError);

const demo = Object.fromEntries(modes.map((m) => [m, simulate(2.75, m)]));
eq(
  modes.map((m) => demo[m].J),
  [16.875, 16.625, 17.125, 17.125, 16.375, 16.625, 16.375]
);
eq(demo.duel.trace.map((s) => s.id).join(""), "ABBC");
eq(demo.memory.trace.map((s) => s.id).join(""), "AAAAAAC");
eq(simulate(2.75, "memory"), demo.memory);

for (const j of [0, 0.1, 17, 1e6, Infinity]) {
  for (const g of [0, 0.125, 3, 2 ** 26]) close(bellman(g, harmonic(j)), harmonic(j + g));
}
eq(harmonic(Infinity), 1);
assert.throws(() => harmonic(-1), RangeError);

const reversal = paired([2, 2], [0.1, 6]);
assert.ok(reversal.G > reversal.L && 0.1 + 6 > 2 + 2);
eq(paired([2, Infinity], [Infinity, 2]).lostArrivals, 1);
eq(promotes({ L: 0, G: 0 }), false);
eq(promotes({ L: 0.0004, G: 0.05 }), true);
eq(promotes({ L: 0.0004, G: 0.05 }, 0), false);
eq(promotes({ L: 0.0006, G: 0.05 }), false);

const m0 = { L: 0.001, G: 0 };
eq(common(m0, 0, 40, 0.5).accept, true);
eq(common(m0, 39, 40, 0.5).accept, false);
close(common(m0, 39, 40, 0.5).T, 0.00005);
eq(common(m0, 0, 1, 0.5, 0.1, 0).accept, false);
eq(common({ L: 0, G: 0 }, 0, 1, 0.5, 0.1, 0).accept, true);

const rows = Object.fromEntries(
  modes.map((mode) => [mode, { sumJ: 0, sumH: 0, vsChamp: [0, 0, 0], vsFixed: [0, 0, 0] }])
);
for (let i = 1; i <= 1024; i++) {
  const x = i / 128;
  const res = Object.fromEntries(modes.map((m) => [m, simulate(x, m)]));
  eq(res.fixed.J, Math.min(...names.map((_, k) => value(k, x))));
  assert.ok(res.memory.J <= res.champ.J && res.switch.J <= res.fixed.J);
  for (const mode of modes) {
    const v = res[mode];
    const row = rows[mode];
    row.sumJ += v.J;
    row.sumH += v.H;
    row.vsChamp[1 + Math.sign(v.J - res.champ.J)]++;
    row.vsFixed[1 + Math.sign(v.J - res.fixed.J)]++;
  }
}
const summary = modes.map((mode) => {
  const { sumJ, sumH, vsChamp, vsFixed } = rows[mode];
  return { mode, J: sumJ / 1024, H: sumH / 1024, vsChamp, vsFixed };
});
eq(
  summary.map((r) => r.vsChamp),
  [
    [0, 1024, 0],
    [228, 737, 59],
    [763, 97, 164],
    [878, 116, 30],
    [909, 115, 0],
    [268, 756, 0],
    [924, 100, 0],
  ]
);
eq(rows.memory.vsFixed, [728, 217, 79]);
eq(rows.switch.vsFixed, [783, 241, 0]);
eq(
  summary.map((r) => r.J),
  [
    23.58331298828125,
    23.36199951171875,
    23.05804443359375,
    22.69396209716797,
    22.607765197753906,
    23.29986572265625,
    22.859344482421875,
  ]
);
assert.ok(rows.memory.sumH > rows.switch.sumH);

// === Parte 2: Guardas do adendo do supervisor (NaN, dimensão, horizonte restante) ===
const spec6d = MESHFREE_PROBLEMS.coupled_6x2;
const xHalf = new Float64Array(6).fill(0.5);
const zeroPolicy = () => new Float64Array(2);

// 2a. Estado com NaN ou dimensão errada jamais conta como chegada
assert.equal(isInTargetStrict(new Float64Array([NaN, 0, 0, 0, 0, 0]), 6, spec6d.targetRadius), false);
const nanStateRes = evaluateTrajectoryStrict(
  spec6d,
  new Float64Array([NaN, 0, 0, 0, 0, 0]),
  zeroPolicy
);
eq(nanStateRes.status, "invalid");
eq(nanStateRes.reason, "nan_state");
eq(nanStateRes.cost, null);
eq(nanStateRes.harmonicCost, 1);

const badDimStateRes = evaluateTrajectoryStrict(
  spec6d,
  new Float64Array([0.1, 0.1, 0.1]),
  zeroPolicy
);
eq(badDimStateRes.status, "invalid");
eq(badDimStateRes.reason, "state_dim_mismatch");
eq(badDimStateRes.cost, null);

// 2b. Ação com NaN jamais conta como chegada
const nanActionRes = evaluateTrajectoryStrict(spec6d, xHalf, () => new Float64Array([NaN, 0]));
eq(nanActionRes.status, "invalid");
eq(nanActionRes.reason, "nan_action");
eq(nanActionRes.cost, null);
eq(nanActionRes.harmonicCost, 1);

// 2c. Ação com Infinity jamais conta como chegada
const infActionRes = evaluateTrajectoryStrict(spec6d, xHalf, () => new Float64Array([Infinity, 0]));
eq(infActionRes.status, "invalid");
eq(infActionRes.reason, "nan_action");
eq(infActionRes.cost, null);

// 2d. Ação com dimensão errada (1 em vez de 2, ou 3 em vez de 2) jamais conta como chegada
const shortActionRes = evaluateTrajectoryStrict(spec6d, xHalf, () => new Float64Array([0]));
eq(shortActionRes.status, "invalid");
eq(shortActionRes.reason, "action_dim_mismatch");
eq(shortActionRes.cost, null);

const longActionRes = evaluateTrajectoryStrict(spec6d, xHalf, () => new Float64Array([0, 0, 0]));
eq(longActionRes.status, "invalid");
eq(longActionRes.reason, "action_dim_mismatch");
eq(longActionRes.cost, null);

// 2e. Teste de horizonte restante em coupled_6x2 partindo de (0.5,...,0.5) com u=0:
//     não chega em 16 passos, chega em 80 passos.
const hor16 = evaluateTrajectoryStrict(spec6d, xHalf, zeroPolicy, {
  remainingSteps: 16,
  substeps: 4,
  staySteps: 6,
  precision: "f64",
});
eq(hor16.status, "timeout");
eq(hor16.cost, null);
eq(hor16.steps, 16);

const hor80 = evaluateTrajectoryStrict(spec6d, xHalf, zeroPolicy, {
  remainingSteps: 80,
  substeps: 4,
  staySteps: 6,
  precision: "f64",
});
eq(hor80.status, "arrived");
assert.ok(Number.isFinite(hor80.cost) && hor80.cost > 0);
assert.ok(hor80.steps > 16 && hor80.steps <= 80);
eq(hor80.stayStrict, true);
eq(hor80.stayTolerated, true);

// 2f. Paridade f32 vs f64 no mesmo teste de horizonte
const hor16_f32 = evaluateTrajectoryStrict(spec6d, xHalf, zeroPolicy, {
  remainingSteps: 16,
  substeps: 4,
  staySteps: 6,
  precision: "f32",
});
eq(hor16_f32.status, "timeout");

const hor80_f32 = evaluateTrajectoryStrict(spec6d, xHalf, zeroPolicy, {
  remainingSteps: 80,
  substeps: 4,
  staySteps: 6,
  precision: "f32",
});
eq(hor80_f32.status, "arrived");
eq(hor80_f32.steps, hor80.steps);
assert.ok(Math.abs(hor80_f32.cost - hor80.cost) < 1e-4);

// 2g. Paridade com bases reais ELM e TS (createSharedBasis + buildInitialTheta)
//     cobrindo evalBasisFP32, evalPolicyStrictF64, evalPolicyStrictF32,
//     evaluateTrajectoryStrict vs evaluateTestSetF64 e rejeição de pesos NaN.
const basisParity = {};
for (const basisType of ["elm", "ts"]) {
  const basis = createSharedBasis(spec6d.d, 24, basisType, 12345);
  const popTheta = buildInitialTheta(spec6d, basis.B, 4, 12345, 1.0);
  // Política 1 tem componentes não lineares não nulas além da parte linear
  const theta1 = popTheta.subarray(basis.B * spec6d.m, 2 * basis.B * spec6d.m);

  const phi64 = evalBasisF64(xHalf, basis);
  const phi32 = evalBasisFP32(xHalf, basis);
  let maxPhiDiff = 0;
  for (let b = 0; b < basis.B; b++) {
    assert.ok(Number.isFinite(phi32[b]));
    maxPhiDiff = Math.max(maxPhiDiff, Math.abs(phi32[b] - phi64[b]));
  }
  assert.ok(maxPhiDiff < 1e-6, `${basisType} maxPhiDiff=${maxPhiDiff}`);

  const uRef = evalPolicyF64(xHalf, theta1, basis, spec6d.m);
  const uStrict64 = evalPolicyStrictF64(xHalf, theta1, basis, spec6d.m);
  const uStrict32 = evalPolicyStrictF32(xHalf, theta1, basis, spec6d.m);
  let maxU64Diff = 0;
  let maxU32Diff = 0;
  for (let c = 0; c < spec6d.m; c++) {
    maxU64Diff = Math.max(maxU64Diff, Math.abs(uStrict64[c] - uRef[c]));
    maxU32Diff = Math.max(maxU32Diff, Math.abs(uStrict32[c] - uRef[c]));
  }
  eq(maxU64Diff, 0);
  assert.ok(maxU32Diff < 1e-6, `${basisType} maxU32Diff=${maxU32Diff}`);

  // Paridade evaluateTrajectoryStrict (f64) vs evaluateTestSetF64 na política 0 (estabilizante)
  const theta0 = popTheta.subarray(0, basis.B * spec6d.m);
  const refSet = evaluateTestSetF64(
    spec6d,
    xHalf,
    1,
    (x) => evalPolicyF64(x, theta0, basis, spec6d.m),
    4
  );
  const strict64 = evaluateTrajectoryStrict(
    spec6d,
    xHalf,
    (x) => evalPolicyStrictF64(x, theta0, basis, spec6d.m),
    { substeps: 4, staySteps: 6, precision: "f64" }
  );
  const strict32 = evaluateTrajectoryStrict(
    spec6d,
    xHalf,
    (x) => evalPolicyStrictF32(x, theta0, basis, spec6d.m),
    { substeps: 4, staySteps: 6, precision: "f32" }
  );
  eq(refSet.arrivals, 1);
  eq(strict64.status, "arrived");
  eq(strict32.status, "arrived");
  close(strict64.cost, refSet.meanRealCost, 1e-12);
  assert.ok(Math.abs(strict32.cost - strict64.cost) < 1e-4);

  // Política com peso NaN deve falhar como "invalid" em f64 e f32
  const nanTheta = new Float32Array(theta0);
  nanTheta[0] = NaN;
  const nanW64 = evaluateTrajectoryStrict(
    spec6d,
    xHalf,
    (x) => evalPolicyStrictF64(x, nanTheta, basis, spec6d.m),
    { substeps: 4, precision: "f64" }
  );
  const nanW32 = evaluateTrajectoryStrict(
    spec6d,
    xHalf,
    (x) => evalPolicyStrictF32(x, nanTheta, basis, spec6d.m),
    { substeps: 4, precision: "f32" }
  );
  eq(nanW64.status, "invalid");
  eq(nanW64.reason, "nan_action");
  eq(nanW64.cost, null);
  eq(nanW32.status, "invalid");
  eq(nanW32.reason, "nan_action");
  eq(nanW32.cost, null);

  basisParity[basisType] = {
    maxPhiDiff,
    maxU64Diff,
    maxU32Diff,
    strict64Cost: strict64.cost,
    strict32Cost: strict32.cost,
    rolloutF32Diff: Math.abs(strict32.cost - strict64.cost),
    nanWeightsRejected: nanW64.status === "invalid" && nanW32.status === "invalid",
  };
}

console.log(
  JSON.stringify(
    {
      status: "PASS",
      package: "WP-EPI-17",
      referenceCommit: "71a1c6142db488a1c22bd2027850a25baea196f0",
      scalarOracle: {
        units: "J = sum(1+6u^2)",
        origins: "i/128, i=1..1024",
        order: ["better", "equal", "worse"],
        summary,
        x0: 2.75,
        demoCosts: Object.fromEntries(modes.map((m) => [m, demo[m].J])),
      },
      supervisorGuards: {
        nanState: nanStateRes.status,
        badDimState: `${badDimStateRes.status}:${badDimStateRes.reason}`,
        nanAction: nanActionRes.status,
        infAction: infActionRes.status,
        shortAction: shortActionRes.status,
        longAction: longActionRes.status,
        horizon16_f64: { status: hor16.status, steps: hor16.steps },
        horizon80_f64: {
          status: hor80.status,
          steps: hor80.steps,
          cost: hor80.cost,
          stayStrict: hor80.stayStrict,
        },
        horizon80_f32: {
          status: hor80_f32.status,
          steps: hor80_f32.steps,
          cost: hor80_f32.cost,
          fp32Diff: Math.abs(hor80_f32.cost - hor80.cost),
        },
        basisParity,
      },
    },
    null,
    2
  )
);
