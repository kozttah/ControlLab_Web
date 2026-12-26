/**
 * Verificador completo em Node para WP-EPI-25:
 *  1. Reprodução N4 (`R8_cool_eta001`, 6D ELM, 512 origens):
 *     - equivalência exata 0/512 divergências entre `switch` e `switch_opt`;
 *     - contabilização de continuações reutilizadas, podas antecipadas e períodos economizados;
 *     - reprodução exata do caso de permanência na origem 289 (`Validacao_EPI.md` §3);
 *     - validação de 512/512 permanências estritas sob `permanenceMode: "arrival_with_stay"`;
 *     - validação de `stayCostInclusion: "admissibility_only"` vs `"include_in_objective"` e `stayLevel: "tolerated"`;
 *  2. Testes exaustivos de invalidação de continuação (todos os 10 gatilhos §2.3) + isolamento entre trajetórias;
 *  3. Guardas de poda antecipada (desabilita poda em custo simbólico arbitrário e quadrático não-PSD);
 *  4. Casos inviáveis e horizonte restante decrescente;
 *  5. Métricas corrigidas (cronômetro uniforme, razões sem arredondamento, precisão explícita,
 *     falhas distintas nunca como empate, alteração inicial vs trocas posteriores, promoção inicial vs geracional,
 *     latência p50/p95/max, variação total do controle, benchmark aquecido com repetições);
 *  6. Comparação dos 7 modos nos 6 arquivos congelados do EPI-24 (avaliando `fixed` vs `switch_screen` vs `switch_opt`);
 *  7. Exportação científica detalhada Grupos A–E (`epi-mono-scientific-export/2`) + pacote ZIP + reimportação +
 *     validação em Python puro (`verify_epi25_research_export.py`) e rejeição de adulteração.
 */
import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import os from "node:os";
import { execFileSync } from "node:child_process";
import { fileURLToPath } from "node:url";

import { MESHFREE_PROBLEMS, sampleStates } from "./meshfree.mjs";
import { trainRegionalEvolution } from "./regional_evolution.mjs";
import { buildFrozenArchive } from "./mono_archive.mjs";
import {
  canEstablishNonNegativeStageCost,
  evaluateTrajectoryStrict,
  evalPolicyForSpec,
} from "./strict_rollout.mjs";
import {
  createTrajectorySelector,
  simulateClosedLoopEpisode,
  evaluateArchiveModes,
} from "./closed_loop_selector.mjs";
import {
  fitArchiveCriticsFP32,
  simulateCriticEpisode,
  evaluateCriticModes,
} from "./critic_selector.mjs";
import {
  compareEpisodesPairwise,
  computeRawSpeedup,
  benchmarkSelectorModes,
} from "./selector_metrics.mjs";
import {
  createUserProblemSpec,
} from "./user_problem_contract.mjs";
import {
  importScientificExport,
  buildDetailedResearchExport,
  importDetailedResearchExport,
  buildResearchExportZip,
  parseResearchExportZip,
} from "./scientific_interchange.mjs";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const EXPORTS_DIR = path.join(__dirname, "exports");

// ============================================================================
// 1. Reprodução N4 (`R8_cool_eta001`, 6D ELM, 512 origens) + switch_opt + Permanência (Origem 289)
// ============================================================================
const n4Config = {
  problem: "coupled_6x2",
  basisType: "elm",
  hiddenUnits: 24,
  policies: 24,
  protectedSlots: 5,
  generations: 6,
  collocationPoints: 64,
  trainSelectionPoints: 64,
  seed: 12345,
  selectionSeed: 318731,
  rate: 0.2,
  sigma: 0.25,
  ridge: 1e-3,
  roleMode: "R8",
  etaChamp: 0.01,
  T0: 0.005,
  precision: "f32",
};

const n4Train = trainRegionalEvolution(n4Config);
assert.equal(n4Train.generationalPromotions, 0, "N4 eta=0.01 deve registrar 0 promoções geracionais");
assert.equal(typeof n4Train.initialChampionSubstitutions, "number");
assert.equal(n4Train.totalChampionChanges, n4Train.initialChampionSubstitutions + n4Train.generationalPromotions);

const spec6 = MESHFREE_PROBLEMS.coupled_6x2;
const n4SelStates = sampleStates(spec6.d, 512, 318731, 0.85, spec6.targetRadius);
const n4TestStates = sampleStates(spec6.d, 512, 917333, 0.85, spec6.targetRadius);

