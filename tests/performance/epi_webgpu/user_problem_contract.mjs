/**
 * Contrato canônico de problema personalizado definido pelo usuário (WP-EPI-24).
 *
 * Reutiliza a representação da bancada de Controle Ótimo (`MeshlessProblem` em
 * `web/features/optimal_control/meshless.ts` / `contracts/schemas/meshless_record.schema.json`):
 *  - estados com limites físicos arbitrários (inclusive assimétricos e fora da origem);
 *  - ações com limites físicos arbitrários e `nominal_action` opcional;
 *  - dinâmica simbólica compilada via `ast_wgsl_compiler.mjs`;
 *  - custo de tempo mínimo, custo quadrático estruturado ou expressão simbólica;
 *  - alvo em caixa física `[lower, upper]` (rejeita explicitamente alvos não suportados como `point_lqr`);
 *  - mapeamento explícito físico <-> normalizado [-1, 1]^d e [-1, 1]^m, preservando
 *    dinâmica, domínio, alvo e custo estritamente em coordenadas físicas;
 *  - emissor `buildUserMeshfreeCommonWGSL(userSpec)` para injeção direta nos kernels
 *    de treinamento e auditoria de `meshfree.mjs`.
 */
import { compileUserSystemToWGSL } from "./ast_wgsl_compiler.mjs";

export const USER_PROBLEM_CONTRACT_VERSION = "epi-user-problem/1.0";

const f32 = Math.fround;

function formatF32(v) {
  const fv = Math.fround(v);
  if (!Number.isFinite(fv)) throw new RangeError(`Valor não representável em f32: ${v}`);
  let s = String(fv);
  if (!s.includes(".") && !s.includes("e") && !s.includes("E")) s += ".0";
  return `${s}f`;
}

