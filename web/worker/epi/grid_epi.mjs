/**
 * Motor EPI em Malha (Uniforme e Adaptativa) para Problemas Personalizados (AST -> WGSL / FP64)
 * — WP-EPI-28.
 *
 * Características arquiteturais:
 *  - Fonte única em `web/worker/epi/grid_epi.mjs` (zero dependência de `tests/performance/`).
 *  - Opera diretamente sobre qualquer `EpiUserProblemInput` compilado via `createUserProblemSpec`
 *    (dinâmica, custo e alvo em caixa definidos pelo usuário, d = 1..3, m = 1..4).
 *  - Avaliação de políticas puramente por Iteração de Bellman de 1 passo sobre malha retilínea
 *    tensorial N-D com interpolação multilinear e operador harmônico H(g, v) = (v + (1-v)g)/(1 + (1-v)g):
 *      * NÃO importa nem invoca `evaluateTrajectoryStrict` durante o treinamento (`training_full_rollouts === 0`).
 *      * Congela `V_old` antes de cada varredura de avaliação.
 *      * Reaproveita cache de transições de 1 passo (custo de etapa + índice/pesos de interpolação do sucessor)
 *        para cada política fixa ao longo das K varreduras.
 *      * Constrói elite por melhoria gulosa sobre o envelope inferior W_env(x) = min_p V_p(x)
 *        e cruzamento Bellman restrito a 2 ou 3 pais + mutação gaussiana limitada + elitismo.
 *  - Suporta:
 *      * Malha Uniforme (`gridKind = "uniform"`): eixos uniformes com `nodesPerAxis`.
 *      * Malha Adaptativa (`gridKind = "adaptive"`): refinamento multi-estágio guiado por indicador
 *        local por célula (resíduo de Bellman + variação da função valor/ação) com prolongamento
 *        multilinear da população entre estágios, respeitando orçamento de nós e memória.
 *  - Serialização/desserialização segura (`epi-grid-controller/1`) para persistência `.ctrlab`
 *    e re-simulação em novas condições iniciais sem retreinamento.
 */

import {
  classifyOutcome,
  integrateControlPeriodStrict,
  isFiniteVector,
  isInDomainStrictSpec,
  isInTargetStrictSpec,
} from "./strict_rollout.mjs";
import {
  createUserProblemSpec,
  deserializeUserProblemSpec,
  isUserAstSpec,
  serializeUserProblemSpec,
} from "./user_problem_contract.mjs";
import { computeSpecHash } from "./mono_archive.mjs";
import { harmonicBellmanOp } from "./bellman_epi.mjs";

export const GRID_EPI_KERNEL_VERSION = "epi28-grid-bellman-ast-v1";
export const GRID_EPI_CONTROLLER_SCHEMA = "epi-grid-controller/1";
export const GRID_EPI_MAX_DIM = 5;
export const GRID_EPI_ADAPTIVE_MAX_DIM = 3;
export const GRID_EPI_MAX_NODES = 65536;

function makeRng(seed) {
  let s = (seed >>> 0) || 1;
  return () => {
    s = (Math.imul(s, 1664525) + 1013904223) >>> 0;
    return s / 4294967296;
  };
}

export function buildUniformAxis(lo, hi, count) {
  const n = Math.max(2, Math.round(count));
  const out = new Float64Array(n);
  if (n === 1) {
    out[0] = 0.5 * (lo + hi);
    return out;
  }
  const step = (hi - lo) / (n - 1);
  for (let i = 0; i < n; i++) {
    out[i] = i === n - 1 ? hi : lo + i * step;
  }
  return out;
}

export function computeStrides(axes) {
  const d = axes.length;
  const strides = new Int32Array(d);
  let stride = 1;
  for (let k = d - 1; k >= 0; k--) {
    strides[k] = stride;
    stride *= axes[k].length;
  }
  return { strides, totalNodes: stride };
}

export function estimateGridEpiBytes({ totalNodes, policies, m, d }) {
  // popActions (f32) + values (f64) + cache (stageCosts f64, status u8, interpIdx/weights)
  const corners = 1 << d;
  const popBytes = policies * totalNodes * m * 4;
  const valBytes = policies * totalNodes * 8 * 2;
  const cacheBytes = policies * totalNodes * (8 + 1 + corners * 4 + corners * 8);
  return popBytes + valBytes + cacheBytes;
}

/**
 * Busca binária em eixo retilíneo crescente `axis` retornando `{ idx, t }` tal que
 * `x` está entre `axis[idx]` e `axis[idx + 1]` com fração `t in [0, 1]`.
 */
function locateInAxis(axis, x) {
  const n = axis.length;
  if (x <= axis[0]) return { idx: 0, t: 0.0 };
  if (x >= axis[n - 1]) return { idx: n - 2, t: 1.0 };
  let lo = 0;
  let hi = n - 1;
  while (hi - lo > 1) {
    const mid = (lo + hi) >> 1;
    if (axis[mid] <= x) lo = mid;
    else hi = mid;
  }
  const span = axis[lo + 1] - axis[lo];
  const t = span > 0 ? (x - axis[lo]) / span : 0.0;
  return { idx: lo, t: t < 0 ? 0 : t > 1 ? 1 : t };
}

/**
 * Interpolação multilinear N-D (d = 1..3) de um campo escalar `values` definido nos nós da malha.
 */
