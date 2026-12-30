/**
 * Camada 3 — Validação Científica Independente, Auditoria de Viés Otimista
 * e Exportação Científica Bellman (WP-EPI-27).
 *
 * Única camada do subsistema Bellman autorizada a invocar rollouts completos
 * (`evaluateTrajectoryStrict` / `simulateClosedLoopEpisode`). Nunca realimenta
 * o treinamento (Camada 1) nem o gating (Camada 2).
 */

import { evalBasisF64 } from "./meshfree.mjs";
import {
  evalBasisFP32,
  evalPolicyForSpec,
  evaluateTrajectoryStrict,
  integrateControlPeriodStrict,
  isInDomainStrictSpec,
  isInTargetStrictSpec,
} from "./strict_rollout.mjs";
import {
  isUserAstSpec,
  normalizeState,
  normalizeStateF32,
} from "./user_problem_contract.mjs";
import { simulateClosedLoopEpisode } from "./closed_loop_selector.mjs";
import { evalCriticFromPhi, harmonicBellmanOp } from "./bellman_epi.mjs";
import {
  deserializeBellmanArchive,
  selectBellmanMoeAction,
  serializeBellmanArchive,
  simulateBellmanMoeEpisode,
} from "./bellman_moe.mjs";

export const BELLMAN_SCIENTIFIC_EXPORT_SCHEMA = "epi-bellman-moe-scientific-export/1";

function evalBasisForSpec(spec, basis, xPhys, precision = "f64") {
  const userAst = isUserAstSpec(spec);
  if (precision === "f32") {
    const z = userAst ? normalizeStateF32(spec, xPhys) : Float32Array.from(xPhys, Math.fround);
    return evalBasisFP32(z, basis);
  }
  const z = userAst ? normalizeState(spec, xPhys) : xPhys;
  return evalBasisF64(z, basis);
}

/**
 * Converte um arquivo Bellman (`epi-bellman-moe-archive/1`) para o formato compatível
 * com `simulateClosedLoopEpisode` (`switch_opt` / `fixed` / `memory`), permitindo
 * comparar o seletor por rollout completo sobre EXATAMENTE o mesmo arquivo de especialistas (Estratégia G).
 */
export function adaptBellmanArchiveForRolloutReference(archive) {
  return {
    schema: "epi-mono-archive/1",
    spec: archive.spec,
    basis: archive.basis,
    specHash: archive.specHash,
    basisHash: archive.basisHash,
    actorCount: archive.actorCount,
    regionCount: archive.regionCount,
    actorIds: archive.actorIds,
    actorThetaHashes: archive.actorThetaHashes,
    theta: archive.theta,
    centers: archive.regionCenters,
    regionCenters: archive.regionCenters,
    regionCounts: archive.regionCounts,
    leader: archive.leader,
  };
}

