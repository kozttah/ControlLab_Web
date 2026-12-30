/**
 * Camada 1 — EPI sem malha com Avaliação Iterativa de Bellman Projetada (Fitted Policy Evaluation)
 * e Métricas Verdadeiras de Resíduo (WP-EPI-27).
 *
 * Arquitetura rigorosamente separada de rollouts completos:
 *  - Este módulo NÃO importa nem invoca `evaluateTrajectoryStrict`.
 *  - `training_full_rollouts` é estruturalmente 0 em toda a Camada 1.
 *  - Avaliação das políticas usa exclusivamente transições de 1 passo:
 *      y_ij = H(g_ij, Vbar_{i,old}(x_next))  com W_old congelado,
 *      W_new = M_proj * Y  (mínimos quadrados regularizados via projeção compartilhada),
 *      W <- (1 - alpha) W_old + alpha W_new.
 *  - Cache temporário das transições (u_ij, x_next, g_ij, phi(x_next)) para cada política fixa
 *    evita reintegrar a dinâmica durante as K varreduras de avaliação (com controle de memória).
 *  - Separa explicitamente:
 *      * `parameterDeltaInf` = max |w_new - w_old|
 *      * `deltaV` = Vbar_new(x) - Vbar_old(x)
 *      * `policyBellmanResidual` = Vbar_pi(x) - T_pi Vbar_pi(x)
 *      * `populationBellmanResidual` = W_env(x) - T_pop W_env(x)
 *  - Suporta tanto execução WebGPU em lote (quando `device` é fornecido) quanto execução
 *    vetorial FP64/FP32 em JavaScript (para oráculo, testes Node e sistemas pequenos).
 *
 * Referência científica: Campos, Neto & Macharet (arXiv:2403.16859), versão mono-objetivo.
 */

import {
  MESHFREE_PROBLEMS,
  buildInitialTheta,
  buildProjectionMatrix,
  createSharedBasis,
  evalBasisF64,
  sampleStates,
} from "./meshfree.mjs";
import {
  evalBasisFP32,
  integrateControlPeriodStrict,
  isInDomainStrictSpec,
  isInTargetStrictSpec,
} from "./strict_rollout.mjs";
import {
  buildUserInitialTheta,
  createUserProblemSpec,
  denormalizeAction,
  isUserAstSpec,
  normalizeState,
  normalizeStateF32,
  sampleUserStates,
} from "./user_problem_contract.mjs";

const f32 = Math.fround;

export const BELLMAN_EPI_KERNEL_VERSION = "epi27-fitted-bellman-fpe-v1";
export const EVALUATION_MODES = Object.freeze(["fitted_bellman", "rollout_regression"]);

/**
 * Operador harmônico canônico:
 *   H(g, v) = (v + (1 - v) * g) / (1 + (1 - v) * g)
 * com guardas para v >= 1 (saturação) ou g não finito.
 */
export function harmonicBellmanOp(g, v) {
  if (!Number.isFinite(g) || g < 0 || !Number.isFinite(v)) return 1.0;
  const vc = v <= 0 ? 0 : v >= 1 ? 1 : v;
  if (vc >= 1.0) return 1.0;
  const oneMinusV = 1.0 - vc;
  const num = vc + oneMinusV * g;
  const den = 1.0 + oneMinusV * g;
  if (!Number.isFinite(num) || !Number.isFinite(den) || den <= 0) return 1.0;
  const res = num / den;
  return res <= 0 ? 0 : res >= 1 ? 1 : res;
}

/**
 * Cria especificação canônica do integrador duplo 2D (referência clássica conhecida)
 * usando o contrato `epi-user-problem/1.0` (AST -> WGSL + oráculo FP64).
 */
export function createDoubleIntegratorUserSpec({
  dt = 0.15,
  horizonSteps = 40,
  targetRadius = 0.12,
  cost = {
    constant: 0.25,
    q: [
      [1.0, 0.0],
      [0.0, 0.5],
    ],
    r: [[0.2]],
  },
} = {}) {
  return createUserProblemSpec({
    id: "double_integrator_2x1",
    label: "Integrador Duplo 2D (referência conhecida)",
    states: [
      { name: "x1", lower: -1.0, upper: 1.0, unit: "m" },
      { name: "x2", lower: -1.0, upper: 1.0, unit: "m/s" },
    ],
    actions: [{ name: "u", lower: -1.0, upper: 1.0, unit: "m/s^2" }],
    dynamics: ["x2", "u"],
    target: {
      lower: [-targetRadius, -targetRadius],
      upper: [targetRadius, targetRadius],
    },
    cost,
    dt,
    horizonSteps,
    substeps: 4,
  });
}

function makeRng(seed) {
  let s = (seed >>> 0) || 1;
  return () => {
    s = (Math.imul(s, 1664525) + 1013904223) >>> 0;
    return s / 4294967296;
  };
}

function evalBasisForSpec(spec, basis, xPhys, precision = "f64") {
  const userAst = isUserAstSpec(spec);
  if (precision === "f32") {
    const z = userAst ? normalizeStateF32(spec, xPhys) : Float32Array.from(xPhys, f32);
    return evalBasisFP32(z, basis);
  }
  const z = userAst ? normalizeState(spec, xPhys) : xPhys;
  return evalBasisF64(z, basis);
}

function evalActionFromPhi(spec, theta, thetaOffset, phi, B, m, precision = "f64") {
  const userAst = isUserAstSpec(spec);
  const aNorm = precision === "f32" ? new Float32Array(m) : new Float64Array(m);
  for (let c = 0; c < m; c++) {
    let acc = 0;
    for (let b = 0; b < B; b++) {
      acc += theta[thetaOffset + b * m + c] * phi[b];
    }
    const clamped = acc < -1 ? -1 : acc > 1 ? 1 : acc;
    aNorm[c] = precision === "f32" ? f32(clamped) : clamped;
  }
  if (userAst) {
    return denormalizeAction(spec, aNorm, precision);
  }
  return aNorm;
}

