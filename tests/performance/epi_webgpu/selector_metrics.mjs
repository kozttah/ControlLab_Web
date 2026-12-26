/**
 * Métricas corrigidas, comparação pareada rigorosa e benchmark aquecido para os seletores EPI
 * (WP-EPI-25 · Seção 2.6).
 *
 * Princípios aplicados:
 *  - cronômetros uniformes (apenas o laço de simulação de episódios, excluindo contabilização);
 *  - razões de velocidade calculadas ANTES de qualquer arredondamento;
 *  - separação explícita entre treino, construção do arquivo, ajuste dos críticos, avaliação inicial e execução;
 *  - distinção explícita de precisão: `fp32_native_gpu`, `fp64_reference`, `fp32_partial_emulation`;
 *  - falhas de naturezas distintas (`exit`, `timeout`, `invalid`, `infeasible_continuation`, `arrived_no_stay`)
 *    NUNCA classificadas como empate entre si;
 *  - separação entre alteração inicial (`step === 0`, escolha !== C) e trocas posteriores (`step > 0`);
 *  - ganhos informados exclusivamente sobre conjuntos comparáveis com denominadores explícitos;
 *  - aquecimento (warmup) e repetições nos benchmarks de desempenho.
 */

export const PRECISION_LABELS = Object.freeze({
  f64: "fp64_reference",
  f32: "fp32_partial_emulation",
  gpu_f32: "fp32_native_gpu",
});

export function describeExecutionPrecision(precision, isGpuNative = false) {
  if (isGpuNative) return PRECISION_LABELS.gpu_f32;
  if (precision === "f32") return PRECISION_LABELS.f32;
  return PRECISION_LABELS.f64;
}

export function quantile(sortedArr, p) {
  if (!sortedArr || sortedArr.length === 0) return null;
  if (sortedArr.length === 1) return sortedArr[0];
  const idx = Math.min(sortedArr.length - 1, Math.max(0, Math.floor(p * (sortedArr.length - 1))));
  return sortedArr[idx];
}

export function median(values) {
  if (!values || values.length === 0) return null;
  const s = values.slice().sort((a, b) => a - b);
  const mid = Math.floor(s.length / 2);
  return s.length % 2 === 1 ? s[mid] : 0.5 * (s[mid - 1] + s[mid]);
}

export function iqr(values) {
  if (!values || values.length === 0) return null;
  const s = values.slice().sort((a, b) => a - b);
  const q1 = quantile(s, 0.25);
  const q3 = quantile(s, 0.75);
  return q3 !== null && q1 !== null ? q3 - q1 : null;
}

/**
 * Comparação pareada rigorosa de `episodes` contra `refEpisodes`.
 * Jamais classifica duas falhas de natureza diferente (ou duas falhas quaisquer) como empate
 * com chegadas: separa `equalArrived`, `bothFailedSameType` e `bothFailedDifferentType`.
 */
