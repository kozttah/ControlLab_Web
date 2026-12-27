/**
 * Seletor em malha fechada com memória sobre arquivo congelado (N2 / WP-EPI-19 + WP-EPI-25).
 *
 * Modos suportados:
 *  - Históricos N2 (`SELECTOR_MODES`): champ, origin, region, duel, memory, fixed, switch;
 *  - WP-EPI-25: `switch_opt` (chaveamento completo exato otimizado com reutilização de
 *    continuações por trajetória, ordenação opcional por críticos sem eliminação e poda
 *    antecipada exata quando não-negatividade de custo de etapa é estabelecida).
 *
 * Garantias preservadas e extensões WP-EPI-25:
 *  - estado de memória e cache de continuação estritamente isolados por trajetória;
 *  - nunca reinicia o horizonte restante ao trocar de política;
 *  - invalidação rigorosa da continuação armazenada em qualquer divergência de estado,
 *    modelo, parâmetros, alvo, restrições, custo, integrador, horizonte ou pesos do especialista;
 *  - permanência opcional na região-alvo (`permanenceMode: "arrival_only" | "arrival_with_stay"`)
 *    participando diretamente da admissibilidade na decisão do seletor;
 *  - definição explícita de `stayCostInclusion: "admissibility_only" | "include_in_objective"`;
 *  - gancho arquitetural reservado `terminalControllerHook` (LQR terminal futuro);
 *  - cronômetro uniforme e métricas corrigidas (`selector_metrics.mjs`).
 */
import {
  assignRegionForSpec,
  getArchiveActorTheta,
} from "./mono_archive.mjs";
import {
  isFiniteVector,
  isInTargetStrictSpec,
  isInDomainStrictSpec,
  evalBasisFP32,
  evalPolicyForSpec,
  integrateControlPeriodStrict,
  evaluateTrajectoryStrict,
  canEstablishNonNegativeStageCost,
  classifyOutcome,
} from "./strict_rollout.mjs";
import { isUserAstSpec, normalizeStateF32 } from "./user_problem_contract.mjs";
import { summarizeModeEpisodes, describeExecutionPrecision } from "./selector_metrics.mjs";

const f32 = Math.fround;

export const SELECTOR_MODES = [
  "champ",
  "origin",
  "region",
  "duel",
  "memory",
  "fixed",
  "switch",
];

export const ALL_EXACT_SELECTOR_MODES = [...SELECTOR_MODES, "switch_opt"];

export const RECOMMENDED_WORKBENCH_SELECTORS = [
  "champ",
  "fixed",
  "memory",
  "switch_opt",
  "switch_screen",
];

function evalActor(archive, actorIdx, x, precision) {
  const theta = getArchiveActorTheta(archive, actorIdx);
  return evalPolicyForSpec(archive.spec, x, theta, archive.basis, precision);
}

function evalCriticsOrdering(archive, wPacked, pool, x) {
  const z = isUserAstSpec(archive.spec) ? normalizeStateF32(archive.spec, x) : x;
  const phi = evalBasisFP32(z, archive.basis);
  const B = archive.basis.B;
  const vals = new Float32Array(pool.length);
  for (let i = 0; i < pool.length; i++) {
    const a = pool[i];
    let s = 0;
    const off = a * B;
    for (let b = 0; b < B; b++) {
      s = f32(s + f32(phi[b] * wPacked[off + b]));
    }
    vals[i] = Number.isFinite(s) ? f32(Math.max(0, Math.min(1, s))) : Infinity;
  }
  return vals;
}

const _hashF64Buf = new ArrayBuffer(8);
const _hashF64View = new Float64Array(_hashF64Buf);
const _hashU32View = new Uint32Array(_hashF64Buf);

function mixU32(h, v) {
  return Math.imul(h ^ (v >>> 0), 0x01000193) >>> 0;
}

function mixF64(h, v) {
  _hashF64View[0] = Number.isFinite(v) ? v : 0;
  h = mixU32(h, _hashU32View[0]);
  return mixU32(h, _hashU32View[1]);
}

function mixStr(h, s) {
  if (typeof s !== "string") return h;
  for (let i = 0; i < s.length; i++) h = mixU32(h, s.charCodeAt(i));
  return h;
}

function fastSpecFingerprint(spec) {
  let h = 0x811c9dc5;
  h = mixU32(h, spec.d | 0);
  h = mixU32(h, spec.m | 0);
  h = mixF64(h, spec.dt);
  h = mixU32(h, spec.horizonSteps | 0);
  if (isUserAstSpec(spec)) {
    h = mixStr(h, spec.name);
    h = mixStr(h, spec.costExpr);
    if (spec.dynamics) for (let i = 0; i < spec.dynamics.length; i++) h = mixStr(h, spec.dynamics[i]);
    for (let k = 0; k < spec.d; k++) {
      h = mixF64(h, spec.stateLower[k]);
      h = mixF64(h, spec.stateUpper[k]);
      h = mixF64(h, spec.targetLower[k]);
      h = mixF64(h, spec.targetUpper[k]);
    }
    for (let c = 0; c < spec.m; c++) {
      h = mixF64(h, spec.actionLower[c]);
      h = mixF64(h, spec.actionUpper[c]);
    }
  } else {
    h = mixU32(h, (spec.chainMode ?? 0) | 0);
    h = mixF64(h, spec.targetRadius);
    if (spec.costParams) {
      for (let i = 0; i < spec.costParams.length; i++) h = mixF64(h, spec.costParams[i]);
    }
  }
  return h >>> 0;
}

function fastF32ArrayFingerprint(arr) {
  let h = 0x811c9dc5;
  const f32View = new Float32Array(_hashF64Buf, 0, 1);
  for (let i = 0; i < arr.length; i++) {
    f32View[0] = Math.fround(arr[i]);
    h = mixU32(h, _hashU32View[0]);
  }
  return h >>> 0;
}