export function interpScalarGridND(axes, strides, values, x, valueOffset = 0) {
  const d = axes.length;
  if (d === 1) {
    const { idx, t } = locateInAxis(axes[0], x[0]);
    return (1.0 - t) * values[valueOffset + idx] + t * values[valueOffset + idx + 1];
  }
  if (d === 2) {
    const l0 = locateInAxis(axes[0], x[0]);
    const l1 = locateInAxis(axes[1], x[1]);
    const s0 = strides[0];
    const i00 = valueOffset + l0.idx * s0 + l1.idx;
    const i01 = i00 + 1;
    const i10 = i00 + s0;
    const i11 = i10 + 1;
    const v0 = (1.0 - l1.t) * values[i00] + l1.t * values[i01];
    const v1 = (1.0 - l1.t) * values[i10] + l1.t * values[i11];
    return (1.0 - l0.t) * v0 + l0.t * v1;
  }
  if (d === 3) {
    const l0 = locateInAxis(axes[0], x[0]);
    const l1 = locateInAxis(axes[1], x[1]);
    const l2 = locateInAxis(axes[2], x[2]);
    const s0 = strides[0];
    const s1 = strides[1];
    const base = valueOffset + l0.idx * s0 + l1.idx * s1 + l2.idx;
    const c00 = (1.0 - l2.t) * values[base] + l2.t * values[base + 1];
    const c01 = (1.0 - l2.t) * values[base + s1] + l2.t * values[base + s1 + 1];
    const c10 = (1.0 - l2.t) * values[base + s0] + l2.t * values[base + s0 + 1];
    const c11 = (1.0 - l2.t) * values[base + s0 + s1] + l2.t * values[base + s0 + s1 + 1];
    const c0 = (1.0 - l1.t) * c00 + l1.t * c01;
    const c1 = (1.0 - l1.t) * c10 + l1.t * c11;
    return (1.0 - l0.t) * c0 + l0.t * c1;
  }

  // d === 4 ou 5 (interpolação multilinear genérica 2^d vértices)
  const idxs = new Int32Array(d);
  const ts = new Float64Array(d);
  let base = valueOffset;
  for (let k = 0; k < d; k++) {
    const loc = locateInAxis(axes[k], x[k]);
    idxs[k] = loc.idx;
    ts[k] = loc.t;
    base += loc.idx * strides[k];
  }
  const nCorners = 1 << d;
  let sum = 0.0;
  for (let mask = 0; mask < nCorners; mask++) {
    let w = 1.0;
    let off = base;
    for (let k = 0; k < d; k++) {
      if ((mask >> k) & 1) {
        w *= ts[k];
        off += strides[k];
      } else {
        w *= 1.0 - ts[k];
      }
    }
    sum += w * values[off];
  }
  return sum;
}

/**
 * Interpolação multilinear N-D de uma política nodal `actions` (`totalNodes * m`),
 * respeitando saturação nos limites físicos `[actionLower, actionUpper]`.
 */
export function interpPolicyGridND(axes, strides, actions, spec, x, policyOffset = 0) {
  const d = axes.length;
  const m = spec.m;
  const out = new Float64Array(m);

  if (d === 1) {
    const l0 = locateInAxis(axes[0], x[0]);
    const b0 = policyOffset + l0.idx * m;
    const b1 = policyOffset + (l0.idx + 1) * m;
    for (let a = 0; a < m; a++) {
      const v = (1.0 - l0.t) * actions[b0 + a] + l0.t * actions[b1 + a];
      out[a] = Math.max(spec.actionLower[a], Math.min(spec.actionUpper[a], v));
    }
    return out;
  }

  if (d === 2) {
    const l0 = locateInAxis(axes[0], x[0]);
    const l1 = locateInAxis(axes[1], x[1]);
    const s0 = strides[0];
    const i00 = policyOffset + (l0.idx * s0 + l1.idx) * m;
    const i01 = i00 + m;
    const i10 = i00 + s0 * m;
    const i11 = i10 + m;
    for (let a = 0; a < m; a++) {
      const v0 = (1.0 - l1.t) * actions[i00 + a] + l1.t * actions[i01 + a];
      const v1 = (1.0 - l1.t) * actions[i10 + a] + l1.t * actions[i11 + a];
      const v = (1.0 - l0.t) * v0 + l0.t * v1;
      out[a] = Math.max(spec.actionLower[a], Math.min(spec.actionUpper[a], v));
    }
    return out;
  }

  if (d === 3) {
    const l0 = locateInAxis(axes[0], x[0]);
    const l1 = locateInAxis(axes[1], x[1]);
    const l2 = locateInAxis(axes[2], x[2]);
    const s0 = strides[0];
    const s1 = strides[1];
    const base = l0.idx * s0 + l1.idx * s1 + l2.idx;
    const i000 = policyOffset + base * m;
    const i001 = policyOffset + (base + 1) * m;
    const i010 = policyOffset + (base + s1) * m;
    const i011 = policyOffset + (base + s1 + 1) * m;
    const i100 = policyOffset + (base + s0) * m;
    const i101 = policyOffset + (base + s0 + 1) * m;
    const i110 = policyOffset + (base + s0 + s1) * m;
    const i111 = policyOffset + (base + s0 + s1 + 1) * m;
    for (let a = 0; a < m; a++) {
      const c00 = (1.0 - l2.t) * actions[i000 + a] + l2.t * actions[i001 + a];
      const c01 = (1.0 - l2.t) * actions[i010 + a] + l2.t * actions[i011 + a];
      const c10 = (1.0 - l2.t) * actions[i100 + a] + l2.t * actions[i101 + a];
      const c11 = (1.0 - l2.t) * actions[i110 + a] + l2.t * actions[i111 + a];
      const c0 = (1.0 - l1.t) * c00 + l1.t * c01;
      const c1 = (1.0 - l1.t) * c10 + l1.t * c11;
      const v = (1.0 - l0.t) * c0 + l0.t * c1;
      out[a] = Math.max(spec.actionLower[a], Math.min(spec.actionUpper[a], v));
    }
    return out;
  }

  // d === 4 ou 5 (interpolação multilinear genérica 2^d vértices)
  const ts = new Float64Array(d);
  let baseNode = 0;
  for (let k = 0; k < d; k++) {
    const loc = locateInAxis(axes[k], x[k]);
    ts[k] = loc.t;
    baseNode += loc.idx * strides[k];
  }
  const nCorners = 1 << d;
  for (let mask = 0; mask < nCorners; mask++) {
    let w = 1.0;
    let nodeOff = baseNode;
    for (let k = 0; k < d; k++) {
      if ((mask >> k) & 1) {
        w *= ts[k];
        nodeOff += strides[k];
      } else {
        w *= 1.0 - ts[k];
      }
    }
    const actOff = policyOffset + nodeOff * m;
    for (let a = 0; a < m; a++) {
      out[a] += w * actions[actOff + a];
    }
  }
  for (let a = 0; a < m; a++) {
    out[a] = Math.max(spec.actionLower[a], Math.min(spec.actionUpper[a], out[a]));
  }
  return out;
}

/**
 * Converte índice linear `nodeIdx` para coordenadas físicas `xOut` nos eixos retilíneos.
 */
function nodeIndexToState(axes, strides, nodeIdx, xOut) {
  let rem = nodeIdx;
  for (let k = 0; k < axes.length; k++) {
    const idx = Math.floor(rem / strides[k]);
    rem -= idx * strides[k];
    xOut[k] = axes[k][idx];
  }
}

