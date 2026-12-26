/**
 * Seletor em malha fechada com memória sobre arquivo congelado (N2 / WP-EPI-19).
 *
 * Implementa a Seção 5 e o protocolo da Seção 8–9 do roteiro `neon_epi_mono`
 * (kozttah/pesquisa @ 71a1c61) + adendo do supervisor:
 *  - 7 modos: champ, origin, region, duel, memory, fixed, switch;
 *  - estado de memória isolado por trajetória (ativo, horizonte restante decrescente);
 *  - nunca reinicia o horizonte restante ao trocar de política;
 *  - nunca aceita continuação com estado/ação NaN, dimensão errada ou saída do domínio;
 *  - suporta execução f64 (referência) e f32 (paridade com aritmética WebGPU).
 */
import { assignRegionForSpec, getArchiveActorTheta } from "./mono_archive.mjs";
import {
  isFiniteVector,
  isInTargetStrictSpec,
  isInDomainStrictSpec,
  evalPolicyForSpec,
  integrateControlPeriodStrict,
  evaluateTrajectoryStrict,
} from "./strict_rollout.mjs";

export const SELECTOR_MODES = [
  "champ",
  "origin",
  "region",
  "duel",
  "memory",
  "fixed",
  "switch",
];

function evalActor(archive, actorIdx, x, precision) {
  const theta = getArchiveActorTheta(archive, actorIdx);
  return evalPolicyForSpec(archive.spec, x, theta, archive.basis, precision);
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
    return { chosen: null, low: null, gap: null };
  }

  const best = [];
  for (let i = 0; i < sorted.length; i++) {
    if (costs[i] <= low + tieTol) best.push(sorted[i]);
  }
  const chosen = best.includes(tiePriority) ? tiePriority : best[0];
  const gap = Number.isFinite(second) ? second - low : null;
  return { chosen, low, gap };
}

/**
 * Cria um controlador com memória isolada para uma única trajetória.
 * Nunca compartilhar a mesma instância entre trajetórias distintas.
 */