function fastBasisFingerprint(basis) {
  let h = mixU32(0x811c9dc5, basis.basisType === "ts" ? 2 : 1);
  h = mixU32(h, basis.d | 0);
  h = mixU32(h, basis.H | 0);
  h = mixU32(h, basis.B | 0);
  return mixU32(h, fastF32ArrayFingerprint(basis.params)) >>> 0;
}

function buildConfigSignature({
  substeps,
  precision,
  tieTol,
  permanenceMode,
  staySteps,
  stayLevel,
  stayCostInclusion,
  stayTolFactor,
}) {
  return JSON.stringify([
    "rk4",
    substeps,
    precision,
    tieTol,
    permanenceMode,
    staySteps,
    stayLevel,
    stayCostInclusion,
    stayTolFactor,
  ]);
}

function sumStageCostsForward(stageCosts, offset, precision) {
  if (precision === "f32") {
    let s = 0;
    for (let k = offset; k < stageCosts.length; k++) {
      s = f32(s + stageCosts[k]);
    }
    return s;
  }
  let s = 0;
  for (let k = offset; k < stageCosts.length; k++) {
    s += stageCosts[k];
  }
  return s;
}

/**
 * Seleciona o melhor ator entre `options` por custo de continuação viável.
 * Empates dentro de `tieTol` favorecem `tiePriority` (quando presente), depois menor índice.
 */
export function decideContinuation(options, tiePriority, evalCostFn, tieTol = 1e-13) {
  const sorted = [...new Set(options)].sort((a, b) => a - b);
  const costs = new Array(sorted.length);
  let low = Infinity;
  let second = Infinity;

  for (let i = 0; i < sorted.length; i++) {
    const c = evalCostFn(sorted[i]);
    if (c !== Infinity && (!Number.isFinite(c) || c < 0)) {
      throw new RangeError(`Custo de continuação inválido: ${c}`);
    }
    costs[i] = c;
    if (c < low) {
      second = low;
      low = c;
    } else if (c < second) {
      second = c;
    }
  }

  if (!Number.isFinite(low)) {
    return { chosen: null, low: null, gap: null, candidateCosts: costs, sortedOptions: sorted };
  }

  const best = [];
  for (let i = 0; i < sorted.length; i++) {
    if (costs[i] <= low + tieTol) best.push(sorted[i]);
  }
  const chosen = best.includes(tiePriority) ? tiePriority : best[0];
  const gap = Number.isFinite(second) ? second - low : null;
  return { chosen, low, gap, candidateCosts: costs, sortedOptions: sorted };
}

/**
 * Cria um controlador com memória e cache de continuação isolados para uma única trajetória.
 * Nunca compartilhar a mesma instância entre trajetórias distintas.
 */
