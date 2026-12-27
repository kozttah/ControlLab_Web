/**
 * Avaliador estrito em malha fechada (f64 e f32) para N0/N1/N2.
 *
 * Preserva intacto o `evaluateTestSetF64` de `meshfree.mjs` (paridade histórica EPI-16)
 * e implementa guardas estritas conforme adendo do supervisor:
 *  - estado finito e dimensão exata `d` antes de qualquer teste de alvo/domínio;
 *  - ação finita e dimensão exata `m` em cada passo;
 *  - chegada explícita (`isInTargetStrict` jamais retorna true para NaN);
 *  - custo físico finito e não negativo;
 *  - suporte a horizonte restante configurável (`remainingSteps`) sem reinicialização;
 *  - suporte a execução f64 (referência) e f32 (paridade com aritmética WebGPU).
 */
import { evalBasisF64 } from "./meshfree.mjs";
import {
  isUserAstSpec,
  normalizeState,
  normalizeStateF32,
  denormalizeAction,
} from "./user_problem_contract.mjs";

const f32 = Math.fround;

function rhsMF64(x, u, d, m, chainMode) {
  const out = new Float64Array(d);
  const L = d / m;
  if (chainMode === 1) {
    for (let c = 0; c < m; c++) {
      const base = 2 * c;
      out[base] = x[base + 1] + 0.08 * Math.sin(x[(base + 2) % d]);
      out[base + 1] = u[c];
    }
    return out;
  }
  for (let c = 0; c < m; c++) {
    const base = c * L;
    const neigh = ((c + 1) % m) * L;
    for (let j = 0; j < L - 1; j++) {
      out[base + j] =
        -0.55 * x[base + j] +
        0.55 * x[base + j + 1] +
        (j === 0 ? 0.12 * Math.sin(x[neigh]) : 0);
    }
    out[base + L - 1] = -0.55 * x[base + L - 1] + u[c];
  }
  return out;
}

function costRateMF64(x, u, spec) {
  let x2 = 0;
  let u2 = 0;
  for (let k = 0; k < spec.d; k++) x2 += x[k] * x[k];
  for (let c = 0; c < spec.m; c++) u2 += u[c] * u[c];
  return (
    spec.costParams[0] +
    spec.costParams[1] * (x2 / spec.d) +
    spec.costParams[2] * (u2 / spec.m)
  );
}

export function isFiniteVector(v, expectedLen) {
  if (!v || typeof v.length !== "number" || v.length !== expectedLen) return false;
  for (let i = 0; i < expectedLen; i++) {
    if (!Number.isFinite(v[i])) return false;
  }
  return true;
}

export function isInTargetStrict(x, d, radius) {
  if (!isFiniteVector(x, d) || !Number.isFinite(radius) || radius < 0) return false;
  for (let k = 0; k < d; k++) {
    if (!(Math.abs(x[k]) <= radius)) return false;
  }
  return true;
}

export function isInDomainStrict(x, d) {
  if (!isFiniteVector(x, d)) return false;
  for (let k = 0; k < d; k++) {
    if (!(Math.abs(x[k]) <= 1.0)) return false;
  }
  return true;
}

export function isInTargetStrictSpec(spec, x, tolFactor = 1.0) {
  const d = spec.d;
  if (!isFiniteVector(x, d)) return false;
  if (!isUserAstSpec(spec)) {
    return isInTargetStrict(x, d, spec.targetRadius * tolFactor);
  }
  for (let k = 0; k < d; k++) {
    const mid = 0.5 * (spec.targetLower[k] + spec.targetUpper[k]);
    const half = 0.5 * (spec.targetUpper[k] - spec.targetLower[k]) * tolFactor;
    if (!(x[k] >= mid - half - 1e-12 && x[k] <= mid + half + 1e-12)) return false;
  }
  return true;
}

export function isInDomainStrictSpec(spec, x) {
  const d = spec.d;
  if (!isFiniteVector(x, d)) return false;
  if (!isUserAstSpec(spec)) {
    return isInDomainStrict(x, d);
  }
  for (let k = 0; k < d; k++) {
    if (!(x[k] >= spec.stateLower[k] - 1e-12 && x[k] <= spec.stateUpper[k] + 1e-12)) return false;
  }
  return true;
}