/**
 * Constrói população inicial de P políticas nodais sobre a malha:
 *  - Políticas 0..min(P-1, 2*m+1): ações constantes (neutra + extremos por atuador);
 *  - Políticas seguintes: feedback proporcional linear variado em direção ao centro do alvo;
 *  - Demais: combinações suaves aleatórias determinísticas.
 */
function buildInitialGridPopulation(axes, strides, totalNodes, spec, policies, seed) {
  const d = spec.d;
  const m = spec.m;
  const rng = makeRng(seed);
  const pop = new Float32Array(policies * totalNodes * m);
  const x = new Float64Array(d);
  const tgtCenter = new Float64Array(d);
  const stateSpan = new Float64Array(d);
  const actMid = new Float64Array(m);
  const actHalf = new Float64Array(m);

  for (let k = 0; k < d; k++) {
    tgtCenter[k] = 0.5 * (spec.targetLower[k] + spec.targetUpper[k]);
    stateSpan[k] = Math.max(1e-6, 0.5 * (spec.stateUpper[k] - spec.stateLower[k]));
  }
  for (let a = 0; a < m; a++) {
    actMid[a] = 0.5 * (spec.actionLower[a] + spec.actionUpper[a]);
    actHalf[a] = 0.5 * (spec.actionUpper[a] - spec.actionLower[a]);
  }

  for (let p = 0; p < policies; p++) {
    const pOff = p * totalNodes * m;
    // Gera ganhos lineares determinísticos para políticas de feedback
    const K = new Float64Array(m * d);
    for (let a = 0; a < m; a++) {
      for (let k = 0; k < d; k++) {
        K[a * d + k] = (rng() * 2.0 - 1.0) * 1.6;
      }
    }
    const bias = new Float64Array(m);
    for (let a = 0; a < m; a++) bias[a] = (rng() * 2.0 - 1.0) * 0.4;

    for (let j = 0; j < totalNodes; j++) {
      nodeIndexToState(axes, strides, j, x);
      const off = pOff + j * m;
      for (let a = 0; a < m; a++) {
        let uNorm = 0.0;
        if (p === 0) {
          uNorm = 0.0;
        } else if (p === 1) {
          uNorm = -1.0;
        } else if (p === 2) {
          uNorm = 1.0;
        } else if (p <= 2 + 2 * m) {
          const targetAct = Math.floor((p - 3) / 2);
          const sign = (p - 3) % 2 === 0 ? -0.75 : 0.75;
          uNorm = a === targetAct ? sign : 0.0;
        } else {
          let s = bias[a];
          for (let k = 0; k < d; k++) {
            s += K[a * d + k] * ((x[k] - tgtCenter[k]) / stateSpan[k]);
          }
          uNorm = Math.tanh(s);
        }
        const uPhys = actMid[a] + actHalf[a] * uNorm;
        pop[off + a] = Math.fround(
          Math.max(spec.actionLower[a], Math.min(spec.actionUpper[a], uPhys)),
        );
      }
    }
  }
  return pop;
}

/**
 * Prolonga a população de políticas da malha anterior `oldAxes` para a nova malha `newAxes`
 * por interpolação multilinear N-D.
 */
export function prolongGridPopulation(oldAxes, newAxes, oldPop, policies, spec) {
  const { strides: oldStrides, totalNodes: oldTotal } = computeStrides(oldAxes);
  const { strides: newStrides, totalNodes: newTotal } = computeStrides(newAxes);
  const m = spec.m;
  const d = spec.d;
  const newPop = new Float32Array(policies * newTotal * m);
  const x = new Float64Array(d);

  for (let p = 0; p < policies; p++) {
    const oldOff = p * oldTotal * m;
    const newOff = p * newTotal * m;
    for (let j = 0; j < newTotal; j++) {
      nodeIndexToState(newAxes, newStrides, j, x);
      const u = interpPolicyGridND(oldAxes, oldStrides, oldPop, spec, x, oldOff);
      for (let a = 0; a < m; a++) {
        newPop[newOff + j * m + a] = Math.fround(u[a]);
      }
    }
  }
  return newPop;
}

/**
 * Pré-computa as transições de 1 passo para P políticas fixas sobre todos os nós da malha:
 * status: 1=já no alvo, 2=chega ao alvo em 1 passo, 3=saiu/inválido, 0=interior (guarda x_next).
 * Evita reintegrar a dinâmica durante as K varreduras de Bellman!
 */
function buildGridTransitionCache(spec, axes, strides, totalNodes, popActions, policies, substeps, counters) {
  const d = spec.d;
  const m = spec.m;
  const rhsPerStep = 4 * substeps;
  const statusCodes = new Uint8Array(policies * totalNodes);
  const stageCosts = new Float64Array(policies * totalNodes);
  const nextStates = new Float64Array(policies * totalNodes * d);
  const inTarget = new Uint8Array(totalNodes);

  const x = new Float64Array(d);
  const u = new Float64Array(m);

  for (let j = 0; j < totalNodes; j++) {
    nodeIndexToState(axes, strides, j, x);
    if (isInTargetStrictSpec(spec, x, 1.0)) inTarget[j] = 1;
  }

  for (let p = 0; p < policies; p++) {
    const pNodeOff = p * totalNodes;
    const pActOff = p * totalNodes * m;
    for (let j = 0; j < totalNodes; j++) {
      const idx = pNodeOff + j;
      if (inTarget[j]) {
        statusCodes[idx] = 1;
        stageCosts[idx] = 0.0;
        continue;
      }
      nodeIndexToState(axes, strides, j, x);
      for (let a = 0; a < m; a++) u[a] = popActions[pActOff + j * m + a];
      const step = integrateControlPeriodStrict(spec, x, u, substeps, "f64");
      if (counters) {
        counters.bellmanTransitions++;
        counters.dynamicsEvalsTrain += rhsPerStep;
      }
      if (step.status !== "ok" || !isInDomainStrictSpec(spec, step.next)) {
        statusCodes[idx] = 3;
        stageCosts[idx] = Number.POSITIVE_INFINITY;
        continue;
      }
      stageCosts[idx] = step.stageCost;
      if (isInTargetStrictSpec(spec, step.next, 1.0)) {
        statusCodes[idx] = 2;
        continue;
      }
      statusCodes[idx] = 0;
      const nOff = idx * d;
      for (let k = 0; k < d; k++) nextStates[nOff + k] = step.next[k];
    }
  }

  return { inTarget, statusCodes, stageCosts, nextStates };
}