export function evalCriticFromPhi(w, wOffset, phi, B, precision = "f64") {
  let acc = 0;
  for (let b = 0; b < B; b++) {
    acc += w[wOffset + b] * phi[b];
  }
  const v = acc <= 0 ? 0 : acc >= 1 ? 1 : acc;
  return precision === "f32" ? f32(v) : v;
}

function summarizeResiduals(absValues, signedValues, { saturatedCount = 0, infeasibleCount = 0, totalCount = 0 } = {}) {
  const n = absValues.length;
  if (n === 0) {
    return {
      count: 0,
      totalCount,
      infNorm: 0,
      rms: 0,
      meanAbs: 0,
      meanSigned: 0,
      p50: 0,
      p95: 0,
      saturatedCount,
      infeasibleCount,
    };
  }
  let infNorm = 0;
  let sumSq = 0;
  let sumAbs = 0;
  let sumSigned = 0;
  for (let i = 0; i < n; i++) {
    const a = absValues[i];
    if (a > infNorm) infNorm = a;
    sumSq += a * a;
    sumAbs += a;
    sumSigned += signedValues[i];
  }
  const sorted = Float64Array.from(absValues).sort();
  const q = (p) => sorted[Math.min(n - 1, Math.max(0, Math.floor(p * (n - 1))))];
  return {
    count: n,
    totalCount,
    infNorm,
    rms: Math.sqrt(sumSq / n),
    meanAbs: sumAbs / n,
    meanSigned: sumSigned / n,
    p50: q(0.5),
    p95: q(0.95),
    saturatedCount,
    infeasibleCount,
  };
}

/**
 * Pré-computa e armazena em cache as transições de 1 passo e `phi(x_next)` para
 * P políticas fixas sobre N estados de colocação X.
 *
 * Evita reintegrar a dinâmica a cada varredura k=1..K do Fitted Policy Evaluation (§10).
 * Se o cache exceder `maxCacheBytes`, cai automaticamente para avaliação sem cache de PhiNext.
 */
export function buildFixedPolicyTransitionCache(
  spec,
  basis,
  thetaPacked,
  P,
  states,
  N,
  {
    substeps = 4,
    precision = "f64",
    maxCacheBytes = 16 * 1024 * 1024,
    counters = null,
  } = {},
) {
  const { d, m } = spec;
  const B = basis.B;
  const actorLen = B * m;
  const rhsPerStep = 4 * substeps;

  // Pré-calcula Phi(X) compartilhado (N x B) — independente da política!
  const phiX = new Float64Array(N * B);
  const inTarget = new Uint8Array(N);
  const xTmp = new Float64Array(d);
  for (let j = 0; j < N; j++) {
    for (let k = 0; k < d; k++) xTmp[k] = states[j * d + k];
    inTarget[j] = isInTargetStrictSpec(spec, xTmp, 1.0) ? 1 : 0;
    const phi = evalBasisForSpec(spec, basis, xTmp, precision);
    for (let b = 0; b < B; b++) phiX[j * B + b] = phi[b];
  }

  // Decide se armazenamos Phi(x_next) em cache (P * N * B * 4 bytes em Float32)
  const estPhiNextBytes = P * N * B * 4;
  const cachePhiNext = estPhiNextBytes <= maxCacheBytes;
  const stageCosts = new Float64Array(P * N);
  // statusCode: 0 = ok_inside_domain, 1 = target_origin, 2 = target_next, 3 = domain_exit, 4 = invalid_transition
  const statusCodes = new Uint8Array(P * N);
  const nextStates = cachePhiNext ? null : new Float64Array(P * N * d);
  const phiNext = cachePhiNext ? new Float32Array(P * N * B) : null;

  const phiRow = new Float64Array(B);
  for (let p = 0; p < P; p++) {
    const thOff = p * actorLen;
    for (let j = 0; j < N; j++) {
      const idx = p * N + j;
      if (inTarget[j]) {
        statusCodes[idx] = 1;
        stageCosts[idx] = 0;
        continue;
      }
      for (let k = 0; k < d; k++) xTmp[k] = states[j * d + k];
      for (let b = 0; b < B; b++) phiRow[b] = phiX[j * B + b];
      const u = evalActionFromPhi(spec, thetaPacked, thOff, phiRow, B, m, precision);
      if (counters) counters.actorEvals++;

      const stepRes = integrateControlPeriodStrict(spec, xTmp, u, substeps, precision);
      if (counters) {
        counters.dynamicsEvalsTrain += rhsPerStep;
        counters.bellmanTransitions++;
      }

      if (stepRes.status === "invalid") {
        statusCodes[idx] = 4;
        stageCosts[idx] = Number.POSITIVE_INFINITY;
        continue;
      }
      if (stepRes.status === "exit" || !isInDomainStrictSpec(spec, stepRes.next)) {
        statusCodes[idx] = 3;
        stageCosts[idx] = Number.POSITIVE_INFINITY;
        continue;
      }
      stageCosts[idx] = stepRes.stageCost;
      if (isInTargetStrictSpec(spec, stepRes.next, 1.0)) {
        statusCodes[idx] = 2;
        continue;
      }
      statusCodes[idx] = 0;
      if (cachePhiNext) {
        const phiN = evalBasisForSpec(spec, basis, stepRes.next, precision);
        const off = idx * B;
        for (let b = 0; b < B; b++) phiNext[off + b] = f32(phiN[b]);
      } else {
        const off = idx * d;
        for (let k = 0; k < d; k++) nextStates[off + k] = stepRes.next[k];
      }
    }
  }

  return {
    P,
    N,
    B,
    d,
    m,
    phiX,
    inTarget,
    stageCosts,
    statusCodes,
    cachePhiNext,
    phiNext,
    nextStates,
    estimatedCacheBytes: phiX.byteLength + stageCosts.byteLength + statusCodes.byteLength + (phiNext ? phiNext.byteLength : nextStates.byteLength),
  };
}