export function evalBasisFP32(x, basis) {
  const { d, H, B, params, basisType } = basis;
  const phi = new Float32Array(B);
  phi[0] = 1.0;
  for (let k = 0; k < d; k++) phi[1 + k] = f32(x[k]);
  if (basisType === "elm") {
    for (let h = 0; h < H; h++) {
      const off = h * (d + 1);
      let s = f32(params[off + d]);
      for (let k = 0; k < d; k++) s = f32(s + f32(f32(params[off + k]) * f32(x[k])));
      phi[1 + d + h] = f32(Math.tanh(s));
    }
  } else {
    const raw = new Float32Array(H);
    let maxLog = -Infinity;
    for (let h = 0; h < H; h++) {
      const off = h * (d + 1);
      const gamma = f32(params[off + d]);
      let dist2 = 0;
      for (let k = 0; k < d; k++) {
        const diff = f32(f32(x[k]) - f32(params[off + k]));
        dist2 = f32(dist2 + f32(diff * diff));
      }
      const lp = f32(-gamma * dist2);
      raw[h] = lp;
      if (lp > maxLog) maxLog = lp;
    }
    let sum = 0;
    for (let h = 0; h < H; h++) {
      const w = f32(Math.exp(f32(raw[h] - maxLog)));
      raw[h] = w;
      sum = f32(sum + w);
    }
    const inv = sum > 0 ? f32(1.0 / sum) : f32(1.0 / Math.max(1, H));
    for (let h = 0; h < H; h++) phi[1 + d + h] = f32(raw[h] * inv);
  }
  return phi;
}

export function evalPolicyStrictF64(x, theta, basis, m) {
  const phi = evalBasisF64(x, basis);
  const u = new Float64Array(m);
  for (let c = 0; c < m; c++) {
    let s = 0;
    for (let b = 0; b < basis.B; b++) s += phi[b] * theta[b * m + c];
    if (!Number.isFinite(s)) {
      u[c] = NaN;
    } else {
      u[c] = Math.max(-1, Math.min(1, s));
    }
  }
  return u;
}

export function evalPolicyStrictF32(x, theta, basis, m) {
  const phi = evalBasisFP32(x, basis);
  const u = new Float32Array(m);
  for (let c = 0; c < m; c++) {
    let s = 0;
    for (let b = 0; b < basis.B; b++) s = f32(s + f32(phi[b] * f32(theta[b * m + c])));
    if (!Number.isFinite(s)) {
      u[c] = NaN;
    } else {
      u[c] = f32(Math.max(-1, Math.min(1, s)));
    }
  }
  return u;
}

/**
 * Avalia uma política em coordenadas físicas: normaliza x -> z, avalia a_norm em [-1,1]^m
 * e desnormaliza a_norm -> u_phys em [actionLower, actionUpper] quando `spec.kind === "user_ast"`.
 */
export function evalPolicyForSpec(spec, xPhys, theta, basis, precision = "f64") {
  if (!isUserAstSpec(spec)) {
    return precision === "f32"
      ? evalPolicyStrictF32(xPhys, theta, basis, spec.m)
      : evalPolicyStrictF64(xPhys, theta, basis, spec.m);
  }
  const z = precision === "f32" ? normalizeStateF32(spec, xPhys) : normalizeState(spec, xPhys);
  const aNorm =
    precision === "f32"
      ? evalPolicyStrictF32(z, theta, basis, spec.m)
      : evalPolicyStrictF64(z, theta, basis, spec.m);
  return denormalizeAction(spec, aNorm, precision);
}

function rhsStep(spec, x, u, useF32) {
  const dx = isUserAstSpec(spec)
    ? spec.evalRhsF64(x, u)
    : rhsMF64(x, u, spec.d, spec.m, spec.chainMode);
  if (!useF32) return dx;
  const out = new Float32Array(spec.d);
  for (let k = 0; k < spec.d; k++) out[k] = f32(dx[k]);
  return out;
}

function costRateStep(x, u, spec, useF32) {
  const r = isUserAstSpec(spec) ? spec.evalCostRateF64(x, u) : costRateMF64(x, u, spec);
  return useF32 ? f32(r) : r;
}

/**
 * Integra um período de controle `dt` com RK4 (`substeps` subpassos) mantendo `u` fixo.
 * Verifica domínio físico e finitude em cada subpasso.
 */