/**
 * Avaliação de políticas por Iteração de Bellman (1 passo, V_old congelado por varredura)
 * sobre a malha retilínea N-D.
 */
function evaluateGridPopulationBellman(
  axes,
  strides,
  totalNodes,
  cache,
  policies,
  { sweeps = 20, dampingAlpha = 0.85, initialValues = null, tolDelta = 1e-4 } = {},
) {
  const d = axes.length;
  const { statusCodes, stageCosts, nextStates } = cache;
  const V = new Float64Array(policies * totalNodes);
  if (initialValues && initialValues.length === policies * totalNodes) {
    V.set(initialValues);
  } else {
    for (let p = 0; p < policies; p++) {
      const pOff = p * totalNodes;
      for (let j = 0; j < totalNodes; j++) {
        V[pOff + j] = statusCodes[pOff + j] === 1 ? 0.0 : 0.5;
      }
    }
  }

  const Vold = new Float64Array(policies * totalNodes);
  const xNext = new Float64Array(d);
  let lastParamDeltaInf = 0.0;
  let sweepsExecuted = 0;

  for (let sw = 0; sw < sweeps; sw++) {
    // Congela V_old para toda a varredura
    Vold.set(V);
    let maxDelta = 0.0;

    for (let p = 0; p < policies; p++) {
      const pOff = p * totalNodes;
      for (let j = 0; j < totalNodes; j++) {
        const idx = pOff + j;
        const sc = statusCodes[idx];
        let target;
        if (sc === 1) {
          target = 0.0;
        } else if (sc === 2) {
          target = harmonicBellmanOp(stageCosts[idx], 0.0);
        } else if (sc === 3) {
          target = 1.0;
        } else {
          const nOff = idx * d;
          for (let k = 0; k < d; k++) xNext[k] = nextStates[nOff + k];
          const vNext = interpScalarGridND(axes, strides, Vold, xNext, pOff);
          target = harmonicBellmanOp(stageCosts[idx], vNext);
        }
        const vNew = (1.0 - dampingAlpha) * Vold[idx] + dampingAlpha * target;
        const diff = Math.abs(vNew - Vold[idx]);
        if (diff > maxDelta) maxDelta = diff;
        V[idx] = vNew;
      }
    }

    lastParamDeltaInf = maxDelta;
    sweepsExecuted = sw + 1;
    if (maxDelta <= tolDelta) break;
  }

  // Calcula resíduo verdadeiro de Bellman r_pi(x) = V(x) - T_pi V(x) por política
  const meanHarmonic = new Float64Array(policies);
  const residualRms = new Float64Array(policies);
  const residualInf = new Float64Array(policies);

  for (let p = 0; p < policies; p++) {
    const pOff = p * totalNodes;
    let sumV = 0.0;
    let sumSq = 0.0;
    let maxR = 0.0;
    for (let j = 0; j < totalNodes; j++) {
      const idx = pOff + j;
      const vCur = V[idx];
      sumV += vCur;
      const sc = statusCodes[idx];
      let target;
      if (sc === 1) target = 0.0;
      else if (sc === 2) target = harmonicBellmanOp(stageCosts[idx], 0.0);
      else if (sc === 3) target = 1.0;
      else {
        const nOff = idx * d;
        for (let k = 0; k < d; k++) xNext[k] = nextStates[nOff + k];
        target = harmonicBellmanOp(stageCosts[idx], interpScalarGridND(axes, strides, V, xNext, pOff));
      }
      const r = Math.abs(vCur - target);
      sumSq += r * r;
      if (r > maxR) maxR = r;
    }
    meanHarmonic[p] = sumV / Math.max(1, totalNodes);
    residualRms[p] = Math.sqrt(sumSq / Math.max(1, totalNodes));
    residualInf[p] = maxR;
  }

  return {
    V,
    sweepsExecuted,
    parameterDeltaInf: lastParamDeltaInf,
    meanHarmonic,
    residualRms,
    residualInf,
  };
}

/**
 * Melhoria gulosa sobre o envelope inferior W_env(x) = min_{p in subset} V_p(x):
 *   Q_p(x_j) = H(g_{p,j}, W_env(x_next_{p,j})), p* = argmin_{p in subset} Q_p(x_j).
 */
function buildGreedyGridPolicy(axes, strides, totalNodes, popActions, V, cache, subsetIndices, m) {
  const d = axes.length;
  const { statusCodes, stageCosts, nextStates } = cache;
  const Wenv = new Float64Array(totalNodes);
  for (let j = 0; j < totalNodes; j++) {
    let mn = 1.0;
    for (let s = 0; s < subsetIndices.length; s++) {
      const v = V[subsetIndices[s] * totalNodes + j];
      if (v < mn) mn = v;
    }
    Wenv[j] = mn;
  }

  const outAction = new Float32Array(totalNodes * m);
  const xNext = new Float64Array(d);
  let sumPopResSq = 0.0;

  for (let j = 0; j < totalNodes; j++) {
    let bestQ = Number.POSITIVE_INFINITY;
    let bestP = subsetIndices[0];
    for (let s = 0; s < subsetIndices.length; s++) {
      const p = subsetIndices[s];
      const idx = p * totalNodes + j;
      const sc = statusCodes[idx];
      let q;
      if (sc === 1) q = 0.0;
      else if (sc === 2) q = harmonicBellmanOp(stageCosts[idx], 0.0);
      else if (sc === 3) q = 1.0;
      else {
        const nOff = idx * d;
        for (let k = 0; k < d; k++) xNext[k] = nextStates[nOff + k];
        const vEnvNext = interpScalarGridND(axes, strides, Wenv, xNext, 0);
        q = harmonicBellmanOp(stageCosts[idx], vEnvNext);
      }
      if (q < bestQ - 1e-13) {
        bestQ = q;
        bestP = p;
      }
    }
    const rPop = Wenv[j] - bestQ;
    sumPopResSq += rPop * rPop;
    const srcOff = (bestP * totalNodes + j) * m;
    const dstOff = j * m;
    for (let a = 0; a < m; a++) outAction[dstOff + a] = popActions[srcOff + a];
  }

  return {
    actions: outAction,
    Wenv,
    popBellmanResidualRms: Math.sqrt(sumPopResSq / Math.max(1, totalNodes)),
  };
}