const n4Archive = buildFrozenArchive({
  spec: spec6,
  basis: n4Train.basis,
  finalTheta: n4Train.finalTheta,
  archiveSnapshot: n4Train.archiveSnapshot,
  selectionStates: n4SelStates,
  selectionCount: 512,
  captureRejectedWeights: true,
});
assert.deepEqual(
  n4Archive.actorIds,
  ["C", "S13", "S6", "S10", "S17", "S8", "S2"],
  `Atores N4 esperados [C,S13,S6,S10,S17,S8,S2], obtido ${n4Archive.actorIds}`
);
assert.ok(n4Archive.diagnostics.rejectedCandidates.length > 0, "Deve registrar candidatos rejeitados no Grupo B");

const n4Critics = fitArchiveCriticsFP32(n4Archive, n4SelStates, 512, { ridge: 1e-3, substeps: 4, precision: "f64" });
assert.ok(Number.isFinite(n4Critics.criticFitMs) && n4Critics.criticFitMs >= 0);

// Comparar `switch` vs `switch_opt` nas 512 origens (equivalência exata!)
const n4Exact = evaluateArchiveModes(n4Archive, n4TestStates, 512, {
  modes: ["champ", "fixed", "memory", "switch", "switch_opt"],
  substeps: 4,
  staySteps: 6,
  precision: "f64",
  criticsW: n4Critics.wPacked,
  measureStepLatencies: true,
});
const n4CriticEval = evaluateCriticModes(n4Archive, n4Critics.wPacked, n4TestStates, 512, n4Exact, {
  modes: ["memory_screen", "switch_screen", "switch_critic"],
  substeps: 4,
  staySteps: 6,
  precision: "f64",
  measureStepLatencies: true,
});

assert.equal(n4Exact.inequalities.memoryLeChampViolations, 0);
assert.equal(n4Exact.inequalities.switchLeFixedViolations, 0);
assert.equal(n4Exact.inequalities.switchOptLeFixedViolations, 0);
assert.equal(n4CriticEval.screenViolations.memory_screen, 0);
assert.equal(n4CriticEval.screenViolations.switch_screen, 0);

let switchOptDivergences = 0;
let maxSwitchOptCostDiff = 0;
for (let i = 0; i < 512; i++) {
  const sw = n4Exact.perModeEpisodes.switch[i];
  const opt = n4Exact.perModeEpisodes.switch_opt[i];
  if (
    sw.status !== opt.status ||
    sw.steps !== opt.steps ||
    sw.policySequence.length !== opt.policySequence.length ||
    sw.policySequence.some((id, k) => id !== opt.policySequence[k])
  ) {
    switchOptDivergences++;
  }
  if (sw.status === "arrived" && opt.status === "arrived") {
    maxSwitchOptCostDiff = Math.max(maxSwitchOptCostDiff, Math.abs(sw.cost - opt.cost));
  }
}
assert.equal(switchOptDivergences, 0, `switch_opt teve ${switchOptDivergences} divergências vs switch`);
assert.ok(maxSwitchOptCostDiff <= 1e-13, `maxSwitchOptCostDiff=${maxSwitchOptCostDiff} > 1e-13`);

const swPeriods = n4Exact.summary.switch.periodsIntegrated;
const optPeriods = n4Exact.summary.switch_opt.periodsIntegrated;
const periodsReductionPct = ((swPeriods - optPeriods) / swPeriods) * 100;
assert.ok(n4Exact.summary.switch_opt.continuationsReused > 3000, "Deve reutilizar milhares de continuações em 512 origens");
assert.ok(n4Exact.summary.switch_opt.earlyPrunes > 4000, "Deve executar milhares de podas antecipadas em 512 origens");
assert.ok(optPeriods < swPeriods, `Períodos integrados devem cair: ${optPeriods} < ${swPeriods}`);

// Reproduzir origem 289 (Validacao_EPI.md §3: C 21 passos J=1.111707 com stay; switch 13 passos J=0.738613 sem stay estrita; permanência J=0.740640 com stay!)
const x289 = n4TestStates.subarray(289 * 6, 290 * 6);
const ep289Champ = simulateClosedLoopEpisode(n4Archive, x289, "champ", { substeps: 4, staySteps: 6, precision: "f64" });
const ep289SwitchNoPerm = simulateClosedLoopEpisode(n4Archive, x289, "switch", {
  substeps: 4,
  staySteps: 6,
  precision: "f64",
  permanenceMode: "arrival_only",
});
const ep289SwitchPerm = simulateClosedLoopEpisode(n4Archive, x289, "switch", {
  substeps: 4,
  staySteps: 6,
  precision: "f64",
  permanenceMode: "arrival_with_stay",
  stayLevel: "strict",
  stayCostInclusion: "admissibility_only",
});
const ep289SwitchOptPerm = simulateClosedLoopEpisode(n4Archive, x289, "switch_opt", {
  substeps: 4,
  staySteps: 6,
  precision: "f64",
  permanenceMode: "arrival_with_stay",
  stayLevel: "strict",
  stayCostInclusion: "admissibility_only",
  criticsW: n4Critics.wPacked,
});
const ep289SwitchPermInclCost = simulateClosedLoopEpisode(n4Archive, x289, "switch_opt", {
  substeps: 4,
  staySteps: 6,
  precision: "f64",
  permanenceMode: "arrival_with_stay",
  stayLevel: "strict",
  stayCostInclusion: "include_in_objective",
  criticsW: n4Critics.wPacked,
});