export function integrateControlPeriodStrict(spec, xIn, uIn, substeps = 4, precision = "f64") {
  const { d, m, dt } = spec;
  const userAst = isUserAstSpec(spec);
  const useF32 = precision === "f32";
  if (!isFiniteVector(xIn, d)) {
    const reason = !xIn || xIn.length !== d ? "state_dim_mismatch" : "nan_state";
    return { status: "invalid", reason, next: null, stageCost: null };
  }
  if (!isFiniteVector(uIn, m)) {
    const reason = !uIn || uIn.length !== m ? "action_dim_mismatch" : "nan_action";
    return { status: "invalid", reason, next: null, stageCost: null };
  }
  const u = useF32 ? new Float32Array(m) : new Float64Array(m);
  for (let c = 0; c < m; c++) {
    const vc = useF32 ? f32(uIn[c]) : uIn[c];
    if (!Number.isFinite(vc)) {
      return { status: "invalid", reason: "nan_action", next: null, stageCost: null };
    }
    const lo = userAst ? (useF32 ? f32(spec.actionLower[c]) : spec.actionLower[c]) : -1;
    const hi = userAst ? (useF32 ? f32(spec.actionUpper[c]) : spec.actionUpper[c]) : 1;
    u[c] = useF32 ? f32(Math.max(lo, Math.min(hi, vc))) : Math.max(lo, Math.min(hi, vc));
  }

  const x = useF32 ? new Float32Array(d) : new Float64Array(d);
  for (let k = 0; k < d; k++) x[k] = useF32 ? f32(xIn[k]) : xIn[k];

  const r0 = costRateStep(x, u, spec, useF32);
  if (!Number.isFinite(r0) || r0 < 0) {
    return { status: "invalid", reason: "non_finite_cost", next: null, stageCost: null };
  }

  const h = useF32 ? f32(dt / substeps) : dt / substeps;
  for (let s = 0; s < substeps; s++) {
    const k1 = rhsStep(spec, x, u, useF32);
    const x2 = useF32 ? new Float32Array(d) : new Float64Array(d);
    for (let k = 0; k < d; k++) x2[k] = useF32 ? f32(x[k] + f32(0.5 * h * k1[k])) : x[k] + 0.5 * h * k1[k];
    const k2 = rhsStep(spec, x2, u, useF32);
    const x3 = useF32 ? new Float32Array(d) : new Float64Array(d);
    for (let k = 0; k < d; k++) x3[k] = useF32 ? f32(x[k] + f32(0.5 * h * k2[k])) : x[k] + 0.5 * h * k2[k];
    const k3 = rhsStep(spec, x3, u, useF32);
    const x4 = useF32 ? new Float32Array(d) : new Float64Array(d);
    for (let k = 0; k < d; k++) x4[k] = useF32 ? f32(x[k] + f32(h * k3[k])) : x[k] + h * k3[k];
    const k4 = rhsStep(spec, x4, u, useF32);
    for (let k = 0; k < d; k++) {
      const inc = (h / 6) * (k1[k] + 2 * k2[k] + 2 * k3[k] + k4[k]);
      x[k] = useF32 ? f32(x[k] + f32(inc)) : x[k] + inc;
    }
    if (!isFiniteVector(x, d)) {
      return { status: "invalid", reason: "nan_integration", next: null, stageCost: null };
    }
    if (!isInDomainStrictSpec(spec, x)) {
      return { status: "exit", reason: "domain_exit", next: x, stageCost: null };
    }
  }

  const r1 = costRateStep(x, u, spec, useF32);
  const g = useF32 ? f32(0.5 * f32(dt) * f32(r0 + r1)) : 0.5 * dt * (r0 + r1);
  if (!Number.isFinite(g) || g < 0) {
    return { status: "invalid", reason: "non_finite_cost", next: null, stageCost: null };
  }
  return { status: "ok", reason: null, next: x, stageCost: g };
}