export function createTrajectorySelector(archive, mode = "memory", opts = {}) {
  if (!SELECTOR_MODES.includes(mode)) {
    throw new RangeError(`Modo de seletor inválido: ${mode}`);
  }
  const substeps = opts.substeps ?? 4;
  const precision = opts.precision ?? "f64";
  const tieTol = opts.tieTol ?? (precision === "f32" ? 1e-6 : 1e-13);
  const allActors = Array.from({ length: archive.actorCount }, (_, i) => i);

  let active = 0;
  let remaining = archive.spec.horizonSteps;
  let stepCount = 0;

  return {
    reset(horizonSteps = archive.spec.horizonSteps) {
      if (!Number.isInteger(horizonSteps) || horizonSteps < 0) {
        throw new RangeError(`horizonSteps inválido: ${horizonSteps}`);
      }
      active = 0;
      remaining = horizonSteps;
      stepCount = 0;
    },
    getState() {
      return { active, remaining, stepCount };
    },
    act(x) {
      const { d, m } = archive.spec;
      if (!isFiniteVector(x, d)) {
        return {
          chosen: null,
          actorId: null,
          command: null,
          queries: 0,
          region: -1,
          gap: null,
          feasible: false,
          reason: !x || x.length !== d ? "state_dim_mismatch" : "nan_state",
        };
      }
      if (remaining <= 0) {
        return {
          chosen: null,
          actorId: null,
          command: null,
          queries: 0,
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
      let gap = null;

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
        (mode === "fixed" && stepCount === 0)
      ) {
        const pool =
          mode === "duel"
            ? [0, archive.leader[r]]
            : mode === "memory"
              ? [0, archive.leader[r], active]
              : allActors;
        // Em duel, desempate volta à campeã (0); em memory/switch/fixed, favorece ativo (ou 0 no passo 0)
        const tiePriority = mode === "duel" ? 0 : active;
        const xCopy = precision === "f32" ? Float32Array.from(x, Math.fround) : Float64Array.from(x);
        const decision = decideContinuation(
          pool,
          tiePriority,
          (actorIdx) => {
            queries++;
            const sim = evaluateTrajectoryStrict(
              archive.spec,
              xCopy,
              (st) => evalActor(archive, actorIdx, st, precision),
              { remainingSteps: remaining, substeps, staySteps: 0, precision }
            );
            return sim.status === "arrived" && Number.isFinite(sim.cost) ? sim.cost : Infinity;
          },
          tieTol
        );
        if (decision.chosen === null) {
          return {
            chosen: null,
            actorId: null,
            command: null,
            queries,
            region: r,
            gap: null,
            feasible: false,
            reason: "no_feasible_continuation",
          };
        }
        chosen = decision.chosen;
        gap = decision.gap;
      }

      const command = evalActor(archive, chosen, x, precision);
      if (!isFiniteVector(command, m)) {
        return {
          chosen: null,
          actorId: null,
          command: null,
          queries,
          region: r,
          gap,
          feasible: false,
          reason: "nan_action",
        };
      }

      const switched = stepCount > 0 && chosen !== active;
      active = chosen;
      remaining--;
      stepCount++;

      return {
        chosen,
        actorId: archive.actorIds[chosen],
        command,
        queries,
        region: r,
        gap,
        switched,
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
  const recordTrace = !!opts.recordTrace;
  const f32 = Math.fround;
  const useF32 = precision === "f32";

  if (!isFiniteVector(x0, d)) {
    return {
      mode,
      status: "invalid",
      reason: !x0 || x0.length !== d ? "state_dim_mismatch" : "nan_state",
      cost: null,
      harmonicCost: 1,
      steps: 0,
      queries: 0,
      switches: 0,
      stayStrict: false,
      stayTolerated: false,
      policySequence: [],
      minGap: null,
      trace: recordTrace ? [] : undefined,
    };
  }
  if (!isInDomainStrictSpec(spec, x0)) {
    return {
      mode,
      status: "exit",
      reason: "initial_out_of_domain",
      cost: null,
      harmonicCost: 1,
      steps: 0,
      queries: 0,
      switches: 0,
      stayStrict: false,
      stayTolerated: false,
      policySequence: [],
      minGap: null,
      trace: recordTrace ? [] : undefined,
    };
  }

  const selector = createTrajectorySelector(archive, mode, {
    substeps,
    precision,
    tieTol: opts.tieTol,
  });
  selector.reset(maxSteps);

  let x = useF32 ? Float32Array.from(x0, f32) : Float64Array.from(x0);
  let J = 0;
  let steps = 0;
  let totalQueries = 0;
  let switches = 0;
  let minGap = Infinity;
  let lastActor = 0;
  const policySequence = [];
  const trace = recordTrace ? [] : undefined;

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
      status: "arrived",
      reason: null,
      cost: 0,
      harmonicCost: 0,
      steps: 0,
      queries: 0,
      switches: 0,
      stayStrict: stay.stayStrict,
      stayTolerated: stay.stayTolerated,
      policySequence,
      minGap: null,
      trace,
    };
  }

  for (let step = 0; step < maxSteps; step++) {
    const dec = selector.act(x);
    totalQueries += dec.queries;
    if (!dec.feasible) {
      return {
        mode,
        status: dec.reason === "no_feasible_continuation" ? "timeout" : "invalid",
        reason: dec.reason,
        cost: null,
        harmonicCost: 1,
        steps,
        queries: totalQueries,
        switches,
        stayStrict: false,
        stayTolerated: false,
        policySequence,
        minGap: Number.isFinite(minGap) ? minGap : null,
        trace,
      };
    }
    if (dec.switched) switches++;
    if (dec.gap !== null && dec.gap < minGap) minGap = dec.gap;
    lastActor = dec.chosen;
    policySequence.push(dec.actorId);

    const stepRes = integrateControlPeriodStrict(spec, x, dec.command, substeps, precision);
    if (stepRes.status === "invalid") {
      return {
        mode,
        status: "invalid",
        reason: stepRes.reason,
        cost: null,
        harmonicCost: 1,
        steps,
        queries: totalQueries,
        switches,
        stayStrict: false,
        stayTolerated: false,
        policySequence,
        minGap: Number.isFinite(minGap) ? minGap : null,
        trace,
      };
    }
    if (stepRes.status === "exit") {
      return {
        mode,
        status: "exit",
        reason: stepRes.reason,
        cost: null,
        harmonicCost: 1,
        steps: steps + 1,
        queries: totalQueries,
        switches,
        stayStrict: false,
        stayTolerated: false,
        policySequence,
        minGap: Number.isFinite(minGap) ? minGap : null,
        trace,
      };
    }

    J = useF32 ? f32(J + stepRes.stageCost) : J + stepRes.stageCost;
    if (!Number.isFinite(J) || J < 0) {
      return {
        mode,
        status: "invalid",
        reason: "non_finite_cost",
        cost: null,
        harmonicCost: 1,
        steps: steps + 1,
        queries: totalQueries,
        switches,
        stayStrict: false,
        stayTolerated: false,
        policySequence,
        minGap: Number.isFinite(minGap) ? minGap : null,
        trace,
      };
    }

    if (recordTrace) {
      trace.push({
        step,
        region: dec.region,
        actor: dec.actorId,
        queries: dec.queries,
        gap: dec.gap,
        remainingAfter: dec.remainingAfter,
        x: Array.from(x),
        u: Array.from(dec.command),
        g: stepRes.stageCost,
        next: Array.from(stepRes.next),
      });
    }

    x = stepRes.next;
    steps++;
    if (isInTargetStrictSpec(spec, x, 1.0)) {
      const stay = measurePostArrivalStay(x, lastActor);
      return {
        mode,
        status: "arrived",
        reason: null,
        cost: J,
        harmonicCost: J / (1 + J),
        steps,
        queries: totalQueries,
        switches,
        stayStrict: stay.stayStrict,
        stayTolerated: stay.stayTolerated,
        policySequence,
        minGap: Number.isFinite(minGap) ? minGap : null,
        trace,
      };
    }
  }

  return {
    mode,
    status: "timeout",
    reason: "horizon_exhausted",
    cost: null,
    harmonicCost: 1,
    steps,
    queries: totalQueries,
    switches,
    stayStrict: false,
    stayTolerated: false,
    policySequence,
    minGap: Number.isFinite(minGap) ? minGap : null,
    trace,
  };
}

function percentile(sortedArr, p) {
  if (!sortedArr.length) return null;
  const idx = Math.min(sortedArr.length - 1, Math.max(0, Math.floor(p * (sortedArr.length - 1))));
  return sortedArr[idx];
}

/**
 * Compara os 7 modos sobre o mesmo arquivo congelado e o mesmo conjunto de origens.
 */
export function evaluateArchiveModes(archive, testStates, count, opts = {}) {
  const modes = opts.modes || SELECTOR_MODES;
  const substeps = opts.substeps ?? 4;
  const staySteps = opts.staySteps ?? 6;
  const precision = opts.precision ?? "f64";
  const reportTol = opts.reportTol ?? 1e-6;
  const inequalityTol = opts.inequalityTol ?? (precision === "f32" ? 1e-4 : 1e-11);
  const d = archive.spec.d;

  const perModeEpisodes = Object.fromEntries(modes.map((m) => [m, new Array(count)]));
  const modeMs = Object.fromEntries(modes.map((m) => [m, 0]));

  for (const mode of modes) {
    const t0 = performance.now();
    for (let i = 0; i < count; i++) {
      const x0 = testStates.subarray(i * d, (i + 1) * d);
      perModeEpisodes[mode][i] = simulateClosedLoopEpisode(archive, x0, mode, {
        substeps,
        staySteps,
        precision,
        recordTrace: false,
      });
    }
    modeMs[mode] = performance.now() - t0;
  }

  const champEps = perModeEpisodes.champ;
  const fixedEps = perModeEpisodes.fixed;

  const summary = {};
  for (const mode of modes) {
    const eps = perModeEpisodes[mode];
    let arrivals = 0;
    let exits = 0;
    let timeouts = 0;
    let invalids = 0;
    let stayStrictCount = 0;
    let stayToleratedCount = 0;
    let sumJ = 0;
    let sumH = 0;
    let sumQueries = 0;
    let sumSwitches = 0;

    const vsChamp = [0, 0, 0]; // [better, equal, worse]
    const vsFixed = [0, 0, 0];
    let lostArrivalsVsChamp = 0;
    let lostArrivalsVsFixed = 0;
    let maxWorseVsChamp = 0;
    let worstOriginVsChamp = -1;
    let maxWorseVsFixed = 0;
    let worstOriginVsFixed = -1;
    const deltasVsChamp = [];
    const deltasVsFixed = [];

    for (let i = 0; i < count; i++) {
      const e = eps[i];
      sumH += e.harmonicCost;
      sumQueries += e.queries;
      sumSwitches += e.switches;
      if (e.status === "arrived") {
        arrivals++;
        sumJ += e.cost;
        if (e.stayStrict) stayStrictCount++;
        if (e.stayTolerated) stayToleratedCount++;
      } else if (e.status === "exit") {
        exits++;
      } else if (e.status === "timeout") {
        timeouts++;
      } else {
        invalids++;
      }

      if (champEps) {
        const c = champEps[i];
        if (c.status === "arrived" && e.status !== "arrived") {
          lostArrivalsVsChamp++;
          vsChamp[2]++;
        } else if (c.status !== "arrived" && e.status === "arrived") {
          vsChamp[0]++;
        } else if (c.status === "arrived" && e.status === "arrived") {
          const dj = e.cost - c.cost;
          deltasVsChamp.push(dj);
          if (dj < -reportTol) vsChamp[0]++;
          else if (dj > reportTol) vsChamp[2]++;
          else vsChamp[1]++;
          if (dj > maxWorseVsChamp) {
            maxWorseVsChamp = dj;
            worstOriginVsChamp = i;
          }
        } else {
          vsChamp[1]++;
        }
      }

      if (fixedEps) {
        const f = fixedEps[i];
        if (f.status === "arrived" && e.status !== "arrived") {
          lostArrivalsVsFixed++;
          vsFixed[2]++;
        } else if (f.status !== "arrived" && e.status === "arrived") {
          vsFixed[0]++;
        } else if (f.status === "arrived" && e.status === "arrived") {
          const dj = e.cost - f.cost;
          deltasVsFixed.push(dj);
          if (dj < -reportTol) vsFixed[0]++;
          else if (dj > reportTol) vsFixed[2]++;
          else vsFixed[1]++;
          if (dj > maxWorseVsFixed) {
            maxWorseVsFixed = dj;
            worstOriginVsFixed = i;
          }
        } else {
          vsFixed[1]++;
        }
      }
    }

    deltasVsChamp.sort((a, b) => a - b);
    deltasVsFixed.sort((a, b) => a - b);

    summary[mode] = {
      mode,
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
      meanSwitches: sumSwitches / count,
      elapsedMs: modeMs[mode],
      vsChamp: {
        better: vsChamp[0],
        equal: vsChamp[1],
        worse: vsChamp[2],
        lostArrivals: lostArrivalsVsChamp,
        maxWorseDeltaJ: maxWorseVsChamp,
        p95DeltaJ: percentile(deltasVsChamp, 0.95),
        worstOriginIdx: worstOriginVsChamp,
      },
      vsFixed: {
        better: vsFixed[0],
        equal: vsFixed[1],
        worse: vsFixed[2],
        lostArrivals: lostArrivalsVsFixed,
        maxWorseDeltaJ: maxWorseVsFixed,
        p95DeltaJ: percentile(deltasVsFixed, 0.95),
        worstOriginIdx: worstOriginVsFixed,
      },
    };
  }

  // Checagem estrita das desigualdades exatas: memory <= champ e switch <= fixed
  const memoryViolations = [];
  const switchViolations = [];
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

  // Exportação compacta por origem
  const perOrigin = new Array(count);
  for (let i = 0; i < count; i++) {
    const row = { originIdx: i };
    for (const mode of modes) {
      const e = perModeEpisodes[mode][i];
      row[mode] = {
        status: e.status,
        J: e.cost,
        H: e.harmonicCost,
        steps: e.steps,
        queries: e.queries,
        switches: e.switches,
        stayStrict: e.stayStrict,
        stayTolerated: e.stayTolerated,
      };
    }
    perOrigin[i] = row;
  }

  return {
    precision,
    substeps,
    staySteps,
    inequalityTol,
    reportTol,
    summary,
    inequalities: {
      memoryLeChampViolations: memoryViolations.length,
      switchLeFixedViolations: switchViolations.length,
      firstMemoryViolation: memoryViolations[0] || null,
      firstSwitchViolation: switchViolations[0] || null,
    },
    perOrigin,
    perModeEpisodes,
  };
}