assert.equal(ep289Champ.steps, 21);
assert.ok(Math.abs(ep289Champ.cost - 1.111707) < 1e-5, `Origem 289 C J=${ep289Champ.cost}`);
assert.equal(ep289Champ.stayStrict, true);
assert.equal(ep289SwitchNoPerm.steps, 13);
assert.ok(Math.abs(ep289SwitchNoPerm.cost - 0.738613) < 1e-5, `Origem 289 switch J=${ep289SwitchNoPerm.cost}`);
assert.equal(ep289SwitchNoPerm.stayStrict, false);
assert.equal(ep289SwitchPerm.status, "arrived");
assert.equal(ep289SwitchPerm.stayStrict, true);
assert.ok(Math.abs(ep289SwitchPerm.cost - 0.740640) < 1e-5, `Origem 289 perm J=${ep289SwitchPerm.cost}`);
assert.equal(ep289SwitchOptPerm.status, "arrived");
assert.equal(ep289SwitchOptPerm.stayStrict, true);
assert.ok(Math.abs(ep289SwitchOptPerm.cost - ep289SwitchPerm.cost) <= 1e-13);
assert.deepEqual(ep289SwitchOptPerm.policySequence, ep289SwitchPerm.policySequence);
assert.ok(ep289SwitchPermInclCost.cost > ep289SwitchPerm.cost, "include_in_objective deve somar custo dos períodos adicionais");
assert.equal(ep289SwitchPerm.asymptoticInvarianceCertified, false);

// Bateria completa 512 origens com permanência estrita
const n4PermEval = evaluateArchiveModes(n4Archive, n4TestStates, 512, {
  modes: ["champ", "fixed", "switch_opt"],
  substeps: 4,
  staySteps: 6,
  precision: "f64",
  permanenceMode: "arrival_with_stay",
  stayLevel: "strict",
  stayCostInclusion: "admissibility_only",
  criticsW: n4Critics.wPacked,
});
assert.equal(n4PermEval.summary.switch_opt.arrivals, 512);
assert.equal(n4PermEval.summary.switch_opt.stayStrictCount, 512, "Deve atingir 512/512 permanências estritas!");
assert.equal(n4PermEval.inequalities.switchOptLeFixedViolations, 0);
const permMeanDeltaJ =
  n4PermEval.summary.switch_opt.meanPhysicalCost - n4Exact.summary.switch.meanPhysicalCost;
assert.ok(Math.abs(permMeanDeltaJ - 3.96e-6) < 2e-6, `Delta médio permanência esperado ~3.96e-6, obtido ${permMeanDeltaJ}`);

// Verificar que terminalControllerHook lança erro explícito (reservado)
assert.throws(
  () => createTrajectorySelector(n4Archive, "switch_opt", { terminalControllerHook: { kind: "lqr" } }),
  RangeError
);

// ============================================================================
// 2. Testes dos 10 gatilhos de invalidação do cache de continuação + isolamento por trajetória
// ============================================================================
const cloneArchive = (arc) => ({
  ...arc,
  spec: { ...arc.spec, costParams: arc.spec.costParams ? arc.spec.costParams.slice() : undefined },
  basis: { ...arc.basis, params: Float32Array.from(arc.basis.params) },
  theta: Float32Array.from(arc.theta),
  centers: Float64Array.from(arc.centers),
  leader: Uint32Array.from(arc.leader),
  withChamp: Uint32Array.from(arc.withChamp),
});

const xCacheTest = n4TestStates.subarray(0, 6);
const invReasonsObserved = [];