function makeUserRng(seed) {
  let s = seed >>> 0 || 1;
  return () => {
    s = (s + 0x6d2b79f5) | 0;
    let t = Math.imul(s ^ (s >>> 15), 1 | s);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

/**
 * Converte custo estruturado (tempo mínimo, quadrático ou expressão) para expressão simbólica segura.
 */
export function buildCostExpressionFromSpec(cost, stateNames, actionNames) {
  if (cost === undefined || cost === null || cost === "time") {
    return { costKind: "minimum_time", costExpr: "1.0" };
  }
  if (typeof cost === "string") {
    const trimmed = cost.trim();
    if (!trimmed) throw new RangeError("Expressão de custo simbólico vazia");
    return { costKind: "symbolic", costExpr: trimmed };
  }
  if (typeof cost === "object" && !Array.isArray(cost)) {
    const { constant, q, r, state_reference, action_reference } = cost;
    const d = stateNames.length;
    const m = actionNames.length;
    if (!Number.isFinite(constant) || constant < 0) {
      throw new RangeError(`Custo quadrático exige constant finito >= 0 (recebido ${constant})`);
    }
    if (!Array.isArray(q) || q.length !== d || q.some((row) => !Array.isArray(row) || row.length !== d)) {
      throw new RangeError(`Matriz Q deve ser ${d}x${d}`);
    }
    if (!Array.isArray(r) || r.length !== m || r.some((row) => !Array.isArray(row) || row.length !== m)) {
      throw new RangeError(`Matriz R deve ser ${m}x${m}`);
    }
    const xref = state_reference ?? new Array(d).fill(0);
    const uref = action_reference ?? new Array(m).fill(0);
    if (!Array.isArray(xref) || xref.length !== d || xref.some((v) => !Number.isFinite(v))) {
      throw new RangeError(`state_reference inválido para d=${d}`);
    }
    if (!Array.isArray(uref) || uref.length !== m || uref.some((v) => !Number.isFinite(v))) {
      throw new RangeError(`action_reference inválido para m=${m}`);
    }

    const terms = [String(constant)];
    const dxTerm = (i) => (xref[i] === 0 ? stateNames[i] : `(${stateNames[i]} - (${xref[i]}))`);
    const duTerm = (c) => (uref[c] === 0 ? actionNames[c] : `(${actionNames[c]} - (${uref[c]}))`);

    for (let i = 0; i < d; i++) {
      if (!Number.isFinite(q[i][i]) || q[i][i] < 0) {
        throw new RangeError(`Diagonal Q[${i}][${i}]=${q[i][i]} deve ser finita e >= 0`);
      }
      for (let j = 0; j < d; j++) {
        const qij = q[i][j];
        if (!Number.isFinite(qij)) throw new RangeError(`Q[${i}][${j}] não finito`);
        if (qij !== 0) {
          terms.push(i === j ? `(${qij})*(${dxTerm(i)})^2` : `(${qij})*(${dxTerm(i)})*(${dxTerm(j)})`);
        }
      }
    }
    for (let i = 0; i < m; i++) {
      if (!Number.isFinite(r[i][i]) || r[i][i] < 0) {
        throw new RangeError(`Diagonal R[${i}][${i}]=${r[i][i]} deve ser finita e >= 0`);
      }
      for (let j = 0; j < m; j++) {
        const rij = r[i][j];
        if (!Number.isFinite(rij)) throw new RangeError(`R[${i}][${j}] não finito`);
        if (rij !== 0) {
          terms.push(i === j ? `(${rij})*(${duTerm(i)})^2` : `(${rij})*(${duTerm(i)})*(${duTerm(j)})`);
        }
      }
    }
    return { costKind: "quadratic", costExpr: terms.join(" + ") };
  }
  throw new RangeError("Formato de custo não suportado: esperado null, string simbólica ou objeto quadrático");
}

/**
 * Valida e compila um problema personalizado da bancada no contrato `epi-user-problem/1.0`.
 * Rejeita explicitamente características não suportadas (ex.: `point_lqr`, limites inválidos,
 * alvo fora do domínio, `nominal_action` fora dos limites de controle).
 */
export function createUserProblemSpec({
  name = "user_custom_system",
  states,
  actions,
  dynamics,
  target,
  cost = "1.0",
  dt,
  horizonSteps,
  arrival_timeout = null,
  substeps = 4,
  nominal_action = null,
  initial_states = null,
  initialFeedback = null,
  parameters = null,
}) {
  if (!Array.isArray(states) || states.length < 1 || states.length > 20) {
    throw new RangeError(`Número de estados fora de [1, 20]: ${states?.length}`);
  }
  if (!Array.isArray(actions) || actions.length < 1 || actions.length > 8) {
    throw new RangeError(`Número de ações fora de [1, 8]: ${actions?.length}`);
  }
  if (!Array.isArray(dynamics) || dynamics.length !== states.length) {
    throw new RangeError("Número de equações dinâmicas deve coincidir com o número de estados");
  }
  if (!Number.isFinite(dt) || dt <= 0) {
    throw new RangeError(`Período de integração dt inválido: ${dt}`);
  }
  let steps = horizonSteps;
  if (steps === undefined || steps === null) {
    if (Number.isFinite(arrival_timeout) && arrival_timeout > 0) {
      steps = Math.max(1, Math.round(arrival_timeout / dt));
    } else {
      throw new RangeError("Informe horizonSteps (>0) ou arrival_timeout (>0)");
    }
  }
  if (!Number.isInteger(steps) || steps < 1 || steps > 2000) {
    throw new RangeError(`horizonSteps fora de [1, 2000]: ${steps}`);
  }
  if (!Number.isInteger(substeps) || substeps < 1 || substeps > 32) {
    throw new RangeError(`substeps fora de [1, 32]: ${substeps}`);
  }

  const d = states.length;
  const m = actions.length;

  const stateNames = new Array(d);
  const stateLower = new Float64Array(d);
  const stateUpper = new Float64Array(d);
  const stateMid = new Float64Array(d);
  const stateHalf = new Float64Array(d);
  const stateUnits = new Array(d);

  for (let k = 0; k < d; k++) {
    const st = states[k];
    if (!st || typeof st.name !== "string" || !Number.isFinite(st.lower) || !Number.isFinite(st.upper)) {
      throw new RangeError(`Estado [${k}] malformado`);
    }
    if (!(st.upper > st.lower)) {
      throw new RangeError(`Estado ${st.name}: upper (${st.upper}) deve ser estritamente maior que lower (${st.lower})`);
    }
    stateNames[k] = st.name;
    stateLower[k] = st.lower;
    stateUpper[k] = st.upper;
    stateMid[k] = 0.5 * (st.lower + st.upper);
    stateHalf[k] = 0.5 * (st.upper - st.lower);
    stateUnits[k] = typeof st.unit === "string" ? st.unit : "";
  }

  const actionNames = new Array(m);
  const actionLower = new Float64Array(m);
  const actionUpper = new Float64Array(m);
  const actionMid = new Float64Array(m);
  const actionHalf = new Float64Array(m);
  const actionUnits = new Array(m);

  for (let c = 0; c < m; c++) {
    const ac = actions[c];
    if (!ac || typeof ac.name !== "string" || !Number.isFinite(ac.lower) || !Number.isFinite(ac.upper)) {
      throw new RangeError(`Ação [${c}] malformada`);
    }
    if (!(ac.upper > ac.lower)) {
      throw new RangeError(`Ação ${ac.name}: upper (${ac.upper}) deve ser estritamente maior que lower (${ac.lower})`);
    }
    actionNames[c] = ac.name;
    actionLower[c] = ac.lower;
    actionUpper[c] = ac.upper;
    actionMid[c] = 0.5 * (ac.lower + ac.upper);
    actionHalf[c] = 0.5 * (ac.upper - ac.lower);
    actionUnits[c] = typeof ac.unit === "string" ? ac.unit : "";
  }

  // Validar região-alvo (somente caixa física suportada; rejeitar point_lqr explicitamente)
  if (!target || typeof target !== "object") {
    throw new RangeError("Região-alvo obrigatória");
  }
  if (target.kind === "point_lqr") {
    throw new RangeError(
      "Alvo 'point_lqr' ainda não é suportado no EPI sem malha WebGPU; informe uma caixa { lower, upper } explícita."
    );
  }
  if (!Array.isArray(target.lower) || !Array.isArray(target.upper) || target.lower.length !== d || target.upper.length !== d) {
    throw new RangeError(`Alvo em caixa deve ter lower e upper de comprimento d=${d}`);
  }
  const targetLower = new Float64Array(d);
  const targetUpper = new Float64Array(d);
  const targetLowerNorm = new Float64Array(d);
  const targetUpperNorm = new Float64Array(d);
  for (let k = 0; k < d; k++) {
    const tl = target.lower[k];
    const tu = target.upper[k];
    if (!Number.isFinite(tl) || !Number.isFinite(tu) || !(tu >= tl)) {
      throw new RangeError(`Alvo inválido na coordenada ${stateNames[k]}: [${tl}, ${tu}]`);
    }
    if (tl < stateLower[k] - 1e-12 || tu > stateUpper[k] + 1e-12) {
      throw new RangeError(
        `Alvo [${tl}, ${tu}] fora dos limites do domínio [${stateLower[k]}, ${stateUpper[k]}] em ${stateNames[k]}`
      );
    }
    targetLower[k] = tl;
    targetUpper[k] = tu;
    targetLowerNorm[k] = (tl - stateMid[k]) / stateHalf[k];
    targetUpperNorm[k] = (tu - stateMid[k]) / stateHalf[k];
  }

  // Validar nominal_action (nunca assume 0 silenciosamente se fora de [lower, upper])
  const nominalAction = new Float64Array(m);
  const nominalActionNorm = new Float64Array(m);
  if (nominal_action !== null && nominal_action !== undefined) {
    if (!Array.isArray(nominal_action) && !(nominal_action instanceof Float64Array) && !(nominal_action instanceof Float32Array)) {
      throw new RangeError("nominal_action deve ser vetor numérico de comprimento m");
    }
    if (nominal_action.length !== m) {
      throw new RangeError(`nominal_action tem comprimento ${nominal_action.length}, esperado m=${m}`);
    }
    for (let c = 0; c < m; c++) {
      const v = nominal_action[c];
      if (!Number.isFinite(v) || v < actionLower[c] - 1e-12 || v > actionUpper[c] + 1e-12) {
        throw new RangeError(
          `nominal_action[${c}]=${v} fora dos limites físicos [${actionLower[c]}, ${actionUpper[c]}]`
        );
      }
      nominalAction[c] = v;
      nominalActionNorm[c] = Math.max(-1, Math.min(1, (v - actionMid[c]) / actionHalf[c]));
    }
  } else {
    for (let c = 0; c < m; c++) {
      nominalAction[c] = actionMid[c];
      nominalActionNorm[c] = 0;
    }
  }

  // Validar condições iniciais explícitas, se fornecidas
  let validatedInitialStates = null;
  if (initial_states !== null && initial_states !== undefined) {
    if (!Array.isArray(initial_states) || initial_states.length === 0) {
      throw new RangeError("initial_states deve ser lista não vazia de vetores de estado");
    }
    validatedInitialStates = initial_states.map((row, idx) => {
      if (!Array.isArray(row) || row.length !== d) {
        throw new RangeError(`initial_states[${idx}] deve ter comprimento d=${d}`);
      }
      const out = new Float64Array(d);
      for (let k = 0; k < d; k++) {
        const v = row[k];
        if (!Number.isFinite(v) || v < stateLower[k] - 1e-12 || v > stateUpper[k] + 1e-12) {
          throw new RangeError(`initial_states[${idx}][${k}]=${v} fora do domínio físico`);
        }
        out[k] = v;
      }
      return out;
    });
  }

  // Compilar dinâmica e custo com o compilador seguro AST -> WGSL
  const { costKind, costExpr } = buildCostExpressionFromSpec(cost, stateNames, actionNames);
  const compiled = compileUserSystemToWGSL({
    stateNames,
    actionNames,
    dynamics,
    costExpr,
  });

  // Checagem inicial de finitude e positividade do custo no centro do alvo + ação nominal
  const targetMid = new Float64Array(d);
  for (let k = 0; k < d; k++) targetMid[k] = 0.5 * (targetLower[k] + targetUpper[k]);
  const probeCost = compiled.evalCostRateF64(targetMid, nominalAction);
  if (!Number.isFinite(probeCost) || probeCost < 0) {
    throw new RangeError(`Taxa de custo inválida ou negativa no ponto nominal: ${probeCost}`);
  }
  const probeRhs = compiled.evalRhsF64(targetMid, nominalAction);
  for (let k = 0; k < d; k++) {
    if (!Number.isFinite(probeRhs[k])) {
      throw new RangeError(`Dinâmica produziu valor não finito no ponto nominal em ${stateNames[k]}`);
    }
  }

  const rawCostSpec =
    typeof cost === "object" && cost !== null ? JSON.parse(JSON.stringify(cost)) : cost;

  const spec = {
    kind: "user_ast",
    contractVersion: USER_PROBLEM_CONTRACT_VERSION,
    name,
    d,
    m,
    dt,
    horizonSteps: steps,
    substeps,
    chainMode: -1, // explicita que NÃO é benchmark chainMode predefinido
    targetRadius: null, // alvo vetorial em caixa [targetLower, targetUpper]
    costKind,
    costExpr,
    costSpec: rawCostSpec,
    dynamics: dynamics.slice(),
    states: states.map((s, k) => ({
      name: stateNames[k],
      lower: stateLower[k],
      upper: stateUpper[k],
      unit: stateUnits[k],
    })),
    actions: actions.map((a, c) => ({
      name: actionNames[c],
      lower: actionLower[c],
      upper: actionUpper[c],
      unit: actionUnits[c],
    })),
    target: {
      lower: Array.from(targetLower),
      upper: Array.from(targetUpper),
    },
    stateLower,
    stateUpper,
    stateMid,
    stateHalf,
    actionLower,
    actionUpper,
    actionMid,
    actionHalf,
    targetLower,
    targetUpper,
    targetLowerNorm,
    targetUpperNorm,
    nominalAction,
    nominalActionNorm,
    initialStates: validatedInitialStates,
    initialFeedback: initialFeedback ? JSON.parse(JSON.stringify(initialFeedback)) : null,
    parameters: parameters ? JSON.parse(JSON.stringify(parameters)) : null,
    compiled,
    evalRhsF64: compiled.evalRhsF64,
    evalCostRateF64: compiled.evalCostRateF64,
  };

  return spec;
}

export function isUserAstSpec(spec) {
  return Boolean(spec && spec.kind === "user_ast");
}

export function normalizeState(spec, xPhys) {
  const d = spec.d;
  const z = new Float64Array(d);
  if (!isUserAstSpec(spec)) {
    for (let k = 0; k < d; k++) z[k] = xPhys[k];
    return z;
  }
  for (let k = 0; k < d; k++) {
    z[k] = (xPhys[k] - spec.stateMid[k]) / spec.stateHalf[k];
  }
  return z;
}

export function normalizeStateF32(spec, xPhys) {
  const d = spec.d;
  const z = new Float32Array(d);
  if (!isUserAstSpec(spec)) {
    for (let k = 0; k < d; k++) z[k] = f32(xPhys[k]);
    return z;
  }
  for (let k = 0; k < d; k++) {
    z[k] = f32(f32(f32(xPhys[k]) - f32(spec.stateMid[k])) / f32(spec.stateHalf[k]));
  }
  return z;
}

export function denormalizeState(spec, zNorm) {
  const d = spec.d;
  const x = new Float64Array(d);
  if (!isUserAstSpec(spec)) {
    for (let k = 0; k < d; k++) x[k] = zNorm[k];
    return x;
  }
  for (let k = 0; k < d; k++) {
    x[k] = spec.stateMid[k] + spec.stateHalf[k] * zNorm[k];
  }
  return x;
}

export function denormalizeAction(spec, aNorm, precision = "f64") {
  const m = spec.m;
  const useF32 = precision === "f32";
  const u = useF32 ? new Float32Array(m) : new Float64Array(m);
  if (!isUserAstSpec(spec)) {
    for (let c = 0; c < m; c++) {
      const a = useF32 ? f32(aNorm[c]) : aNorm[c];
      u[c] = Number.isFinite(a) ? (useF32 ? f32(Math.max(-1, Math.min(1, a))) : Math.max(-1, Math.min(1, a))) : NaN;
    }
    return u;
  }
  for (let c = 0; c < m; c++) {
    const a = useF32 ? f32(aNorm[c]) : aNorm[c];
    if (!Number.isFinite(a)) {
      u[c] = NaN;
    } else {
      const ac = Math.max(-1, Math.min(1, a));
      const v = useF32
        ? f32(f32(spec.actionMid[c]) + f32(f32(spec.actionHalf[c]) * f32(ac)))
        : spec.actionMid[c] + spec.actionHalf[c] * ac;
      u[c] = useF32
        ? f32(Math.max(f32(spec.actionLower[c]), Math.min(f32(spec.actionUpper[c]), v)))
        : Math.max(spec.actionLower[c], Math.min(spec.actionUpper[c], v));
    }
  }
  return u;
}

export function normalizeAction(spec, uPhys) {
  const m = spec.m;
  const a = new Float64Array(m);
  if (!isUserAstSpec(spec)) {
    for (let c = 0; c < m; c++) a[c] = uPhys[c];
    return a;
  }
  for (let c = 0; c < m; c++) {
    a[c] = (uPhys[c] - spec.actionMid[c]) / spec.actionHalf[c];
  }
  return a;
}

/**
 * Amostra estados físicos dentro de `[stateLower, stateUpper]` (fração `bound` do
 * semieixo a partir do ponto médio), mantendo mistura balanceada dentro/fora do alvo.
 * Retorna tanto `physicalF64` quanto `normalizedF32` (para a GPU).
 */
export function sampleUserStates(spec, count, seed, bound = 0.85) {
  const { d, stateMid, stateHalf, targetLower, targetUpper } = spec;
  const rng = makeUserRng(seed);
  const physicalF64 = new Float64Array(count * d);
  const normalizedF32 = new Float32Array(count * d);
  const targetMid = new Float64Array(d);
  const targetHalf = new Float64Array(d);
  for (let k = 0; k < d; k++) {
    targetMid[k] = 0.5 * (targetLower[k] + targetUpper[k]);
    targetHalf[k] = 0.5 * (targetUpper[k] - targetLower[k]);
  }
  for (let i = 0; i < count; i++) {
    const insideTarget = i % 10 === 0;
    for (let k = 0; k < d; k++) {
      let xk;
      if (insideTarget) {
        xk = targetMid[k] + (2 * rng() - 1) * targetHalf[k] * 0.9;
      } else {
        xk = stateMid[k] + (2 * rng() - 1) * stateHalf[k] * bound;
      }
      xk = Math.max(spec.stateLower[k], Math.min(spec.stateUpper[k], xk));
      physicalF64[i * d + k] = xk;
      normalizedF32[i * d + k] = f32((xk - stateMid[k]) / stateHalf[k]);
    }
  }
  return { physicalF64, normalizedF32 };
}

/**
 * Inicializa pesos da população `Theta (P x B x m)` em coordenadas normalizadas para
 * um sistema arbitrário definido pelo usuário (SEM supor equilíbrio na origem ou
 * estrutura de cadeia de integradores).
 */
export function buildUserInitialTheta(spec, B, P, seed, incumbentScale = 1.0) {
  const { d, m, nominalActionNorm, initialFeedback } = spec;
  const rng = makeUserRng(seed ^ 0xabcdef1);
  const Theta = new Float32Array(P * B * m);

  for (let p = 0; p < P; p++) {
    const pOff = p * B * m;
    if (p === 0) {
      // Titular inicial: ação nominal explícita + feedback linear opcional fornecido pelo usuário
      for (let c = 0; c < m; c++) {
        Theta[pOff + c] = f32(nominalActionNorm[c]);
      }
      if (initialFeedback && Array.isArray(initialFeedback.K)) {
        // u_norm = nominal + K * (z - z_target_mid)
        const zTgtMid = new Float64Array(d);
        for (let k = 0; k < d; k++) {
          zTgtMid[k] = 0.5 * (spec.targetLowerNorm[k] + spec.targetUpperNorm[k]);
        }
        for (let c = 0; c < m; c++) {
          let biasShift = 0;
          for (let k = 0; k < d; k++) {
            const kck = (initialFeedback.K[c]?.[k] ?? 0) * incumbentScale;
            Theta[pOff + (1 + k) * m + c] = f32(kck);
            biasShift -= kck * zTgtMid[k];
          }
          Theta[pOff + c] = f32(Math.max(-4, Math.min(4, Theta[pOff + c] + biasShift)));
        }
      }
    } else if (p >= P - 2) {
      // Sondas constantes nos extremos físicos (normalizado -0.5/+0.5 alternado)
      const kIdx = p - (P - 2);
      for (let c = 0; c < m; c++) {
        const sgn = (kIdx + c) % 2 === 0 ? 1.0 : -1.0;
        Theta[pOff + c] = f32(0.5 * sgn);
      }
    } else {
      // População diversa centrada em nominalActionNorm com ganhos lineares e não lineares moderados
      for (let c = 0; c < m; c++) {
        Theta[pOff + c] = f32(
          Math.max(-2.5, Math.min(2.5, nominalActionNorm[c] + (2 * rng() - 1) * 0.45))
        );
        for (let k = 0; k < d; k++) {
          const baseK = initialFeedback?.K?.[c]?.[k] ?? 0;
          Theta[pOff + (1 + k) * m + c] = f32(baseK * (0.6 + 0.8 * rng()) + (2 * rng() - 1) * 0.45);
        }
        for (let b = 1 + d; b < B; b++) {
          Theta[pOff + b * m + c] = f32((2 * rng() - 1) * 0.15);
        }
      }
    }
  }
  return Theta;
}

/**
 * Emite o cabeçalho WGSL `MESHFREE_COMMON` personalizado para `userSpec`, injetando
 * diretamente `user_rhs` e `user_cost_rate` do compilador AST -> WGSL nos kernels
 * de treinamento, switching, cruzamento e auditoria do `meshfree.mjs`.
 *
 * Estados e ações nos buffers de `meshfree.mjs` ficam em coordenadas normalizadas [-1, 1];
 * este cabeçalho desnormaliza para coordenadas físicas antes de avaliar `user_rhs`,
 * `user_cost_rate`, domínio físico e alvo físico, e renormaliza o sucessor.
 */
export function buildUserMeshfreeCommonWGSL(userSpec) {
  if (!isUserAstSpec(userSpec)) {
    throw new RangeError("buildUserMeshfreeCommonWGSL exige um UserProblemSpec (kind='user_ast')");
  }
  const { d, m, stateMid, stateHalf, stateLower, stateUpper, actionMid, actionHalf, actionLower, actionUpper, targetLowerNorm, targetUpperNorm, compiled } = userSpec;

  const arrConst = (name, len, vals) => {
    const items = [];
    for (let i = 0; i < len; i++) items.push(formatF32(vals[i]));
    return `const ${name}: array<f32, ${len}> = array<f32, ${len}>(${items.join(", ")});`;
  };

  return `
struct MFConfig {
  d: u32, m: u32, B: u32, H: u32,
  N: u32, P: u32, basisType: u32, chainMode: u32,
  dt: f32, targetR: f32, c0: f32, qx: f32,
  ru: f32, domainHi: f32, steps: u32, slack: f32,
};

${arrConst("CL_X_MID", d, stateMid)}
${arrConst("CL_X_HALF", d, stateHalf)}
${arrConst("CL_X_LO", d, stateLower)}
${arrConst("CL_X_HI", d, stateUpper)}
${arrConst("CL_U_MID", m, actionMid)}
${arrConst("CL_U_HALF", m, actionHalf)}
${arrConst("CL_U_LO", m, actionLower)}
${arrConst("CL_U_HI", m, actionUpper)}
${arrConst("CL_TGT_LO_N", d, targetLowerNorm)}
${arrConst("CL_TGT_HI_N", d, targetUpperNorm)}

${compiled.wgslModule}

fn in_target(z: ptr<function, array<f32, 20>>, d: u32, r: f32) -> bool {
  for (var k = 0u; k < ${d}u; k++) {
    let zk = (*z)[k];
    if (!(zk >= CL_TGT_LO_N[k] && zk <= CL_TGT_HI_N[k])) { return false; }
  }
  return true;
}

fn in_domain(z: ptr<function, array<f32, 20>>, d: u32, hi: f32) -> bool {
  for (var k = 0u; k < ${d}u; k++) {
    let zk = (*z)[k];
    if (!(zk >= -1.0f && zk <= 1.0f)) { return false; }
  }
  return true;
}

fn cl_in_phys_domain(x: ptr<function, array<f32, ${d}>>) -> bool {
  for (var k = 0u; k < ${d}u; k++) {
    let xk = (*x)[k];
    if (!(xk >= CL_X_LO[k] && xk <= CL_X_HI[k])) { return false; }
  }
  return true;
}

fn step_rk2(z: ptr<function, array<f32, 20>>, a: ptr<function, array<f32, 8>>,
            zn: ptr<function, array<f32, 20>>, cfg: MFConfig) -> bool {
  var x0: array<f32, ${d}>;
  var u0: array<f32, ${m}>;
  for (var k = 0u; k < ${d}u; k++) {
    let zk = (*z)[k];
    if (!(zk >= -1.0f && zk <= 1.0f)) { return false; }
    x0[k] = CL_X_MID[k] + CL_X_HALF[k] * zk;
  }
  for (var c = 0u; c < ${m}u; c++) {
    let ac = clamp((*a)[c], -1.0f, 1.0f);
    u0[c] = clamp(CL_U_MID[c] + CL_U_HALF[c] * ac, CL_U_LO[c], CL_U_HI[c]);
  }
  let f0 = user_rhs(&x0, &u0);
  var x1: array<f32, ${d}>;
  for (var k = 0u; k < ${d}u; k++) {
    x1[k] = x0[k] + cfg.dt * f0[k];
  }
  if (!cl_in_phys_domain(&x1)) { return false; }
  let f1 = user_rhs(&x1, &u0);
  var xNext: array<f32, ${d}>;
  for (var k = 0u; k < ${d}u; k++) {
    xNext[k] = x0[k] + 0.5f * cfg.dt * (f0[k] + f1[k]);
  }
  if (!cl_in_phys_domain(&xNext)) { return false; }
  for (var k = 0u; k < ${d}u; k++) {
    (*zn)[k] = (xNext[k] - CL_X_MID[k]) / CL_X_HALF[k];
  }
  return in_domain(zn, cfg.d, cfg.domainHi);
}

fn cost_rate_fn(z: ptr<function, array<f32, 20>>, a: ptr<function, array<f32, 8>>, cfg: MFConfig) -> f32 {
  var x0: array<f32, ${d}>;
  var u0: array<f32, ${m}>;
  for (var k = 0u; k < ${d}u; k++) {
    x0[k] = CL_X_MID[k] + CL_X_HALF[k] * (*z)[k];
  }
  for (var c = 0u; c < ${m}u; c++) {
    let ac = clamp((*a)[c], -1.0f, 1.0f);
    u0[c] = clamp(CL_U_MID[c] + CL_U_HALF[c] * ac, CL_U_LO[c], CL_U_HI[c]);
  }
  let rate = user_cost_rate(&x0, &u0);
  if (!(rate >= 0.0f)) { return 1e6f; }
  return rate;
}

fn harmonic_fn(v: f32, g: f32) -> f32 {
  if (!(g >= 0.0f)) { return 1.0f; }
  let vc = clamp(v, 0.0f, 1.0f);
  let a = g * (1.0f - vc);
  return (vc + a) / (1.0f + a);
}
`;
}

/**
 * Serializa metadados matemáticos puros de `userSpec` (para JSON / .ctrlab / exportação científica).
 */
export function serializeUserProblemSpec(spec) {
  if (!isUserAstSpec(spec)) return { ...spec };
  return {
    kind: "user_ast",
    contractVersion: spec.contractVersion,
    name: spec.name,
    d: spec.d,
    m: spec.m,
    dt: spec.dt,
    horizonSteps: spec.horizonSteps,
    substeps: spec.substeps,
    costKind: spec.costKind,
    costExpr: spec.costExpr,
    costSpec: spec.costSpec,
    dynamics: spec.dynamics.slice(),
    states: spec.states.map((s) => ({ ...s })),
    actions: spec.actions.map((a) => ({ ...a })),
    target: {
      lower: spec.target.lower.slice(),
      upper: spec.target.upper.slice(),
    },
    nominal_action: Array.from(spec.nominalAction),
    initial_states: spec.initialStates ? spec.initialStates.map((r) => Array.from(r)) : null,
    initialFeedback: spec.initialFeedback,
    parameters: spec.parameters,
  };
}

/**
 * Reconstrói um `UserProblemSpec` compilado a partir do formato serializado JSON.
 */
export function deserializeUserProblemSpec(obj) {
  if (!obj || obj.kind !== "user_ast") {
    throw new RangeError("Objeto não é um UserProblemSpec serializado (kind='user_ast')");
  }
  return createUserProblemSpec({
    name: obj.name,
    states: obj.states,
    actions: obj.actions,
    dynamics: obj.dynamics,
    target: obj.target,
    cost: obj.costSpec !== undefined ? obj.costSpec : obj.costExpr,
    dt: obj.dt,
    horizonSteps: obj.horizonSteps,
    substeps: obj.substeps ?? 4,
    nominal_action: obj.nominal_action ?? null,
    initial_states: obj.initial_states ?? null,
    initialFeedback: obj.initialFeedback ?? null,
    parameters: obj.parameters ?? null,
  });
}

/**
 * Reconstrói um benchmark interno de `MESHFREE_PROBLEMS` EXCLUSIVAMENTE como
 * expressão AST no contrato do usuário (para Teste A de validação ponta a ponta).
 */
export function builtinSpecToUserAstProblem(builtinSpec, { includeLinearInit = true } = {}) {
  const { name, d, m, dt, targetRadius, horizonSteps, costParams, chainMode } = builtinSpec;
  const states = Array.from({ length: d }, (_, k) => ({
    name: `x${k + 1}`,
    lower: -1,
    upper: 1,
    unit: "",
  }));
  const actions = Array.from({ length: m }, (_, c) => ({
    name: `u${c + 1}`,
    lower: -1,
    upper: 1,
    unit: "",
  }));
  const dynamics = new Array(d);
  const L = d / m;
  if (chainMode === 1) {
    for (let c = 0; c < m; c++) {
      const base = 2 * c;
      const neigh = (base + 2) % d;
      dynamics[base] = `x${base + 2} + 0.08 * sin(x${neigh + 1})`;
      dynamics[base + 1] = `u${c + 1}`;
    }
  } else {
    for (let c = 0; c < m; c++) {
      const base = c * L;
      const neigh = ((c + 1) % m) * L;
      for (let j = 0; j < L - 1; j++) {
        const coup = j === 0 ? ` + 0.12 * sin(x${neigh + 1})` : "";
        dynamics[base + j] = `-0.55 * x${base + j + 1} + 0.55 * x${base + j + 2}${coup}`;
      }
      dynamics[base + L - 1] = `-0.55 * x${base + L} + u${c + 1}`;
    }
  }
  const x2Sum = states.map((s) => `${s.name}^2`).join(" + ");
  const u2Sum = actions.map((a) => `${a.name}^2`).join(" + ");
  const costExpr = `${costParams[0]} + ${costParams[1]} * (${x2Sum}) / ${d} + ${costParams[2]} * (${u2Sum}) / ${m}`;

  let initialFeedback = null;
  if (includeLinearInit) {
    const K = Array.from({ length: m }, () => new Array(d).fill(0));
    for (let c = 0; c < m; c++) {
      const base = c * L;
      if (chainMode === 1) {
        K[c][base] = -0.8;
        K[c][base + 1] = -1.2;
      } else {
        for (let j = 0; j < L; j++) K[c][base + j] = -0.45 - 0.15 * j;
      }
    }
    initialFeedback = { K };
  }

  return createUserProblemSpec({
    name: `${name}_ast`,
    states,
    actions,
    dynamics,
    target: {
      lower: new Array(d).fill(-targetRadius),
      upper: new Array(d).fill(targetRadius),
    },
    cost: costExpr,
    dt,
    horizonSteps,
    substeps: 4,
    nominal_action: new Array(m).fill(0),
    initialFeedback,
  });
}

/**
 * Constrói o exemplo térmico de 6 zonas em anel da bancada (`meshlessThermalExample`
 * em `web/features/optimal_control/meshless.ts`) no contrato `epi-user-problem/1.0`.
 */
export function createWorkbenchThermalProblem({ cost = undefined, dt = 0.2, horizonSteps = 45 } = {}) {
  const conductance = [0.85, 1.1, 0.92, 0.72, 1.2, 1.0];
  const leakage = [0.20, 0.16, 0.24, 0.14, 0.22, 0.18];
  const states = Array.from({ length: 6 }, (_, i) => ({
    name: `x${i + 1}`,
    unit: "",
    lower: -1,
    upper: 1,
  }));
  const actions = [
    { name: "u1", unit: "", lower: -1, upper: 1 },
    { name: "u2", unit: "", lower: -1, upper: 1 },
  ];
  const dynamics = states.map(({ name }, i) => {
    const prev = (i + 5) % 6;
    const next = (i + 1) % 6;
    const left = `(${states[prev].name}-${name})`;
    const right = `(${states[next].name}-${name})`;
    const act = i === 0 ? "+1.6*u1" : i === 3 ? "+1.6*u2" : "";
    return `${conductance[prev]}*${left}+${conductance[i]}*${right}+0.16*(${left}^3+${right}^3)-${leakage[i]}*${name}${act}`;
  });
  const defaultCost =
    cost === undefined
      ? "0.5 + 0.35*(x1^2+x2^2+x3^2+x4^2+x5^2+x6^2)/6 + 0.15*(u1^2+u2^2)/2"
      : cost;
  return createUserProblemSpec({
    name: "workbench_thermal_6x2",
    states,
    actions,
    dynamics,
    target: { lower: new Array(6).fill(-0.18), upper: new Array(6).fill(0.18) },
    cost: defaultCost,
    dt,
    horizonSteps,
    substeps: 4,
    nominal_action: [0, 0],
    initial_states: [
      [0.10, 0.65, 0.55, 0.08, 0.45, 0.60],
      [-0.10, -0.55, -0.62, -0.05, -0.65, -0.45],
      [0.45, 0.55, 0.28, -0.23, -0.38, -0.48],
      [-0.40, -0.46, -0.28, 0.22, 0.55, 0.41],
      [0.40, 0.30, 0.45, 0.48, 0.30, 0.49],
      [-0.36, -0.48, -0.29, -0.44, -0.33, -0.48],
    ],
    parameters: { conductance, leakage },
  });
}
