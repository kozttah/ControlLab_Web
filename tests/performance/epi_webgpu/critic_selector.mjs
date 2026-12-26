/**
 * Seletor por críticos FP32 e triagem + confirmação (N3 / WP-EPI-20).
 *
 * Implementa a Seção 5 ("Aceleração gradual") e a Seção 8 (N3) do roteiro neon_epi_mono:
 *  - recalcula críticos FP32 sincronizados `w[A, B]` para os atores efetivamente arquivados;
 *  - compara críticos puros (`memory_critic`, `switch_critic`, marcados `approximate: true`),
 *    triagem por crítico + confirmação por simulação (`memory_screen`, `switch_screen`)
 *    e oráculo exato (`memory`, `switch`);
 *  - mede inversões de ranking, arrependimento, saturação, consultas, latência e regressões;
 *  - NUNCA alega garantia pontual para os modos de crítico puro.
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
} from "./strict_rollout.mjs";
import {
  isUserAstSpec,
  normalizeState,
  normalizeStateF32,
} from "./user_problem_contract.mjs";
import { decideContinuation } from "./closed_loop_selector.mjs";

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

  return { wPacked, fitDiagnostics };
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

    // Inversões par-a-par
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

    // Top-1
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
 * Executa uma trajetória usando crítico puro (`*_critic`, aproximado) ou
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
  const tieTol = opts.tieTol ?? (precision === "f32" ? 1e-6 : 1e-13);
  const criticTieTol = opts.criticTieTol ?? 1e-6;
  const useF32 = precision === "f32";
  const isPureCritic = mode === "memory_critic" || mode === "switch_critic";
  const isFullPool = mode === "switch_critic" || mode === "switch_screen";
  const allActors = Array.from({ length: archive.actorCount }, (_, i) => i);

  if (!isFiniteVector(x0, d)) {
    return {
      mode,
      approximate: isPureCritic,
      status: "invalid",
      reason: !x0 || x0.length !== d ? "state_dim_mismatch" : "nan_state",
      cost: null,
      harmonicCost: 1,
      steps: 0,
      queries: 0,
      criticCalls: 0,
      switches: 0,
      confirmationsTriggered: 0,
      confirmationsRejected: 0,
      stayStrict: false,
      stayTolerated: false,
    };
  }
  if (!isInDomainStrictSpec(spec, x0)) {
    return {
      mode,
      approximate: isPureCritic,
      status: "exit",
      reason: "initial_out_of_domain",
      cost: null,
      harmonicCost: 1,
      steps: 0,
      queries: 0,
      criticCalls: 0,
      switches: 0,
      confirmationsTriggered: 0,
      confirmationsRejected: 0,
      stayStrict: false,
      stayTolerated: false,
    };
  }

  let x = useF32 ? Float32Array.from(x0, f32) : Float64Array.from(x0);
  let active = 0;
  let remaining = maxSteps;
  let J = 0;
  let steps = 0;
  let queries = 0;
  let criticCalls = 0;
  let switches = 0;
  let confirmationsTriggered = 0;
  let confirmationsRejected = 0;

  const measurePostArrivalStay = (xArr, actorIdx) => {
    if (staySteps <= 0) return { stayStrict: null, stayTolerated: null };
    let xs = useF32 ? Float32Array.from(xArr, f32) : Float64Array.from(xArr);
    let stayStrict = true;
    let stayTolerated = true;
    for (let s = 0; s < staySteps; s++) {
      const u = evalActor(archive, actorIdx, xs, precision);
      const stepRes = integrateControlPeriodStrict(spec, xs, u, substeps, precision);
      if (stepRes.status !== "ok") {
        stayStrict = false;
        stayTolerated = false;
        break;
      }
      xs = stepRes.next;
      if (!isInTargetStrictSpec(spec, xs, 1.0)) stayStrict = false;
      if (!isInTargetStrictSpec(spec, xs, stayTolFactor)) stayTolerated = false;
    }
    return { stayStrict, stayTolerated };
  };

  if (isInTargetStrictSpec(spec, x, 1.0)) {
    const stay = measurePostArrivalStay(x, 0);
    return {
      mode,
      approximate: isPureCritic,
      status: "arrived",
      reason: null,
      cost: 0,
      harmonicCost: 0,
      steps: 0,
      queries: 0,
      criticCalls: 0,
      switches: 0,
      confirmationsTriggered: 0,
      confirmationsRejected: 0,
      stayStrict: stay.stayStrict,
      stayTolerated: stay.stayTolerated,
    };
  }

  for (let step = 0; step < maxSteps; step++) {
    const r =
      archive.regionCount > 0
        ? assignRegionForSpec(spec, x, archive.centers, archive.regionCount)
        : -1;
    let chosen = active;

    if (archive.actorCount > 1 && r >= 0) {
      const pool = isFullPool ? allActors : [...new Set([0, archive.leader[r], active])].sort((a, b) => a - b);
      const vPred = evalCriticValuesForSpec(spec, archive.basis, wPacked, pool, x);
      criticCalls += pool.length;

      // Melhor candidato segundo o crítico FP32 (empate favorece active, depois menor índice)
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
      } else {
        // Triagem por crítico FP32 + confirmação por simulação apenas quando challenger !== active
        if (challenger !== active) {
          confirmationsTriggered++;
          const xCopy = useF32 ? Float32Array.from(x, f32) : Float64Array.from(x);
          const dec = decideContinuation(
            [active, challenger],
            active,
            (actorIdx) => {
              queries++;
              const sim = evaluateTrajectoryStrict(
                spec,
                xCopy,
                (st) => evalActor(archive, actorIdx, st, precision),
                { remainingSteps: remaining, substeps, staySteps: 0, precision }
              );
              return sim.status === "arrived" && Number.isFinite(sim.cost) ? sim.cost : Infinity;
            },
            tieTol
          );
          if (dec.chosen === null) {
            // Nenhuma das duas continuações chega no horizonte restante -> manter ativo
            chosen = active;
            confirmationsRejected++;
          } else {
            chosen = dec.chosen;
            if (chosen === active) confirmationsRejected++;
          }
        } else {
          chosen = active;
        }
      }
    }

    const u = evalActor(archive, chosen, x, precision);
    if (!isFiniteVector(u, m)) {
      return {
        mode,
        approximate: isPureCritic,
        status: "invalid",
        reason: "nan_action",
        cost: null,
        harmonicCost: 1,
        steps,
        queries,
        criticCalls,
        switches,
        confirmationsTriggered,
        confirmationsRejected,
        stayStrict: false,
        stayTolerated: false,
      };
    }

    if (step > 0 && chosen !== active) switches++;
    active = chosen;
    remaining--;

    const stepRes = integrateControlPeriodStrict(spec, x, u, substeps, precision);
    if (stepRes.status === "invalid" || stepRes.status === "exit") {
      return {
        mode,
        approximate: isPureCritic,
        status: stepRes.status,
        reason: stepRes.reason,
        cost: null,
        harmonicCost: 1,
        steps: steps + (stepRes.status === "exit" ? 1 : 0),
        queries,
        criticCalls,
        switches,
        confirmationsTriggered,
        confirmationsRejected,
        stayStrict: false,
        stayTolerated: false,
      };
    }

    J = useF32 ? f32(J + stepRes.stageCost) : J + stepRes.stageCost;
    x = stepRes.next;
    steps++;
    if (isInTargetStrictSpec(spec, x, 1.0)) {
      const stay = measurePostArrivalStay(x, active);
      return {
        mode,
        approximate: isPureCritic,
        status: "arrived",
        reason: null,
        cost: J,
        harmonicCost: J / (1 + J),
        steps,
        queries,
        criticCalls,
        switches,
        confirmationsTriggered,
        confirmationsRejected,
        stayStrict: stay.stayStrict,
        stayTolerated: stay.stayTolerated,
      };
    }
  }

  return {
    mode,
    approximate: isPureCritic,
    status: "timeout",
    reason: "horizon_exhausted",
    cost: null,
    harmonicCost: 1,
    steps,
    queries,
    criticCalls,
    switches,
    confirmationsTriggered,
    confirmationsRejected,
    stayStrict: false,
    stayTolerated: false,
  };
}

/**
 * Avalia os 4 modos de crítico/triagem em lote contra a linha de base exata (champ, fixed, memory, switch).
 */