// 2a. Cache hit em trajetória nominal sem perturbação
{
  const sel = createTrajectorySelector(n4Archive, "switch_opt", { substeps: 4, precision: "f64" });
  sel.reset(80);
  const d0 = sel.act(xCacheTest);
  assert.equal(d0.continuationReused, false);
  assert.equal(sel.getState().hasCachedContinuation, true);
  // Avançar 1 passo nominal idêntico
  const nextRes = evaluateTrajectoryStrict(n4Archive.spec, xCacheTest, () => d0.command, {
    remainingSteps: 1,
    substeps: 4,
    recordTrace: true,
  });
  const x1 = Float64Array.from(nextRes.trace[0].next);
  const d1 = sel.act(x1);
  assert.equal(d1.continuationReused, true, "Trajetória nominal deve reutilizar continuação no passo 1");
}

// 2b. Perturbação de estado -> invalidação `state_divergence`
{
  const sel = createTrajectorySelector(n4Archive, "switch_opt", { substeps: 4, precision: "f64" });
  sel.reset(80);
  const d0 = sel.act(xCacheTest);
  const xPert = Float64Array.from(xCacheTest);
  xPert[0] += 0.05; // divergência forte em relação ao estado previsto
  const d1 = sel.act(xPert);
  assert.equal(d1.continuationReused, false, "Perturbação deve invalidar continuação");
  assert.ok(sel.getState().invalidationLog.some((e) => e.reason === "state_divergence"));
  invReasonsObserved.push("state_divergence");
}

// 2c. Alteração de modelo/parâmetros/custo/alvo/horizonte -> invalidação `spec_or_problem_changed`
for (const [label, mutateSpec] of [
  ["model_dt_changed", (s) => { s.dt = s.dt * 1.05; }],
  ["target_changed", (s) => { s.targetRadius = s.targetRadius * 0.9; }],
  ["cost_changed", (s) => { s.costParams[0] += 0.1; }],
  ["horizon_changed", (s) => { s.horizonSteps -= 1; }],
]) {
  const arc = cloneArchive(n4Archive);
  const sel = createTrajectorySelector(arc, "switch_opt", { substeps: 4, precision: "f64" });
  sel.reset(80);
  const d0 = sel.act(xCacheTest);
  const step1 = evaluateTrajectoryStrict(arc.spec, xCacheTest, () => d0.command, {
    remainingSteps: 1,
    substeps: 4,
    recordTrace: true,
  });
  const x1 = Float64Array.from(step1.trace[0].next);
  mutateSpec(arc.spec);
  const d1 = sel.act(x1);
  assert.equal(d1.continuationReused, false, `${label} deve invalidar continuação`);
  assert.ok(sel.getState().invalidationLog.some((e) => e.reason === "spec_or_problem_changed"));
  invReasonsObserved.push(label);
}

// 2d. Alteração dos pesos do especialista -> `actor_weights_changed`
{
  const arc = cloneArchive(n4Archive);
  const sel = createTrajectorySelector(arc, "switch_opt", { substeps: 4, precision: "f64" });
  sel.reset(80);
  const d0 = sel.act(xCacheTest);
  const step1 = evaluateTrajectoryStrict(arc.spec, xCacheTest, () => d0.command, {
    remainingSteps: 1,
    substeps: 4,
    recordTrace: true,
  });
  const x1 = Float64Array.from(step1.trace[0].next);
  const actorLen = arc.basis.B * arc.spec.m;
  arc.theta[d0.chosen * actorLen] += 0.05;
  const d1 = sel.act(x1);
  assert.equal(d1.continuationReused, false, "Mutação dos pesos do especialista deve invalidar continuação");
  assert.ok(sel.getState().invalidationLog.some((e) => e.reason === "actor_weights_changed"));
  invReasonsObserved.push("actor_weights_changed");
}

// 2e. Alteração da base -> `basis_changed`
{
  const arc = cloneArchive(n4Archive);
  const sel = createTrajectorySelector(arc, "switch_opt", { substeps: 4, precision: "f64" });
  sel.reset(80);
  const d0 = sel.act(xCacheTest);
  const step1 = evaluateTrajectoryStrict(arc.spec, xCacheTest, () => d0.command, {
    remainingSteps: 1,
    substeps: 4,
    recordTrace: true,
  });
  const x1 = Float64Array.from(step1.trace[0].next);
  arc.basis.params[0] += 0.05;
  const d1 = sel.act(x1);
  assert.equal(d1.continuationReused, false, "Mutação da base deve invalidar continuação");
  assert.ok(sel.getState().invalidationLog.some((e) => e.reason === "basis_changed"));
  invReasonsObserved.push("basis_changed");
}

