/**
 * Campanha Experimental Pareada WP-EPI-27 (§11 e §12).
 *
 * Compara de forma controlada e pareada nos 8 problemas obrigatórios:
 *   A. EPI-16 original (arquivos congelados históricos quando disponíveis)
 *   B. EPI Bellman puro (solveBellmanEPI, training_full_rollouts === 0)
 *   C. Campeã individual de B
 *   D. MoE por valor (value_switch) com críticos de B
 *   E. MoE por Bellman (bellman_switch) com críticos de B
 *   F. MoE regional por Bellman (envelope global vs regional)
 *   G. Seletor por rollout completo (switch_opt) sobre o MESMO arquivo de B
 *   H. Regressão sobre retornos completos (fitArchiveCriticsFP32 + fixed / switch_screen)
 *      sobre o MESMO arquivo de B (ablação isolada do método de crítico e gating)
 *
 * Também executa estudos de ablação (múltiplas sementes, evalSweeps, H/N, f64 vs f32,
 * cache de transições) e exporta arquivos congelados validados pelo oráculo Python FP64.
 *
 * Uso:
 *   node tests/performance/epi_webgpu/run_epi27_experiments.mjs
 */
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

import { MESHFREE_PROBLEMS, sampleStates } from "./meshfree.mjs";
import { createUserProblemSpec, isUserAstSpec, sampleUserStates } from "./user_problem_contract.mjs";
import { deserializeArchive } from "./mono_archive.mjs";
import { simulateClosedLoopEpisode } from "./closed_loop_selector.mjs";
import { fitArchiveCriticsFP32, simulateCriticEpisode } from "./critic_selector.mjs";
import {
  createDoubleIntegratorUserSpec,
  solveBellmanEPI,
} from "./bellman_epi.mjs";
import { buildBellmanFrozenArchive } from "./bellman_moe.mjs";
import {
  adaptBellmanArchiveForRolloutReference,
  auditBellmanMoeAgainstRollouts,
  buildBellmanScientificExport,
} from "./bellman_validation.mjs";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const EXPORTS_DIR = path.join(__dirname, "exports_epi27");
const RESULTS_PATH = path.join(__dirname, "epi27-results.json");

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

function sampleSpecStates(spec, count, seed) {
  if (isUserAstSpec(spec)) return sampleUserStates(spec, count, seed).physicalF64;
  return Float64Array.from(sampleStates(spec.d, count, seed));
}

function tryLoadHistoricalEpi16Archive(archiveFile) {
  if (!archiveFile) return null;
  const fullPath = path.join(__dirname, "archives", archiveFile);
  if (!fs.existsSync(fullPath)) return null;
  try {
    const raw = JSON.parse(fs.readFileSync(fullPath, "utf8"));
    return deserializeArchive(raw);
  } catch {
    return null;
  }
}

function evalSimpleClosedLoop(archive, testStates, testCount, mode, opts = {}) {
  const d = archive.spec.d;
  let arrived = 0;
  let sumJ = 0;
  let sumH = 0;
  let domainExits = 0;
  let timeouts = 0;
  const t0 = performance.now();
  for (let j = 0; j < testCount; j++) {
    const x0 = testStates.subarray(j * d, (j + 1) * d);
    const ep = simulateClosedLoopEpisode(archive, x0, mode, { precision: "f64", ...opts });
    const isArrived = ep.arrived === true || ep.status === "arrived";
    const phys = Number.isFinite(ep.physicalCost) ? ep.physicalCost : ep.cost;
    if (isArrived) {
      arrived++;
      if (Number.isFinite(phys)) sumJ += phys;
    }
    if (ep.status === "out_of_domain") domainExits++;
    else if (ep.status === "timeout") timeouts++;
    sumH += Number.isFinite(phys) ? phys / (1 + phys) : 1.0;
  }
  return {
    mode,
    arrived,
    totalOrigins: testCount,
    arrivalRate: arrived / testCount,
    domainExits,
    timeouts,
    meanPhysicalCostOnArrived: arrived > 0 ? sumJ / arrived : null,
    meanHarmonicAll: sumH / testCount,
    totalMs: performance.now() - t0,
  };
}

