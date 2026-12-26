/**
 * Seletor por críticos FP32 e triagem + confirmação (N3 / WP-EPI-20 + WP-EPI-25).
 *
 * Implementa a Seção 5 ("Aceleração gradual") e a Seção 8 (N3) do roteiro neon_epi_mono
 * + extensões WP-EPI-25:
 *  - recalcula críticos FP32 sincronizados `w[A, B]` para os atores efetivamente arquivados
 *    com cronômetro separado (`criticFitMs`);
 *  - suporta permanência opcional (`permanenceMode: "arrival_only" | "arrival_with_stay"`)
 *    na confirmação por simulação (`memory_screen`, `switch_screen`);
 *  - cronômetro uniforme em `evaluateCriticModes` (mede exclusivamente o laço de episódios);
 *  - métricas corrigidas (separação de alteração inicial vs trocas posteriores, confirmações
 *    aceitas/rejeitadas, variação total do controle, traço detalhado Grupo D);
 *  - NUNCA recomenda nem alega garantia pontual para os modos de crítico puro (`approximate: true`).
 */
import { buildProjectionMatrix } from "./meshfree.mjs";
import { assignRegionForSpec, getArchiveActorTheta } from "./mono_archive.mjs";
import {
  isFiniteVector,
  isInTargetStrictSpec,
  isInDomainStrictSpec,
  evalBasisFP32,
  evalPolicyForSpec,
  integrateControlPeriodStrict,
  evaluateTrajectoryStrict,
  classifyOutcome,
} from "./strict_rollout.mjs";
import {
  isUserAstSpec,
  normalizeState,
  normalizeStateF32,
} from "./user_problem_contract.mjs";
import { decideContinuation } from "./closed_loop_selector.mjs";
import { summarizeModeEpisodes, describeExecutionPrecision } from "./selector_metrics.mjs";

const f32 = Math.fround;

export const CRITIC_MODES = [
  "memory_critic",
  "switch_critic",
  "memory_screen",
  "switch_screen",
];

function evalActor(archive, actorIdx, x, precision) {
  const theta = getArchiveActorTheta(archive, actorIdx);
  return evalPolicyForSpec(archive.spec, x, theta, archive.basis, precision);
}

/**
 * Recalcula críticos FP32 `w[A * B]` para todos os atores efetivamente arquivados
 * usando projeção regularizada (ridge) sobre as origens de seleção X_s.
 */
export function fitArchiveCriticsFP32(
  archive,
  selectionStates,
  selectionCount,
  { ridge = 1e-3, substeps = 4, precision = "f64" } = {}
) {
  const tFit0 = performance.now();
  const { spec, basis, actorCount } = archive;
  const { d, B } = basis;
  let projStates = selectionStates;
  if (isUserAstSpec(spec)) {
    projStates = new Float32Array(selectionCount * d);
    const tmp = new Float64Array(d);
    for (let s = 0; s < selectionCount; s++) {
      for (let k = 0; k < d; k++) tmp[k] = selectionStates[s * d + k];
      const z = normalizeState(spec, tmp);
      for (let k = 0; k < d; k++) projStates[s * d + k] = f32(z[k]);
    }
  }
  const { MprojF32: Mproj } = buildProjectionMatrix(projStates, selectionCount, basis, ridge);

  const wPacked = new Float32Array(actorCount * B);
  const fitDiagnostics = [];
  const x = new Float64Array(d);

  for (let a = 0; a < actorCount; a++) {
    const targetH = new Float64Array(selectionCount);
    for (let s = 0; s < selectionCount; s++) {
      for (let k = 0; k < d; k++) x[k] = selectionStates[s * d + k];
      const res = evaluateTrajectoryStrict(
        spec,
        x,
        (st) => evalActor(archive, a, st, precision),
        { substeps, staySteps: 0, precision }
      );
      targetH[s] = res.harmonicCost;
    }

    // w_a = Mproj (B x N) * targetH (N) -> armazenar em FP32
    for (let b = 0; b < B; b++) {
      let acc = 0;
      const rowOff = b * selectionCount;
      for (let s = 0; s < selectionCount; s++) {
        acc += Mproj[rowOff + s] * targetH[s];
      }
      wPacked[a * B + b] = f32(acc);
    }

    // Medir RMSE de ajuste em FP32 e taxa de saturação nas origens de seleção
    let sse = 0;
    let saturated = 0;
    for (let s = 0; s < selectionCount; s++) {
      for (let k = 0; k < d; k++) x[k] = selectionStates[s * d + k];
      const vPred = evalCriticValuesForSpec(spec, basis, wPacked, [a], x)[0];
      const err = vPred - targetH[s];
      sse += err * err;
      if (vPred >= 1 - 1e-6) saturated++;
    }
    fitDiagnostics.push({
      actorId: archive.actorIds[a],
      fitRMSE: Math.sqrt(sse / selectionCount),
      selectionSaturationRate: saturated / selectionCount,
    });
  }

  return { wPacked, fitDiagnostics, criticFitMs: performance.now() - tFit0 };
}