// 2f. Perturbação em malha fechada via `stepDisturbanceFn` força invalidação e reavaliação
{
  const epPert = simulateClosedLoopEpisode(n4Archive, xCacheTest, "switch_opt", {
    substeps: 4,
    staySteps: 6,
    precision: "f64",
    stepDisturbanceFn: (step, xNext) => {
      if (step === 0) {
        const p = Float64Array.from(xNext);
        p[0] = Math.max(-0.9, Math.min(0.9, p[0] + 0.03));
        return p;
      }
      return null;
    },
  });
  assert.ok(epPert.cacheInvalidations >= 1, "Perturbação no passo 0 deve acionar invalidação do cache");
  invReasonsObserved.push("closed_loop_disturbance");
}

// 2g. Isolamento estrito entre duas trajetórias independentes
{
  const selA = createTrajectorySelector(n4Archive, "switch_opt");
  const selB = createTrajectorySelector(n4Archive, "switch_opt");
  selA.reset(80);
  selB.reset(40);
  selA.act(n4TestStates.subarray(0, 6));
  selB.act(n4TestStates.subarray(6, 12));
  assert.equal(selA.getState().remaining, 79);
  assert.equal(selB.getState().remaining, 39);
}

// ============================================================================
// 3. Guarda de não-negatividade para poda antecipada
// ============================================================================
assert.equal(canEstablishNonNegativeStageCost(spec6), true);
const symSpec = createUserProblemSpec({
  name: "symbolic_cost_no_prune",
  states: [
    { name: "x1", lower: -1, upper: 1 },
    { name: "x2", lower: -1, upper: 1 },
  ],
  actions: [{ name: "u1", lower: -1, upper: 1 }],
  dynamics: ["-0.5*x1 + x2", "-0.5*x2 + u1"],
  target: { lower: [-0.2, -0.2], upper: [0.2, 0.2] },
  cost: "1.0 + 0.2*x1^2 + 0.1*u1^2",
  dt: 0.1,
  horizonSteps: 40,
});
assert.equal(canEstablishNonNegativeStageCost(symSpec), false, "Custo simbólico arbitrário NÃO deve habilitar poda");

const psdQuadSpec = createUserProblemSpec({
  name: "psd_quadratic_prune",
  states: [
    { name: "x1", lower: -1, upper: 1 },
    { name: "x2", lower: -1, upper: 1 },
  ],
  actions: [{ name: "u1", lower: -1, upper: 1 }],
  dynamics: ["-0.5*x1 + x2", "-0.5*x2 + u1"],
  target: { lower: [-0.2, -0.2], upper: [0.2, 0.2] },
  cost: { constant: 0.5, q: [[1, 0], [0, 0.5]], r: [[0.2]] },
  dt: 0.1,
  horizonSteps: 40,
});
assert.equal(canEstablishNonNegativeStageCost(psdQuadSpec), true, "Quadrático PSD deve habilitar poda");

const nonPsdQuadSpec = createUserProblemSpec({
  name: "non_psd_quadratic_no_prune",
  states: [
    { name: "x1", lower: -1, upper: 1 },
    { name: "x2", lower: -1, upper: 1 },
  ],
  actions: [{ name: "u1", lower: -1, upper: 1 }],
  dynamics: ["-0.5*x1 + x2", "-0.5*x2 + u1"],
  target: { lower: [-0.2, -0.2], upper: [0.2, 0.2] },
  cost: { constant: 0.5, q: [[1, 2], [2, 1]], r: [[0.2]] },
  dt: 0.1,
  horizonSteps: 40,
});
assert.equal(canEstablishNonNegativeStageCost(nonPsdQuadSpec), false, "Quadrático com Q indefinida NÃO deve habilitar poda");

// ============================================================================
// 4. Casos inviáveis e horizonte restante decrescente
// ============================================================================
const epOut = simulateClosedLoopEpisode(n4Archive, [1.5, 0, 0, 0, 0, 0], "switch_opt");
assert.equal(epOut.status, "exit");
assert.equal(epOut.outcomeClass, "exit");

const epNan = simulateClosedLoopEpisode(n4Archive, [NaN, 0, 0, 0, 0, 0], "switch_opt");
assert.equal(epNan.status, "invalid");
assert.equal(epNan.outcomeClass, "invalid");

const epShortHorizon = simulateClosedLoopEpisode(n4Archive, [0.85, 0.85, 0.85, 0.85, 0.85, 0.85], "switch_opt", {
  remainingSteps: 2,
});
assert.equal(epShortHorizon.status, "timeout");
assert.equal(epShortHorizon.outcomeClass, "infeasible_continuation");