/**
 * Executa K varreduras de Fitted Policy Evaluation (FPE) para P políticas fixas
 * usando o cache de transições de 1 passo e a matriz de projeção compartilhada M_proj (B x N).
 *
 * Para cada varredura k:
 *  1. Congela W_old (snapshot antes do laço sobre os N estados).
 *  2. Calcula y_ij = T_{pi_i} Vbar_{i,old}(x_j) (1 passo!).
 *  3. Resolve W_new = M_proj * Y (mínimos quadrados regularizados).
 *  4. Atualiza W <- (1 - alpha) W_old + alpha W_new.
 *  5. Registra separadamente `parameterDeltaInf` (max |w_new - w_old|), `deltaV` e
 *     resíduo verdadeiro de Bellman `policyBellmanResidual`.
 */
export function runFittedPolicyEvaluation(
  spec,
  basis,
  cache,
  Mproj,
  {
    sweeps = 12,
    dampingAlpha = 0.65,
    initialW = null,
    precision = "f64",
    tolParam = 1e-4,
    tolBellmanRms = 1e-4,
    counters = null,
  } = {},
) {
  const { P, N, B, d, phiX, stageCosts, statusCodes, cachePhiNext, phiNext, nextStates } = cache;
  const W = new Float64Array(P * B);
  if (initialW && initialW.length === P * B) {
    for (let i = 0; i < P * B; i++) {
      W[i] = Number.isFinite(initialW[i]) ? initialW[i] : 0;
    }
  } else {
    // Inicialização neutra Vbar = 0.5 (J = 1.0) evita viés otimista de inicialização em 0
    for (let p = 0; p < P; p++) {
      W[p * B] = 0.5;
    }
  }
  const Wold = new Float64Array(P * B);
  const Wnew = new Float64Array(P * B);
  const targets = new Float64Array(N);
  const xNextTmp = new Float64Array(d);
  const phiNextTmp = new Float64Array(B);

  let lastParamDeltaInf = 0;
  let lastDeltaVStats = null;
  let sweepsExecuted = 0;
  const sweepTrace = [];

  for (let sw = 0; sw < sweeps; sw++) {
    // 1. Congela W_old para toda a varredura
    Wold.set(W);
    let maxParamDelta = 0;

    for (let p = 0; p < P; p++) {
      const wOff = p * B;
      // 2. Constrói alvos de Bellman com Wold congelado
      for (let j = 0; j < N; j++) {
        const idx = p * N + j;
        const sc = statusCodes[idx];
        if (sc === 1) {
          targets[j] = 0.0;
        } else if (sc === 2) {
          targets[j] = harmonicBellmanOp(stageCosts[idx], 0.0);
        } else if (sc === 3 || sc === 4) {
          targets[j] = 1.0;
        } else {
          let vNext = 0;
          if (cachePhiNext) {
            const pOff = idx * B;
            for (let b = 0; b < B; b++) vNext += Wold[wOff + b] * phiNext[pOff + b];
          } else {
            const sOff = idx * d;
            for (let k = 0; k < d; k++) xNextTmp[k] = nextStates[sOff + k];
            const phiN = evalBasisForSpec(spec, basis, xNextTmp, precision);
            for (let b = 0; b < B; b++) vNext += Wold[wOff + b] * phiN[b];
          }
          if (counters) counters.criticEvals++;
          vNext = vNext <= 0 ? 0 : vNext >= 1 ? 1 : vNext;
          targets[j] = harmonicBellmanOp(stageCosts[idx], vNext);
        }
      }

      // 3. Projeção regularizada W_new = M_proj (B x N) * targets (N)
      for (let b = 0; b < B; b++) {
        let acc = 0;
        const mOff = b * N;
        for (let j = 0; j < N; j++) acc += Mproj[mOff + j] * targets[j];
        const wn = Number.isFinite(acc) ? acc : Wold[wOff + b];
        Wnew[wOff + b] = wn;
        const updated = (1.0 - dampingAlpha) * Wold[wOff + b] + dampingAlpha * wn;
        const finalW = precision === "f32" ? f32(updated) : updated;
        W[wOff + b] = finalW;
        const diff = Math.abs(finalW - Wold[wOff + b]);
        if (diff > maxParamDelta) maxParamDelta = diff;
      }
    }

    sweepsExecuted = sw + 1;
    lastParamDeltaInf = maxParamDelta;

    // Mede deltaV(x) = Vbar_new(x) - Vbar_old(x) no campeão/índice 0 (ou média da população)
    const dvAbs = new Float64Array(N);
    const dvSigned = new Float64Array(N);
    for (let j = 0; j < N; j++) {
      let vOld = 0;
      let vNew = 0;
      const xOff = j * B;
      for (let b = 0; b < B; b++) {
        vOld += Wold[b] * phiX[xOff + b];
        vNew += W[b] * phiX[xOff + b];
      }
      vOld = vOld <= 0 ? 0 : vOld >= 1 ? 1 : vOld;
      vNew = vNew <= 0 ? 0 : vNew >= 1 ? 1 : vNew;
      dvSigned[j] = vNew - vOld;
      dvAbs[j] = Math.abs(vNew - vOld);
    }
    lastDeltaVStats = summarizeResiduals(dvAbs, dvSigned, { totalCount: N });
    sweepTrace.push({
      sweep: sw + 1,
      parameterDeltaInf: maxParamDelta,
      deltaVInf: lastDeltaVStats.infNorm,
      deltaVRms: lastDeltaVStats.rms,
    });

    if (maxParamDelta <= tolParam && lastDeltaVStats.rms <= tolBellmanRms) {
      break;
    }
  }

  // Calcula resíduo verdadeiro de Bellman r_pi(x) = Vbar_pi(x) - T_pi Vbar_pi(x)
  // para cada indivíduo nos pontos de colocação
  const perPolicyResiduals = new Array(P);
  for (let p = 0; p < P; p++) {
    const wOff = p * B;
    const absRes = new Float64Array(N);
    const signedRes = new Float64Array(N);
    let saturated = 0;
    let infeasible = 0;
    for (let j = 0; j < N; j++) {
      const idx = p * N + j;
      const xOff = j * B;
      let vCur = 0;
      for (let b = 0; b < B; b++) vCur += W[wOff + b] * phiX[xOff + b];
      vCur = vCur <= 0 ? 0 : vCur >= 1 ? 1 : vCur;
      if (vCur >= 1 - 1e-6) saturated++;

      const sc = statusCodes[idx];
      let target;
      if (sc === 1) {
        target = 0.0;
      } else if (sc === 2) {
        target = harmonicBellmanOp(stageCosts[idx], 0.0);
      } else if (sc === 3 || sc === 4) {
        target = 1.0;
        infeasible++;
      } else {
        let vNext = 0;
        if (cachePhiNext) {
          const pOff = idx * B;
          for (let b = 0; b < B; b++) vNext += W[wOff + b] * phiNext[pOff + b];
        } else {
          const sOff = idx * d;
          for (let k = 0; k < d; k++) xNextTmp[k] = nextStates[sOff + k];
          const phiN = evalBasisForSpec(spec, basis, xNextTmp, precision);
          for (let b = 0; b < B; b++) vNext += W[wOff + b] * phiN[b];
        }
        vNext = vNext <= 0 ? 0 : vNext >= 1 ? 1 : vNext;
        target = harmonicBellmanOp(stageCosts[idx], vNext);
      }
      const r = vCur - target;
      signedRes[j] = r;
      absRes[j] = Math.abs(r);
    }
    perPolicyResiduals[p] = summarizeResiduals(absRes, signedRes, {
      saturatedCount: saturated,
      infeasibleCount: infeasible,
      totalCount: N,
    });
  }

  return {
    W,
    WF32: Float32Array.from(W, f32),
    sweepsExecuted,
    parameterDeltaInf: lastParamDeltaInf,
    deltaV: lastDeltaVStats,
    perPolicyResiduals,
    sweepTrace,
  };
}