export function createTrajectorySelector(archive, mode = "memory", opts = {}) {
  if (!ALL_EXACT_SELECTOR_MODES.includes(mode)) {
    throw new RangeError(`Modo de seletor inválido: ${mode}`);
  }
  if (opts.terminalControllerHook !== undefined && opts.terminalControllerHook !== null) {
    throw new RangeError(
      "terminalControllerHook está reservado na arquitetura para controlador terminal LQR futuro e ainda não é suportado neste pacote."
    );
  }

  const substeps = opts.substeps ?? 4;
  const precision = opts.precision ?? "f64";
  const tieTol = opts.tieTol ?? (precision === "f32" ? 1e-6 : 1e-13);
  const permanenceMode = opts.permanenceMode ?? "arrival_only";
  const staySteps = opts.staySteps ?? 6;
  const stayLevel = opts.stayLevel ?? "strict";
  const stayCostInclusion = opts.stayCostInclusion ?? "admissibility_only";
  const stayTolFactor =
    opts.stayTolFactor ??
    (opts.stayTolRadius !== undefined &&
    Number.isFinite(archive.spec.targetRadius) &&
    archive.spec.targetRadius > 0
      ? opts.stayTolRadius / archive.spec.targetRadius
      : 1.5);
  const useContinuationReuse = opts.useContinuationReuse ?? mode === "switch_opt";
  const useEarlyPruning = opts.useEarlyPruning ?? mode === "switch_opt";
  const criticsW = opts.criticsW ?? null;
  const stateMatchTol = opts.stateMatchTol ?? (precision === "f32" ? 1e-7 : 1e-14);
  const recordDetailedTrace = Boolean(opts.recordDetailedTrace);
  const allActors = Array.from({ length: archive.actorCount }, (_, i) => i);

  const selectionStaySteps = permanenceMode === "arrival_with_stay" ? staySteps : 0;
  const staticConfigSignature = buildConfigSignature({
    substeps,
    precision,
    tieTol,
    permanenceMode,
    staySteps: selectionStaySteps,
    stayLevel,
    stayCostInclusion,
    stayTolFactor,
  });

  let active = 0;
  let remaining = archive.spec.horizonSteps;
  let stepCount = 0;
  let cachedContinuation = null;
  let cacheInvalidations = 0;
  const invalidationLog = [];

  const invalidateCache = (reason) => {
    if (cachedContinuation !== null) {
      cacheInvalidations++;
      invalidationLog.push({ step: stepCount, reason });
      cachedContinuation = null;
    }
  };

  const getCurrentContext = (actorIdx) => ({
    liveSpecHash: fastSpecFingerprint(archive.spec),
    liveBasisHash: fastBasisFingerprint(archive.basis),
    liveActorThetaHash: fastF32ArrayFingerprint(getArchiveActorTheta(archive, actorIdx)),
    configSignature: staticConfigSignature,
  });

  const tryLookupCachedContinuation = (actorIdx, x, rem) => {
    if (!useContinuationReuse || cachedContinuation === null) {
      return { hit: false, reason: "empty_cache" };
    }
    const c = cachedContinuation;
    if (c.actorIdx !== actorIdx) {
      return { hit: false, reason: "actor_mismatch" };
    }
    const ctx = getCurrentContext(actorIdx);
    if (c.specHash !== ctx.liveSpecHash) {
      invalidateCache("spec_or_problem_changed");
      return { hit: false, reason: "spec_or_problem_changed" };
    }
    if (c.basisHash !== ctx.liveBasisHash) {
      invalidateCache("basis_changed");
      return { hit: false, reason: "basis_changed" };
    }
    if (c.actorThetaHash !== ctx.liveActorThetaHash) {
      invalidateCache("actor_weights_changed");
      return { hit: false, reason: "actor_weights_changed" };
    }
    if (c.configSignature !== ctx.configSignature) {
      invalidateCache("config_or_integrator_changed");
      return { hit: false, reason: "config_or_integrator_changed" };
    }
    if (!c.feasible) {
      invalidateCache("cached_infeasible");
      return { hit: false, reason: "cached_infeasible" };
    }
    const offset = c.initialRemaining - rem;
    if (!Number.isInteger(offset) || offset < 0 || offset >= c.predictedStates.length) {
      invalidateCache("horizon_mismatch");
      return { hit: false, reason: "horizon_mismatch" };
    }
    const predState = c.predictedStates[offset];
    if (!predState || predState.length !== x.length) {
      invalidateCache("state_dim_mismatch");
      return { hit: false, reason: "state_dim_mismatch" };
    }
    let maxDiff = 0;
    for (let k = 0; k < x.length; k++) {
      const diff = Math.abs(x[k] - predState[k]);
      if (!Number.isFinite(diff) || diff > maxDiff) maxDiff = diff;
    }
    if (!Number.isFinite(maxDiff) || maxDiff > stateMatchTol) {
      invalidateCache("state_divergence");
      return { hit: false, reason: "state_divergence", maxDiff };
    }

    // Sem acúmulo de erro por subtrações sucessivas: usa soma reversa (f64) ou soma direta dos stageCosts (f32)
    const arrivalCostRem =
      precision === "f32"
        ? sumStageCostsForward(c.stageCosts, offset, "f32")
        : c.remainingCosts[offset];
    const totalCostRem =
      precision === "f32"
        ? f32(arrivalCostRem + f32(c.stayCost))
        : arrivalCostRem + c.stayCost;
    const stepsRemaining = c.stageCosts.length - offset;
    const periodsSaved =
      stepsRemaining + (permanenceMode === "arrival_with_stay" ? selectionStaySteps : 0);

    return {
      hit: true,
      cost: totalCostRem,
      arrivalCost: arrivalCostRem,
      stayCost: c.stayCost,
      stepsRemaining,
      periodsSaved,
      stayStrict: c.stayStrict,
      stayTolerated: c.stayTolerated,
      predictedAction: offset < c.predictedActions.length ? c.predictedActions[offset] : null,
      offset,
    };
  };

  const storeContinuation = (actorIdx, sim) => {
    if (!useContinuationReuse || !sim || !sim.feasible || !sim.continuation) {
      cachedContinuation = null;
      return;
    }
    const ctx = getCurrentContext(actorIdx);
    cachedContinuation = {
      actorIdx,
      actorId: archive.actorIds[actorIdx],
      specHash: ctx.liveSpecHash,
      basisHash: ctx.liveBasisHash,
      actorThetaHash: ctx.liveActorThetaHash,
      configSignature: ctx.configSignature,
      feasible: true,
      status: sim.status,
      initialRemaining: sim.continuation.initialRemaining,
      predictedStates: sim.continuation.predictedStates,
      predictedActions: sim.continuation.predictedActions,
      stageCosts: sim.continuation.stageCosts,
      remainingCosts: sim.continuation.remainingCosts,
      stayCost: sim.continuation.stayCost,
      stayStrict: sim.continuation.stayStrict,
      stayTolerated: sim.continuation.stayTolerated,
    };
  };

  return {
    reset(horizonSteps = archive.spec.horizonSteps) {
      if (!Number.isInteger(horizonSteps) || horizonSteps < 0) {
        throw new RangeError(`horizonSteps inválido: ${horizonSteps}`);
      }
      active = 0;
      remaining = horizonSteps;
      stepCount = 0;
      cachedContinuation = null;
      cacheInvalidations = 0;
      invalidationLog.length = 0;
    },
    invalidateCache(reason = "external_invalidation") {
      invalidateCache(reason);
    },
    getState() {
      return {
        active,
        remaining,
        stepCount,
        hasCachedContinuation: cachedContinuation !== null,
        cachedActorIdx: cachedContinuation ? cachedContinuation.actorIdx : null,
        cacheInvalidations,
        invalidationLog: invalidationLog.slice(),
      };
    },
    act(x) {
      const { d, m } = archive.spec;
      const activeBefore = active;
      if (!isFiniteVector(x, d)) {
        invalidateCache("invalid_state");
        return {
          chosen: null,
          actorId: null,
          activeBefore,
          command: null,
          queries: 0,
          criticCalls: 0,
          periodsIntegrated: 0,
          periodsSavedByReuse: 0,
          dynamicsEvaluations: 0,
          continuationReused: false,
          earlyPrunes: 0,
          region: -1,
          gap: null,
          feasible: false,
          reason: !x || x.length !== d ? "state_dim_mismatch" : "nan_state",
        };
      }
      if (remaining <= 0) {
        invalidateCache("horizon_exhausted");
        return {
          chosen: null,
          actorId: null,
          activeBefore,
          command: null,
          queries: 0,
          criticCalls: 0,
          periodsIntegrated: 0,
          periodsSavedByReuse: 0,
          dynamicsEvaluations: 0,
          continuationReused: false,
          earlyPrunes: 0,
          region: -1,
          gap: null,
          feasible: false,
          reason: "horizon_exhausted",
        };
      }

      const r =
        archive.regionCount > 0
          ? assignRegionForSpec(archive.spec, x, archive.centers, archive.regionCount)
          : -1;
      let chosen = active;
      let queries = 0;
      let criticCalls = 0;
      let periodsIntegrated = 0;
      let periodsSavedByReuse = 0;
      let dynamicsEvaluations = 0;
      let continuationReused = false;
      let earlyPrunes = 0;
      let gap = null;
      let evaluatedCandidates = null;
      let continuationCostsMap = null;
      let continuationStatusesMap = null;
      let criticValuesMap = null;

      if (archive.actorCount === 1 || r < 0) {
        chosen = 0;
      } else if (mode === "champ") {
        chosen = 0;
      } else if (mode === "origin") {
        if (stepCount === 0) chosen = archive.withChamp[r];
      } else if (mode === "region") {
        chosen = archive.withChamp[r];
      } else if (
        mode === "duel" ||
        mode === "memory" ||
        mode === "switch" ||
        mode === "switch_opt" ||
        (mode === "fixed" && stepCount === 0)
      ) {
        const rawPool =
          mode === "duel"
            ? [0, archive.leader[r]]
            : mode === "memory"
              ? [0, archive.leader[r], active]
              : allActors;
        const sortedPool = [...new Set(rawPool)].sort((a, b) => a - b);
        const tiePriority = mode === "duel" ? 0 : active;
        const xCopy = precision === "f32" ? Float32Array.from(x, f32) : Float64Array.from(x);
        const canPruneSpec = useEarlyPruning && canEstablishNonNegativeStageCost(archive.spec);

        if (mode === "switch_opt" || useContinuationReuse || useEarlyPruning) {
          // Construir ordem de avaliação: ativo primeiro (para aproveitar cache e apertar cota),
          // demais ordenados pelo crítico FP32 (quando disponível) SEM eliminar nenhum candidato.
          let evalOrder = sortedPool.slice();
          const criticValsByActor = new Map();
          if (criticsW && sortedPool.length > 1) {
            const cv = evalCriticsOrdering(archive, criticsW, sortedPool, xCopy);
            criticCalls += sortedPool.length;
            for (let i = 0; i < sortedPool.length; i++) {
              criticValsByActor.set(sortedPool[i], cv[i]);
            }
          }
          const others = sortedPool.filter((a) => a !== tiePriority);
          if (criticValsByActor.size > 0) {
            others.sort((a, b) => {
              const va = criticValsByActor.get(a);
              const vb = criticValsByActor.get(b);
              if (va !== vb) return va - vb;
              return a - b;
            });
          }
          evalOrder = sortedPool.includes(tiePriority) ? [tiePriority, ...others] : others;

          const costByActor = new Map();
          const statusByActor = new Map();
          const simByActor = new Map();
          let bestFeasible = Infinity;
          let secondFeasible = Infinity;
          let activeCacheUsed = false;

          for (const actorIdx of evalOrder) {
            // Tentar reutilizar continuação armazenada quando actorIdx é o especialista em cache
            const cacheHit = tryLookupCachedContinuation(actorIdx, xCopy, remaining);
            if (cacheHit.hit) {
              continuationReused = true;
              activeCacheUsed = true;
              periodsSavedByReuse += cacheHit.periodsSaved;
              const c = cacheHit.cost;
              costByActor.set(actorIdx, c);
              statusByActor.set(actorIdx, "cached_arrived");
              if (c < bestFeasible) {
                secondFeasible = bestFeasible;
                bestFeasible = c;
              } else if (c < secondFeasible) {
                secondFeasible = c;
              }
              continue;
            }

            queries++;
            // Poda exata: interrompe apenas quando custo parcial > bestFeasible + tieTol
            // (preserva integralmente todos os candidatos dentro da faixa de empate tieTol!)
            const bound =
              canPruneSpec && Number.isFinite(bestFeasible) ? bestFeasible + tieTol : Infinity;
            const sim = evaluateTrajectoryStrict(
              archive.spec,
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
                costBound: bound,
                enableEarlyPrune: canPruneSpec && Number.isFinite(bound),
                recordContinuation: useContinuationReuse,
              }
            );
            periodsIntegrated += sim.periodsIntegrated;
            dynamicsEvaluations += sim.dynamicsEvaluations;
            simByActor.set(actorIdx, sim);
            statusByActor.set(actorIdx, sim.status);

            if (sim.status === "pruned") {
              earlyPrunes++;
              costByActor.set(actorIdx, Infinity);
              continue;
            }
            const c = sim.status === "arrived" && sim.feasible && Number.isFinite(sim.cost) ? sim.cost : Infinity;
            if (c !== Infinity && (!Number.isFinite(c) || c < 0)) {
              throw new RangeError(`Custo de continuação inválido: ${c}`);
            }
            costByActor.set(actorIdx, c);
            if (c < bestFeasible) {
              secondFeasible = bestFeasible;
              bestFeasible = c;
            } else if (c < secondFeasible) {
              secondFeasible = c;
            }
          }

          if (recordDetailedTrace) {
            evaluatedCandidates = sortedPool.map((a) => archive.actorIds[a]);
            continuationCostsMap = Object.fromEntries(
              sortedPool.map((a) => [archive.actorIds[a], Number.isFinite(costByActor.get(a)) ? costByActor.get(a) : null])
            );
            continuationStatusesMap = Object.fromEntries(
              sortedPool.map((a) => [archive.actorIds[a], statusByActor.get(a)])
            );
            if (criticValsByActor.size > 0) {
              criticValuesMap = Object.fromEntries(
                sortedPool.map((a) => [archive.actorIds[a], criticValsByActor.get(a)])
              );
            }
          }

          if (!Number.isFinite(bestFeasible)) {
            cachedContinuation = null;
            return {
              chosen: null,
              actorId: null,
              activeBefore,
              command: null,
              queries,
              criticCalls,
              periodsIntegrated,
              periodsSavedByReuse,
              dynamicsEvaluations,
              continuationReused,
              earlyPrunes,
              region: r,
              gap: null,
              evaluatedCandidates,
              continuationCosts: continuationCostsMap,
              continuationStatuses: continuationStatusesMap,
              criticValues: criticValuesMap,
              feasible: false,
              reason: "no_feasible_continuation",
            };
          }

          // Desempate exatamente idêntico a `decideContinuation`
          const best = [];
          for (const a of sortedPool) {
            if (costByActor.get(a) <= bestFeasible + tieTol) best.push(a);
          }
          chosen = best.includes(tiePriority) ? tiePriority : best[0];
          gap = Number.isFinite(secondFeasible) ? secondFeasible - bestFeasible : null;

          // Atualizar cache de continuação para o vencedor escolhido
          if (chosen === tiePriority && activeCacheUsed && cachedContinuation && cachedContinuation.actorIdx === chosen) {
            // Manter o mesmo objeto de continuação já validado (o próximo passo avançará offset + 1)
          } else {
            const winSim = simByActor.get(chosen);
            storeContinuation(chosen, winSim);
          }
        } else {
          // Caminho clássico exato (preservação integral de N2) com suporte a permanência opcional
          const statusByActor = new Map();
          const decision = decideContinuation(
            sortedPool,
            tiePriority,
            (actorIdx) => {
              queries++;
              const sim = evaluateTrajectoryStrict(
                archive.spec,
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
              statusByActor.set(actorIdx, sim.status);
              return sim.status === "arrived" && sim.feasible && Number.isFinite(sim.cost)
                ? sim.cost
                : Infinity;
            },
            tieTol
          );
          evaluatedCandidates = sortedPool.map((a) => archive.actorIds[a]);
          continuationCostsMap = Object.fromEntries(
            decision.sortedOptions.map((a, idx) => [
              archive.actorIds[a],
              Number.isFinite(decision.candidateCosts[idx]) ? decision.candidateCosts[idx] : null,
            ])
          );
          continuationStatusesMap = Object.fromEntries(
            sortedPool.map((a) => [archive.actorIds[a], statusByActor.get(a)])
          );
          if (decision.chosen === null) {
            return {
              chosen: null,
              actorId: null,
              activeBefore,
              command: null,
              queries,
              criticCalls,
              periodsIntegrated,
              periodsSavedByReuse,
              dynamicsEvaluations,
              continuationReused: false,
              earlyPrunes: 0,
              region: r,
              gap: null,
              evaluatedCandidates,
              continuationCosts: continuationCostsMap,
              continuationStatuses: continuationStatusesMap,
              criticValues: null,
              feasible: false,
              reason: "no_feasible_continuation",
            };
          }
          chosen = decision.chosen;
          gap = decision.gap;
        }
      }

      const command = evalActor(archive, chosen, x, precision);
      if (!isFiniteVector(command, m)) {
        invalidateCache("nan_action");
        return {
          chosen: null,
          actorId: null,
          activeBefore,
          command: null,
          queries,
          criticCalls,
          periodsIntegrated,
          periodsSavedByReuse,
          dynamicsEvaluations,
          continuationReused,
          earlyPrunes,
          region: r,
          gap,
          evaluatedCandidates,
          continuationCosts: continuationCostsMap,
          continuationStatuses: continuationStatusesMap,
          criticValues: criticValuesMap,
          feasible: false,
          reason: "nan_action",
        };
      }

      const initialChanged = stepCount === 0 && chosen !== 0;
      const switched = stepCount > 0 && chosen !== active;
      active = chosen;
      remaining--;
      stepCount++;

      return {
        chosen,
        actorId: archive.actorIds[chosen],
        activeBefore,
        activeBeforeId: archive.actorIds[activeBefore],
        command,
        queries,
        criticCalls,
        periodsIntegrated,
        periodsSavedByReuse,
        dynamicsEvaluations,
        continuationReused,
        earlyPrunes,
        region: r,
        gap,
        initialChanged,
        switched,
        evaluatedCandidates,
        continuationCosts: continuationCostsMap,
        continuationStatuses: continuationStatusesMap,
        criticValues: criticValuesMap,
        feasible: true,
        reason: null,
        remainingAfter: remaining,
      };
    },
  };
}