export function compareEpisodesPairwise(episodes, refEpisodes, { reportTol = 1e-6, inequalityTol = 1e-11 } = {}) {
  const n = Math.min(episodes.length, refEpisodes.length);
  let betterArrived = 0;
  let equalArrived = 0;
  let worseArrived = 0;
  let rescuedFailures = 0;
  let lostArrivals = 0;
  let bothFailedSameType = 0;
  let bothFailedDifferentType = 0;
  let nonRegressionViolations = 0;

  let comparableArrivedCount = 0;
  let sumCandComparableJ = 0;
  let sumRefComparableJ = 0;
  let sumDeltaJ = 0;
  let maxWorseDeltaJ = 0;
  let worstOriginIdx = -1;
  const deltas = [];

  for (let i = 0; i < n; i++) {
    const e = episodes[i];
    const r = refEpisodes[i];
    const eArr = e.status === "arrived" && Number.isFinite(e.cost);
    const rArr = r.status === "arrived" && Number.isFinite(r.cost);

    if (rArr && !eArr) {
      lostArrivals++;
      nonRegressionViolations++;
    } else if (!rArr && eArr) {
      rescuedFailures++;
    } else if (rArr && eArr) {
      comparableArrivedCount++;
      sumCandComparableJ += e.cost;
      sumRefComparableJ += r.cost;
      const dj = e.cost - r.cost;
      sumDeltaJ += dj;
      deltas.push(dj);
      if (dj < -reportTol) betterArrived++;
      else if (dj > reportTol) worseArrived++;
      else equalArrived++;
      if (dj > inequalityTol) nonRegressionViolations++;
      if (dj > maxWorseDeltaJ) {
        maxWorseDeltaJ = dj;
        worstOriginIdx = i;
      }
    } else {
      // Nenhum chegou: distinguir falhas do mesmo tipo vs tipos distintos (nunca contar como empate cego)
      const eType = e.outcomeClass || e.status;
      const rType = r.outcomeClass || r.status;
      if (eType === rType) bothFailedSameType++;
      else bothFailedDifferentType++;
    }
  }

  deltas.sort((a, b) => a - b);
  const meanCandComparableJ = comparableArrivedCount > 0 ? sumCandComparableJ / comparableArrivedCount : null;
  const meanRefComparableJ = comparableArrivedCount > 0 ? sumRefComparableJ / comparableArrivedCount : null;
  const meanDeltaJOnComparable = comparableArrivedCount > 0 ? sumDeltaJ / comparableArrivedCount : null;
  const relativeGainOnComparable =
    comparableArrivedCount > 0 && sumRefComparableJ > 0
      ? (sumRefComparableJ - sumCandComparableJ) / sumRefComparableJ
      : null;

  return {
    totalPairs: n,
    comparableArrivedCount,
    betterArrived,
    equalArrived,
    worseArrived,
    rescuedFailures,
    lostArrivals,
    bothFailedSameType,
    bothFailedDifferentType,
    // Compatibilidade explícita sem fundir falhas diferentes:
    better: betterArrived + rescuedFailures,
    equal: equalArrived,
    worse: worseArrived + lostArrivals,
    nonRegressionViolations,
    noRegressionSatisfied: nonRegressionViolations === 0,
    meanCandComparableJ,
    meanRefComparableJ,
    meanDeltaJOnComparable,
    relativeGainOnComparable,
    maxWorseDeltaJ,
    p95DeltaJ: quantile(deltas, 0.95),
    worstOriginIdx,
  };
}

/**
 * Resume o conjunto de episódios de um modo com separação de falhas, latências,
 * mudanças iniciais vs trocas posteriores, esforço de integração e variação total do controle.
 */