function summarizeBellmanEpisodes(episodes, baselineEpisodes = null) {
  const n = episodes.length;
  let arrived = 0;
  let stayStrict = 0;
  let stayTolerated = 0;
  let domainExits = 0;
  let timeouts = 0;
  let numericFailures = 0;
  let sumPhysArrived = 0;
  let sumHarmAll = 0;
  let sumSwitchFreq = 0;
  let sumControlTV = 0;
  let sumBestGap = 0;
  let totalMs = 0;
  let gatingRollouts = 0;
  const stepLatencies = [];

  for (let i = 0; i < n; i++) {
    const ep = episodes[i];
    if (ep.arrived) {
      arrived++;
      if (Number.isFinite(ep.physicalCost)) sumPhysArrived += ep.physicalCost;
    }
    if (ep.stayStrict === true) stayStrict++;
    if (ep.stayTolerated === true) stayTolerated++;
    if (ep.status === "out_of_domain") domainExits++;
    else if (ep.status === "timeout") timeouts++;
    else if (ep.status === "numeric_failure") numericFailures++;

    sumHarmAll += Number.isFinite(ep.harmonicCost) ? ep.harmonicCost : 1.0;
    sumSwitchFreq += ep.switchFrequency ?? 0;
    sumControlTV += ep.controlTV ?? 0;
    sumBestGap += ep.meanBestGap ?? 0;
    totalMs += ep.totalMs ?? 0;
    gatingRollouts += ep.counters?.gating_full_rollouts ?? ep.rolloutCount ?? 0;
    if (Number.isFinite(ep.medianLatencyMs)) stepLatencies.push(ep.medianLatencyMs);
  }

  let improved = 0;
  let regressed = 0;
  let tied = 0;
  let comparableArrived = 0;
  let worstRegressionPhysical = 0;
  let worstRegressionOrigin = -1;
  let sumBaselineComparable = 0;
  let sumModeComparable = 0;

  if (baselineEpisodes && baselineEpisodes.length === n) {
    for (let i = 0; i < n; i++) {
      const ep = episodes[i];
      const base = baselineEpisodes[i];
      if (ep.arrived && base.arrived) {
        comparableArrived++;
        sumModeComparable += ep.physicalCost;
        sumBaselineComparable += base.physicalCost;
        const diff = ep.physicalCost - base.physicalCost;
        if (diff < -1e-9) improved++;
        else if (diff > 1e-9) {
          regressed++;
          if (diff > worstRegressionPhysical) {
            worstRegressionPhysical = diff;
            worstRegressionOrigin = i;
          }
        } else {
          tied++;
        }
      } else if (ep.arrived && !base.arrived) {
        improved++;
      } else if (!ep.arrived && base.arrived) {
        regressed++;
        worstRegressionPhysical = Number.POSITIVE_INFINITY;
        worstRegressionOrigin = i;
      }
      // Duas falhas NÃO são classificadas automaticamente como empate (§2.6 / §12)
    }
  }

  stepLatencies.sort((a, b) => a - b);
  const medianStepMs =
    stepLatencies.length > 0 ? stepLatencies[Math.floor(stepLatencies.length / 2)] : 0;

  return {
    totalOrigins: n,
    arrived,
    arrivalRate: n > 0 ? arrived / n : 0,
    stayStrict,
    stayTolerated,
    domainExits,
    timeouts,
    numericFailures,
    meanPhysicalCostOnArrived: arrived > 0 ? sumPhysArrived / arrived : Number.POSITIVE_INFINITY,
    arrivedDenominator: arrived,
    meanHarmonicAll: n > 0 ? sumHarmAll / n : 1.0,
    meanSwitchFrequency: n > 0 ? sumSwitchFreq / n : 0,
    meanControlTV: n > 0 ? sumControlTV / n : 0,
    meanBestGap: n > 0 ? sumBestGap / n : 0,
    totalMs,
    medianStepMs,
    gating_full_rollouts: gatingRollouts,
    vsBaseline: baselineEpisodes
      ? {
          improved,
          regressed,
          tied,
          comparableArrived,
          meanPhysicalComparable:
            comparableArrived > 0 ? sumModeComparable / comparableArrived : null,
          baselineMeanPhysicalComparable:
            comparableArrived > 0 ? sumBaselineComparable / comparableArrived : null,
          relativeGainComparable:
            comparableArrived > 0 && sumBaselineComparable > 0
              ? (sumBaselineComparable - sumModeComparable) / sumBaselineComparable
              : null,
          worstRegressionPhysical: Number.isFinite(worstRegressionPhysical)
            ? worstRegressionPhysical
            : null,
          worstRegressionOrigin,
        }
      : null,
  };
}

/**
 * Auditoria científica independente da Camada 3 sobre um arquivo MoE Bellman:
 *  - Erro de aproximação dos críticos vs rollouts FP64 independentes;
 *  - Erro de ordenação dos especialistas (top-1 e inversões par a par);
 *  - Medição explícita do viés otimista de `min_j Vbar_j(x)`;
 *  - Comparação pareada em malha fechada: `champion`, `value_switch`, `bellman_switch`,
 *    `regional_bellman_switch` (global e regional) e `switch_opt` (referência rollout completo).
 */