async function runSingleBenchmarkCase(cfg) {
  const {
    id,
    spec,
    basisType = "elm",
    hiddenUnits = 20,
    policies = 8,
    generations = 5,
    collocationPoints = 96,
    validationPoints = 48,
    selectionCount = 64,
    testCount = 32,
    evalSweeps = 24,
    seed = 2027,
    precision = "f64",
    historicalArchiveFile = null,
    saveExport = true,
  } = cfg;

  const tCase0 = performance.now();
  // Camada 1 — Treinamento Bellman puro (0 rollouts completos)
  const train = await solveBellmanEPI(null, {
    spec,
    basisType,
    hiddenUnits,
    policies,
    generations,
    collocationPoints,
    validationPoints,
    evalSweeps,
    dampingAlpha: 0.75,
    ridge: 1e-3,
    seed,
    precision,
  });

  if (train.counters.training_full_rollouts !== 0) {
    throw new Error(`Violação de invariante em ${id}: training_full_rollouts=${train.counters.training_full_rollouts}`);
  }

  // Camada 2 — Arquivo congelado MoE Bellman (0 rollouts completos)
  const selectionStates = sampleSpecStates(spec, selectionCount, seed + 10001);
  const archive = buildBellmanFrozenArchive({
    spec,
    basis: train.basis,
    finalTheta: train.finalTheta,
    finalW: train.finalWF64,
    archiveSnapshot: train.archiveSnapshot,
    selectionStates,
    selectionCount,
    maxRegions: 6,
    minOccupancy: 6,
    maxSpecialists: 7,
    precision,
  });

  // Camada 3 — Auditoria independente com rollouts FP64 (C, D, E, F1, F2, G)
  const testStates = sampleSpecStates(spec, testCount, seed + 20002);
  const audit = auditBellmanMoeAgainstRollouts(archive, testStates, testCount, {
    staySteps: 0,
    stayTolFactor: 1.05,
    includeRolloutReference: true,
    precision: "f64",
  });

  // Estratégia H — Ablação: mesmos atores do arquivo B, mas com críticos ajustados por regressão de rollouts
  // + seletores `fixed` e `switch_screen`
  const compatArchive = adaptBellmanArchiveForRolloutReference(archive);
  const hFixed = evalSimpleClosedLoop(compatArchive, testStates, testCount, "fixed");

  let hSwitchScreen = null;
  if (archive.actorCount > 1) {
    const tFit0 = performance.now();
    const fitCount = Math.min(32, selectionCount);
    const fitStatesF32 = Float32Array.from(selectionStates.subarray(0, fitCount * spec.d));
    const fitted = fitArchiveCriticsFP32(compatArchive, fitStatesF32, fitCount, {
      ridge: 1e-3,
      precision: "f64",
    });
    const fitMs = performance.now() - tFit0;
    let arrived = 0;
    let sumJ = 0;
    let sumH = 0;
    const tEval0 = performance.now();
    for (let j = 0; j < testCount; j++) {
      const x0 = testStates.subarray(j * spec.d, (j + 1) * spec.d);
      const ep = simulateCriticEpisode(compatArchive, fitted.wPacked, x0, "switch_screen", {
        precision: "f64",
      });
      const isArrived = ep.arrived === true || ep.status === "arrived";
      const phys = Number.isFinite(ep.physicalCost) ? ep.physicalCost : ep.cost;
      if (isArrived) {
        arrived++;
        if (Number.isFinite(phys)) sumJ += phys;
      }
      sumH += Number.isFinite(phys) ? phys / (1 + phys) : 1.0;
    }
    hSwitchScreen = {
      mode: "switch_screen_rollout_critics",
      fitMs,
      evalMs: performance.now() - tEval0,
      arrived,
      totalOrigins: testCount,
      arrivalRate: arrived / testCount,
      meanPhysicalCostOnArrived: arrived > 0 ? sumJ / arrived : null,
      meanHarmonicAll: sumH / testCount,
    };
  }

  // Estratégia A — Referência EPI-16 histórica (quando arquivo congelado existe no repositório)
  let strategyA = null;
  const histArchive = tryLoadHistoricalEpi16Archive(historicalArchiveFile);
  if (histArchive && histArchive.spec.d === spec.d && histArchive.spec.m === spec.m) {
    strategyA = {
      sourceArchive: historicalArchiveFile,
      actorCount: histArchive.actorCount,
      champ: evalSimpleClosedLoop(histArchive, testStates, testCount, "champ"),
      fixed: evalSimpleClosedLoop(histArchive, testStates, testCount, "fixed"),
      switch_opt: evalSimpleClosedLoop(histArchive, testStates, testCount, "switch_opt"),
    };
  }

  let exportFile = null;
  if (saveExport) {
    fs.mkdirSync(EXPORTS_DIR, { recursive: true });
    const exported = buildBellmanScientificExport({
      trainResult: train,
      archive,
      validationAudit: audit,
      testStates,
      testCount,
      gatingMode: "bellman_switch",
      metadata: {
        campaign: "wp_epi27_paired_experiments",
        caseId: id,
      },
    });
    exportFile = path.join(EXPORTS_DIR, `${id}_bellman_export.json`);
    fs.writeFileSync(exportFile, JSON.stringify(exported, null, 2));
  }

  const cl = audit.closedLoop;
  console.log(
    `[CASE] ${id.padEnd(28)} A=${archive.actorCount} train=${train.totalMs.toFixed(0)}ms ` +
      `r_pi=${train.finalBellmanResidual?.rms?.toFixed(4)} ` +
      `C=${cl.champion.arrived}/${testCount}(${cl.champion.meanPhysicalCostOnArrived?.toFixed?.(3) ?? "inf"}) ` +
      `Val=${cl.value_switch.arrived}/${testCount}(${cl.value_switch.meanPhysicalCostOnArrived?.toFixed?.(3) ?? "inf"}) ` +
      `Bell=${cl.bellman_switch.arrived}/${testCount}(${cl.bellman_switch.meanPhysicalCostOnArrived?.toFixed?.(3) ?? "inf"}) ` +
      `RefOpt=${cl.switch_opt_reference.arrived}/${testCount}(${cl.switch_opt_reference.meanPhysicalCostOnArrived?.toFixed?.(3) ?? "inf"}) ` +
      `optBias=${audit.optimisticBiasAnalysis.envelopeOptimisticBias.toFixed(4)}`,
  );

  return {
    id,
    problem: spec.name ?? spec.id,
    basisType,
    d: spec.d,
    m: spec.m,
    hiddenUnits,
    B: train.basis.B,
    policies,
    generations,
    collocationPoints,
    validationPoints,
    evalSweeps,
    seed,
    precision,
    caseWallMs: performance.now() - tCase0,
    training: {
      totalMs: train.totalMs,
      estimatedBytes: train.estimatedBytes,
      acceptedGenerations: train.acceptedGenerations,
      rejectedGenerations: train.rejectedGenerations,
      finalFitnessHarmonic: train.finalFitnessHarmonic,
      finalBellmanResidual: train.finalBellmanResidual,
      finalPopBellmanResidual: train.finalPopBellmanResidual,
      lastParameterDeltaInf: train.history.at(-1)?.parameterDeltaInf ?? null,
      counters: train.counters,
    },
    archive: {
      actorCount: archive.actorCount,
      regionCount: archive.regionCount,
      actorIds: archive.actorIds,
      buildMs: archive.diagnostics.buildMs,
      reEvaluatedCriticCount: archive.diagnostics.reEvaluatedCriticCount,
      rejectedCandidateCount: archive.diagnostics.rejectedCandidates.length,
    },
    criticQuality: audit.criticQuality,
    optimisticBiasAnalysis: audit.optimisticBiasAnalysis,
    strategies: {
      A_epi16_historical: strategyA,
      C_bellman_champion: cl.champion,
      D_bellman_value_switch: cl.value_switch,
      E_bellman_switch: cl.bellman_switch,
      F1_regional_bellman_global_env: cl.regional_bellman_switch_global,
      F2_regional_bellman_regional_env: cl.regional_bellman_switch_regional,
      G_rollout_switch_opt_on_B: cl.switch_opt_reference,
      H_rollout_fixed_on_B: hFixed,
      H_rollout_switch_screen_on_B: hSwitchScreen,
    },
    exportFile: exportFile ? path.relative(__dirname, exportFile) : null,
  };
}