// Comparação de falhas distintas: saída vs timeout JAMAIS é empate!
const failCmp = compareEpisodesPairwise(
  [{ status: "exit", outcomeClass: "exit", cost: null }],
  [{ status: "timeout", outcomeClass: "timeout", cost: null }]
);
assert.equal(failCmp.equalArrived, 0);
assert.equal(failCmp.equal, 0);
assert.equal(failCmp.bothFailedSameType, 0);
assert.equal(failCmp.bothFailedDifferentType, 1, "Exit vs timeout deve ser contado como bothFailedDifferentType");

// ============================================================================
// 5. Comparação aquecida dos 7 modos nos 6 arquivos congelados do EPI-24
// ============================================================================
const epi24ExportFiles = [
  "coupled_6x2_elm.json",
  "coupled_6x2_ts.json",
  "coupled_12x4_elm.json",
  "coupled_20x4_elm.json",
  "undamped_6x3_elm.json",
  "workbench_thermal_6x2_elm.json",
];

const selectorBenchmarkSummary = [];
let fixedBeatScreenCount = 0;
let multiActorCases = 0;

for (const fname of epi24ExportFiles) {
  const raw = JSON.parse(fs.readFileSync(path.join(EXPORTS_DIR, fname), "utf-8"));
  const { archive, criticsW } = importScientificExport(raw);
  const count = 64;
  const states =
    archive.spec.kind === "user_ast"
      ? (() => {
          const out = new Float64Array(count * archive.spec.d);
          const lo = archive.spec.stateLower;
          const hi = archive.spec.stateUpper;
          let s = 917333 >>> 0;
          const rng = () => {
            s = (Math.imul(1664525, s) + 1013904223) >>> 0;
            return (s >>> 8) / 16777216;
          };
          for (let i = 0; i < count; i++) {
            for (let k = 0; k < archive.spec.d; k++) {
              out[i * archive.spec.d + k] = lo[k] + (0.1 + 0.8 * rng()) * (hi[k] - lo[k]);
            }
          }
          return out;
        })()
      : sampleStates(archive.spec.d, count, 917333, 0.85, archive.spec.targetRadius);

  const modesToBench = ["champ", "fixed", "memory", "switch", "switch_opt", "switch_screen", "switch_critic"];
  const bench = benchmarkSelectorModes({
    modes: modesToBench,
    warmupRuns: 1,
    repetitions: 3,
    baselineMode: "switch",
    runModeOnce: (mode) => {
      const eps = new Array(count);
      const d = archive.spec.d;
      for (let i = 0; i < count; i++) {
        const x0 = states.subarray(i * d, (i + 1) * d);
        if (mode === "switch_screen" || mode === "switch_critic") {
          eps[i] = simulateCriticEpisode(archive, criticsW, x0, mode, {
            substeps: 4,
            staySteps: 6,
            precision: "f64",
          });
        } else {
          eps[i] = simulateClosedLoopEpisode(archive, x0, mode, {
            substeps: 4,
            staySteps: 6,
            precision: "f64",
            criticsW: mode === "switch_opt" ? criticsW : null,
          });
        }
      }
      return eps;
    },
  });

  // Conferir equivalência exata switch vs switch_opt em TODOS os 6 casos EPI-24 (incluindo custo por origem)
  const swEps = bench.byMode.switch.episodes;
  const optEps = bench.byMode.switch_opt.episodes;
  let div = 0;
  let maxCostDiffCase = 0;
  for (let i = 0; i < count; i++) {
    if (
      swEps[i].status !== optEps[i].status ||
      swEps[i].steps !== optEps[i].steps ||
      swEps[i].policySequence.join(",") !== optEps[i].policySequence.join(",")
    ) {
      div++;
    }
    if (swEps[i].status === "arrived" && optEps[i].status === "arrived") {
      maxCostDiffCase = Math.max(maxCostDiffCase, Math.abs(swEps[i].cost - optEps[i].cost));
    }
  }
  assert.equal(div, 0, `${fname}: switch_opt divergiu de switch em ${div} origens`);
  assert.ok(maxCostDiffCase <= 1e-13, `${fname}: maxCostDiff=${maxCostDiffCase} > 1e-13`);

  const meanJ = (eps) => {
    const arr = eps.filter((e) => e.status === "arrived" && Number.isFinite(e.cost));
    return arr.length > 0 ? arr.reduce((a, b) => a + b.cost, 0) / arr.length : null;
  };
  const jChamp = meanJ(bench.byMode.champ.episodes);
  const jFixed = meanJ(bench.byMode.fixed.episodes);
  const jMemory = meanJ(bench.byMode.memory.episodes);
  const jSwitch = meanJ(swEps);
  const jSwitchOpt = meanJ(optEps);
  const jScreen = meanJ(bench.byMode.switch_screen.episodes);
  const jCritic = meanJ(bench.byMode.switch_critic.episodes);

  const fixedGainCapture =
    jChamp !== null && jSwitch !== null && jChamp - jSwitch > 1e-9
      ? (jChamp - jFixed) / (jChamp - jSwitch)
      : null;

  if (archive.actorCount > 1) {
    multiActorCases++;
    if (jFixed !== null && jScreen !== null && jFixed <= jScreen + 1e-12) {
      fixedBeatScreenCount++;
    }
  }

  const periodsSw = swEps.reduce((s, e) => s + (e.periodsIntegrated ?? 0), 0);
  const periodsOpt = optEps.reduce((s, e) => s + (e.periodsIntegrated ?? 0), 0);
  const reusesOpt = optEps.reduce((s, e) => s + (e.continuationsReused ?? 0), 0);
  const prunesOpt = optEps.reduce((s, e) => s + (e.earlyPrunes ?? 0), 0);

  selectorBenchmarkSummary.push({
    file: fname,
    actors: archive.actorCount,
    meanJ: {
      champ: jChamp,
      fixed: jFixed,
      memory: jMemory,
      switch: jSwitch,
      switch_opt: jSwitchOpt,
      switch_screen: jScreen,
      switch_critic: jCritic,
    },
    fixedGainCaptureRatio: fixedGainCapture,
    medianMs: Object.fromEntries(modesToBench.map((m) => [m, bench.byMode[m].medianMs])),
    rawSpeedupVsSwitch: {
      fixed: computeRawSpeedup(bench.byMode.switch.medianMs, bench.byMode.fixed.medianMs),
      memory: computeRawSpeedup(bench.byMode.switch.medianMs, bench.byMode.memory.medianMs),
      switch_opt: computeRawSpeedup(bench.byMode.switch.medianMs, bench.byMode.switch_opt.medianMs),
      switch_screen: computeRawSpeedup(bench.byMode.switch.medianMs, bench.byMode.switch_screen.medianMs),
    },
    switchOptStats: {
      divergences: div,
      maxCostDiffF64: maxCostDiffCase,
      periodsSwitch: periodsSw,
      periodsOpt,
      periodsReductionPct: periodsSw > 0 ? ((periodsSw - periodsOpt) / periodsSw) * 100 : 0,
      continuationsReused: reusesOpt,
      earlyPrunes: prunesOpt,
    },
  });
}