/**
 * Seleciona novos nós (bissecção de intervalos) nos eixos retilíneos para refinamento adaptativo
 * com base na variação local de `eliteValues` e no resíduo de Bellman por nó.
 */
export function refineAdaptiveAxesND(
  axes,
  strides,
  eliteValues,
  nodeResiduals,
  { tolerance = 0.02, maxNodes = GRID_EPI_MAX_NODES, refineFraction = 0.35 } = {},
) {
  const d = axes.length;
  const totalNodes = eliteValues.length;
  const axisErrors = axes.map((ax) => new Float64Array(Math.max(1, ax.length - 1)));
  const coords = new Int32Array(d);

  // Acumula erro local (gradiente de valor + resíduo de Bellman) por intervalo de cada eixo
  for (let j = 0; j < totalNodes; j++) {
    let rem = j;
    for (let k = 0; k < d; k++) {
      coords[k] = Math.floor(rem / strides[k]);
      rem -= coords[k] * strides[k];
    }
    const vCur = eliteValues[j];
    const rCur = nodeResiduals[j];
    for (let k = 0; k < d; k++) {
      const ik = coords[k];
      if (ik + 1 < axes[k].length) {
        const jNext = j + strides[k];
        const vDiff = Math.abs(eliteValues[jNext] - vCur);
        const indicator = 0.6 * vDiff + 0.4 * Math.max(rCur, nodeResiduals[jNext]);
        if (indicator > axisErrors[k][ik]) axisErrors[k][ik] = indicator;
      }
    }
  }

  // Encontra o maior indicador global
  let maxIndicator = 0.0;
  for (let k = 0; k < d; k++) {
    for (let i = 0; i < axisErrors[k].length; i++) {
      if (axisErrors[k][i] > maxIndicator) maxIndicator = axisErrors[k][i];
    }
  }

  if (maxIndicator <= tolerance) {
    return {
      axes,
      refined: false,
      maxIndicator,
      addedKnots: 0,
      reason: "tolerance_met",
    };
  }

  // Ordena intervalos candidatos acima da tolerância por indicador decrescente
  const candidates = [];
  for (let k = 0; k < d; k++) {
    for (let i = 0; i < axisErrors[k].length; i++) {
      if (axisErrors[k][i] > tolerance) {
        candidates.push({ axis: k, interval: i, score: axisErrors[k][i] });
      }
    }
  }
  candidates.sort((a, b) => b.score - a.score);

  const selectedByAxis = axes.map(() => new Set());
  const counts = axes.map((ax) => ax.length);
  const maxNew = Math.max(1, Math.ceil(candidates.length * refineFraction));
  let added = 0;

  for (let c = 0; c < candidates.length && added < maxNew; c++) {
    const { axis, interval } = candidates[c];
    const nextTotal = counts.reduce((acc, n, idx) => acc * (idx === axis ? n + 1 : n), 1);
    if (nextTotal > maxNodes) continue;
    selectedByAxis[axis].add(interval);
    counts[axis]++;
    added++;
  }

  if (added === 0) {
    return {
      axes,
      refined: false,
      maxIndicator,
      addedKnots: 0,
      reason: "node_budget_reached",
    };
  }

  const newAxes = axes.map((ax, k) => {
    const picks = selectedByAxis[k];
    if (picks.size === 0) return Float64Array.from(ax);
    const merged = [];
    for (let i = 0; i < ax.length; i++) {
      merged.push(ax[i]);
      if (picks.has(i) && i + 1 < ax.length) {
        merged.push(0.5 * (ax[i] + ax[i + 1]));
      }
    }
    return Float64Array.from(merged);
  });

  return {
    axes: newAxes,
    refined: true,
    maxIndicator,
    addedKnots: added,
    reason: "refined",
  };
}

/**
 * Executa o EPI em malha (uniforme ou adaptativa) sobre um problema personalizado do usuário
 * (`EpiUserProblemInput`), utilizando exclusivamente Iteração de Bellman de 1 passo
 * (`counters.training_full_rollouts === 0`).
 */