/**
 * Executa uma trajetória completa em malha fechada usando o seletor especificado.
 */
export function simulateClosedLoopEpisode(archive, x0, mode = "memory", opts = {}) {
  const spec = archive.spec;
  const { d, targetRadius, horizonSteps } = spec;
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
  const recordTrace = !!opts.recordTrace;
  const recordDetailedTrace = !!opts.recordDetailedTrace;
  const measureStepLatencies = !!opts.measureStepLatencies;
  const stepDisturbanceFn = typeof opts.stepDisturbanceFn === "function" ? opts.stepDisturbanceFn : null;
  const useF32 = precision === "f32";
  const rhsPerPeriod = 4 * substeps;

  const emptyMeta = (status, reason, stayStrict = false, stayTolerated = false) => ({
    mode,
    status,
    reason,
    outcomeClass: classifyOutcome({ status, stayStrict, stayTolerated, reason }),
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
    periodsIntegrated: 0,
    periodsSavedByReuse: 0,
    continuationsReused: 0,
    earlyPrunes: 0,
    dynamicsEvaluations: 0,
    controlTotalVariation: 0,
    stayStrict,
    stayTolerated,
    policySequence: [],
    minGap: null,
    trace: recordTrace || recordDetailedTrace ? [] : undefined,
    stepLatenciesMs: measureStepLatencies ? [] : undefined,
  });

  if (!isFiniteVector(x0, d)) {
    const reason = !x0 || x0.length !== d ? "state_dim_mismatch" : "nan_state";
    return emptyMeta("invalid", reason);
  }
  if (!isInDomainStrictSpec(spec, x0)) {
    return emptyMeta("exit", "initial_out_of_domain");
  }

  const selector = createTrajectorySelector(archive, mode, {
    substeps,
    precision,
    tieTol: opts.tieTol,
    permanenceMode,
    staySteps,
    stayLevel,
    stayCostInclusion,
    stayTolFactor,
    criticsW: opts.criticsW ?? null,
    useContinuationReuse: opts.useContinuationReuse,
    useEarlyPruning: opts.useEarlyPruning,
    stateMatchTol: opts.stateMatchTol,
    recordDetailedTrace,
    terminalControllerHook: opts.terminalControllerHook ?? null,
  });
  selector.reset(maxSteps);

  let x = useF32 ? Float32Array.from(x0, f32) : Float64Array.from(x0);
  let J = 0;
  let steps = 0;
  let totalQueries = 0;
  let totalCriticCalls = 0;
  let initialChanged = false;
  let switches = 0;
  let periodsIntegrated = 0;
  let periodsSavedByReuse = 0;
  let continuationsReused = 0;
  let earlyPrunes = 0;
  let dynamicsEvaluations = 0;
  let controlTotalVariation = 0;
  let prevU = null;
  let minGap = Infinity;
  let lastActor = 0;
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

  const buildArrivalResult = (xArr, arrivalJ, arrivalSteps, actorIdx) => {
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
    const selState = selector.getState();

    if (!stayPassed) {
      const reason = stay.failureReason || "stay_requirement_failed";
      return {
        mode,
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
        queries: totalQueries,
        criticCalls: totalCriticCalls,
        initialChanged,
        switches,
        periodsIntegrated: totalPeriods,
        periodsSavedByReuse,
        continuationsReused,
        earlyPrunes,
        cacheInvalidations: selState.cacheInvalidations,
        dynamicsEvaluations: totalDynEvals,
        controlTotalVariation,
        stayStrict: stay.stayStrict,
        stayTolerated: stay.stayTolerated,
        policySequence,
        minGap: Number.isFinite(minGap) ? minGap : null,
        trace,
        stepLatenciesMs,
      };
    }

    return {
      mode,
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
      queries: totalQueries,
      criticCalls: totalCriticCalls,
      initialChanged,
      switches,
      periodsIntegrated: totalPeriods,
      periodsSavedByReuse,
      continuationsReused,
      earlyPrunes,
      cacheInvalidations: selState.cacheInvalidations,
      dynamicsEvaluations: totalDynEvals,
      controlTotalVariation,
      stayStrict: stay.stayStrict,
      stayTolerated: stay.stayTolerated,
      policySequence,
      minGap: Number.isFinite(minGap) ? minGap : null,
      trace,
      stepLatenciesMs,
    };
  };

  if (isInTargetStrictSpec(spec, x, 1.0)) {
    return buildArrivalResult(x, 0, 0, 0);
  }

  for (let step = 0; step < maxSteps; step++) {
    const tStep0 = measureStepLatencies ? performance.now() : 0;
    const dec = selector.act(x);
    if (measureStepLatencies) stepLatenciesMs.push(performance.now() - tStep0);

    totalQueries += dec.queries;
    totalCriticCalls += dec.criticCalls ?? 0;
    periodsIntegrated += dec.periodsIntegrated ?? 0;
    periodsSavedByReuse += dec.periodsSavedByReuse ?? 0;
    if (dec.continuationReused) continuationsReused++;
    earlyPrunes += dec.earlyPrunes ?? 0;
    dynamicsEvaluations += dec.dynamicsEvaluations ?? 0;

    if (!dec.feasible) {
      const failStatus = dec.reason === "no_feasible_continuation" ? "timeout" : "invalid";
      const selState = selector.getState();
      return {
        mode,
        status: failStatus,
        reason: dec.reason,
        outcomeClass: classifyOutcome({ status: failStatus, reason: dec.reason }),
        precisionMode: describeExecutionPrecision(precision, false),
        permanenceMode,
        stayCostInclusion,
        asymptoticInvarianceCertified: false,
        cost: null,
        arrivalCost: null,
        stayCost: null,
        harmonicCost: 1,
        steps,
        queries: totalQueries,
        criticCalls: totalCriticCalls,
        initialChanged,
        switches,
        periodsIntegrated,
        periodsSavedByReuse,
        continuationsReused,
        earlyPrunes,
        cacheInvalidations: selState.cacheInvalidations,
        dynamicsEvaluations,
        controlTotalVariation,
        stayStrict: false,
        stayTolerated: false,
        policySequence,
        minGap: Number.isFinite(minGap) ? minGap : null,
        trace,
        stepLatenciesMs,
      };
    }

    if (dec.initialChanged) initialChanged = true;
    if (dec.switched) switches++;
    if (dec.gap !== null && dec.gap < minGap) minGap = dec.gap;
    lastActor = dec.chosen;
    policySequence.push(dec.actorId);

    if (prevU !== null) {
      let stepTV = 0;
      for (let c = 0; c < dec.command.length; c++) {
        stepTV += Math.abs(dec.command[c] - prevU[c]);
      }
      controlTotalVariation += stepTV;
    }
    prevU = Float64Array.from(dec.command);

    const stepRes = integrateControlPeriodStrict(spec, x, dec.command, substeps, precision);
    periodsIntegrated++;
    dynamicsEvaluations += rhsPerPeriod;

    if (stepRes.status === "invalid") {
      const selState = selector.getState();
      return {
        mode,
        status: "invalid",
        reason: stepRes.reason,
        outcomeClass: "invalid",
        precisionMode: describeExecutionPrecision(precision, false),
        permanenceMode,
        stayCostInclusion,
        asymptoticInvarianceCertified: false,
        cost: null,
        arrivalCost: null,
        stayCost: null,
        harmonicCost: 1,
        steps,
        queries: totalQueries,
        criticCalls: totalCriticCalls,
        initialChanged,
        switches,
        periodsIntegrated,
        periodsSavedByReuse,
        continuationsReused,
        earlyPrunes,
        cacheInvalidations: selState.cacheInvalidations,
        dynamicsEvaluations,
        controlTotalVariation,
        stayStrict: false,
        stayTolerated: false,
        policySequence,
        minGap: Number.isFinite(minGap) ? minGap : null,
        trace,
        stepLatenciesMs,
      };
    }
    if (stepRes.status === "exit") {
      const selState = selector.getState();
      return {
        mode,
        status: "exit",
        reason: stepRes.reason,
        outcomeClass: "exit",
        precisionMode: describeExecutionPrecision(precision, false),
        permanenceMode,
        stayCostInclusion,
        asymptoticInvarianceCertified: false,
        cost: null,
        arrivalCost: null,
        stayCost: null,
        harmonicCost: 1,
        steps: steps + 1,
        queries: totalQueries,
        criticCalls: totalCriticCalls,
        initialChanged,
        switches,
        periodsIntegrated,
        periodsSavedByReuse,
        continuationsReused,
        earlyPrunes,
        cacheInvalidations: selState.cacheInvalidations,
        dynamicsEvaluations,
        controlTotalVariation,
        stayStrict: false,
        stayTolerated: false,
        policySequence,
        minGap: Number.isFinite(minGap) ? minGap : null,
        trace,
        stepLatenciesMs,
      };
    }

    J = useF32 ? f32(J + stepRes.stageCost) : J + stepRes.stageCost;
    if (!Number.isFinite(J) || J < 0) {
      const selState = selector.getState();
      return {
        mode,
        status: "invalid",
        reason: "non_finite_cost",
        outcomeClass: "invalid",
        precisionMode: describeExecutionPrecision(precision, false),
        permanenceMode,
        stayCostInclusion,
        asymptoticInvarianceCertified: false,
        cost: null,
        arrivalCost: null,
        stayCost: null,
        harmonicCost: 1,
        steps: steps + 1,
        queries: totalQueries,
        criticCalls: totalCriticCalls,
        initialChanged,
        switches,
        periodsIntegrated,
        periodsSavedByReuse,
        continuationsReused,
        earlyPrunes,
        cacheInvalidations: selState.cacheInvalidations,
        dynamicsEvaluations,
        controlTotalVariation,
        stayStrict: false,
        stayTolerated: false,
        policySequence,
        minGap: Number.isFinite(minGap) ? minGap : null,
        trace,
        stepLatenciesMs,
      };
    }

    let nextState = stepRes.next;
    if (stepDisturbanceFn) {
      const perturbed = stepDisturbanceFn(step, nextState);
      if (perturbed) {
        nextState = useF32 ? Float32Array.from(perturbed, f32) : Float64Array.from(perturbed);
      }
    }

    if (recordTrace || recordDetailedTrace) {
      const entry = {
        step,
        region: dec.region,
        actor: dec.actorId,
        queries: dec.queries,
        gap: dec.gap,
        remainingAfter: dec.remainingAfter,
        x: Array.from(x),
        u: Array.from(dec.command),
        g: stepRes.stageCost,
        next: Array.from(nextState),
      };
      if (recordDetailedTrace) {
        entry.activeBefore = dec.activeBeforeId;
        entry.activeAfter = dec.actorId;
        entry.evaluatedCandidates = dec.evaluatedCandidates;
        entry.continuationCosts = dec.continuationCosts;
        entry.continuationStatuses = dec.continuationStatuses;
        entry.criticValues = dec.criticValues;
        entry.decisionMargin = dec.gap;
        entry.confirmed = true;
        entry.continuationReused = dec.continuationReused;
        entry.earlyPrunes = dec.earlyPrunes;
        entry.remainingBefore = dec.remainingAfter + 1;
        entry.arrivedAfterStep = isInTargetStrictSpec(spec, nextState, 1.0);
        entry.violatedConstraints = !isInDomainStrictSpec(spec, nextState) ? ["domain_bounds"] : [];
      }
      trace.push(entry);
    }

    x = nextState;
    steps++;
    if (isInTargetStrictSpec(spec, x, 1.0)) {
      return buildArrivalResult(x, J, steps, lastActor);
    }
  }

  const selState = selector.getState();
  return {
    mode,
    status: "timeout",
    reason: "horizon_exhausted",
    outcomeClass: "timeout",
    precisionMode: describeExecutionPrecision(precision, false),
    permanenceMode,
    stayCostInclusion,
    asymptoticInvarianceCertified: false,
    cost: null,
    arrivalCost: null,
    stayCost: null,
    harmonicCost: 1,
    steps,
    queries: totalQueries,
    criticCalls: totalCriticCalls,
    initialChanged,
    switches,
    periodsIntegrated,
    periodsSavedByReuse,
    continuationsReused,
    earlyPrunes,
    cacheInvalidations: selState.cacheInvalidations,
    dynamicsEvaluations,
    controlTotalVariation,
    stayStrict: false,
    stayTolerated: false,
    policySequence,
    minGap: Number.isFinite(minGap) ? minGap : null,
    trace,
    stepLatenciesMs,
  };
}