async function main() {
  const tAll0 = performance.now();

  // 1. Matriz principal dos 8 problemas obrigatórios (§11)
  const mainConfigs = [
    {
      id: "double_integrator_2x1_elm",
      spec: createDoubleIntegratorUserSpec(),
      basisType: "elm",
      hiddenUnits: 16,
      policies: 8,
      generations: 6,
      collocationPoints: 96,
      validationPoints: 48,
      selectionCount: 64,
      testCount: 32,
      evalSweeps: 14,
      seed: 2027,
    },
    {
      id: "coupled_6x2_elm",
      spec: MESHFREE_PROBLEMS.coupled_6x2,
      basisType: "elm",
      hiddenUnits: 20,
      policies: 8,
      generations: 5,
      collocationPoints: 96,
      validationPoints: 48,
      selectionCount: 64,
      testCount: 32,
      evalSweeps: 24,
      seed: 2027,
      historicalArchiveFile: "coupled_6x2_elm.json",
    },
    {
      id: "coupled_6x2_ts",
      spec: MESHFREE_PROBLEMS.coupled_6x2,
      basisType: "ts",
      hiddenUnits: 20,
      policies: 8,
      generations: 5,
      collocationPoints: 96,
      validationPoints: 48,
      selectionCount: 64,
      testCount: 32,
      evalSweeps: 24,
      seed: 2027,
      historicalArchiveFile: "coupled_6x2_ts.json",
    },
    {
      id: "coupled_12x4_elm",
      spec: MESHFREE_PROBLEMS.coupled_12x4,
      basisType: "elm",
      hiddenUnits: 20,
      policies: 6,
      generations: 4,
      collocationPoints: 80,
      validationPoints: 40,
      selectionCount: 48,
      testCount: 24,
      evalSweeps: 10,
      seed: 2027,
      historicalArchiveFile: "coupled_12x4_elm.json",
    },
    {
      id: "coupled_20x4_elm",
      spec: MESHFREE_PROBLEMS.coupled_20x4,
      basisType: "elm",
      hiddenUnits: 20,
      policies: 6,
      generations: 3,
      collocationPoints: 64,
      validationPoints: 32,
      selectionCount: 40,
      testCount: 20,
      evalSweeps: 10,
      seed: 2027,
      historicalArchiveFile: "coupled_20x4_elm.json",
    },
    {
      id: "undamped_6x3_elm",
      spec: MESHFREE_PROBLEMS.undamped_6x3,
      basisType: "elm",
      hiddenUnits: 20,
      policies: 8,
      generations: 5,
      collocationPoints: 96,
      validationPoints: 48,
      selectionCount: 64,
      testCount: 32,
      evalSweeps: 12,
      seed: 2027,
      historicalArchiveFile: "undamped_6x3_elm.json",
    },
    {
      id: "workbench_thermal_6x2_elm",
      spec: createWorkbenchThermal6x2Spec(),
      basisType: "elm",
      hiddenUnits: 18,
      policies: 8,
      generations: 5,
      collocationPoints: 80,
      validationPoints: 40,
      selectionCount: 64,
      testCount: 24,
      evalSweeps: 12,
      seed: 2027,
      historicalArchiveFile: "workbench_thermal_6x2_elm.json",
    },
    {
      id: "asymmetric_off_origin_4x2_elm",
      spec: createAsymmetricOffOrigin4x2Spec(),
      basisType: "elm",
      hiddenUnits: 18,
      policies: 8,
      generations: 5,
      collocationPoints: 80,
      validationPoints: 40,
      selectionCount: 64,
      testCount: 24,
      evalSweeps: 12,
      seed: 2027,
    },
  ];

  console.log("=== WP-EPI-27: Matriz Principal (8 problemas obrigatórios) ===");
  const mainResults = [];
  for (const cfg of mainConfigs) {
    mainResults.push(await runSingleBenchmarkCase(cfg));
  }

  // 2. Estudos de Ablação (§11)
  console.log("\n=== WP-EPI-27: Estudos de Ablação (sementes, varreduras, precisão, cache) ===");
  const ablations = {
    multiSeedDoubleIntegrator: [],
    evalSweepsCoupled6x2: [],
    precisionCoupled6x2: [],
    transitionCacheTradeoff: [],
  };

  for (const seed of [101, 202, 303]) {
    ablations.multiSeedDoubleIntegrator.push(
      await runSingleBenchmarkCase({
        id: `ablation_di_seed_${seed}`,
        spec: createDoubleIntegratorUserSpec(),
        basisType: "elm",
        hiddenUnits: 16,
        policies: 6,
        generations: 4,
        collocationPoints: 64,
        validationPoints: 32,
        selectionCount: 48,
        testCount: 24,
        evalSweeps: 12,
        seed,
        saveExport: false,
      }),
    );
  }

  for (const evalSweeps of [4, 12, 24]) {
    ablations.evalSweepsCoupled6x2.push(
      await runSingleBenchmarkCase({
        id: `ablation_c6_sweeps_${evalSweeps}`,
        spec: MESHFREE_PROBLEMS.coupled_6x2,
        basisType: "elm",
        hiddenUnits: 16,
        policies: 6,
        generations: 4,
        collocationPoints: 64,
        validationPoints: 32,
        selectionCount: 48,
        testCount: 24,
        evalSweeps,
        seed: 2027,
        saveExport: false,
      }),
    );
  }

  for (const precision of ["f64", "f32"]) {
    ablations.precisionCoupled6x2.push(
      await runSingleBenchmarkCase({
        id: `ablation_c6_prec_${precision}`,
        spec: MESHFREE_PROBLEMS.coupled_6x2,
        basisType: "elm",
        hiddenUnits: 16,
        policies: 6,
        generations: 4,
        collocationPoints: 64,
        validationPoints: 32,
        selectionCount: 48,
        testCount: 24,
        evalSweeps: 12,
        seed: 2027,
        precision,
        saveExport: false,
      }),
    );
  }

  for (const maxCacheBytes of [0, 16 * 1024 * 1024]) {
    const t0 = performance.now();
    const res = await solveBellmanEPI(null, {
      spec: MESHFREE_PROBLEMS.coupled_6x2,
      basisType: "elm",
      hiddenUnits: 20,
      policies: 8,
      generations: 3,
      collocationPoints: 96,
      validationPoints: 32,
      evalSweeps: 16,
      seed: 2027,
      precision: "f64",
      maxCacheBytes,
    });
    ablations.transitionCacheTradeoff.push({
      cachePhiNextEnabled: maxCacheBytes > 0,
      maxCacheBytes,
      totalMs: performance.now() - t0,
      estimatedBytes: res.estimatedBytes,
      bellmanTransitions: res.counters.bellmanTransitions,
      finalBellmanResidualRms: res.finalBellmanResidual?.rms ?? null,
    });
  }

  const summary = {
    schema: "epi27-paired-experiments/1",
    generatedAt: new Date().toISOString(),
    totalWallMs: performance.now() - tAll0,
    invariants: {
      allTrainingFullRolloutsZero: mainResults.every((r) => r.training.counters.training_full_rollouts === 0),
      allGatingFullRolloutsZero: mainResults.every(
        (r) =>
          r.strategies.C_bellman_champion.gating_full_rollouts === 0 &&
          r.strategies.D_bellman_value_switch.gating_full_rollouts === 0 &&
          r.strategies.E_bellman_switch.gating_full_rollouts === 0 &&
          r.strategies.F1_regional_bellman_global_env.gating_full_rollouts === 0 &&
          r.strategies.F2_regional_bellman_regional_env.gating_full_rollouts === 0,
      ),
    },
    mainProblems: mainResults,
    ablations,
  };

  fs.writeFileSync(RESULTS_PATH, JSON.stringify(summary, null, 2));
  console.log(`\nResultados salvos em ${path.relative(process.cwd(), RESULTS_PATH)} (${(summary.totalWallMs / 1000).toFixed(1)} s).`);
  console.log("Invariantes:", JSON.stringify(summary.invariants));
}

main().catch((err) => {
  console.error(err);
  process.exit(1);
});