export function auditBellmanMoeAgainstRollouts(
  archive,
  testStates,
  testCount,
  {
    substeps = null,
    staySteps = 0,
    stayTolFactor = 1.05,
    includeRolloutReference = true,
    precision = "f64",
  } = {},
) {
  const spec = archive.spec;
  const basis = archive.basis;
  const d = spec.d;
  const B = basis.B;
  const m = spec.m;
  const actorLen = B * m;
  const A = archive.actorCount;
  const sub = substeps ?? spec.substeps ?? 4;
  const wBuf = archive.criticsWF64 ?? archive.criticsW;

  let validation_full_rollouts = 0;

  // 1. Rollouts FP64 independentes para cada especialista em cada origem de teste
  const vTrue = Array.from({ length: A }, () => new Float64Array(testCount));
  const jTrue = Array.from({ length: A }, () => new Float64Array(testCount));
  const vPred = Array.from({ length: A }, () => new Float64Array(testCount));

  for (let a = 0; a < A; a++) {
    const thetaA = archive.theta.subarray(a * actorLen, (a + 1) * actorLen);
    const policyFn = (x) => evalPolicyForSpec(spec, x, thetaA, basis, "f64");
    for (let j = 0; j < testCount; j++) {
      const x0 = testStates.subarray(j * d, (j + 1) * d);
      const res = evaluateTrajectoryStrict(spec, x0, policyFn, {
        substeps: sub,
        precision: "f64",
      });
      validation_full_rollouts++;
      const trueCost = Number.isFinite(res.cost)
        ? res.cost
        : Number.isFinite(res.physicalCost)
          ? res.physicalCost
          : Number.POSITIVE_INFINITY;
      jTrue[a][j] = trueCost;
      vTrue[a][j] = Number.isFinite(res.harmonicCost)
        ? res.harmonicCost
        : Number.isFinite(trueCost)
          ? trueCost / (1.0 + trueCost)
          : 1.0;

      const phi = evalBasisForSpec(spec, basis, x0, archive.precision ?? "f64");
      vPred[a][j] = evalCriticFromPhi(wBuf, a * B, phi, B, archive.precision ?? "f64");
    }
  }

  // 2. Erro de aproximação por especialista e agregado
  const perActorCriticError = [];
  let aggAbsErr = 0;
  let aggSqErr = 0;
  let aggSignedErr = 0;
  let aggMaxAbsErr = 0;
  let aggCount = 0;

  for (let a = 0; a < A; a++) {
    let sumAbs = 0;
    let sumSq = 0;
    let sumSigned = 0;
    let maxAbs = 0;
    for (let j = 0; j < testCount; j++) {
      const err = vPred[a][j] - vTrue[a][j];
      const absErr = Math.abs(err);
      sumAbs += absErr;
      sumSq += err * err;
      sumSigned += err;
      if (absErr > maxAbs) maxAbs = absErr;
      aggAbsErr += absErr;
      aggSqErr += err * err;
      aggSignedErr += err;
      if (absErr > aggMaxAbsErr) aggMaxAbsErr = absErr;
      aggCount++;
    }
    perActorCriticError.push({
      actorId: archive.actorIds[a],
      mae: testCount > 0 ? sumAbs / testCount : 0,
      rmse: testCount > 0 ? Math.sqrt(sumSq / testCount) : 0,
      signedBias: testCount > 0 ? sumSigned / testCount : 0,
      maxAbsError: maxAbs,
    });
  }

  // 3. Erro de ordenação dos especialistas e VIÉS OTIMISTA de min_j Vbar_j(x) (§12)
  let top1Match = 0;
  let pairTotal = 0;
  let pairInversions = 0;
  let sumEnvPred = 0;
  let sumEnvTrue = 0;
  let sumChosenPredMinusTrue = 0;
  let sumChosenTrueRegret = 0;
  let chosenUnderestimatedCount = 0;

  for (let j = 0; j < testCount; j++) {
    let bestPredIdx = 0;
    let bestPredV = vPred[0][j];
    let bestTrueIdx = 0;
    let bestTrueV = vTrue[0][j];

    for (let a = 1; a < A; a++) {
      if (vPred[a][j] < bestPredV) {
        bestPredV = vPred[a][j];
        bestPredIdx = a;
      }
      if (vTrue[a][j] < bestTrueV) {
        bestTrueV = vTrue[a][j];
        bestTrueIdx = a;
      }
    }

    if (bestPredIdx === bestTrueIdx || Math.abs(vTrue[bestPredIdx][j] - bestTrueV) <= 1e-6) {
      top1Match++;
    }

    for (let a = 0; a < A; a++) {
      for (let b = a + 1; b < A; b++) {
        const diffTrue = vTrue[a][j] - vTrue[b][j];
        if (Math.abs(diffTrue) <= 1e-6) continue;
        pairTotal++;
        const diffPred = vPred[a][j] - vPred[b][j];
        if (diffTrue * diffPred < 0) pairInversions++;
      }
    }

    sumEnvPred += bestPredV;
    sumEnvTrue += bestTrueV;
    const chosenBias = vPred[bestPredIdx][j] - vTrue[bestPredIdx][j];
    sumChosenPredMinusTrue += chosenBias;
    sumChosenTrueRegret += Math.max(0, vTrue[bestPredIdx][j] - bestTrueV);
    if (chosenBias < -1e-6) chosenUnderestimatedCount++;
  }

  const optimisticBiasAnalysis = {
    actorCount: A,
    testCount,
    envelopeMeanPredicted: testCount > 0 ? sumEnvPred / testCount : 0,
    envelopeMeanTrueMin: testCount > 0 ? sumEnvTrue / testCount : 0,
    envelopeOptimisticBias: testCount > 0 ? (sumEnvPred - sumEnvTrue) / testCount : 0,
    chosenExpertMeanBias: testCount > 0 ? sumChosenPredMinusTrue / testCount : 0,
    chosenExpertUnderestimationRate:
      testCount > 0 ? chosenUnderestimatedCount / testCount : 0,
    chosenExpertMeanTrueHarmonicRegret:
      testCount > 0 ? sumChosenTrueRegret / testCount : 0,
    top1RankingAgreement: testCount > 0 ? top1Match / testCount : 1,
    pairwiseInversionRate: pairTotal > 0 ? pairInversions / pairTotal : 0,
  };

  // 4. Comparação pareada em malha fechada sobre as origens de teste
  const runMode = (mode, envelopeScope = "global") => {
    const eps = [];
    for (let j = 0; j < testCount; j++) {
      const x0 = testStates.subarray(j * d, (j + 1) * d);
      eps.push(
        simulateBellmanMoeEpisode(archive, x0, mode, {
          envelopeScope,
          substeps: sub,
          precision,
          staySteps,
          stayTolFactor,
        }),
      );
    }
    return eps;
  };

  const champEps = runMode("champion");
  const valueSwitchEps = runMode("value_switch");
  const bellmanSwitchEps = runMode("bellman_switch");
  const regGlobalEps = runMode("regional_bellman_switch", "global");
  const regLocalEps = runMode("regional_bellman_switch", "regional");

  const closedLoop = {
    champion: summarizeBellmanEpisodes(champEps, null),
    value_switch: summarizeBellmanEpisodes(valueSwitchEps, champEps),
    bellman_switch: summarizeBellmanEpisodes(bellmanSwitchEps, champEps),
    regional_bellman_switch_global: summarizeBellmanEpisodes(regGlobalEps, champEps),
    regional_bellman_switch_regional: summarizeBellmanEpisodes(regLocalEps, champEps),
  };

  if (includeRolloutReference) {
    const compatArchive = adaptBellmanArchiveForRolloutReference(archive);
    const refEps = [];
    for (let j = 0; j < testCount; j++) {
      const x0 = testStates.subarray(j * d, (j + 1) * d);
      const ep = simulateClosedLoopEpisode(compatArchive, x0, "switch_opt", {
        substeps: sub,
        precision: "f64",
        staySteps,
        stayTolFactor,
      });
      const physCost = Number.isFinite(ep.physicalCost)
        ? ep.physicalCost
        : Number.isFinite(ep.cost)
          ? ep.cost
          : Number.POSITIVE_INFINITY;
      const arrivedFlag = ep.arrived === true || ep.status === "arrived";
      const rolloutCalls = ep.queries ?? ep.rolloutCount ?? ep.rollouts ?? 0;
      const epSwitches = ep.switches ?? ep.subsequentSwitchCount ?? ep.switchCount ?? 0;
      const epControlTV = ep.controlTotalVariation ?? ep.controlTV ?? 0;
      const epElapsedMs = ep.elapsedMs ?? ep.totalMs ?? 0;
      validation_full_rollouts += rolloutCalls;
      refEps.push({
        ...ep,
        arrived: arrivedFlag,
        physicalCost: physCost,
        harmonicCost: Number.isFinite(physCost) ? physCost / (1.0 + physCost) : 1.0,
        controlTV: epControlTV,
        totalMs: epElapsedMs,
        rolloutCount: rolloutCalls,
        switchFrequency: ep.steps > 1 ? epSwitches / (ep.steps - 1) : 0,
      });
    }
    closedLoop.switch_opt_reference = summarizeBellmanEpisodes(refEps, champEps);
  }

  return {
    criticQuality: {
      aggregateMae: aggCount > 0 ? aggAbsErr / aggCount : 0,
      aggregateRmse: aggCount > 0 ? Math.sqrt(aggSqErr / aggCount) : 0,
      aggregateSignedBias: aggCount > 0 ? aggSignedErr / aggCount : 0,
      aggregateMaxAbsError: aggMaxAbsErr,
      perActor: perActorCriticError,
    },
    optimisticBiasAnalysis,
    closedLoop,
    counters: {
      validation_full_rollouts,
    },
  };
}