/**
 * Avalia os críticos FP32 para um subconjunto de atores usando UMA única avaliação de phi(x) em FP32.
 */
export function evalCriticValuesFP32(basis, wPacked, actorIndices, x) {
  const phi = evalBasisFP32(x, basis);
  const B = basis.B;
  const out = new Float32Array(actorIndices.length);
  for (let i = 0; i < actorIndices.length; i++) {
    const a = actorIndices[i];
    let s = 0;
    const off = a * B;
    for (let b = 0; b < B; b++) {
      s = f32(s + f32(phi[b] * wPacked[off + b]));
    }
    out[i] = Number.isFinite(s) ? f32(Math.max(0, Math.min(1, s))) : NaN;
  }
  return out;
}

export function evalCriticValuesForSpec(spec, basis, wPacked, actorIndices, x) {
  const z = isUserAstSpec(spec) ? normalizeStateF32(spec, x) : x;
  return evalCriticValuesFP32(basis, wPacked, actorIndices, z);
}

/**
 * Audita inversões de ranking, erro top-1, arrependimento e saturação dos críticos FP32
 * frente às continuações exatas em um conjunto independente de estados de teste.
 */
export function auditCriticRanking(
  archive,
  wPacked,
  testStates,
  count,
  { substeps = 4, precision = "f64", pairTol = 1e-6 } = {}
) {
  const { spec, basis, actorCount } = archive;
  const { d } = spec;
  const allActors = Array.from({ length: actorCount }, (_, i) => i);
  const x = new Float64Array(d);

  let totalPairs = 0;
  let invertedPairs = 0;
  let statesChecked = 0;
  let top1Misranks = 0;
  let sumRegret = 0;
  let maxRegret = 0;
  let totalCriticEvals = 0;
  let saturatedEvals = 0;

  for (let i = 0; i < count; i++) {
    for (let k = 0; k < d; k++) x[k] = testStates[i * d + k];
    if (isInTargetStrictSpec(spec, x, 1.0)) continue;
    statesChecked++;

    const trueCosts = new Float64Array(actorCount);
    for (let a = 0; a < actorCount; a++) {
      const sim = evaluateTrajectoryStrict(
        spec,
        x,
        (st) => evalActor(archive, a, st, precision),
        { substeps, staySteps: 0, precision }
      );
      trueCosts[a] = sim.status === "arrived" && Number.isFinite(sim.cost) ? sim.cost : Infinity;
    }

    const vPred = evalCriticValuesForSpec(spec, basis, wPacked, allActors, x);
    for (let a = 0; a < actorCount; a++) {
      totalCriticEvals++;
      if (vPred[a] >= 1 - 1e-6) saturatedEvals++;
    }

    for (let a = 0; a < actorCount; a++) {
      for (let b = a + 1; b < actorCount; b++) {
        const diffTrue = trueCosts[a] - trueCosts[b];
        if (!Number.isFinite(diffTrue) || Math.abs(diffTrue) <= pairTol) continue;
        totalPairs++;
        const diffPred = vPred[a] - vPred[b];
        if ((diffTrue < 0 && diffPred > 0) || (diffTrue > 0 && diffPred < 0)) {
          invertedPairs++;
        }
      }
    }

    let trueBest = 0;
    let predBest = 0;
    for (let a = 1; a < actorCount; a++) {
      if (trueCosts[a] < trueCosts[trueBest]) trueBest = a;
      if (vPred[a] < vPred[predBest]) predBest = a;
    }
    if (Number.isFinite(trueCosts[trueBest])) {
      const regret = Number.isFinite(trueCosts[predBest])
        ? trueCosts[predBest] - trueCosts[trueBest]
        : Infinity;
      if (regret > pairTol) top1Misranks++;
      if (Number.isFinite(regret)) {
        sumRegret += regret;
        if (regret > maxRegret) maxRegret = regret;
      }
    }
  }

  return {
    statesChecked,
    totalPairs,
    invertedPairs,
    pairwiseInversionRate: totalPairs > 0 ? invertedPairs / totalPairs : 0,
    top1Misranks,
    top1MisrankRate: statesChecked > 0 ? top1Misranks / statesChecked : 0,
    meanRegret: statesChecked > 0 ? sumRegret / statesChecked : 0,
    maxRegret,
    saturationRate: totalCriticEvals > 0 ? saturatedEvals / totalCriticEvals : 0,
  };
}