export function summarizeModeEpisodes(mode, episodes, {
  elapsedMs = null,
  precision = "f64",
  isGpuNative = false,
  estimatedMemoryBytes = null,
  champEpisodes = null,
  fixedEpisodes = null,
  reportTol = 1e-6,
  inequalityTol = 1e-11,
} = {}) {
  const count = episodes.length;
  let arrivals = 0;
  let arrivedStayStrict = 0;
  let arrivedStayToleratedOnly = 0;
  let arrivedStayUnchecked = 0;
  let arrivedNoStay = 0;
  let stayStrictCount = 0;
  let stayToleratedCount = 0;
  let exits = 0;
  let timeouts = 0;
  let invalids = 0;
  let infeasibleContinuations = 0;

  let sumJ = 0;
  let sumH = 0;
  let sumSteps = 0;
  let sumQueries = 0;
  let sumCriticCalls = 0;
  let sumConfirmationsTriggered = 0;
  let sumConfirmationsAccepted = 0;
  let sumConfirmationsRejected = 0;
  let initialChangesCount = 0;
  let subsequentSwitchesCount = 0;
  let sumPeriodsIntegrated = 0;
  let sumPeriodsSavedByReuse = 0;
  let sumContinuationsReused = 0;
  let sumEarlyPrunes = 0;
  let sumDynamicsEvaluations = 0;
  let sumControlTV = 0;
  let controlTVCount = 0;
  const stepLatencies = [];
  const specialistsUsed = new Set();

  for (let i = 0; i < count; i++) {
    const e = episodes[i];
    sumH += Number.isFinite(e.harmonicCost) ? e.harmonicCost : 1;
    sumSteps += e.steps ?? 0;
    sumQueries += e.queries ?? 0;
    sumCriticCalls += e.criticCalls ?? 0;
    sumConfirmationsTriggered += e.confirmationsTriggered ?? 0;
    sumConfirmationsAccepted += e.confirmationsAccepted ?? 0;
    sumConfirmationsRejected += e.confirmationsRejected ?? 0;
    if (e.initialChanged) initialChangesCount++;
    subsequentSwitchesCount += e.switches ?? 0;
    sumPeriodsIntegrated += e.periodsIntegrated ?? 0;
    sumPeriodsSavedByReuse += e.periodsSavedByReuse ?? 0;
    sumContinuationsReused += e.continuationsReused ?? 0;
    sumEarlyPrunes += e.earlyPrunes ?? 0;
    sumDynamicsEvaluations += e.dynamicsEvaluations ?? 0;

    if (Number.isFinite(e.controlTotalVariation)) {
      sumControlTV += e.controlTotalVariation;
      controlTVCount++;
    }
    if (Array.isArray(e.stepLatenciesMs)) {
      for (let k = 0; k < e.stepLatenciesMs.length; k++) {
        stepLatencies.push(e.stepLatenciesMs[k]);
      }
    }
    if (Array.isArray(e.policySequence)) {
      for (const id of e.policySequence) specialistsUsed.add(id);
    }

    const cls = e.outcomeClass || e.status;
    if (e.status === "arrived" && Number.isFinite(e.cost)) {
      arrivals++;
      sumJ += e.cost;
      if (e.stayStrict === true) {
        stayStrictCount++;
        arrivedStayStrict++;
      } else if (e.stayTolerated === true) {
        arrivedStayToleratedOnly++;
      } else if (e.stayStrict === null && e.stayTolerated === null) {
        arrivedStayUnchecked++;
      } else {
        arrivedNoStay++;
      }
      if (e.stayTolerated === true) stayToleratedCount++;
    } else if (cls === "arrived_no_stay" || e.status === "arrived_no_stay") {
      arrivedNoStay++;
    } else if (cls === "infeasible_continuation" || e.reason === "no_feasible_continuation") {
      infeasibleContinuations++;
    } else if (e.status === "exit" || e.status === "collision") {
      exits++;
    } else if (e.status === "timeout") {
      timeouts++;
    } else {
      invalids++;
    }
  }

  stepLatencies.sort((a, b) => a - b);

  const summary = {
    mode,
    precisionMode: describeExecutionPrecision(precision, isGpuNative),
    count,
    arrivals,
    arrivalRate: count > 0 ? arrivals / count : 0,
    outcomes: {
      arrivedStayStrict,
      arrivedStayToleratedOnly,
      arrivedStayUnchecked,
      arrivedNoStay,
      exit: exits,
      timeout: timeouts,
      invalid: invalids,
      infeasibleContinuation: infeasibleContinuations,
    },
    exits,
    timeouts,
    invalids,
    infeasibleContinuations,
    stayStrictCount,
    stayToleratedCount,
    constraintsSatisfiedCount: arrivals - 0, // sem saída de domínio entre chegadas
    domainViolationsCount: exits,
    // Médias condicionais sempre acompanhadas do denominador explícito:
    meanPhysicalCostOnArrived: arrivals > 0 ? sumJ / arrivals : null,
    meanPhysicalCostDenominator: arrivals,
    meanPhysicalCost: arrivals > 0 ? sumJ / arrivals : null,
    meanHarmonicAll: count > 0 ? sumH / count : 1,
    meanSteps: count > 0 ? sumSteps / count : 0,
    meanQueries: count > 0 ? sumQueries / count : 0,
    meanCriticCalls: count > 0 ? sumCriticCalls / count : 0,
    totalCriticQueries: sumCriticCalls,
    confirmationsTriggered: sumConfirmationsTriggered,
    confirmationsAccepted: sumConfirmationsAccepted,
    confirmationsRejected: sumConfirmationsRejected,
    initialChangesCount,
    subsequentSwitchesCount,
    meanInitialChangeRate: count > 0 ? initialChangesCount / count : 0,
    meanSwitches: count > 0 ? subsequentSwitchesCount / count : 0,
    switchingFrequency: sumSteps > 0 ? subsequentSwitchesCount / sumSteps : 0,
    periodsIntegrated: sumPeriodsIntegrated,
    periodsSavedByReuse: sumPeriodsSavedByReuse,
    continuationsReused: sumContinuationsReused,
    earlyPrunes: sumEarlyPrunes,
    dynamicsEvaluations: sumDynamicsEvaluations,
    activeSpecialistsCount: specialistsUsed.size,
    activeSpecialistsUsed: Array.from(specialistsUsed),
    meanControlTotalVariation: controlTVCount > 0 ? sumControlTV / controlTVCount : null,
    stepLatencyMs: {
      samples: stepLatencies.length,
      p50: quantile(stepLatencies, 0.5),
      p95: quantile(stepLatencies, 0.95),
      max: stepLatencies.length > 0 ? stepLatencies[stepLatencies.length - 1] : null,
    },
    estimatedMemoryBytes,
    elapsedMs,
    asymptoticInvarianceCertified: false,
  };

  if (champEpisodes) {
    summary.vsChamp = compareEpisodesPairwise(episodes, champEpisodes, { reportTol, inequalityTol });
  }
  if (fixedEpisodes) {
    summary.vsFixed = compareEpisodesPairwise(episodes, fixedEpisodes, { reportTol, inequalityTol });
  }
  return summary;
}