export async function solveGridEPI({
  userProblem,
  gridKind = "uniform",
  nodesPerAxis = null,
  policies = 12,
  generations = 6,
  evalSweeps = 20,
  dampingAlpha = 0.85,
  mutationRate = 0.2,
  mutationSigma = 0.25,
  nSwitchParents = 2,
  seed = 12345,
  substeps = 4,
  adaptiveTolerance = 0.02,
  maxRefinements = 2,
  maxNodes = 16384,
  maxMemoryBytes = 64 * 1024 * 1024,
  signal = null,
  onProgress = null,
}) {
  const t0 = performance.now();
  const spec = isUserAstSpec(userProblem) ? userProblem : createUserProblemSpec(userProblem);
  const d = spec.d;
  const m = spec.m;

  if (gridKind !== "uniform" && gridKind !== "adaptive") {
    throw new RangeError(`gridKind inválido: "${gridKind}". Use "uniform" ou "adaptive".`);
  }
  const maxAllowedDim = gridKind === "adaptive" ? GRID_EPI_ADAPTIVE_MAX_DIM : GRID_EPI_MAX_DIM;
  if (d < 1 || d > maxAllowedDim) {
    throw new RangeError(
      gridKind === "adaptive"
        ? `EPI em malha adaptativa suporta 1 a ${GRID_EPI_ADAPTIVE_MAX_DIM} estados (recebido d=${d}). Para 4 ou 5 estados use malha uniforme; para 6+ estados use o modo sem malha.`
        : `EPI em malha uniforme suporta 1 a ${GRID_EPI_MAX_DIM} estados (recebido d=${d}). Para 6+ estados use o modo sem malha.`,
    );
  }

  const defaultPerAxis =
    gridKind === "adaptive"
      ? d === 1
        ? 17
        : d === 2
          ? 9
          : 5
      : d === 1
        ? 33
        : d === 2
          ? 15
          : d === 3
            ? 7
            : 5;

  const initCounts = Array.from({ length: d }, (_, k) => {
    const raw = Array.isArray(nodesPerAxis) ? nodesPerAxis[k] : nodesPerAxis;
    const c = Number.isFinite(raw) ? Math.max(3, Math.round(raw)) : defaultPerAxis;
    return gridKind === "adaptive" ? Math.min(c, d === 3 ? 7 : 15) : c;
  });

  let axes = initCounts.map((n, k) => buildUniformAxis(spec.stateLower[k], spec.stateUpper[k], n));
  let { strides, totalNodes } = computeStrides(axes);

  const initialBytes = estimateGridEpiBytes({ totalNodes, policies, m, d });
  if (totalNodes > maxNodes || initialBytes > maxMemoryBytes) {
    throw new RangeError(
      `Malha inicial (${totalNodes} nós, ${(initialBytes / 1048576).toFixed(2)} MiB) excede o orçamento (${maxNodes} nós / ${(maxMemoryBytes / 1048576).toFixed(2)} MiB).`,
    );
  }

  const rng = makeRng(seed + 7331);
  const counters = {
    dynamicsEvalsTrain: 0,
    bellmanTransitions: 0,
    training_full_rollouts: 0,
    gating_full_rollouts: 0,
  };

  const totalStages = gridKind === "adaptive" ? Math.max(1, Math.min(5, Math.round(maxRefinements) + 1)) : 1;
  let popActions = buildInitialGridPopulation(axes, strides, totalNodes, spec, policies, seed);
  let eliteActions = Float32Array.from(popActions.subarray(0, totalNodes * m));
  let eliteValues = new Float64Array(totalNodes).fill(1.0);
  let eliteMeanHarmonic = 1.0;
  let eliteResidualRms = 1.0;
  let lastPopResidualRms = 1.0;
  let lastParamDeltaInf = 0.0;
  let peakBytes = initialBytes;
  let acceptedGenerations = 0;

  const history = [];
  const refinementStages = [];
  let globalGen = 0;

  for (let stage = 0; stage < totalStages; stage++) {
    if (signal?.aborted) throw new DOMException("Cancelado", "AbortError");
    const stageGens =
      gridKind === "adaptive"
        ? Math.max(2, Math.ceil(generations / totalStages))
        : generations;

    let stageV = null;
    for (let g = 0; g < stageGens; g++) {
      if (signal?.aborted) throw new DOMException("Cancelado", "AbortError");
      globalGen++;

      // 1. Cache de transições de 1 passo da população fixa
      const cache = buildGridTransitionCache(
        spec,
        axes,
        strides,
        totalNodes,
        popActions,
        policies,
        substeps,
        counters,
      );

      // 2. Avaliação iterativa de Bellman (V_old congelado, 0 rollouts)
      const evalRes = evaluateGridPopulationBellman(axes, strides, totalNodes, cache, policies, {
        sweeps: evalSweeps,
        dampingAlpha,
        initialValues: stageV,
      });
      stageV = evalRes.V;
      lastParamDeltaInf = evalRes.parameterDeltaInf;

      // 3. Melhoria gulosa sobre o envelope inferior de toda a população
      const allIdx = Array.from({ length: policies }, (_, i) => i);
      const greedy = buildGreedyGridPolicy(
        axes,
        strides,
        totalNodes,
        popActions,
        evalRes.V,
        cache,
        allIdx,
        m,
      );
      lastPopResidualRms = greedy.popBellmanResidualRms;

      // 4. Reavalia a política gulosa elite via FPE de 1 passo
      const eliteCache = buildGridTransitionCache(
        spec,
        axes,
        strides,
        totalNodes,
        greedy.actions,
        1,
        substeps,
        counters,
      );
      const eliteEval = evaluateGridPopulationBellman(axes, strides, totalNodes, eliteCache, 1, {
        sweeps: evalSweeps,
        dampingAlpha,
        initialValues: greedy.Wenv,
      });

      // Também compara o melhor indivíduo direto da população
      let bestPop = 0;
      for (let p = 1; p < policies; p++) {
        if (evalRes.meanHarmonic[p] < evalRes.meanHarmonic[bestPop]) bestPop = p;
      }

      const candMean = eliteEval.meanHarmonic[0];
      const bestPopMean = evalRes.meanHarmonic[bestPop];
      let accepted = false;
      let acceptMode = "keep";

      if (candMean <= bestPopMean && candMean < eliteMeanHarmonic - 1e-6) {
        eliteActions = greedy.actions;
        eliteValues = eliteEval.V;
        eliteMeanHarmonic = candMean;
        eliteResidualRms = eliteEval.residualRms[0];
        accepted = true;
        acceptMode = "grid_bellman_elite";
        acceptedGenerations++;
      } else if (bestPopMean < eliteMeanHarmonic - 1e-6) {
        eliteActions = Float32Array.from(
          popActions.subarray(bestPop * totalNodes * m, (bestPop + 1) * totalNodes * m),
        );
        eliteValues = Float64Array.from(
          evalRes.V.subarray(bestPop * totalNodes, (bestPop + 1) * totalNodes),
        );
        eliteMeanHarmonic = bestPopMean;
        eliteResidualRms = evalRes.residualRms[bestPop];
        accepted = true;
        acceptMode = "grid_bellman_pop_best";
        acceptedGenerations++;
      } else if (globalGen === 1) {
        eliteActions = greedy.actions;
        eliteValues = eliteEval.V;
        eliteMeanHarmonic = candMean;
        eliteResidualRms = eliteEval.residualRms[0];
        accepted = true;
        acceptMode = "grid_init";
        acceptedGenerations++;
      }

      // 5. Evolução da população: elitismo + cruzamento Bellman (2/3 pais) + mutação limitada
      const ranked = allIdx.slice().sort((a, b) => evalRes.meanHarmonic[a] - evalRes.meanHarmonic[b]);
      const nextPop = new Float32Array(policies * totalNodes * m);
      nextPop.set(eliteActions, 0);

      let slot = 1;
      for (let r = 0; r < ranked.length && slot < Math.min(3, policies); r++) {
        const idx = ranked[r];
        nextPop.set(
          popActions.subarray(idx * totalNodes * m, (idx + 1) * totalNodes * m),
          slot * totalNodes * m,
        );
        slot++;
      }

      const topPool = Math.max(nSwitchParents, Math.min(policies, Math.ceil(policies / 2)));
      const nCross = Math.max(1, Math.floor((policies - slot) / 2));
      for (let c = 0; c < nCross && slot < policies; c++) {
        const parents = [];
        while (parents.length < Math.min(nSwitchParents, topPool)) {
          const pick = ranked[Math.floor(rng() * topPool)];
          if (!parents.includes(pick)) parents.push(pick);
        }
        const child = buildGreedyGridPolicy(
          axes,
          strides,
          totalNodes,
          popActions,
          evalRes.V,
          cache,
          parents,
          m,
        );
        nextPop.set(child.actions, slot * totalNodes * m);
        slot++;
      }

      while (slot < policies) {
        const pA = ranked[Math.floor(rng() * topPool)];
        const pB = ranked[Math.floor(rng() * topPool)];
        const mix = 0.25 + 0.5 * rng();
        const dst = slot * totalNodes * m;
        const offA = pA * totalNodes * m;
        const offB = pB * totalNodes * m;
        for (let j = 0; j < totalNodes; j++) {
          for (let a = 0; a < m; a++) {
            const k = j * m + a;
            let val = mix * popActions[offA + k] + (1.0 - mix) * popActions[offB + k];
            if (rng() < mutationRate) {
              const half = 0.5 * (spec.actionUpper[a] - spec.actionLower[a]);
              const gauss = (rng() + rng() + rng() - 1.5) * 1.414213562;
              val += mutationSigma * half * gauss;
            }
            nextPop[dst + k] = Math.fround(
              Math.max(spec.actionLower[a], Math.min(spec.actionUpper[a], val)),
            );
          }
        }
        slot++;
      }
      popActions = nextPop;

      const recoveredPhys =
        eliteMeanHarmonic < 0.999 ? eliteMeanHarmonic / (1.0 - eliteMeanHarmonic) : Number.POSITIVE_INFINITY;
      history.push({
        gen: globalGen,
        stage: stage + 1,
        nodes: totalNodes,
        bestMeanV: eliteMeanHarmonic,
        champMeanV: eliteMeanHarmonic,
        champMeanPhys: recoveredPhys,
        champArrival: 0,
        accepted,
        acceptMode,
        parameterDeltaInf: lastParamDeltaInf,
        policyBellmanResidualRms: eliteResidualRms,
        popBellmanResidualRms: lastPopResidualRms,
      });

      onProgress?.({
        stage: "training",
        generation: globalGen,
        totalGenerations: gridKind === "adaptive" ? totalStages * stageGens : generations,
        elapsedMs: performance.now() - t0,
        accepted,
        championPhysicalCost: recoveredPhys,
        championHarmonicCost: eliteMeanHarmonic,
        championArrivalRate: 0,
        message: `EPI Malha ${gridKind === "adaptive" ? `Adaptativa (estágio ${stage + 1}/${totalStages}, ${totalNodes} nós)` : `Uniforme (${totalNodes} nós)`} · Geração ${globalGen} · Vbar=${eliteMeanHarmonic.toFixed(4)} · r_pi=${eliteResidualRms.toFixed(4)}`,
      });
    }

    // Calcula resíduo nodal da elite no fim do estágio (usado no indicador adaptativo)
    const nodeResiduals = new Float64Array(totalNodes);
    const stageEliteCache = buildGridTransitionCache(
      spec,
      axes,
      strides,
      totalNodes,
      eliteActions,
      1,
      substeps,
      counters,
    );
    const xNextTmp = new Float64Array(d);
    for (let j = 0; j < totalNodes; j++) {
      const sc = stageEliteCache.statusCodes[j];
      let tgt;
      if (sc === 1) tgt = 0.0;
      else if (sc === 2) tgt = harmonicBellmanOp(stageEliteCache.stageCosts[j], 0.0);
      else if (sc === 3) tgt = 1.0;
      else {
        for (let k = 0; k < d; k++) xNextTmp[k] = stageEliteCache.nextStates[j * d + k];
        tgt = harmonicBellmanOp(
          stageEliteCache.stageCosts[j],
          interpScalarGridND(axes, strides, eliteValues, xNextTmp, 0),
        );
      }
      nodeResiduals[j] = Math.abs(eliteValues[j] - tgt);
    }

    refinementStages.push({
      stage: stage + 1,
      axisLengths: axes.map((a) => a.length),
      totalNodes,
      eliteMeanHarmonic,
      eliteResidualRms,
    });

    // Refinamento adaptativo entre estágios
    if (gridKind === "adaptive" && stage + 1 < totalStages) {
      const ref = refineAdaptiveAxesND(axes, strides, eliteValues, nodeResiduals, {
        tolerance: adaptiveTolerance,
        maxNodes,
      });
      refinementStages[refinementStages.length - 1].refinementDecision = ref.reason;
      refinementStages[refinementStages.length - 1].maxIndicator = ref.maxIndicator;
      refinementStages[refinementStages.length - 1].addedKnots = ref.addedKnots;
      if (!ref.refined) break;

      const nextGeom = computeStrides(ref.axes);
      const nextBytes = estimateGridEpiBytes({
        totalNodes: nextGeom.totalNodes,
        policies,
        m,
        d,
      });
      if (nextBytes > maxMemoryBytes) {
        refinementStages[refinementStages.length - 1].refinementDecision = "memory_budget_reached";
        break;
      }
      peakBytes = Math.max(peakBytes, nextBytes);
      popActions = prolongGridPopulation(axes, ref.axes, popActions, policies, spec);
      eliteActions = prolongGridPopulation(axes, ref.axes, eliteActions, 1, spec);
      // Prolonga eliteValues para a nova malha
      const nextEliteV = new Float64Array(nextGeom.totalNodes);
      const xTmp = new Float64Array(d);
      for (let j = 0; j < nextGeom.totalNodes; j++) {
        nodeIndexToState(ref.axes, nextGeom.strides, j, xTmp);
        nextEliteV[j] = interpScalarGridND(axes, strides, eliteValues, xTmp, 0);
      }
      eliteValues = nextEliteV;
      axes = ref.axes;
      strides = nextGeom.strides;
      totalNodes = nextGeom.totalNodes;
    }
  }

  const controller = {
    schema: GRID_EPI_CONTROLLER_SCHEMA,
    kernelVersion: GRID_EPI_KERNEL_VERSION,
    executionBackend: "cpu_grid_bellman",
    evaluationMode: "fitted_bellman",
    gridKind,
    spec,
    specHash: computeSpecHash(spec),
    d,
    m,
    axes,
    strides,
    totalNodes,
    eliteActions,
    eliteValues,
    refinementStages,
  };

  return {
    controller,
    totalMs: performance.now() - t0,
    estimatedBytes: peakBytes,
    acceptedGenerations,
    eliteMeanHarmonic,
    eliteResidualRms,
    lastPopResidualRms,
    lastParamDeltaInf,
    history,
    counters,
  };
}