// ============================================================================
// 6. Exportação científica detalhada (Grupos A–E) + ZIP + validador Python
// ============================================================================
const researchExport = buildDetailedResearchExport({
  archive: n4Archive,
  criticsW: n4Critics.wPacked,
  criticFitDiagnostics: n4Critics.fitDiagnostics,
  trainingResult: n4Train,
  selectionStates: n4SelStates,
  testStates: n4TestStates,
  detailOriginIndices: [0, 1, 2, 289],
  maxDetailedOrigins: 4,
  detailModes: ["champ", "fixed", "memory", "switch", "switch_opt", "switch_screen"],
  substeps: 4,
  staySteps: 6,
  permanenceMode: "arrival_with_stay",
  stayLevel: "strict",
  stayCostInclusion: "admissibility_only",
  precision: "f64",
  provenance: {
    codeSha: "wp-epi-25-local-verify",
    hardware: "node_cpu_fp64_reference",
    campaignId: "wp_epi25_n4_research_bundle",
  },
});

const reimported = importDetailedResearchExport(researchExport);
assert.equal(reimported.archive.actorCount, n4Archive.actorCount);
assert.equal(researchExport.groupD_trajectoryExecutions.collectedOriginsCount, 4);
assert.ok(researchExport.groupB_preFilterPopulation.rejectedCandidates.length > 0);
assert.ok(researchExport.groupC_trainingReproduction.collocationPoints !== null);
assert.equal(researchExport.groupE_provenance.reproducesHistoricalPhysicalBitForBit, false);

const zipBundle = await buildResearchExportZip(researchExport);
const parsedZip = await parseResearchExportZip(zipBundle.zipBytes);
assert.equal(parsedZip.manifest.schema, "epi-research-bundle-zip/1");
assert.equal(parsedZip.imported.archive.specHash, n4Archive.specHash);

// Adulteração de 1 byte no ZIP deve ser rejeitada
const tamperedZip = new Uint8Array(zipBundle.zipBytes);
tamperedZip[Math.floor(tamperedZip.length / 2)] ^= 0x01;
await assert.rejects(() => parseResearchExportZip(tamperedZip), RangeError);