/**
 * Avalia métricas de Bellman sobre um conjunto INDEPENDENTE de estados (ex.: X_val):
 *  - fitness_i = mean_j Vbar_i(x_j) (média harmônica)
 *  - custo físico recuperado médio (sobre estados não saturados)
 *  - resíduo verdadeiro de avaliação de política r_pi(x) = Vbar_i(x) - T_{pi_i} Vbar_i(x)
 *  - resíduo verdadeiro de melhoria da população r_pop(x) = W_env(x) - T_pop W_env(x)
 *
 * ZERO rollouts completos (apenas transições de 1 passo).
 */
export function evaluateBellmanDiagnosticsOnStates(
  spec,
  basis,
  thetaPacked,
  W,
  P,
  states,
  count,
  { substeps = 4, precision = "f64", counters = null } = {},
) {
  const { d, m } = spec;
  const B = basis.B;
  const actorLen = B * m;
  const rhsPerStep = 4 * substeps;

  const meanHarmonic = new Float64Array(P);
  const meanRecoveredPhysical = new Float64Array(P);
  const unsaturatedCounts = new Int32Array(P);
  const saturatedCounts = new Int32Array(P);
  const infeasibleCounts = new Int32Array(P);

  const policyAbs = Array.from({ length: P }, () => new Float64Array(count));
  const policySigned = Array.from({ length: P }, () => new Float64Array(count));

  const popAbs = new Float64Array(count);
  const popSigned = new Float64Array(count);
  let popSaturated = 0;
  let popInfeasible = 0;

  const x = new Float64Array(d);
  const vAtX = new Float64Array(P);

  for (let j = 0; j < count; j++) {
    for (let k = 0; k < d; k++) x[k] = states[j * d + k];
    const inTgt = isInTargetStrictSpec(spec, x, 1.0);
    const phiX = evalBasisForSpec(spec, basis, x, precision);

    let wEnvX = 1.0;
    for (let p = 0; p < P; p++) {
      const v = inTgt ? 0.0 : evalCriticFromPhi(W, p * B, phiX, B, precision);
      if (counters) counters.criticEvals++;
      vAtX[p] = v;
      if (v < wEnvX) wEnvX = v;
      meanHarmonic[p] += v;
      if (v >= 1 - 1e-6) {
        saturatedCounts[p]++;
      } else {
        meanRecoveredPhysical[p] += v / (1.0 - v);
        unsaturatedCounts[p]++;
      }
    }
    if (wEnvX >= 1 - 1e-6) popSaturated++;

    let bestPopQ = 1.0;
    let anyFeasible = false;

    for (let p = 0; p < P; p++) {
      let tPiV;
      let qPop;
      if (inTgt) {
        tPiV = 0.0;
        qPop = 0.0;
        anyFeasible = true;
      } else {
        const u = evalActionFromPhi(spec, thetaPacked, p * actorLen, phiX, B, m, precision);
        if (counters) counters.actorEvals++;
        const stepRes = integrateControlPeriodStrict(spec, x, u, substeps, precision);
        if (counters) {
          counters.dynamicsEvalsTrain += rhsPerStep;
          counters.bellmanTransitions++;
        }
        if (stepRes.status !== "ok" || !isInDomainStrictSpec(spec, stepRes.next)) {
          tPiV = 1.0;
          qPop = 1.0;
          infeasibleCounts[p]++;
        } else if (isInTargetStrictSpec(spec, stepRes.next, 1.0)) {
          tPiV = harmonicBellmanOp(stepRes.stageCost, 0.0);
          qPop = tPiV;
          anyFeasible = true;
        } else {
          anyFeasible = true;
          const phiNext = evalBasisForSpec(spec, basis, stepRes.next, precision);
          const vNextOwn = evalCriticFromPhi(W, p * B, phiNext, B, precision);
          let wEnvNext = 1.0;
          for (let q = 0; q < P; q++) {
            const vq = evalCriticFromPhi(W, q * B, phiNext, B, precision);
            if (vq < wEnvNext) wEnvNext = vq;
          }
          if (counters) counters.criticEvals += P + 1;
          tPiV = harmonicBellmanOp(stepRes.stageCost, vNextOwn);
          qPop = harmonicBellmanOp(stepRes.stageCost, wEnvNext);
        }
      }
      const rPi = vAtX[p] - tPiV;
      policySigned[p][j] = rPi;
      policyAbs[p][j] = Math.abs(rPi);
      if (qPop < bestPopQ) bestPopQ = qPop;
    }

    if (!anyFeasible) popInfeasible++;
    const rPop = wEnvX - bestPopQ;
    popSigned[j] = rPop;
    popAbs[j] = Math.abs(rPop);
  }

  const perPolicy = new Array(P);
  for (let p = 0; p < P; p++) {
    meanHarmonic[p] /= Math.max(1, count);
    meanRecoveredPhysical[p] =
      unsaturatedCounts[p] > 0 ? meanRecoveredPhysical[p] / unsaturatedCounts[p] : Number.POSITIVE_INFINITY;
    perPolicy[p] = {
      meanHarmonic: meanHarmonic[p],
      meanRecoveredPhysical: meanRecoveredPhysical[p],
      unsaturatedCount: unsaturatedCounts[p],
      bellmanResidual: summarizeResiduals(policyAbs[p], policySigned[p], {
        saturatedCount: saturatedCounts[p],
        infeasibleCount: infeasibleCounts[p],
        totalCount: count,
      }),
    };
  }

  return {
    meanHarmonic,
    meanRecoveredPhysical,
    perPolicy,
    populationBellmanResidual: summarizeResiduals(popAbs, popSigned, {
      saturatedCount: popSaturated,
      infeasibleCount: popInfeasible,
      totalCount: count,
    }),
  };
}