/**
 * Simula uma trajetória em malha fechada usando o controlador EPI em malha (interpolação multilinear).
 */
export function simulateGridEpiEpisode(
  controller,
  x0,
  {
    substeps = null,
    staySteps = 0,
    stayTolFactor = 1.05,
    stayObjectiveMode = "admissibility_only",
  } = {},
) {
  const spec = controller.spec;
  const d = spec.d;
  const m = spec.m;
  const H = spec.horizonSteps;
  const sub = substeps ?? spec.substeps ?? 4;
  const dt = spec.dt;

  let x = Float64Array.from(x0);
  const t0 = performance.now();
  const times = [0];
  const states = [Array.from(x)];
  const actions = [];

  let status = "timeout";
  let failureReason = null;
  let physicalCost = 0.0;
  let arrivalStep = null;
  let consecutiveTarget = 0;
  let consecutiveTol = 0;
  let stayStrict = staySteps <= 0 ? null : false;
  let stayTolerated = staySteps <= 0 ? null : false;
  let controlTV = 0.0;
  let prevU = null;
  let stepsExecuted = 0;

  if (!isFiniteVector(x, d) || !isInDomainStrictSpec(spec, x)) {
    status = "out_of_domain";
    failureReason = "initial_state_out_of_domain";
  } else if (isInTargetStrictSpec(spec, x, 1.0) && staySteps <= 0) {
    status = "arrived";
    arrivalStep = 0;
  }

  if (status === "timeout") {
    const maxSteps = H + Math.max(0, staySteps);
    for (let k = 0; k < maxSteps; k++) {
      const u = interpPolicyGridND(
        controller.axes,
        controller.strides,
        controller.eliteActions,
        spec,
        x,
        0,
      );
      if (prevU) {
        for (let a = 0; a < m; a++) controlTV += Math.abs(u[a] - prevU[a]);
      }
      prevU = Float64Array.from(u);

      const step = integrateControlPeriodStrict(spec, x, u, sub, "f64");
      stepsExecuted = k + 1;
      actions.push(Array.from(u));

      if (step.status === "invalid" || !step.next || !isFiniteVector(step.next, d)) {
        status = "numeric_failure";
        failureReason = step.reason ?? "non_finite_step";
        physicalCost = Number.POSITIVE_INFINITY;
        break;
      }

      x = step.next;
      times.push((k + 1) * dt);
      states.push(Array.from(x));

      if (step.status === "exit" || !isInDomainStrictSpec(spec, x)) {
        status = "out_of_domain";
        failureReason = step.reason ?? "domain_exit";
        physicalCost = Number.POSITIVE_INFINITY;
        break;
      }

      const inStay = arrivalStep !== null;
      if (!inStay || stayObjectiveMode === "include_stay_cost") {
        physicalCost += step.stageCost;
      }

      const inTarget = isInTargetStrictSpec(spec, x, 1.0);
      const inTargetTol = isInTargetStrictSpec(spec, x, stayTolFactor);
      if (arrivalStep === null && inTarget) {
        arrivalStep = k + 1;
        if (staySteps <= 0) {
          status = "arrived";
          break;
        }
        consecutiveTarget = 0;
        consecutiveTol = 0;
      } else if (arrivalStep !== null && staySteps > 0) {
        if (inTarget) consecutiveTarget++;
        if (inTargetTol) consecutiveTol++;
        if (k + 1 - arrivalStep >= staySteps) {
          stayStrict = consecutiveTarget >= staySteps;
          stayTolerated = consecutiveTol >= staySteps;
          status = "arrived";
          break;
        }
      }

      if (arrivalStep === null && k + 1 >= H) {
        status = "timeout";
        break;
      }
    }
  }

  const outcome = classifyOutcome({
    status,
    stayStrict,
    stayTolerated,
    reason: failureReason,
  });

  return {
    status,
    outcome,
    arrived: status === "arrived",
    cost: Number.isFinite(physicalCost) ? physicalCost : null,
    steps: stepsExecuted,
    stayStrict,
    stayTolerated,
    controlTotalVariation: controlTV,
    elapsedMs: performance.now() - t0,
    times,
    states,
    actions,
    violatedConstraints:
      status === "out_of_domain"
        ? ["domain_exit"]
        : status === "numeric_failure"
          ? ["numeric_failure"]
          : [],
  };
}