/**
 * Executa uma trajetória usando crítico puro (`*_critic`, aproximado/diagnóstico) ou
 * triagem por crítico FP32 + confirmação por simulação (`*_screen`).
 */
export function simulateCriticEpisode(archive, wPacked, x0, mode, opts = {}) {
  if (!CRITIC_MODES.includes(mode)) {
    throw new RangeError(`Modo de crítico inválido: ${mode}`);
  }
  const spec = archive.spec;
  const { d, m, targetRadius, horizonSteps } = spec;
  const maxSteps = opts.remainingSteps !== undefined ? opts.remainingSteps : horizonSteps;
  const substeps = opts.substeps ?? 4;
  const staySteps = opts.staySteps ?? 6;
  const stayTolFactor =
    opts.stayTolFactor ??
    (opts.stayTolRadius !== undefined && Number.isFinite(targetRadius) && targetRadius > 0
      ? opts.stayTolRadius / targetRadius
      : 1.5);
  const precision = opts.precision ?? "f64";
  const permanenceMode = opts.permanenceMode ?? "arrival_only";
  const stayLevel = opts.stayLevel ?? "strict";
  const stayCostInclusion = opts.stayCostInclusion ?? "admissibility_only";
  const tieTol = opts.tieTol ?? (precision === "f32" ? 1e-6 : 1e-13);
  const criticTieTol = opts.criticTieTol ?? 1e-6;
  const recordTrace = !!opts.recordTrace;
  const recordDetailedTrace = !!opts.recordDetailedTrace;
  const measureStepLatencies = !!opts.measureStepLatencies;
  const useF32 = precision === "f32";
  const isPureCritic = mode === "memory_critic" || mode === "switch_critic";
  const isFullPool = mode === "switch_critic" || mode === "switch_screen";
  const allActors = Array.from({ length: archive.actorCount }, (_, i) => i);
  const selectionStaySteps = permanenceMode === "arrival_with_stay" ? staySteps : 0;
  const rhsPerPeriod = 4 * substeps;

  const emptyMeta = (status, reason) => ({
    mode,
    approximate: isPureCritic,
    status,
    reason,
    outcomeClass: classifyOutcome({ status, reason }),
    precisionMode: describeExecutionPrecision(precision, false),
    permanenceMode,
    stayCostInclusion,
    asymptoticInvarianceCertified: false,
    cost: null,
    arrivalCost: null,
    stayCost: null,
    harmonicCost: 1,
    steps: 0,
    queries: 0,
    criticCalls: 0,
    initialChanged: false,
    switches: 0,
    confirmationsTriggered: 0,
    confirmationsAccepted: 0,
    confirmationsRejected: 0,
    periodsIntegrated: 0,
    periodsSavedByReuse: 0,
    continuationsReused: 0,
    earlyPrunes: 0,
    dynamicsEvaluations: 0,
    controlTotalVariation: 0,
    stayStrict: false,
    stayTolerated: false,
    policySequence: [],
    trace: recordTrace || recordDetailedTrace ? [] : undefined,
    stepLatenciesMs: measureStepLatencies ? [] : undefined,
  });

  if (!isFiniteVector(x0, d)) {
    return emptyMeta("invalid", !x0 || x0.length !== d ? "state_dim_mismatch" : "nan_state");
  }
  if (!isInDomainStrictSpec(spec, x0)) {
    return emptyMeta("exit", "initial_out_of_domain");
  }

  let x = useF32 ? Float32Array.from(x0, f32) : Float64Array.from(x0);
  let active = 0;
  let remaining = maxSteps;
  let J = 0;
  let steps = 0;
  let queries = 0;
  let criticCalls = 0;
  let initialChanged = false;
  let switches = 0;
  let confirmationsTriggered = 0;
  let confirmationsAccepted = 0;
  let confirmationsRejected = 0;
  let periodsIntegrated = 0;
  let dynamicsEvaluations = 0;
  let controlTotalVariation = 0;
  let prevU = null;
  const policySequence = [];
  const trace = recordTrace || recordDetailedTrace ? [] : undefined;
  const stepLatenciesMs = measureStepLatencies ? [] : undefined;

  const measurePostArrivalStay = (xArr, actorIdx) => {
    if (staySteps <= 0) {
      return { stayStrict: null, stayTolerated: null, stayCost: 0, stayPeriods: 0, failureReason: null };
    }
    let xs = useF32 ? Float32Array.from(xArr, f32) : Float64Array.from(xArr);
    let stayStrict = true;
    let stayTolerated = true;
    let stayCost = 0;
    let stayPeriods = 0;
    let failureReason = null;
    for (let s = 0; s < staySteps; s++) {
      const u = evalActor(archive, actorIdx, xs, precision);
      const stepRes = integrateControlPeriodStrict(spec, xs, u, substeps, precision);
      stayPeriods++;
      if (stepRes.status !== "ok") {
        stayStrict = false;
        stayTolerated = false;
        stayCost = null;
        failureReason = stepRes.status === "exit" ? "stay_domain_exit" : "stay_numerical_invalid";
        break;
      }
      stayCost = useF32 ? f32(stayCost + stepRes.stageCost) : stayCost + stepRes.stageCost;
      xs = stepRes.next;
      if (!isInTargetStrictSpec(spec, xs, 1.0)) {
        stayStrict = false;
        if (!failureReason) failureReason = "stay_left_strict_target";
      }
      if (!isInTargetStrictSpec(spec, xs, stayTolFactor)) {
        stayTolerated = false;
        failureReason = "stay_left_tolerated_target";
      }
    }
    return { stayStrict, stayTolerated, stayCost, stayPeriods, failureReason };
  };

  const buildArrival = (xArr, arrivalJ, arrivalSteps, actorIdx) => {
    const stay = measurePostArrivalStay(xArr, actorIdx);
    const totalPeriods = periodsIntegrated + stay.stayPeriods;
    const totalDynEvals = dynamicsEvaluations + stay.stayPeriods * rhsPerPeriod;
    const requireStay = permanenceMode === "arrival_with_stay" && staySteps > 0;
    const stayPassed =
      !requireStay || (stayLevel === "tolerated" ? stay.stayTolerated === true : stay.stayStrict === true);
    const addedStay =
      requireStay && stayCostInclusion === "include_in_objective" && Number.isFinite(stay.stayCost)
        ? stay.stayCost
        : 0;
    const finalCost = useF32 ? f32(arrivalJ + f32(addedStay)) : arrivalJ + addedStay;

    if (!stayPassed) {
      const reason = stay.failureReason || "stay_requirement_failed";
      return {
        mode,
        approximate: isPureCritic,
        status: "arrived_no_stay",
        reason,
        outcomeClass: classifyOutcome({
          status: "arrived_no_stay",
          stayStrict: stay.stayStrict,
          stayTolerated: stay.stayTolerated,
          reason,
        }),
        precisionMode: describeExecutionPrecision(precision, false),
        permanenceMode,
        stayCostInclusion,
        asymptoticInvarianceCertified: false,
        cost: null,
        arrivalCost: arrivalJ,
        stayCost: stay.stayCost,
        harmonicCost: 1,
        steps: arrivalSteps,
        queries,
        criticCalls,
        initialChanged,
        switches,
        confirmationsTriggered,
        confirmationsAccepted,
        confirmationsRejected,
        periodsIntegrated: totalPeriods,
        periodsSavedByReuse: 0,
        continuationsReused: 0,
        earlyPrunes: 0,
        dynamicsEvaluations: totalDynEvals,
        controlTotalVariation,
        stayStrict: stay.stayStrict,
        stayTolerated: stay.stayTolerated,
        policySequence,
        trace,
        stepLatenciesMs,
      };
    }

    return {
      mode,
      approximate: isPureCritic,
      status: "arrived",
      reason: null,
      outcomeClass: classifyOutcome({
        status: "arrived",
        stayStrict: stay.stayStrict,
        stayTolerated: stay.stayTolerated,
        reason: null,
      }),
      precisionMode: describeExecutionPrecision(precision, false),
      permanenceMode,
      stayCostInclusion,
      asymptoticInvarianceCertified: false,
      cost: finalCost,
      arrivalCost: arrivalJ,
      stayCost: stay.stayCost,
      harmonicCost: finalCost / (1 + finalCost),
      steps: arrivalSteps,
      queries,
      criticCalls,
      initialChanged,
      switches,
      confirmationsTriggered,
      confirmationsAccepted,
      confirmationsRejected,
      periodsIntegrated: totalPeriods,
      periodsSavedByReuse: 0,
      continuationsReused: 0,
      earlyPrunes: 0,
      dynamicsEvaluations: totalDynEvals,
      controlTotalVariation,
      stayStrict: stay.stayStrict,
      stayTolerated: stay.stayTolerated,
      policySequence,
      trace,
      stepLatenciesMs,
    };
  };

  if (isInTargetStrictSpec(spec, x, 1.0)) {
    return buildArrival(x, 0, 0, 0);
  }

  for (let step = 0; step < maxSteps; step++) {
    const tStep0 = measureStepLatencies ? performance.now() : 0;
    const r =
      archive.regionCount > 0
        ? assignRegionForSpec(spec, x, archive.centers, archive.regionCount)
        : -1;
    const activeBefore = active;
    let chosen = active;
    let stepQueries = 0;
    let stepGap = null;
    let stepConfirmed = !isPureCritic;
    let evaluatedCandidates = null;
    let continuationCosts = null;
    let continuationStatuses = null;
    let criticValues = null;

    if (archive.actorCount > 1 && r >= 0) {
      const pool = isFullPool ? allActors : [...new Set([0, archive.leader[r], active])].sort((a, b) => a - b);
      const vPred = evalCriticValuesForSpec(spec, archive.basis, wPacked, pool, x);
      criticCalls += pool.length;
      if (recordDetailedTrace) {
        evaluatedCandidates = pool.map((a) => archive.actorIds[a]);
        criticValues = Object.fromEntries(pool.map((a, idx) => [archive.actorIds[a], vPred[idx]]));
      }

      let lowV = Infinity;
      for (let i = 0; i < pool.length; i++) {
        if (Number.isFinite(vPred[i]) && vPred[i] < lowV) lowV = vPred[i];
      }
      let challenger = active;
      if (Number.isFinite(lowV)) {
        const nearBest = [];
        for (let i = 0; i < pool.length; i++) {
          if (Number.isFinite(vPred[i]) && vPred[i] <= lowV + criticTieTol) {
            nearBest.push(pool[i]);
          }
        }
        challenger = nearBest.includes(active) ? active : nearBest[0];
      }

      if (isPureCritic) {
        chosen = challenger;
        stepConfirmed = false;
      } else if (challenger !== active) {
        confirmationsTriggered++;
        const xCopy = useF32 ? Float32Array.from(x, f32) : Float64Array.from(x);
        const statusMap = {};
        const dec = decideContinuation(
          [active, challenger],
          active,
          (actorIdx) => {
            queries++;
            stepQueries++;
            const sim = evaluateTrajectoryStrict(
              spec,
              xCopy,
              (st) => evalActor(archive, actorIdx, st, precision),
              {
                remainingSteps: remaining,
                substeps,
                staySteps: selectionStaySteps,
                stayTolFactor,
                precision,
                permanenceMode,
                stayLevel,
                stayCostInclusion,
              }
            );
            periodsIntegrated += sim.periodsIntegrated;
            dynamicsEvaluations += sim.dynamicsEvaluations;
            statusMap[archive.actorIds[actorIdx]] = sim.status;
            return sim.status === "arrived" && sim.feasible && Number.isFinite(sim.cost)
              ? sim.cost
              : Infinity;
          },
          tieTol
        );
        stepGap = dec.gap;
        if (recordDetailedTrace) {
          continuationCosts = Object.fromEntries(
            dec.sortedOptions.map((a, idx) => [
              archive.actorIds[a],
              Number.isFinite(dec.candidateCosts[idx]) ? dec.candidateCosts[idx] : null,
            ])
          );
          continuationStatuses = statusMap;
        }
        if (dec.chosen === null) {
          chosen = active;
          confirmationsRejected++;
        } else {
          chosen = dec.chosen;
          if (chosen === active) confirmationsRejected++;
          else confirmationsAccepted++;
        }
      } else {
        chosen = active;
      }
    }

    if (measureStepLatencies) stepLatenciesMs.push(performance.now() - tStep0);

    const u = evalActor(archive, chosen, x, precision);
    if (!isFiniteVector(u, m)) {
      return {
        ...emptyMeta("invalid", "nan_action"),
        steps,
        queries,
        criticCalls,
        initialChanged,
        switches,
        confirmationsTriggered,
        confirmationsAccepted,
        confirmationsRejected,
        periodsIntegrated,
        dynamicsEvaluations,
        controlTotalVariation,
        policySequence,
        trace,
        stepLatenciesMs,
      };
    }

    if (step === 0 && chosen !== 0) initialChanged = true;
    if (step > 0 && chosen !== active) switches++;
    active = chosen;
    remaining--;
    policySequence.push(archive.actorIds[chosen]);

    if (prevU !== null) {
      let stepTV = 0;
      for (let c = 0; c < u.length; c++) stepTV += Math.abs(u[c] - prevU[c]);
      controlTotalVariation += stepTV;
    }
    prevU = Float64Array.from(u);

    const stepRes = integrateControlPeriodStrict(spec, x, u, substeps, precision);
    periodsIntegrated++;
    dynamicsEvaluations += rhsPerPeriod;

    if (stepRes.status === "invalid" || stepRes.status === "exit") {
      return {
        ...emptyMeta(stepRes.status, stepRes.reason),
        steps: steps + (stepRes.status === "exit" ? 1 : 0),
        queries,
        criticCalls,
        initialChanged,
        switches,
        confirmationsTriggered,
        confirmationsAccepted,
        confirmationsRejected,
        periodsIntegrated,
        dynamicsEvaluations,
        controlTotalVariation,
        policySequence,
        trace,
        stepLatenciesMs,
      };
    }

    J = useF32 ? f32(J + stepRes.stageCost) : J + stepRes.stageCost;

    if (recordTrace || recordDetailedTrace) {
      const entry = {
        step,
        region: r,
        actor: archive.actorIds[chosen],
        queries: stepQueries,
        gap: stepGap,
        remainingAfter: remaining,
        x: Array.from(x),
        u: Array.from(u),
        g: stepRes.stageCost,
        next: Array.from(stepRes.next),
      };
      if (recordDetailedTrace) {
        entry.activeBefore = archive.actorIds[activeBefore];
        entry.activeAfter = archive.actorIds[chosen];
        entry.evaluatedCandidates = evaluatedCandidates;
        entry.continuationCosts = continuationCosts;
        entry.continuationStatuses = continuationStatuses;
        entry.criticValues = criticValues;
        entry.decisionMargin = stepGap;
        entry.confirmed = stepConfirmed;
        entry.remainingBefore = remaining + 1;
        entry.arrivedAfterStep = isInTargetStrictSpec(spec, stepRes.next, 1.0);
        entry.violatedConstraints = !isInDomainStrictSpec(spec, stepRes.next) ? ["domain_bounds"] : [];
      }
      trace.push(entry);
    }

    x = stepRes.next;
    steps++;
    if (isInTargetStrictSpec(spec, x, 1.0)) {
      return buildArrival(x, J, steps, active);
    }
  }

  return {
    ...emptyMeta("timeout", "horizon_exhausted"),
    steps,
    queries,
    criticCalls,
    initialChanged,
    switches,
    confirmationsTriggered,
    confirmationsAccepted,
    confirmationsRejected,
    periodsIntegrated,
    dynamicsEvaluations,
    controlTotalVariation,
    policySequence,
    trace,
    stepLatenciesMs,
  };
}