function isSymmetricPsdMatrix(mat, eps = 1e-12) {
  if (!Array.isArray(mat) || mat.length === 0) return false;
  const n = mat.length;
  const A = new Float64Array(n * n);
  for (let i = 0; i < n; i++) {
    if (!Array.isArray(mat[i]) || mat[i].length !== n) return false;
    for (let j = 0; j < n; j++) {
      const v = mat[i][j];
      if (!Number.isFinite(v)) return false;
      if (Math.abs(v - mat[j][i]) > 1e-10 * Math.max(1, Math.abs(v), Math.abs(mat[j][i]))) {
        return false;
      }
      A[i * n + j] = 0.5 * (v + mat[j][i]);
    }
    if (A[i * n + i] < -eps) return false;
  }
  // Cholesky semidefinida positiva com shift zero (eliminação de pivôs positivos)
  const L = new Float64Array(n * n);
  for (let i = 0; i < n; i++) {
    for (let j = 0; j <= i; j++) {
      let s = A[i * n + j];
      for (let k = 0; k < j; k++) s -= L[i * n + k] * L[j * n + k];
      if (i === j) {
        if (s < -eps) return false;
        L[i * n + j] = s > 0 ? Math.sqrt(s) : 0;
      } else {
        const djj = L[j * n + j];
        if (djj <= 1e-15) {
          if (Math.abs(s) > eps) return false;
          L[i * n + j] = 0;
        } else {
          L[i * n + j] = s / djj;
        }
      }
    }
  }
  return true;
}

/**
 * Estabelece rigorosamente se a taxa de custo de etapa é garantidamente não negativa (>= 0)
 * para todo (x, u) admissível. Jamais assume positividade para expressões simbólicas arbitrárias.
 */
export function canEstablishNonNegativeStageCost(spec) {
  if (!spec || typeof spec !== "object") return false;
  if (!Number.isFinite(spec.dt) || spec.dt < 0) return false;
  if (!isUserAstSpec(spec)) {
    const cp = spec.costParams;
    return (
      Array.isArray(cp) &&
      cp.length >= 3 &&
      Number.isFinite(cp[0]) &&
      cp[0] >= 0 &&
      Number.isFinite(cp[1]) &&
      cp[1] >= 0 &&
      Number.isFinite(cp[2]) &&
      cp[2] >= 0
    );
  }
  if (spec.costKind === "minimum_time") return true;
  if (spec.costKind === "quadratic" && spec.costSpec && typeof spec.costSpec === "object") {
    const { constant, q, r } = spec.costSpec;
    if (!Number.isFinite(constant) || constant < 0) return false;
    return isSymmetricPsdMatrix(q) && isSymmetricPsdMatrix(r);
  }
  // Expressão simbólica arbitrária: não assumir não-negatividade para poda
  return false;
}

/**
 * Classificação explícita e mutuamente exclusiva do desfecho de uma trajetória.
 */
export function classifyOutcome({ status, stayStrict = null, stayTolerated = null, reason = null }) {
  if (status === "arrived") {
    if (stayStrict === true) return "arrived_stay_strict";
    if (stayTolerated === true) return "arrived_stay_tolerated";
    return "arrived_no_stay";
  }
  if (status === "arrived_no_stay") return "arrived_no_stay";
  if (status === "infeasible_continuation" || reason === "no_feasible_continuation") {
    return "infeasible_continuation";
  }
  if (status === "exit" || status === "collision") return "exit";
  if (status === "timeout") return "timeout";
  if (status === "pruned") return "pruned";
  return "invalid";
}

/**
 * Simula uma política fixa a partir de `x0` com horizonte restante explícito `remainingSteps`.
 * Nunca conta NaN/Inf/dimensão errada como chegada.
 *
 * Recursos WP-EPI-25 (100% opt-in; defaults preservam comportamento N0–N6):
 *  - `enableEarlyPrune` + `costBound`: poda exata quando custo parcial > `costBound` e
 *    não-negatividade de etapa é matematicamente estabelecida (`canEstablishNonNegativeStageCost`);
 *  - `recordContinuation`: grava estados, ações, custos de etapa e custos acumulados restantes
 *    por soma reversa (evitando erro acumulado de subtrações sucessivas);
 *  - `permanenceMode`: `"arrival_only"` (Modalidade A) ou `"arrival_with_stay"` (Modalidade B),
 *    com `stayLevel` (`"strict"` | `"tolerated"`) e `stayCostInclusion`
 *    (`"admissibility_only"` | `"include_in_objective"`).
 */