export function serializeGridEpiController(controller) {
  return {
    schema: GRID_EPI_CONTROLLER_SCHEMA,
    kernelVersion: controller.kernelVersion,
    executionBackend: controller.executionBackend,
    evaluationMode: "fitted_bellman",
    gridKind: controller.gridKind,
    specHash: controller.specHash,
    spec: serializeUserProblemSpec(controller.spec),
    d: controller.d,
    m: controller.m,
    axes: controller.axes.map((a) => Array.from(a)),
    totalNodes: controller.totalNodes,
    eliteActions: Array.from(controller.eliteActions),
    eliteValues: Array.from(controller.eliteValues),
    refinementStages: controller.refinementStages ?? [],
  };
}

export function deserializeGridEpiController(jsonObj) {
  if (!jsonObj || jsonObj.schema !== GRID_EPI_CONTROLLER_SCHEMA) {
    throw new Error(
      `Schema de controlador EPI em malha inválido: esperado "${GRID_EPI_CONTROLLER_SCHEMA}", recebido "${jsonObj?.schema}".`,
    );
  }
  const spec = deserializeUserProblemSpec(jsonObj.spec);
  const axes = jsonObj.axes.map((a) => Float64Array.from(a));
  const { strides, totalNodes } = computeStrides(axes);
  if (totalNodes !== jsonObj.totalNodes) {
    throw new RangeError("Contagem de nós inconsistente no controlador EPI em malha.");
  }
  return {
    schema: GRID_EPI_CONTROLLER_SCHEMA,
    kernelVersion: jsonObj.kernelVersion ?? GRID_EPI_KERNEL_VERSION,
    executionBackend: jsonObj.executionBackend ?? "cpu_grid_bellman",
    evaluationMode: "fitted_bellman",
    gridKind: jsonObj.gridKind === "adaptive" ? "adaptive" : "uniform",
    spec,
    specHash: jsonObj.specHash ?? computeSpecHash(spec),
    d: spec.d,
    m: spec.m,
    axes,
    strides,
    totalNodes,
    eliteActions: Float32Array.from(jsonObj.eliteActions),
    eliteValues: Float64Array.from(jsonObj.eliteValues),
    refinementStages: Array.isArray(jsonObj.refinementStages) ? jsonObj.refinementStages : [],
  };
}