/**
 * Exportação científica completa da modalidade Bellman MoE (§14), incluindo
 * valores intermediários de Bellman em pontos de teste para verificação por oráculo FP64 externo.
 */
export function buildBellmanScientificExport({
  trainResult = null,
  archive,
  validationAudit = null,
  testStates = null,
  testCount = 0,
  gatingMode = "bellman_switch",
  envelopeScope = "global",
  metadata = {},
}) {
  const serializedArchive = serializeBellmanArchive(archive);
  const spec = archive.spec;
  const basis = archive.basis;
  const d = spec.d;
  const B = basis.B;
  const m = spec.m;
  const actorLen = B * m;
  const A = archive.actorCount;
  const wBuf = archive.criticsWF64 ?? archive.criticsW;
  const sub = spec.substeps ?? 4;

  // Valores intermediários de Bellman em até 16 pontos de teste para reprodução exata no Python FP64
  const sampleCount = testStates && testCount > 0 ? Math.min(16, testCount) : 0;
  const intermediateBellmanValues = [];
  for (let j = 0; j < sampleCount; j++) {
    const x = testStates.subarray(j * d, (j + 1) * d);
    const phiX = evalBasisForSpec(spec, basis, x, archive.precision ?? "f64");
    const vAtX = [];
    for (let a = 0; a < A; a++) {
      vAtX.push(evalCriticFromPhi(wBuf, a * B, phiX, B, archive.precision ?? "f64"));
    }
    const sel = selectBellmanMoeAction(archive, x, gatingMode, { activeActor: 0 }, {
      envelopeScope,
      substeps: sub,
      precision: archive.precision ?? "f64",
    });

    // Transição de 1 passo detalhada para a campeã (ator 0) como ponto de checagem direto do operador H(g, v)
    const u0 = evalPolicyForSpec(spec, x, archive.theta.subarray(0, actorLen), basis, archive.precision ?? "f64");
    const step0 = integrateControlPeriodStrict(spec, x, u0, sub, archive.precision ?? "f64");
    let v0Next = 1.0;
    let target0 = 1.0;
    if (step0.status === "ok" && isInDomainStrictSpec(spec, step0.next)) {
      if (isInTargetStrictSpec(spec, step0.next)) {
        v0Next = 0.0;
      } else {
        const phiNext = evalBasisForSpec(spec, basis, step0.next, archive.precision ?? "f64");
        v0Next = evalCriticFromPhi(wBuf, 0, phiNext, B, archive.precision ?? "f64");
      }
      target0 = harmonicBellmanOp(step0.stageCost, v0Next);
    }

    intermediateBellmanValues.push({
      index: j,
      state: Array.from(x),
      vValuesAtX: vAtX,
      champAction: Array.from(u0),
      champNextState: step0.status === "ok" ? Array.from(step0.next) : null,
      champStageCost: step0.status === "ok" ? step0.stageCost : null,
      champCriticAtNext: v0Next,
      champBellmanTarget: target0,
      champPolicyResidual: vAtX[0] - target0,
      gatingDecision: {
        mode: gatingMode,
        envelopeScope,
        chosenActorIdx: sel.actorIdx,
        chosenActorId: sel.actorId,
        qValues: sel.qValues,
        envAtNext: sel.envAtNext,
        bestGap: sel.bestGap,
      },
    });
  }

  return {
    schema: BELLMAN_SCIENTIFIC_EXPORT_SCHEMA,
    exportedAt: new Date().toISOString(),
    evaluationMode: "fitted_bellman",
    criticTrainingSource: "fitted_bellman",
    gatingMode,
    envelopeScope,
    precision: archive.precision ?? "f64",
    seed: trainResult?.seed ?? metadata.seed ?? null,
    referenceSha: metadata.referenceSha ?? metadata.codeSha ?? null,
    evalSweeps: trainResult?.evalSweeps ?? metadata.evalSweeps ?? null,
    acceptanceCriteria: {
      mode: "bellman_validation_fitness_with_residual_guard",
      usesRolloutsForAcceptance: false,
      usesRolloutsForCriticFit: false,
      usesRolloutsForGating: false,
    },
    counters: {
      training_full_rollouts: trainResult?.counters?.training_full_rollouts ?? 0,
      gating_full_rollouts: 0,
      validation_full_rollouts: validationAudit?.counters?.validation_full_rollouts ?? 0,
      bellmanTransitionsTraining: trainResult?.counters?.bellmanTransitions ?? null,
      dynamicEvalsTraining:
        trainResult?.counters?.dynamicsEvalsTrain ??
        trainResult?.counters?.dynamicEvalsTraining ??
        null,
    },
    convergenceHistory: trainResult?.history ?? [],
    finalBellmanResidual: trainResult?.finalBellmanResidual ?? null,
    finalPopBellmanResidual: trainResult?.finalPopBellmanResidual ?? null,
    archive: serializedArchive,
    initialStates:
      testStates && testCount > 0
        ? Array.from({ length: Math.min(testCount, 64) }, (_, j) =>
            Array.from(testStates.subarray(j * d, (j + 1) * d)),
          )
        : [],
    intermediateBellmanValues,
    validationAudit,
    provenance: {
      kernelVersion: trainResult?.kernelVersion ?? "epi27-fitted-bellman-fpe-v1",
      formatVersion: BELLMAN_SCIENTIFIC_EXPORT_SCHEMA,
      ...metadata,
    },
  };
}

/**
 * Reimporta o pacote científico Bellman validando integridade e proveniência dos críticos.
 */
export function importBellmanScientificExport(payload) {
  if (!payload || payload.schema !== BELLMAN_SCIENTIFIC_EXPORT_SCHEMA) {
    throw new Error(
      `Schema científico Bellman inválido: esperado "${BELLMAN_SCIENTIFIC_EXPORT_SCHEMA}", recebido "${payload?.schema}".`,
    );
  }
  if (payload.criticTrainingSource !== "fitted_bellman") {
    throw new RangeError(
      `Exportação científica Bellman inválida: criticTrainingSource="${payload.criticTrainingSource}".`,
    );
  }
  const archive = deserializeBellmanArchive(payload.archive);
  return {
    ...payload,
    archive,
  };
}