export function evaluateTrajectoryStrict(spec, x0, policyFn, opts = {}) {
  const { d, horizonSteps } = spec;
  const remainingSteps = opts.remainingSteps !== undefined ? opts.remainingSteps : horizonSteps;
  const substeps = opts.substeps ?? 4;
  const staySteps = opts.staySteps ?? 0;
  const stayTolFactor = opts.stayTolFactor ?? 1.5;
  const precision = opts.precision ?? "f64";
  const recordTrace = !!opts.recordTrace;
  const recordContinuation = !!opts.recordContinuation;
  const permanenceMode = opts.permanenceMode ?? "arrival_only";
  const stayLevel = opts.stayLevel ?? "strict";
  const stayCostInclusion = opts.stayCostInclusion ?? "admissibility_only";
  const costBound = opts.costBound !== undefined ? opts.costBound : Infinity;
  const canPrune =
    Boolean(opts.enableEarlyPrune) &&
    Number.isFinite(costBound) &&
    canEstablishNonNegativeStageCost(spec);

  if (!Number.isInteger(remainingSteps) || remainingSteps < 0) {
    throw new RangeError(`remainingSteps inválido: ${remainingSteps}`);
  }
  if (permanenceMode !== "arrival_only" && permanenceMode !== "arrival_with_stay") {
    throw new RangeError(`permanenceMode inválido: ${permanenceMode}`);
  }
  if (stayLevel !== "strict" && stayLevel !== "tolerated") {
    throw new RangeError(`stayLevel inválido: ${stayLevel}`);
  }
  if (stayCostInclusion !== "admissibility_only" && stayCostInclusion !== "include_in_objective") {
    throw new RangeError(`stayCostInclusion inválido: ${stayCostInclusion}`);
  }

  const rhsPerPeriod = 4 * substeps;
  const baseMeta = (periodsIntegrated, status, reason, stayStrict, stayTolerated) => ({
    periodsIntegrated,
    dynamicsEvaluations: periodsIntegrated * rhsPerPeriod,
    outcomeClass: classifyOutcome({ status, stayStrict, stayTolerated, reason }),
    asymptoticInvarianceCertified: false,
  });

  if (!isFiniteVector(x0, d)) {
    const reason = !x0 || x0.length !== d ? "state_dim_mismatch" : "nan_state";
    return {
      status: "invalid",
      reason,
      feasible: false,
      cost: null,
      arrivalCost: null,
      stayCost: null,
      harmonicCost: 1,
      steps: 0,
      stayStrict: false,
      stayTolerated: false,
      trace: recordTrace ? [] : undefined,
      ...baseMeta(0, "invalid", reason, false, false),
    };
  }
  if (!isInDomainStrictSpec(spec, x0)) {
    return {
      status: "exit",
      reason: "initial_out_of_domain",
      feasible: false,
      cost: null,
      arrivalCost: null,
      stayCost: null,
      harmonicCost: 1,
      steps: 0,
      stayStrict: false,
      stayTolerated: false,
      trace: recordTrace ? [] : undefined,
      ...baseMeta(0, "exit", "initial_out_of_domain", false, false),
    };
  }

  const useF32 = precision === "f32";
  let x = useF32 ? Float32Array.from(x0, f32) : Float64Array.from(x0);
  let J = 0;
  let steps = 0;
  let periodsIntegrated = 0;
  const trace = recordTrace ? [] : undefined;
  const predictedStates = recordContinuation ? [useF32 ? Float32Array.from(x) : Float64Array.from(x)] : null;
  const predictedActions = recordContinuation ? [] : null;
  const stageCosts = recordContinuation ? [] : null;

  const finalizeArrival = (xArr, arrivalJ, arrivalSteps) => {
    const effStaySteps =
      permanenceMode === "arrival_with_stay" ? Math.max(0, staySteps) : staySteps;
    const stay = measureStay(
      spec,
      xArr,
      policyFn,
      effStaySteps,
      stayTolFactor,
      substeps,
      precision,
      arrivalJ,
      stayCostInclusion === "include_in_objective" && canPrune ? costBound : Infinity
    );
    periodsIntegrated += stay.periodsIntegrated;

    const requireStay = permanenceMode === "arrival_with_stay" && effStaySteps > 0;
    const stayPassed =
      !requireStay ||
      (stayLevel === "tolerated" ? stay.stayTolerated === true : stay.stayStrict === true);

    if (stay.pruned) {
      return {
        status: "pruned",
        reason: "cost_bound_exceeded_during_stay",
        feasible: false,
        cost: null,
        arrivalCost: arrivalJ,
        stayCost: stay.stayCost,
        lowerBound: arrivalJ + (stay.stayCost ?? 0),
        harmonicCost: 1,
        steps: arrivalSteps,
        stayStrict: false,
        stayTolerated: false,
        trace,
        ...baseMeta(periodsIntegrated, "pruned", "cost_bound_exceeded_during_stay", false, false),
      };
    }

    if (!stayPassed) {
      const failReason = stay.failureReason || "stay_requirement_failed";
      return {
        status: "arrived_no_stay",
        reason: failReason,
        feasible: false,
        arrived: true,
        cost: null,
        arrivalCost: arrivalJ,
        stayCost: stay.stayCost,
        harmonicCost: 1,
        steps: arrivalSteps,
        stayStrict: stay.stayStrict,
        stayTolerated: stay.stayTolerated,
        trace,
        ...baseMeta(periodsIntegrated, "arrived_no_stay", failReason, stay.stayStrict, stay.stayTolerated),
      };
    }

    const addedStayCost =
      stayCostInclusion === "include_in_objective" && Number.isFinite(stay.stayCost)
        ? stay.stayCost
        : 0;
    const totalCost = useF32 ? f32(arrivalJ + f32(addedStayCost)) : arrivalJ + addedStayCost;
    if (!Number.isFinite(totalCost) || totalCost < 0) {
      return {
        status: "invalid",
        reason: "non_finite_cost",
        feasible: false,
        cost: null,
        arrivalCost: arrivalJ,
        stayCost: stay.stayCost,
        harmonicCost: 1,
        steps: arrivalSteps,
        stayStrict: false,
        stayTolerated: false,
        trace,
        ...baseMeta(periodsIntegrated, "invalid", "non_finite_cost", false, false),
      };
    }

    let continuation = undefined;
    if (recordContinuation) {
      const K = stageCosts.length;
      const remainingCosts = useF32 ? new Float32Array(K + 1) : new Float64Array(K + 1);
      remainingCosts[K] = 0;
      for (let k = K - 1; k >= 0; k--) {
        remainingCosts[k] = useF32
          ? f32(stageCosts[k] + remainingCosts[k + 1])
          : stageCosts[k] + remainingCosts[k + 1];
      }
      continuation = {
        predictedStates,
        predictedActions,
        stageCosts: useF32 ? Float32Array.from(stageCosts) : Float64Array.from(stageCosts),
        remainingCosts,
        stayCost: addedStayCost,
        stayStrict: stay.stayStrict,
        stayTolerated: stay.stayTolerated,
        initialRemaining: remainingSteps,
        stepsToArrival: arrivalSteps,
      };
    }

    return {
      status: "arrived",
      reason: null,
      feasible: true,
      arrived: true,
      cost: totalCost,
      arrivalCost: arrivalJ,
      stayCost: stay.stayCost,
      harmonicCost: totalCost / (1 + totalCost),
      steps: arrivalSteps,
      stayStrict: stay.stayStrict,
      stayTolerated: stay.stayTolerated,
      trace,
      ...(continuation ? { continuation } : {}),
      ...baseMeta(periodsIntegrated, "arrived", null, stay.stayStrict, stay.stayTolerated),
    };
  };

  if (isInTargetStrictSpec(spec, x, 1.0)) {
    return finalizeArrival(x, 0, 0);
  }

  for (let step = 0; step < remainingSteps; step++) {
    const u = policyFn(x);
    const res = integrateControlPeriodStrict(spec, x, u, substeps, precision);
    periodsIntegrated++;
    if (res.status === "invalid") {
      return {
        status: "invalid",
        reason: res.reason,
        feasible: false,
        cost: null,
        arrivalCost: null,
        stayCost: null,
        harmonicCost: 1,
        steps,
        stayStrict: false,
        stayTolerated: false,
        trace,
        ...baseMeta(periodsIntegrated, "invalid", res.reason, false, false),
      };
    }
    if (res.status === "exit") {
      return {
        status: "exit",
        reason: res.reason,
        feasible: false,
        cost: null,
        arrivalCost: null,
        stayCost: null,
        harmonicCost: 1,
        steps: steps + 1,
        stayStrict: false,
        stayTolerated: false,
        trace,
        ...baseMeta(periodsIntegrated, "exit", res.reason, false, false),
      };
    }
    J = useF32 ? f32(J + res.stageCost) : J + res.stageCost;
    if (!Number.isFinite(J) || J < 0) {
      return {
        status: "invalid",
        reason: "non_finite_cost",
        feasible: false,
        cost: null,
        arrivalCost: null,
        stayCost: null,
        harmonicCost: 1,
        steps: steps + 1,
        stayStrict: false,
        stayTolerated: false,
        trace,
        ...baseMeta(periodsIntegrated, "invalid", "non_finite_cost", false, false),
      };
    }
    if (recordTrace) {
      trace.push({
        step,
        x: Array.from(x),
        u: Array.from(u),
        g: res.stageCost,
        next: Array.from(res.next),
      });
    }
    if (recordContinuation) {
      predictedActions.push(useF32 ? Float32Array.from(u, f32) : Float64Array.from(u));
      stageCosts.push(res.stageCost);
      predictedStates.push(useF32 ? Float32Array.from(res.next) : Float64Array.from(res.next));
    }
    x = res.next;
    steps++;
    if (isInTargetStrictSpec(spec, x, 1.0)) {
      return finalizeArrival(x, J, steps);
    }
    // Poda antecipada exata (somente se não-negatividade foi estabelecida e J > costBound estritamente)
    if (canPrune && J > costBound) {
      return {
        status: "pruned",
        reason: "cost_bound_exceeded",
        feasible: false,
        cost: null,
        arrivalCost: null,
        stayCost: null,
        lowerBound: J,
        harmonicCost: 1,
        steps,
        stayStrict: false,
        stayTolerated: false,
        trace,
        ...baseMeta(periodsIntegrated, "pruned", "cost_bound_exceeded", false, false),
      };
    }
  }

  return {
    status: "timeout",
    reason: "horizon_exhausted",
    feasible: false,
    cost: null,
    arrivalCost: null,
    stayCost: null,
    harmonicCost: 1,
    steps,
    stayStrict: false,
    stayTolerated: false,
    trace,
    ...baseMeta(periodsIntegrated, "timeout", "horizon_exhausted", false, false),
  };
}