/**
 * Avalia os 4 modos de crítico/triagem em lote contra a linha de base exata (champ, fixed, memory, switch)
 * usando cronômetro estritamente uniforme (apenas o laço de simulação de episódios).
 */
export function evaluateCriticModes(archive, wPacked, testStates, count, exactEval, opts = {}) {
  const modes = opts.modes || CRITIC_MODES;
  const substeps = opts.substeps ?? 4;
  const staySteps = opts.staySteps ?? 6;
  const precision = opts.precision ?? "f64";
  const permanenceMode = opts.permanenceMode ?? "arrival_only";
  const stayLevel = opts.stayLevel ?? "strict";
  const stayCostInclusion = opts.stayCostInclusion ?? "admissibility_only";
  const reportTol = opts.reportTol ?? 1e-6;
  const inequalityTol = opts.inequalityTol ?? (precision === "f32" ? 1e-4 : 1e-11);
  const measureStepLatencies = !!opts.measureStepLatencies;
  const d = archive.spec.d;

  const champEps = exactEval.perModeEpisodes.champ;
  const fixedEps = exactEval.perModeEpisodes.fixed;
  const perModeEpisodes = Object.fromEntries(modes.map((m) => [m, new Array(count)]));
  const modeMs = Object.fromEntries(modes.map((m) => [m, 0]));

  // Cronômetro uniforme: mede estritamente o laço de simulação de episódios (sem contabilização)
  for (const mode of modes) {
    const eps = perModeEpisodes[mode];
    const t0 = performance.now();
    for (let i = 0; i < count; i++) {
      const x0 = testStates.subarray(i * d, (i + 1) * d);
      eps[i] = simulateCriticEpisode(archive, wPacked, x0, mode, {
        substeps,
        staySteps,
        precision,
        permanenceMode,
        stayLevel,
        stayCostInclusion,
        tieTol: opts.tieTol,
        measureStepLatencies,
        recordTrace: false,
      });
    }
    modeMs[mode] = performance.now() - t0;
  }

  const summary = {};
  const screenViolations = { memory_screen: 0, switch_screen: 0 };

  for (const mode of modes) {
    const eps = perModeEpisodes[mode];
    const isApprox = mode === "memory_critic" || mode === "switch_critic";
    summary[mode] = {
      ...summarizeModeEpisodes(mode, eps, {
        elapsedMs: modeMs[mode],
        precision,
        isGpuNative: false,
        champEpisodes: champEps,
        fixedEpisodes: fixedEps,
        reportTol,
        inequalityTol,
      }),
      approximate: isApprox,
    };

    if (mode in screenViolations && champEps) {
      for (let i = 0; i < count; i++) {
        const c = champEps[i];
        const e = eps[i];
        if (c.status === "arrived") {
          if (e.status !== "arrived" || e.cost > c.cost + inequalityTol) {
            screenViolations[mode]++;
          }
        }
      }
    }
  }

  return { summary, screenViolations, perModeEpisodes };
}