/**
 * Constrói a política gulosa por Bellman (Policy Switching sobre o envelope de um subconjunto
 * de índices `subsetIndices`) e projeta sobre a base funcional compartilhada via `Mproj`.
 */
export function buildGreedyBellmanPolicy(
  spec,
  basis,
  thetaPacked,
  W,
  subsetIndices,
  states,
  N,
  Mproj,
  { substeps = 4, precision = "f64", counters = null } = {},
) {
  const { d, m } = spec;
  const B = basis.B;
  const actorLen = B * m;
  const userAst = isUserAstSpec(spec);
  const rhsPerStep = 4 * substeps;
  const targetActionsNorm = new Float64Array(N * m);
  const chosenOwners = new Int32Array(N);
  const x = new Float64Array(d);

  for (let j = 0; j < N; j++) {
    for (let k = 0; k < d; k++) x[k] = states[j * d + k];
    const inTgt = isInTargetStrictSpec(spec, x, 1.0);
    const phiX = evalBasisForSpec(spec, basis, x, precision);
    let bestQ = Number.POSITIVE_INFINITY;
    let bestActor = subsetIndices[0];
    let bestUNorm = new Float64Array(m);

    for (let si = 0; si < subsetIndices.length; si++) {
      const p = subsetIndices[si];
      const uNorm = new Float64Array(m);
      for (let c = 0; c < m; c++) {
        let acc = 0;
        for (let b = 0; b < B; b++) acc += thetaPacked[p * actorLen + b * m + c] * phiX[b];
        uNorm[c] = acc < -1 ? -1 : acc > 1 ? 1 : acc;
      }
      if (counters) counters.actorEvals++;

      let qVal;
      if (inTgt) {
        qVal = 0.0;
      } else {
        const uPhys = userAst ? denormalizeAction(spec, uNorm, precision) : uNorm;
        const stepRes = integrateControlPeriodStrict(spec, x, uPhys, substeps, precision);
        if (counters) {
          counters.dynamicsEvalsTrain += rhsPerStep;
          counters.bellmanTransitions++;
        }
        if (stepRes.status !== "ok" || !isInDomainStrictSpec(spec, stepRes.next)) {
          qVal = 1.0;
        } else if (isInTargetStrictSpec(spec, stepRes.next, 1.0)) {
          qVal = harmonicBellmanOp(stepRes.stageCost, 0.0);
        } else {
          const phiNext = evalBasisForSpec(spec, basis, stepRes.next, precision);
          // Envelope restrito ao subconjunto de pais/candidatos (§5.2, §5.4)
          let wEnvNext = 1.0;
          for (let qIdx = 0; qIdx < subsetIndices.length; qIdx++) {
            const q = subsetIndices[qIdx];
            const vq = evalCriticFromPhi(W, q * B, phiNext, B, precision);
            if (vq < wEnvNext) wEnvNext = vq;
          }
          if (counters) counters.criticEvals += subsetIndices.length;
          qVal = harmonicBellmanOp(stepRes.stageCost, wEnvNext);
        }
      }
      if (qVal < bestQ - 1e-13) {
        bestQ = qVal;
        bestActor = p;
        bestUNorm = uNorm;
      }
    }
    chosenOwners[j] = bestActor;
    for (let c = 0; c < m; c++) targetActionsNorm[j * m + c] = bestUNorm[c];
  }

  // Projeta ação gulosa sobre a base funcional compartilhada: Theta_elite = M_proj * U
  const projectedTheta = new Float32Array(actorLen);
  for (let b = 0; b < B; b++) {
    const mOff = b * N;
    for (let c = 0; c < m; c++) {
      let acc = 0;
      for (let j = 0; j < N; j++) acc += Mproj[mOff + j] * targetActionsNorm[j * m + c];
      projectedTheta[b * m + c] = f32(Number.isFinite(acc) ? acc : 0);
    }
  }
  return { projectedTheta, chosenOwners, targetActionsNorm };
}

/**
 * Treinador completo da Camada 1 — EPI sem malha baseado exclusivamente em
 * Avaliação Iterativa de Bellman Projetada (Fitted Policy Evaluation).
 *
 * ZERO rollouts completos no treinamento, fitness ou aceitação da elite
 * (`counters.training_full_rollouts === 0`).
 *
 * Quando `device` (GPUDevice WebGPU) é passado, utiliza-o para aceleração em lote
 * respeitando o orçamento de memória; quando `device === null`, executa diretamente
 * em FP64/FP32 CPU com exatamente a mesma formulação matemática.
 */