/**
 * Compara os modos selecionados sobre o mesmo arquivo congelado e o mesmo conjunto de origens,
 * utilizando cronômetro uniforme (somente o laço de episódios) e métricas corrigidas.
 */
export function evaluateArchiveModes(archive, testStates, count, opts = {}) {
  const modes = opts.modes || SELECTOR_MODES;
  const substeps = opts.substeps ?? 4;
  const staySteps = opts.staySteps ?? 6;
  const precision = opts.precision ?? "f64";
  const permanenceMode = opts.permanenceMode ?? "arrival_only";
  const stayLevel = opts.stayLevel ?? "strict";
  const stayCostInclusion = opts.stayCostInclusion ?? "admissibility_only";
  const reportTol = opts.reportTol ?? 1e-6;
  const inequalityTol = opts.inequalityTol ?? (precision === "f32" ? 1e-4 : 1e-11);
  const measureStepLatencies = !!opts.measureStepLatencies;
  const criticsW = opts.criticsW ?? null;
  const d = archive.spec.d;

  const perModeEpisodes = Object.fromEntries(modes.map((m) => [m, new Array(count)]));
  const modeMs = Object.fromEntries(modes.map((m) => [m, 0]));

  for (const mode of modes) {
    const eps = perModeEpisodes[mode];
    const t0 = performance.now();
    for (let i = 0; i < count; i++) {
      const x0 = testStates.subarray(i * d, (i + 1) * d);
      eps[i] = simulateClosedLoopEpisode(archive, x0, mode, {
        substeps,
        staySteps,
        precision,
        permanenceMode,
        stayLevel,
        stayCostInclusion,
        tieTol: opts.tieTol,
        criticsW,
        measureStepLatencies,
        recordTrace: false,
      });
    }
    modeMs[mode] = performance.now() - t0;
  }

  const champEps = perModeEpisodes.champ || null;
  const fixedEps = perModeEpisodes.fixed || null;

  const summary = {};
  for (const mode of modes) {
    summary[mode] = summarizeModeEpisodes(mode, perModeEpisodes[mode], {
      elapsedMs: modeMs[mode],
      precision,
      isGpuNative: false,
      champEpisodes: champEps,
      fixedEpisodes: fixedEps,
      reportTol,
      inequalityTol,
    });
  }

  // Checagem estrita das desigualdades exatas: memory <= champ, switch <= fixed e switch_opt <= fixed
  const memoryViolations = [];
  const switchViolations = [];
  const switchOptViolations = [];
  if (perModeEpisodes.memory && champEps) {
    for (let i = 0; i < count; i++) {
      const m = perModeEpisodes.memory[i];
      const c = champEps[i];
      if (c.status === "arrived") {
        if (m.status !== "arrived" || m.cost > c.cost + inequalityTol) {
          memoryViolations.push({
            originIdx: i,
            memoryStatus: m.status,
            memoryCost: m.cost,
            champCost: c.cost,
            diff: m.cost !== null ? m.cost - c.cost : null,
          });
        }
      }
    }
  }
  if (perModeEpisodes.switch && fixedEps) {
    for (let i = 0; i < count; i++) {
      const sw = perModeEpisodes.switch[i];
      const fx = fixedEps[i];
      if (fx.status === "arrived") {
        if (sw.status !== "arrived" || sw.cost > fx.cost + inequalityTol) {
          switchViolations.push({
            originIdx: i,
            switchStatus: sw.status,
            switchCost: sw.cost,
            fixedCost: fx.cost,
            diff: sw.cost !== null ? sw.cost - fx.cost : null,
          });
        }
      }
    }
  }
  if (perModeEpisodes.switch_opt && fixedEps) {
    for (let i = 0; i < count; i++) {
      const sw = perModeEpisodes.switch_opt[i];
      const fx = fixedEps[i];
      if (fx.status === "arrived") {
        if (sw.status !== "arrived" || sw.cost > fx.cost + inequalityTol) {
          switchOptViolations.push({
            originIdx: i,
            switchStatus: sw.status,
            switchCost: sw.cost,
            fixedCost: fx.cost,
            diff: sw.cost !== null ? sw.cost - fx.cost : null,
          });
        }
      }
    }
  }

  // Exportação compacta por origem
  const perOrigin = new Array(count);
  for (let i = 0; i < count; i++) {
    const row = { originIdx: i };
    for (const mode of modes) {
      const e = perModeEpisodes[mode][i];
      row[mode] = {
        status: e.status,
        outcomeClass: e.outcomeClass,
        J: e.cost,
        H: e.harmonicCost,
        steps: e.steps,
        queries: e.queries,
        initialChanged: e.initialChanged,
        switches: e.switches,
        stayStrict: e.stayStrict,
        stayTolerated: e.stayTolerated,
      };
    }
    perOrigin[i] = row;
  }

  return {
    precision,
    precisionMode: describeExecutionPrecision(precision, false),
    substeps,
    staySteps,
    permanenceMode,
    stayLevel,
    stayCostInclusion,
    inequalityTol,
    reportTol,
    summary,
    inequalities: {
      memoryLeChampViolations: memoryViolations.length,
      switchLeFixedViolations: switchViolations.length,
      switchOptLeFixedViolations: switchOptViolations.length,
      firstMemoryViolation: memoryViolations[0] || null,
      firstSwitchViolation: switchViolations[0] || null,
      firstSwitchOptViolation: switchOptViolations[0] || null,
    },
    perOrigin,
    perModeEpisodes,
  };
}