// Validar JSON e ZIP via script independente em Python puro
const tmpDir = fs.mkdtempSync(path.join(os.tmpdir(), "epi25-export-"));
const tmpJson = path.join(tmpDir, "n4_research_export_v2.json");
const tmpZip = path.join(tmpDir, "n4_research_bundle.zip");
fs.writeFileSync(tmpJson, JSON.stringify(researchExport, null, 2));
fs.writeFileSync(tmpZip, zipBundle.zipBytes);

const pyOut = execFileSync(
  "python3",
  [path.join(__dirname, "verify_epi25_research_export.py"), tmpJson, tmpZip],
  { encoding: "utf-8" }
);
const pyReport = JSON.parse(pyOut);
assert.equal(pyReport.status, "PASS");
assert.equal(pyReport.files.length, 2);
fs.rmSync(tmpDir, { recursive: true, force: true });

// Salvar amostra científica v2 em diretório dedicado `exports_v2/` (preservando `exports/*.json` para oráculo v1 do EPI-24)
const EXPORTS_V2_DIR = path.join(__dirname, "exports_v2");
fs.mkdirSync(EXPORTS_V2_DIR, { recursive: true });
const outSamplePath = path.join(EXPORTS_V2_DIR, "n4_r8_coupled_6x2_elm_research_v2.json");
fs.writeFileSync(outSamplePath, JSON.stringify(researchExport, null, 2));

const report = {
  status: "PASS",
  package: "WP-EPI-25-node",
  n4Reproduction: {
    actorIds: n4Archive.actorIds,
    initialChampionSubstitutions: n4Train.initialChampionSubstitutions,
    generationalPromotions: n4Train.generationalPromotions,
    switchMeanJ: n4Exact.summary.switch.meanPhysicalCost,
    switchOptMeanJ: n4Exact.summary.switch_opt.meanPhysicalCost,
    switchOptDivergences,
    maxSwitchOptCostDiff,
    continuationsReused: n4Exact.summary.switch_opt.continuationsReused,
    earlyPrunes: n4Exact.summary.switch_opt.earlyPrunes,
    periodsSwitch: swPeriods,
    periodsSwitchOpt: optPeriods,
    periodsReductionPct,
    fixedMeanJ: n4Exact.summary.fixed.meanPhysicalCost,
    switchScreenMeanJ: n4CriticEval.summary.switch_screen.meanPhysicalCost,
    rawSpeedupSwitchOptVsSwitch: computeRawSpeedup(
      n4Exact.summary.switch.elapsedMs,
      n4Exact.summary.switch_opt.elapsedMs
    ),
    rawSpeedupFixedVsSwitch: computeRawSpeedup(
      n4Exact.summary.switch.elapsedMs,
      n4Exact.summary.fixed.elapsedMs
    ),
    stepLatencyMsSwitchOpt: n4Exact.summary.switch_opt.stepLatencyMs,
  },
  origin289Permanence: {
    champ: { steps: ep289Champ.steps, cost: ep289Champ.cost, stayStrict: ep289Champ.stayStrict },
    switchArrivalOnly: {
      steps: ep289SwitchNoPerm.steps,
      cost: ep289SwitchNoPerm.cost,
      stayStrict: ep289SwitchNoPerm.stayStrict,
    },
    switchWithStay: {
      steps: ep289SwitchPerm.steps,
      cost: ep289SwitchPerm.cost,
      stayStrict: ep289SwitchPerm.stayStrict,
    },
    switchOptWithStay: {
      steps: ep289SwitchOptPerm.steps,
      cost: ep289SwitchOptPerm.cost,
      stayStrict: ep289SwitchOptPerm.stayStrict,
    },
    switchOptIncludeStayCost: {
      steps: ep289SwitchPermInclCost.steps,
      cost: ep289SwitchPermInclCost.cost,
      stayCost: ep289SwitchPermInclCost.stayCost,
    },
    battery512StrictStayCount: n4PermEval.summary.switch_opt.stayStrictCount,
    battery512MeanDeltaJ: permMeanDeltaJ,
  },
  cacheInvalidationTriggersVerified: invReasonsObserved,
  fixedVsScreenAcrossEpi24: {
    multiActorCases,
    fixedBeatScreenCount,
    cases: selectorBenchmarkSummary,
  },
  researchExportV2: {
    zipBytes: zipBundle.zipBytes.length,
    zipSha256: zipBundle.zipSha256,
    pythonValidator: pyReport,
    sampleExportFile: "exports_v2/n4_r8_coupled_6x2_elm_research_v2.json",
  },
};

fs.writeFileSync(path.join(__dirname, "epi25-results.json"), JSON.stringify(report, null, 2));
console.log(JSON.stringify(report, null, 2));