/**
 * Calcula razão de velocidade exata (antes de qualquer arredondamento).
 * Retorna null se o denominador for <= 0 ou não finito.
 */
export function computeRawSpeedup(baselineMs, candidateMs) {
  if (!Number.isFinite(baselineMs) || !Number.isFinite(candidateMs) || candidateMs <= 0) {
    return null;
  }
  return baselineMs / candidateMs;
}

/**
 * Executa benchmark de seletores com aquecimento (warmup) e repetições,
 * medindo exclusivamente o laço de execução em malha fechada (cronômetro uniforme).
 */
export function benchmarkSelectorModes({
  modes,
  runModeOnce,
  warmupRuns = 1,
  repetitions = 5,
  baselineMode = "switch",
}) {
  const results = {};
  for (const mode of modes) {
    for (let w = 0; w < warmupRuns; w++) {
      runModeOnce(mode);
    }
    const samplesMs = [];
    let lastEpisodes = null;
    for (let r = 0; r < repetitions; r++) {
      const t0 = performance.now();
      const eps = runModeOnce(mode);
      const dt = performance.now() - t0;
      samplesMs.push(dt);
      lastEpisodes = eps;
    }
    results[mode] = {
      mode,
      warmupRuns,
      repetitions,
      samplesMs,
      medianMs: median(samplesMs),
      iqrMs: iqr(samplesMs),
      minMs: Math.min(...samplesMs),
      maxMs: Math.max(...samplesMs),
      episodes: lastEpisodes,
    };
  }

  const baseMed = results[baselineMode]?.medianMs ?? null;
  const rawSpeedupsVsBaseline = {};
  for (const mode of modes) {
    rawSpeedupsVsBaseline[mode] =
      baseMed !== null ? computeRawSpeedup(baseMed, results[mode].medianMs) : null;
  }

  return {
    baselineMode,
    warmupRuns,
    repetitions,
    byMode: results,
    rawSpeedupsVsBaseline,
  };
}