function measureStay(
  spec,
  xArrived,
  policyFn,
  staySteps,
  stayTolFactor,
  substeps,
  precision,
  arrivalJ = 0,
  totalCostBound = Infinity
) {
  if (staySteps <= 0) {
    return {
      stayStrict: null,
      stayTolerated: null,
      stayCost: 0,
      periodsIntegrated: 0,
      failureReason: null,
      pruned: false,
    };
  }
  const useF32 = precision === "f32";
  let x = useF32 ? Float32Array.from(xArrived, f32) : Float64Array.from(xArrived);
  let stayStrict = true;
  let stayTolerated = true;
  let stayCost = 0;
  let periodsIntegrated = 0;
  let failureReason = null;
  const checkBound = Number.isFinite(totalCostBound) && canEstablishNonNegativeStageCost(spec);

  for (let s = 0; s < staySteps; s++) {
    const u = policyFn(x);
    const res = integrateControlPeriodStrict(spec, x, u, substeps, precision);
    periodsIntegrated++;
    if (res.status !== "ok") {
      stayStrict = false;
      stayTolerated = false;
      failureReason = res.status === "exit" ? "stay_domain_exit" : "stay_numerical_invalid";
      stayCost = null;
      break;
    }
    stayCost = useF32 ? f32(stayCost + res.stageCost) : stayCost + res.stageCost;
    x = res.next;
    if (!isInTargetStrictSpec(spec, x, 1.0)) {
      stayStrict = false;
      if (!failureReason) failureReason = "stay_left_strict_target";
    }
    if (!isInTargetStrictSpec(spec, x, stayTolFactor)) {
      stayTolerated = false;
      failureReason = "stay_left_tolerated_target";
    }
    const totalPartial = useF32 ? f32(arrivalJ + f32(stayCost)) : arrivalJ + stayCost;
    if (checkBound && totalPartial > totalCostBound) {
      return {
        stayStrict: false,
        stayTolerated: false,
        stayCost,
        periodsIntegrated,
        failureReason: "cost_bound_exceeded_during_stay",
        pruned: true,
      };
    }
  }
  return { stayStrict, stayTolerated, stayCost, periodsIntegrated, failureReason, pruned: false };
}