export function evaluateCriticModes(archive, wPacked, testStates, count, exactEval, opts = {}) {
  const substeps = opts.substeps ?? 4;
  const staySteps = opts.staySteps ?? 6;
  const precision = opts.precision ?? "f64";
  const reportTol = opts.reportTol ?? 1e-6;
  const inequalityTol = opts.inequalityTol ?? (precision === "f32" ? 1e-4 : 1e-11);
  const d = archive.spec.d;

  const champEps = exactEval.perModeEpisodes.champ;
  const fixedEps = exactEval.perModeEpisodes.fixed;
  const summary = {};
  const screenViolations = { memory_screen: 0, switch_screen: 0 };

  for (const mode of CRITIC_MODES) {
    const t0 = performance.now();
    let arrivals = 0;
    let exits = 0;
    let timeouts = 0;
    let invalids = 0;
    let stayStrictCount = 0;
    let stayToleratedCount = 0;
    let sumJ = 0;
    let sumH = 0;
    let sumQueries = 0;
    let sumCriticCalls = 0;
    let sumSwitches = 0;
    let sumConfTrig = 0;
    let sumConfRej = 0;
    const vsChamp = [0, 0, 0];
    const vsFixed = [0, 0, 0];
    let lostArrivalsVsChamp = 0;
    let maxWorseVsChamp = 0;

    for (let i = 0; i < count; i++) {
      const x0 = testStates.subarray(i * d, (i + 1) * d);
      const e = simulateCriticEpisode(archive, wPacked, x0, mode, {
        substeps,
        staySteps,
        precision,
      });
      sumH += e.harmonicCost;
      sumQueries += e.queries;
      sumCriticCalls += e.criticCalls;
      sumSwitches += e.switches;
      sumConfTrig += e.confirmationsTriggered;
      sumConfRej += e.confirmationsRejected;
      if (e.status === "arrived") {
        arrivals++;
        sumJ += e.cost;
        if (e.stayStrict) stayStrictCount++;
        if (e.stayTolerated) stayToleratedCount++;
      } else if (e.status === "exit") exits++;
      else if (e.status === "timeout") timeouts++;
      else invalids++;

      const c = champEps[i];
      if (c.status === "arrived" && e.status !== "arrived") {
        lostArrivalsVsChamp++;
        vsChamp[2]++;
        if (mode in screenViolations) screenViolations[mode]++;
      } else if (c.status !== "arrived" && e.status === "arrived") {
        vsChamp[0]++;
      } else if (c.status === "arrived" && e.status === "arrived") {
        const dj = e.cost - c.cost;
        if (dj < -reportTol) vsChamp[0]++;
        else if (dj > reportTol) vsChamp[2]++;
        else vsChamp[1]++;
        if (dj > maxWorseVsChamp) maxWorseVsChamp = dj;
        if (mode in screenViolations && e.cost > c.cost + inequalityTol) {
          screenViolations[mode]++;
        }
      } else {
        vsChamp[1]++;
      }

      const f = fixedEps[i];
      if (f.status === "arrived" && e.status === "arrived") {
        const dj = e.cost - f.cost;
        if (dj < -reportTol) vsFixed[0]++;
        else if (dj > reportTol) vsFixed[2]++;
        else vsFixed[1]++;
      } else if (f.status === "arrived" && e.status !== "arrived") {
        vsFixed[2]++;
      } else if (f.status !== "arrived" && e.status === "arrived") {
        vsFixed[0]++;
      } else {
        vsFixed[1]++;
      }
    }

    const elapsedMs = performance.now() - t0;
    summary[mode] = {
      mode,
      approximate: mode === "memory_critic" || mode === "switch_critic",
      count,
      arrivals,
      exits,
      timeouts,
      invalids,
      stayStrictCount,
      stayToleratedCount,
      meanPhysicalCost: arrivals > 0 ? sumJ / arrivals : null,
      meanHarmonicAll: sumH / count,
      meanQueries: sumQueries / count,
      meanCriticCalls: sumCriticCalls / count,
      meanSwitches: sumSwitches / count,
      confirmationsTriggered: sumConfTrig,
      confirmationsRejected: sumConfRej,
      elapsedMs,
      vsChamp: {
        better: vsChamp[0],
        equal: vsChamp[1],
        worse: vsChamp[2],
        lostArrivals: lostArrivalsVsChamp,
        maxWorseDeltaJ: maxWorseVsChamp,
      },
      vsFixed: {
        better: vsFixed[0],
        equal: vsFixed[1],
        worse: vsFixed[2],
      },
    };
  }

  return { summary, screenViolations };
}