export async function solveBellmanEPI(
  device,
  {
    problem = null,
    userProblem = null,
    spec: specOption = null,
    basisType = "elm",
    hiddenUnits = 24,
    collocationPoints = 384,
    validationPoints = 96,
    policies = 16,
    generations = 8,
    evalSweeps = 12,
    dampingAlpha = 0.65,
    ridge = 1e-3,
    rate = 0.2,
    sigma = 0.25,
    nSwitchParents = 2,
    seed = 12345,
    substeps = 4,
    precision = "f64",
    warmStartCritics = true,
    maxResidualForAcceptance = 0.25,
    maxCacheBytes = 16 * 1024 * 1024,
    signal = null,
    onProgress = null,
  } = {},
) {
  const t0 = performance.now();
  let spec;
  if (specOption !== null && specOption !== undefined) {
    spec = specOption;
  } else if (userProblem !== null && userProblem !== undefined) {
    spec = isUserAstSpec(userProblem) ? userProblem : createUserProblemSpec(userProblem);
  } else if (typeof problem === "string") {
    if (problem === "double_integrator_2x1") {
      spec = createDoubleIntegratorUserSpec();
    } else if (Object.prototype.hasOwnProperty.call(MESHFREE_PROBLEMS, problem)) {
      spec = MESHFREE_PROBLEMS[problem];
    } else {
      throw new RangeError(`Problema desconhecido em solveBellmanEPI: ${problem}`);
    }
  } else if (problem && typeof problem === "object") {
    spec = isUserAstSpec(problem) ? problem : createUserProblemSpec(problem);
  } else {
    spec = MESHFREE_PROBLEMS.coupled_6x2;
  }

  const userAst = isUserAstSpec(spec);
  const { d, m } = spec;
  const basis = createSharedBasis(d, hiddenUnits, basisType, seed);
  const B = basis.B;
  const actorLen = B * m;

  // Conjuntos independentes de colocação e validação (sem sobreposição de sementes)
  const collSample = userAst
    ? sampleUserStates(spec, collocationPoints, seed + 101, 0.85)
    : null;
  const valSample = userAst
    ? sampleUserStates(spec, validationPoints, seed + 202, 0.85)
    : null;
  const X = userAst
    ? collSample.physicalF64
    : sampleStates(d, collocationPoints, seed + 101, 0.85, spec.targetRadius);
  const XnormF32 = userAst ? collSample.normalizedF32 : Float32Array.from(X, f32);
  const Xval = userAst
    ? valSample.physicalF64
    : sampleStates(d, validationPoints, seed + 202, 0.85, spec.targetRadius);

  const { MprojF32 } = buildProjectionMatrix(XnormF32, collocationPoints, basis, ridge);
  const Mproj = Float64Array.from(MprojF32);

  // População inicial (preserva inicialização canônica)
  let popTheta = userAst
    ? buildUserInitialTheta(spec, B, policies, seed + 303, 1.0)
    : buildInitialTheta(spec, B, policies, seed + 303, 1.0);
  const initialTheta = Float32Array.from(popTheta.subarray(0, actorLen));

  const counters = {
    dynamicsEvalsTrain: 0,
    bellmanTransitions: 0,
    training_full_rollouts: 0,
    validation_full_rollouts: 0,
    gating_full_rollouts: 0,
    criticEvals: 0,
    actorEvals: 0,
  };

  // Avalia a campeã inicial por Fitted Policy Evaluation (ZERO rollouts)
  let incTheta = Float32Array.from(initialTheta);
  const initCache = buildFixedPolicyTransitionCache(spec, basis, incTheta, 1, X, collocationPoints, {
    substeps,
    precision,
    maxCacheBytes,
    counters,
  });
  const initFpe = runFittedPolicyEvaluation(spec, basis, initCache, Mproj, {
    sweeps: evalSweeps,
    dampingAlpha,
    precision,
    counters,
  });
  let incW = Float64Array.from(initFpe.W);
  let incValDiag = evaluateBellmanDiagnosticsOnStates(
    spec,
    basis,
    incTheta,
    incW,
    1,
    Xval,
    validationPoints,
    { substeps, precision, counters },
  );
  let incFitness = incValDiag.meanHarmonic[0];
  let incValResidualRms = incValDiag.perPolicy[0].bellmanResidual.rms;

  const rng = makeRng(seed + 777);
  const history = [];
  const historicalChampionThetas = [Float32Array.from(incTheta)];
  const historicalChampionWs = [Float32Array.from(incW, f32)];
  let prevPopW = null;
  let preservedSlotMask = new Uint8Array(policies);
  let lastEvaluatedTheta = null;
  let lastEvaluatedW = null;
  let lastPopCollocationResiduals = null;
  let lastPopValidationDiag = null;
  let peakCacheBytes = initCache.estimatedCacheBytes;
  const allIndices = Array.from({ length: policies }, (_, i) => i);

  for (let g = 0; g < generations; g++) {
    if (signal?.aborted) {
      throw new DOMException("Treinamento EPI Bellman cancelado", "AbortError");
    }

    // Garante que o slot 0 da população contém a campeã atual (elitismo)
    popTheta.set(incTheta, 0);
    preservedSlotMask[0] = 1;

    // Warm-start seletivo de críticos apenas para slots preservados (não alterados)
    let warmW = null;
    if (warmStartCritics && prevPopW) {
      warmW = new Float64Array(policies * B);
      warmW.set(incW, 0);
      for (let p = 1; p < policies; p++) {
        if (preservedSlotMask[p]) {
          warmW.set(prevPopW.subarray(p * B, (p + 1) * B), p * B);
        }
      }
    }

    // 1. Fitted Policy Evaluation simultânea de toda a população (1 passo + cache)
    const popCache = buildFixedPolicyTransitionCache(
      spec,
      basis,
      popTheta,
      policies,
      X,
      collocationPoints,
      { substeps, precision, maxCacheBytes, counters },
    );
    if (popCache.estimatedCacheBytes > peakCacheBytes) {
      peakCacheBytes = popCache.estimatedCacheBytes;
    }

    const popFpe = runFittedPolicyEvaluation(spec, basis, popCache, Mproj, {
      sweeps: evalSweeps,
      dampingAlpha,
      initialW: warmW,
      precision,
      counters,
    });
    const popW = popFpe.W;
    prevPopW = Float64Array.from(popW);
    lastPopCollocationResiduals = popFpe.perPolicyResiduals;

    // Atualiza o crítico da campeã a partir do slot 0
    incW = Float64Array.from(popW.subarray(0, B));

    // 2. Diagnóstico independente na validação (fitness Bellman + r_pi + r_pop; ZERO rollouts)
    const popValDiag = evaluateBellmanDiagnosticsOnStates(
      spec,
      basis,
      popTheta,
      popW,
      policies,
      Xval,
      validationPoints,
      { substeps, precision, counters },
    );
    lastPopValidationDiag = popValDiag;
    incFitness = popValDiag.meanHarmonic[0];
    incValResidualRms = popValDiag.perPolicy[0].bellmanResidual.rms;

    // 3. Construção da elite gulosa por Bellman sobre o envelope da população (§5.2–§5.3)
    const eliteBuild = buildGreedyBellmanPolicy(
      spec,
      basis,
      popTheta,
      popW,
      allIndices,
      X,
      collocationPoints,
      Mproj,
      { substeps, precision, counters },
    );

    // Testa projeção direta (beta=1.0), amortecida (beta=0.5) e melhor indivíduo direto da população
    const candidateSpecs = [
      { label: "bellman_elite_proj", theta: eliteBuild.projectedTheta },
      {
        label: "bellman_elite_damped_0.5",
        theta: Float32Array.from(eliteBuild.projectedTheta, (v, i) => f32(0.5 * v + 0.5 * incTheta[i])),
      },
    ];
    let bestPopIdx = 0;
    for (let p = 1; p < policies; p++) {
      if (popValDiag.meanHarmonic[p] < popValDiag.meanHarmonic[bestPopIdx]) {
        bestPopIdx = p;
      }
    }
    if (bestPopIdx > 0) {
      candidateSpecs.push({
        label: "bellman_pop_best",
        theta: Float32Array.from(popTheta.subarray(bestPopIdx * actorLen, (bestPopIdx + 1) * actorLen)),
      });
    }

    // Reavalia o crítico de cada candidato por Fitted Policy Evaluation (§5.3) e decide aceitação
    // exclusivamente por Bellman (ZERO rollouts completos!)
    let accepted = false;
    let acceptMode = "rejected";
    let bestCandFitness = incFitness;
    let bestCandTheta = null;
    let bestCandW = null;
    let bestCandResRms = incValResidualRms;

    for (const cand of candidateSpecs) {
      const cCache = buildFixedPolicyTransitionCache(
        spec,
        basis,
        cand.theta,
        1,
        X,
        collocationPoints,
        { substeps, precision, maxCacheBytes, counters },
      );
      const cFpe = runFittedPolicyEvaluation(spec, basis, cCache, Mproj, {
        sweeps: evalSweeps,
        dampingAlpha,
        precision,
        counters,
      });
      const cVal = evaluateBellmanDiagnosticsOnStates(
        spec,
        basis,
        cand.theta,
        cFpe.W,
        1,
        Xval,
        validationPoints,
        { substeps, precision, counters },
      );
      const cFit = cVal.meanHarmonic[0];
      const cResRms = cVal.perPolicy[0].bellmanResidual.rms;
      const cInfeasible = cVal.perPolicy[0].bellmanResidual.infeasibleCount;
      const incInfeasible = popValDiag.perPolicy[0].bellmanResidual.infeasibleCount;

      // Critério de proteção baseado em Bellman: exige melhoria na média harmônica de validação,
      // sem aumentar estados inviáveis de 1 passo e com resíduo de Bellman confiável.
      const residualTrustworthy =
        Number.isFinite(cResRms) && cResRms <= Math.max(maxResidualForAcceptance, incValResidualRms * 1.5 + 0.05);
      if (
        Number.isFinite(cFit) &&
        cFit < bestCandFitness - 1e-6 &&
        cInfeasible <= incInfeasible &&
        residualTrustworthy
      ) {
        bestCandFitness = cFit;
        bestCandTheta = cand.theta;
        bestCandW = Float64Array.from(cFpe.W);
        bestCandResRms = cResRms;
        accepted = true;
        acceptMode = cand.label;
      }
    }

    if (accepted && bestCandTheta && bestCandW) {
      incTheta = Float32Array.from(bestCandTheta);
      incW = Float64Array.from(bestCandW);
      incFitness = bestCandFitness;
      incValResidualRms = bestCandResRms;
      historicalChampionThetas.push(Float32Array.from(incTheta));
      historicalChampionWs.push(Float32Array.from(incW, f32));
    }

    // Preserva o último estado avaliado antes do último breed (para construção do arquivo MoE)
    if (g === generations - 1) {
      lastEvaluatedTheta = Float32Array.from(popTheta);
      lastEvaluatedW = Float32Array.from(popW, f32);
      // Garante que o slot 0 tem a campeã final e seu crítico Bellman
      lastEvaluatedTheta.set(incTheta, 0);
      lastEvaluatedW.set(Float32Array.from(incW, f32), 0);
    }

    // 4. Cruzamento e mutação para próxima geração (§5.4)
    const ranked = allIndices
      .slice()
      .sort((a, b) => popValDiag.meanHarmonic[a] - popValDiag.meanHarmonic[b]);
    const nextPop = new Float32Array(policies * actorLen);
    const nextPreserved = new Uint8Array(policies);

    // Slot 0: campeã (elitismo)
    nextPop.set(incTheta, 0);
    nextPreserved[0] = 1;

    // Slots 1..2: preservação dos melhores especialistas diversos da população
    let writeSlot = 1;
    for (let r = 0; r < ranked.length && writeSlot < Math.min(3, policies); r++) {
      const idx = ranked[r];
      if (idx === 0) continue;
      nextPop.set(popTheta.subarray(idx * actorLen, (idx + 1) * actorLen), writeSlot * actorLen);
      nextPreserved[writeSlot] = 1;
      writeSlot++;
    }

    // Cruzamento Bellman restrito a 2 ou 3 pais (metade dos slots restantes)
    const nSwitchSlots = Math.max(1, Math.floor((policies - writeSlot) / 2));
    const topPoolSize = Math.max(nSwitchParents, Math.min(policies, Math.ceil(policies / 2)));
    for (let s = 0; s < nSwitchSlots && writeSlot < policies; s++) {
      const parents = [];
      while (parents.length < Math.min(nSwitchParents, topPoolSize)) {
        const pick = ranked[Math.floor(rng() * topPoolSize)];
        if (!parents.includes(pick)) parents.push(pick);
      }
      const child = buildGreedyBellmanPolicy(
        spec,
        basis,
        popTheta,
        popW,
        parents,
        X,
        collocationPoints,
        Mproj,
        { substeps, precision, counters },
      );
      nextPop.set(child.projectedTheta, writeSlot * actorLen);
      nextPreserved[writeSlot] = 0;
      writeSlot++;
    }

    // Cruzamento aritmético + mutação gaussiana limitada nos demais slots
    while (writeSlot < policies) {
      const pA = ranked[Math.floor(rng() * topPoolSize)];
      const pB = ranked[Math.floor(rng() * topPoolSize)];
      const alphaMix = 0.25 + 0.5 * rng();
      const dstOff = writeSlot * actorLen;
      const offA = pA * actorLen;
      const offB = pB * actorLen;
      for (let i = 0; i < actorLen; i++) {
        let val = alphaMix * popTheta[offA + i] + (1.0 - alphaMix) * popTheta[offB + i];
        if (rng() < rate) {
          // Box-Muller aproximado (soma de 3 uniformes)
          const gauss = (rng() + rng() + rng() - 1.5) * 1.414213562;
          val += sigma * gauss;
        }
        nextPop[dstOff + i] = f32(Math.max(-4.0, Math.min(4.0, val)));
      }
      nextPreserved[writeSlot] = 0;
      writeSlot++;
    }

    popTheta = nextPop;
    preservedSlotMask = nextPreserved;

    const champCollRes = popFpe.perPolicyResiduals[0];
    const champValRes = popValDiag.perPolicy[0].bellmanResidual;
    const entry = {
      generation: g + 1,
      accepted,
      acceptMode,
      parameterDeltaInf: popFpe.parameterDeltaInf,
      deltaVInf: popFpe.deltaV.infNorm,
      deltaVRms: popFpe.deltaV.rms,
      sweepsExecuted: popFpe.sweepsExecuted,
      champFitnessHarmonic: incFitness,
      champRecoveredPhysical: popValDiag.perPolicy[0].meanRecoveredPhysical,
      collocationPolicyResidual: champCollRes,
      validationPolicyResidual: champValRes,
      validationPopResidual: popValDiag.populationBellmanResidual,
      // Aliases de compatibilidade para gráficos existentes
      gen: g + 1,
      incMeanHarmonic: incFitness,
      incMeanPhysical: popValDiag.perPolicy[0].meanRecoveredPhysical,
    };
    history.push(entry);

    if (typeof onProgress === "function") {
      onProgress({
        stage: "train",
        generation: g + 1,
        totalGenerations: generations,
        accepted,
        acceptMode,
        incArrivals: validationPoints - champValRes.saturatedCount,
        validationPoints,
        incMeanPhysical: entry.champRecoveredPhysical,
        incMeanHarmonic: incFitness,
        acceptedGenerations: history.filter((h) => h.accepted).length,
        elapsedMs: performance.now() - t0,
      });
    }
  }

  return {
    evaluationMode: "fitted_bellman",
    criticTrainingSource: "fitted_bellman",
    kernelVersion: BELLMAN_EPI_KERNEL_VERSION,
    executionBackend: "cpu_fpe",
    problem: spec.name ?? spec.id,
    dynamicSource: userAst ? "user_ast_wgsl" : "builtin_chain",
    d,
    m,
    basisType,
    hiddenUnits,
    B,
    collocationPoints,
    validationPoints,
    policies,
    generations,
    evalSweeps,
    dampingAlpha,
    ridge,
    rate,
    sigma,
    nSwitchParents,
    seed,
    precision,
    totalMs: performance.now() - t0,
    estimatedBytes: peakCacheBytes,
    acceptedGenerations: history.filter((h) => h.accepted).length,
    rejectedGenerations: history.filter((h) => !h.accepted).length,
    finalFitnessHarmonic: incFitness,
    finalRecoveredPhysical: history.at(-1)?.champRecoveredPhysical ?? Number.POSITIVE_INFINITY,
    finalBellmanResidual: history.at(-1)?.validationPolicyResidual ?? null,
    finalPopBellmanResidual: history.at(-1)?.validationPopResidual ?? null,
    history,
    basis,
    spec,
    initialTheta,
    finalTheta: incTheta,
    finalW: Float32Array.from(incW, f32),
    finalWF64: Float64Array.from(incW),
    counters: { ...counters },
    archiveSnapshot: {
      criticSource: "fitted_bellman",
      lastEvaluatedTheta,
      lastEvaluatedW,
      historicalChampionThetas,
      historicalChampionWs,
      collocationStates: Float64Array.from(X),
      validationStates: Float64Array.from(Xval),
      lastPopCollocationResiduals,
      lastPopValidationDiag,
      projectionMatrixShape: [B, collocationPoints],
      ridge,
      rate,
      sigma,
      policies,
    },
  };
}
