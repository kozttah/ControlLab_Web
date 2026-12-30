/**
 * Camada 2 — Arquivo de Especialistas e Gating MoE baseado em Bellman (WP-EPI-27).
 *
 * Separação rigorosa de rollouts completos:
 *  - Este módulo NÃO importa nem invoca `evaluateTrajectoryStrict`.
 *  - `training_full_rollouts === 0` e `gating_full_rollouts === 0` por construção.
 *  - Construção do arquivo regional utiliza exclusivamente funções valor `Vbar_i(x)`
 *    obtidas por Fitted Policy Evaluation (`fitted_bellman`) e diversidade funcional.
 *  - Modalidades de gating:
 *      * `champion`: política campeã individual (`actor 0`).
 *      * `value_switch`: `i* = argmin_i Vbar_i(x)`, `u = pi_{i*}(x)`.
 *      * `bellman_switch`: principal nova modalidade — para cada especialista `i`,
 *        integra 1 passo `x_next = F(x, pi_i(x))`, avalia o envelope inferior dos críticos
 *        `W_env(x_next) = min_j Vbar_j(x_next)` e escolhe `argmin_i H(g_i, W_env(x_next))`.
 *      * `regional_bellman_switch`: restringe candidatos a `{campeã, líder regional, ativo}`,
 *        suportando explicitamente `envelopeScope: "global" | "regional"`.
 *  - Recusa misturar silenciosamente críticos treinados por rollouts quando em modo Bellman puro.
 */

import {
  MESHFREE_PROBLEMS,
  buildProjectionMatrix,
  evalBasisF64,
} from "./meshfree.mjs";
import {
  evalBasisFP32,
  integrateControlPeriodStrict,
  isFiniteVector,
  isInDomainStrictSpec,
  isInTargetStrictSpec,
  classifyOutcome,
} from "./strict_rollout.mjs";
import {
  denormalizeAction,
  deserializeUserProblemSpec,
  isUserAstSpec,
  normalizeState,
  normalizeStateF32,
  serializeUserProblemSpec,
} from "./user_problem_contract.mjs";
import {
  assignRegionForSpec,
  buildMaxMinRegions,
  computeActorThetaHash,
  computeBasisHash,
  computeFunctionalSignature,
  computeSpecHash,
} from "./mono_archive.mjs";
import {
  buildFixedPolicyTransitionCache,
  evalCriticFromPhi,
  evaluateBellmanDiagnosticsOnStates,
  harmonicBellmanOp,
  runFittedPolicyEvaluation,
} from "./bellman_epi.mjs";

const f32 = Math.fround;

export const BELLMAN_ARCHIVE_SCHEMA = "epi-bellman-moe-archive/1";
export const BELLMAN_GATING_MODES = Object.freeze([
  "champion",
  "value_switch",
  "bellman_switch",
  "regional_bellman_switch",
]);
export const ENVELOPE_SCOPES = Object.freeze(["global", "regional"]);

function float64ArrayToHex(arr) {
  const buf = new ArrayBuffer(8);
  const f64 = new Float64Array(buf);
  const u32 = new Uint32Array(buf);
  const out = new Array(arr.length);
  for (let i = 0; i < arr.length; i++) {
    f64[0] = arr[i];
    out[i] =
      u32[1].toString(16).padStart(8, "0") +
      u32[0].toString(16).padStart(8, "0");
  }
  return out;
}

function hexToFloat64Array(hexArr) {
  const buf = new ArrayBuffer(8);
  const f64 = new Float64Array(buf);
  const u32 = new Uint32Array(buf);
  const out = new Float64Array(hexArr.length);
  for (let i = 0; i < hexArr.length; i++) {
    const h = hexArr[i];
    u32[1] = parseInt(h.slice(0, 8), 16) >>> 0;
    u32[0] = parseInt(h.slice(8, 16), 16) >>> 0;
    out[i] = f64[0];
  }
  return out;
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

function evalActorFromPhi(spec, theta, thetaOffset, phi, B, m, precision = "f64") {
  const userAst = isUserAstSpec(spec);
  const uNorm = new Float64Array(m);
  for (let a = 0; a < m; a++) {
    let s = 0.0;
    if (precision === "f32") {
      let sf = 0;
      for (let b = 0; b < B; b++) {
        sf = f32(sf + f32(f32(theta[thetaOffset + b * m + a]) * f32(phi[b])));
      }
      s = sf;
    } else {
      for (let b = 0; b < B; b++) {
        s += theta[thetaOffset + b * m + a] * phi[b];
      }
    }
    if (!Number.isFinite(s)) s = 0.0;
    uNorm[a] = s < -1 ? -1 : s > 1 ? 1 : s;
  }
  return userAst ? denormalizeAction(spec, uNorm) : uNorm;
}

function isFiniteSlice(arr, offset, len) {
  if (!arr || offset + len > arr.length) return false;
  for (let i = 0; i < len; i++) {
    if (!Number.isFinite(arr[offset + i])) return false;
  }
  return true;
}

function ensureBellmanCriticSource(archive, allowNonBellmanCritics = false) {
  if (allowNonBellmanCritics === true) return;
  if (!archive || archive.criticSource !== "fitted_bellman") {
    throw new RangeError(
      `Modo Bellman puro exige archive.criticSource === "fitted_bellman" (recebido: "${archive?.criticSource ?? "indefinido"}"). ` +
      "Críticos treinados por regressão de rollouts não podem ser usados silenciosamente no gating Bellman.",
    );
  }
}

/**
 * Constrói o arquivo congelado MoE baseado exclusivamente em funções valor de Bellman
 * (`fitted_bellman`), preservando atores e críticos correspondentes sem executar rollouts.
 */
export function buildBellmanFrozenArchive({
  spec,
  basis,
  finalTheta,
  finalW = null,
  archiveSnapshot = null,
  selectionStates,
  selectionCount,
  maxRegions = 8,
  minOccupancy = 8,
  maxSpecialists = 9,
  ridge = 1e-4,
  evalSweeps = 12,
  dampingAlpha = 0.7,
  substeps = 4,
  precision = "f64",
  requireBellmanCritics = true,
  maxResidualMultiplier = 4.0,
  counters = null,
}) {
  if (!spec || !basis || !finalTheta) {
    throw new Error("buildBellmanFrozenArchive requer spec, basis e finalTheta.");
  }
  if (
    requireBellmanCritics &&
    archiveSnapshot?.criticSource &&
    archiveSnapshot.criticSource !== "fitted_bellman"
  ) {
    throw new RangeError(
      `buildBellmanFrozenArchive recusa snapshot com criticSource="${archiveSnapshot.criticSource}". ` +
      "Use apenas snapshots gerados por Fitted Policy Evaluation (fitted_bellman).",
    );
  }

  const t0 = performance.now();
  const d = spec.d;
  const m = spec.m;
  const B = basis.B;
  const actorLen = B * m;

  const localCounters = counters ?? {
    dynamicEvalsTraining: 0,
    bellmanTransitions: 0,
    training_full_rollouts: 0,
    validation_full_rollouts: 0,
    gating_full_rollouts: 0,
    criticEvaluations: 0,
    actorEvaluations: 0,
  };

  // 1. Partição regional max-min nos estados de seleção
  const regions = buildMaxMinRegions(spec, selectionStates, selectionCount, {
    maxRegions,
    minOccupancy,
  });
  const R = regions.regionCount;

  // 2. Coleta de candidatos (índice 0 = campeã global, depois população e histórico)
  const rawCandidates = [];
  rawCandidates.push({
    role: "champion",
    theta: Float32Array.from(finalTheta.subarray(0, actorLen), f32),
    w: finalW && isFiniteSlice(finalW, 0, B) ? Float64Array.from(finalW.subarray(0, B)) : null,
  });

  if (archiveSnapshot?.lastEvaluatedTheta) {
    const popTheta = archiveSnapshot.lastEvaluatedTheta;
    const popW = archiveSnapshot.lastEvaluatedW ?? null;
    const nPop = Math.floor(popTheta.length / actorLen);
    for (let p = 0; p < nPop; p++) {
      const th = popTheta.subarray(p * actorLen, (p + 1) * actorLen);
      if (!isFiniteSlice(th, 0, actorLen)) continue;
      const wSlice =
        popW && isFiniteSlice(popW, p * B, B)
          ? Float64Array.from(popW.subarray(p * B, (p + 1) * B))
          : null;
      rawCandidates.push({
        role: `pop_${p}`,
        theta: Float32Array.from(th, f32),
        w: wSlice,
      });
    }
  }

  if (Array.isArray(archiveSnapshot?.historicalChampionThetas)) {
    const histWs = archiveSnapshot.historicalChampionWs ?? [];
    for (let h = 0; h < archiveSnapshot.historicalChampionThetas.length; h++) {
      const th = archiveSnapshot.historicalChampionThetas[h];
      if (!th || !isFiniteSlice(th, 0, actorLen)) continue;
      const hw = histWs[h];
      rawCandidates.push({
        role: `hist_champ_${h}`,
        theta: Float32Array.from(th.subarray(0, actorLen), f32),
        w: hw && isFiniteSlice(hw, 0, B) ? Float64Array.from(hw.subarray(0, B)) : null,
      });
    }
  }

  // 3. Deduplicação funcional (mantém campeã sempre no índice 0)
  const sigCount = Math.min(64, selectionCount);
  const uniqueCandidates = [];
  const seenSigKeys = new Set();
  const rejectedCandidates = [];

  for (let c = 0; c < rawCandidates.length; c++) {
    const cand = rawCandidates[c];
    const sig = computeFunctionalSignature(
      cand.theta,
      basis,
      m,
      selectionStates,
      selectionCount,
      sigCount,
      spec,
    );
    if (!sig) {
      rejectedCandidates.push({ role: cand.role, reason: "non_finite_action" });
      continue;
    }
    if (c > 0 && seenSigKeys.has(sig.hash)) {
      rejectedCandidates.push({ role: cand.role, reason: "functional_duplicate" });
      continue;
    }
    seenSigKeys.add(sig.hash);
    uniqueCandidates.push({ ...cand, signatureHash: sig.hash });
  }

  const nCand = uniqueCandidates.length;
  const candThetaFlat = new Float32Array(nCand * actorLen);
  const candWFlat = new Float64Array(nCand * B);
  const missingCriticIndices = [];

  for (let c = 0; c < nCand; c++) {
    candThetaFlat.set(uniqueCandidates[c].theta, c * actorLen);
    if (uniqueCandidates[c].w) {
      candWFlat.set(uniqueCandidates[c].w, c * B);
    } else {
      missingCriticIndices.push(c);
    }
  }

  // 4. Reavalia por Bellman (FPE) qualquer crítico ausente ou desatualizado (0 rollouts!)
  if (missingCriticIndices.length > 0) {
    const nMiss = missingCriticIndices.length;
    const subTheta = new Float32Array(nMiss * actorLen);
    for (let k = 0; k < nMiss; k++) {
      const idx = missingCriticIndices[k];
      subTheta.set(
        candThetaFlat.subarray(idx * actorLen, (idx + 1) * actorLen),
        k * actorLen,
      );
    }
    const cache = buildFixedPolicyTransitionCache(
      spec,
      basis,
      subTheta,
      nMiss,
      selectionStates,
      selectionCount,
      { substeps, precision, counters: localCounters },
    );
    const selNorm = new Float64Array(selectionCount * d);
    for (let j = 0; j < selectionCount; j++) {
      const xj = selectionStates.subarray(j * d, (j + 1) * d);
      const zn = isUserAstSpec(spec) ? normalizeState(spec, xj) : xj;
      selNorm.set(zn, j * d);
    }
    const { MprojF32: Mproj } = buildProjectionMatrix(selNorm, selectionCount, basis, ridge);
    const reEval = runFittedPolicyEvaluation(
      spec,
      basis,
      cache,
      Mproj,
      {
        sweeps: evalSweeps,
        dampingAlpha,
        precision,
        counters: localCounters,
      },
    );
    for (let k = 0; k < nMiss; k++) {
      const idx = missingCriticIndices[k];
      candWFlat.set(reEval.W.subarray(k * B, (k + 1) * B), idx * B);
    }
  }

  // 5. Avalia diagnósticos de Bellman (r_pi, Vbar_i) em todos os estados de seleção
  const diag = evaluateBellmanDiagnosticsOnStates(
    spec,
    basis,
    candThetaFlat,
    candWFlat,
    nCand,
    selectionStates,
    selectionCount,
    { substeps, precision, counters: localCounters },
  );

  // 6. Avalia Vbar_i(x) por região e aplica filtro de confiabilidade (nunca escolhe só por menor resíduo)
  const champRms = Math.max(1e-4, diag.perPolicy[0].bellmanResidual.rms);
  const maxAllowedRms = Math.max(0.5, champRms * maxResidualMultiplier);

  const reliableMask = new Uint8Array(nCand);
  reliableMask[0] = 1; // campeã sempre elegível
  for (let c = 1; c < nCand; c++) {
    const res = diag.perPolicy[c].bellmanResidual;
    const allSaturated = res.saturatedCount >= selectionCount;
    const tooNoisy = !Number.isFinite(res.rms) || res.rms > maxAllowedRms;
    if (allSaturated) {
      rejectedCandidates.push({
        role: uniqueCandidates[c].role,
        reason: "all_values_saturated",
        residualRms: res.rms,
      });
    } else if (tooNoisy) {
      rejectedCandidates.push({
        role: uniqueCandidates[c].role,
        reason: "unreliable_bellman_critic",
        residualRms: res.rms,
        threshold: maxAllowedRms,
      });
    } else {
      reliableMask[c] = 1;
    }
  }

  // Pré-calcula Phi(x) nos estados de seleção para pontuação regional score(i, r) = mean_{x in Omega_r} Vbar_i(x)
  const regionScores = Array.from({ length: nCand }, () => new Float64Array(R));
  const regionDenoms = new Int32Array(R);
  for (let j = 0; j < selectionCount; j++) {
    const r = regions.labels[j];
    regionDenoms[r]++;
    const x = selectionStates.subarray(j * d, (j + 1) * d);
    const phi = evalBasisForSpec(spec, basis, x, precision);
    for (let c = 0; c < nCand; c++) {
      if (!reliableMask[c]) continue;
      const v = evalCriticFromPhi(candWFlat, c * B, phi, B, precision);
      regionScores[c][r] += v;
      localCounters.criticEvaluations++;
    }
  }
  for (let c = 0; c < nCand; c++) {
    for (let r = 0; r < R; r++) {
      regionScores[c][r] =
        regionDenoms[r] > 0 && reliableMask[c]
          ? regionScores[c][r] / regionDenoms[r]
          : Number.POSITIVE_INFINITY;
    }
  }

  // 7. Seleciona líderes regionais com desempate em favor da campeã (margem 1e-6)
  const regionBestCand = new Int32Array(R);
  const selectedCandSet = new Set([0]);
  const selectedCandOrder = [0];

  for (let r = 0; r < R; r++) {
    let bestC = 0;
    let bestScore = regionScores[0][r];
    for (let c = 1; c < nCand; c++) {
      if (!reliableMask[c]) continue;
      const sc = regionScores[c][r];
      if (sc + 1e-6 < bestScore) {
        bestScore = sc;
        bestC = c;
      }
    }
    regionBestCand[r] = bestC;
    if (!selectedCandSet.has(bestC) && selectedCandOrder.length < maxSpecialists) {
      selectedCandSet.add(bestC);
      selectedCandOrder.push(bestC);
    }
  }

  // Mapeia candidato -> índice final no arquivo (0..A-1)
  const candToActor = new Map();
  for (let a = 0; a < selectedCandOrder.length; a++) {
    candToActor.set(selectedCandOrder[a], a);
  }

  const A = selectedCandOrder.length;
  const leader = new Int32Array(R);
  for (let r = 0; r < R; r++) {
    const c = regionBestCand[r];
    leader[r] = candToActor.has(c) ? candToActor.get(c) : 0;
  }

  const theta = new Float32Array(A * actorLen);
  const criticsW = new Float32Array(A * B);
  const criticsWF64 = new Float64Array(A * B);
  const actorIds = new Array(A);
  const actorRoles = new Array(A);
  const actorThetaHashes = new Array(A);
  const criticDiagnostics = new Array(A);

  for (let a = 0; a < A; a++) {
    const c = selectedCandOrder[a];
    const th = candThetaFlat.subarray(c * actorLen, (c + 1) * actorLen);
    const w = candWFlat.subarray(c * B, (c + 1) * B);
    theta.set(th, a * actorLen);
    criticsWF64.set(w, a * B);
    for (let b = 0; b < B; b++) {
      criticsW[a * B + b] = f32(w[b]);
    }
    actorIds[a] = a === 0 ? "C" : `E${a}`;
    actorRoles[a] = uniqueCandidates[c].role;
    actorThetaHashes[a] = computeActorThetaHash(th);
    criticDiagnostics[a] = {
      actorId: actorIds[a],
      meanHarmonicSelection: diag.perPolicy[c].meanHarmonic,
      meanRecoveredPhysicalSelection: diag.perPolicy[c].meanRecoveredPhysical,
      bellmanResidual: diag.perPolicy[c].bellmanResidual,
      regionScores: Array.from(regionScores[c]),
    };
  }

  return {
    schema: BELLMAN_ARCHIVE_SCHEMA,
    evaluationMode: "fitted_bellman",
    criticSource: "fitted_bellman",
    precision,
    spec,
    basis,
    specHash: computeSpecHash(spec),
    basisHash: computeBasisHash(basis),
    actorCount: A,
    regionCount: R,
    actorIds,
    actorRoles,
    actorThetaHashes,
    theta,
    criticsW,
    criticsWF64,
    regionCenters: regions.centers,
    regionCounts: regions.counts,
    leader,
    criticDiagnostics,
    populationBellmanResidualSelection: diag.populationBellmanResidual,
    diagnostics: {
      buildMs: performance.now() - t0,
      rawCandidateCount: rawCandidates.length,
      uniqueCandidateCount: nCand,
      reEvaluatedCriticCount: missingCriticIndices.length,
      rejectedCandidates,
      counters: { ...localCounters },
    },
  };
}

/**
 * Seleciona a ação de um passo usando o MoE baseado em Bellman (0 rollouts completos!).
 *
 * Modalidades:
 *  - `champion`: ator 0 (`u = pi_0(x)`)
 *  - `value_switch`: `i* = argmin_i Vbar_i(x)`, `u = pi_{i*}(x)`
 *  - `bellman_switch`: `Q_i(x) = H(g(x, pi_i(x)), min_j Vbar_j(F(x, pi_i(x))))`, `i* = argmin_i Q_i(x)`
 *  - `regional_bellman_switch`: candidatos `{0, leader[r(x)], activeActor}`,
 *    com `envelopeScope = "global"` (envelope sobre todos os A críticos) ou `"regional"` (apenas candidatos).
 */
export function selectBellmanMoeAction(
  archive,
  x,
  mode = "bellman_switch",
  state = null,
  {
    envelopeScope = "global",
    substeps = null,
    precision = null,
    tieTol = 1e-12,
    allowNonBellmanCritics = false,
  } = {},
) {
  if (!BELLMAN_GATING_MODES.includes(mode)) {
    throw new RangeError(`Modalidade de gating Bellman desconhecida: "${mode}".`);
  }
  if (!ENVELOPE_SCOPES.includes(envelopeScope)) {
    throw new RangeError(`envelopeScope inválido: "${envelopeScope}".`);
  }
  ensureBellmanCriticSource(archive, allowNonBellmanCritics);

  const spec = archive.spec;
  const basis = archive.basis;
  const B = basis.B;
  const m = spec.m;
  const actorLen = B * m;
  const A = archive.actorCount;
  const prec = precision ?? archive.precision ?? "f64";
  const sub = substeps ?? spec.substeps ?? 4;
  const wBuf = prec === "f32" ? archive.criticsW : archive.criticsWF64 ?? archive.criticsW;
  const prevActor = state && Number.isInteger(state.activeActor) ? state.activeActor : 0;

  const countersDelta = {
    bellmanTransitions: 0,
    criticEvaluations: 0,
    actorEvaluations: 0,
    gating_full_rollouts: 0,
  };

  const region = assignRegionForSpec(spec, x, archive.regionCenters, archive.regionCount);
  const phiX = evalBasisForSpec(spec, basis, x, prec);

  // Sempre calcula Vbar_i(x) no estado corrente para diagnóstico (e uso direto em value_switch)
  const vValues = new Float64Array(A);
  for (let i = 0; i < A; i++) {
    vValues[i] = evalCriticFromPhi(wBuf, i * B, phiX, B, prec);
    countersDelta.criticEvaluations++;
  }

  if (mode === "champion" || A === 1) {
    const command = evalActorFromPhi(spec, archive.theta, 0, phiX, B, m, prec);
    countersDelta.actorEvaluations++;
    return {
      mode,
      actorIdx: 0,
      actorId: archive.actorIds[0],
      command,
      region,
      candidates: [0],
      envelopeScope,
      vValues: Array.from(vValues),
      qValues: null,
      envAtNext: null,
      bestGap: 0,
      switched: prevActor !== 0,
      validCandidateCount: 1,
      countersDelta,
    };
  }

  if (mode === "value_switch") {
    let bestIdx = 0;
    let bestV = vValues[0];
    let secondV = Number.POSITIVE_INFINITY;
    for (let i = 1; i < A; i++) {
      const v = vValues[i];
      if (v + tieTol < bestV) {
        secondV = bestV;
        bestV = v;
        bestIdx = i;
      } else if (v < secondV) {
        secondV = v;
      }
    }
    // Desempate determinístico em favor do especialista ativo, se dentro de tieTol
    if (prevActor >= 0 && prevActor < A && Math.abs(vValues[prevActor] - bestV) <= tieTol) {
      bestIdx = prevActor;
    } else if (Math.abs(vValues[0] - bestV) <= tieTol) {
      bestIdx = 0;
    }
    const command = evalActorFromPhi(spec, archive.theta, bestIdx * actorLen, phiX, B, m, prec);
    countersDelta.actorEvaluations++;
    return {
      mode,
      actorIdx: bestIdx,
      actorId: archive.actorIds[bestIdx],
      command,
      region,
      candidates: Array.from({ length: A }, (_, i) => i),
      envelopeScope: "current_state",
      vValues: Array.from(vValues),
      qValues: null,
      envAtNext: null,
      bestGap: Number.isFinite(secondV) ? Math.max(0, secondV - bestV) : 0,
      switched: prevActor !== bestIdx,
      validCandidateCount: A,
      countersDelta,
    };
  }

  // bellman_switch ou regional_bellman_switch
  let candidates;
  if (mode === "regional_bellman_switch") {
    const set = new Set([0]);
    const regLeader = archive.leader[region] ?? 0;
    if (regLeader >= 0 && regLeader < A) set.add(regLeader);
    if (prevActor >= 0 && prevActor < A) set.add(prevActor);
    candidates = Array.from(set).sort((a, b) => a - b);
  } else {
    candidates = Array.from({ length: A }, (_, i) => i);
  }

  const envelopeIndices =
    mode === "regional_bellman_switch" && envelopeScope === "regional"
      ? candidates
      : Array.from({ length: A }, (_, i) => i);

  const nCand = candidates.length;
  const qValues = new Float64Array(nCand);
  const envAtNext = new Float64Array(nCand);
  const commands = new Array(nCand);
  const validFlags = new Uint8Array(nCand);
  let validCandidateCount = 0;

  for (let ci = 0; ci < nCand; ci++) {
    const actorIdx = candidates[ci];
    const u = evalActorFromPhi(spec, archive.theta, actorIdx * actorLen, phiX, B, m, prec);
    commands[ci] = u;
    countersDelta.actorEvaluations++;

    const step = integrateControlPeriodStrict(spec, x, u, sub, prec);
    countersDelta.bellmanTransitions++;

    if (step.status !== "ok" || !isInDomainStrictSpec(spec, step.next)) {
      envAtNext[ci] = 1.0;
      qValues[ci] = 1.0;
      validFlags[ci] = 0;
      continue;
    }

    validFlags[ci] = 1;
    validCandidateCount++;

    if (isInTargetStrictSpec(spec, step.next)) {
      envAtNext[ci] = 0.0;
      qValues[ci] = harmonicBellmanOp(step.stageCost, 0.0);
      continue;
    }

    const phiNext = evalBasisForSpec(spec, basis, step.next, prec);
    let minV = 1.0;
    for (let e = 0; e < envelopeIndices.length; e++) {
      const critIdx = envelopeIndices[e];
      const vn = evalCriticFromPhi(wBuf, critIdx * B, phiNext, B, prec);
      countersDelta.criticEvaluations++;
      if (vn < minV) minV = vn;
    }
    envAtNext[ci] = minV;
    qValues[ci] = harmonicBellmanOp(step.stageCost, minV);
  }

  // Seleciona melhor candidato com desempate determinístico (ativo -> campeã -> menor índice)
  let bestCi = 0;
  let bestQ = Number.POSITIVE_INFINITY;
  let secondQ = Number.POSITIVE_INFINITY;

  for (let ci = 0; ci < nCand; ci++) {
    // Prefere candidatos válidos quando há pelo menos um válido
    const score = validCandidateCount > 0 && !validFlags[ci] ? 2.0 : qValues[ci];
    if (score + tieTol < bestQ) {
      secondQ = bestQ;
      bestQ = score;
      bestCi = ci;
    } else if (score < secondQ) {
      secondQ = score;
    }
  }

  // Desempate determinístico
  const activeCi = candidates.indexOf(prevActor);
  const champCi = candidates.indexOf(0);
  if (
    activeCi >= 0 &&
    (validCandidateCount === 0 || validFlags[activeCi]) &&
    Math.abs(qValues[activeCi] - bestQ) <= tieTol
  ) {
    bestCi = activeCi;
  } else if (
    champCi >= 0 &&
    (validCandidateCount === 0 || validFlags[champCi]) &&
    Math.abs(qValues[champCi] - bestQ) <= tieTol
  ) {
    bestCi = champCi;
  }

  const chosenActor = candidates[bestCi];
  const bestGap =
    Number.isFinite(secondQ) && secondQ <= 1.5 ? Math.max(0, secondQ - bestQ) : 0;

  return {
    mode,
    actorIdx: chosenActor,
    actorId: archive.actorIds[chosenActor],
    command: commands[bestCi],
    region,
    candidates,
    envelopeScope,
    vValues: Array.from(vValues),
    qValues: Array.from(qValues),
    envAtNext: Array.from(envAtNext),
    bestGap,
    switched: prevActor !== chosenActor,
    validCandidateCount,
    countersDelta,
  };
}

/**
 * Simula uma trajetória completa em malha fechada usando o seletor MoE baseado em Bellman.
 * A simulação do sistema controlado é a execução normal da planta (`gating_full_rollouts === 0`).
 */
export function simulateBellmanMoeEpisode(
  archive,
  x0,
  mode = "bellman_switch",
  {
    envelopeScope = "global",
    horizonSteps = null,
    substeps = null,
    precision = "f64",
    gatingPrecision = null,
    staySteps = 0,
    stayTolFactor = 1.05,
    stayObjectiveMode = "admissibility_only",
    tieTol = 1e-12,
    recordTrace = false,
    allowNonBellmanCritics = false,
  } = {},
) {
  ensureBellmanCriticSource(archive, allowNonBellmanCritics);

  const spec = archive.spec;
  const d = spec.d;
  const m = spec.m;
  const H = horizonSteps ?? spec.horizonSteps;
  const sub = substeps ?? spec.substeps ?? 4;
  const gPrec = gatingPrecision ?? archive.precision ?? "f64";

  let x = Float64Array.from(x0);
  const state = { activeActor: 0 };
  const tStart = performance.now();

  let status = "timeout";
  let failureReason = null;
  let physicalCost = 0.0;
  let arrivalStep = null;
  let consecutiveTargetSteps = 0;
  let consecutiveTolSteps = 0;
  let stayStrict = staySteps <= 0 ? null : false;
  let stayTolerated = staySteps <= 0 ? null : false;
  let switchCount = 0;
  let initialSelectionChanged = false;
  let subsequentSwitchCount = 0;
  let controlTV = 0.0;
  let prevU = null;

  const selectionLatenciesMs = [];
  const bestGaps = [];
  const activeActorsUsed = new Set();
  const trace = recordTrace ? [] : null;
  const counters = {
    plantSteps: 0,
    bellmanTransitions: 0,
    criticEvaluations: 0,
    actorEvaluations: 0,
    gating_full_rollouts: 0,
  };

  if (!isFiniteVector(x, d) || !isInDomainStrictSpec(spec, x)) {
    status = "out_of_domain";
    failureReason = "initial_state_out_of_domain";
  } else if (isInTargetStrictSpec(spec, x) && staySteps <= 0) {
    status = "arrived";
    arrivalStep = 0;
  }

  let stepsExecuted = 0;
  if (status === "timeout") {
    const maxSteps = H + Math.max(0, staySteps);
    for (let k = 0; k < maxSteps; k++) {
      const tSel0 = performance.now();
      const sel = selectBellmanMoeAction(archive, x, mode, state, {
        envelopeScope,
        substeps: sub,
        precision: gPrec,
        tieTol,
        allowNonBellmanCritics,
      });
      selectionLatenciesMs.push(performance.now() - tSel0);

      counters.bellmanTransitions += sel.countersDelta.bellmanTransitions;
      counters.criticEvaluations += sel.countersDelta.criticEvaluations;
      counters.actorEvaluations += sel.countersDelta.actorEvaluations;
      bestGaps.push(sel.bestGap);

      if (k === 0) {
        if (sel.actorIdx !== 0) initialSelectionChanged = true;
      } else if (sel.actorIdx !== state.activeActor) {
        switchCount++;
        subsequentSwitchCount++;
      }
      state.activeActor = sel.actorIdx;
      activeActorsUsed.add(sel.actorIdx);

      const u = sel.command;
      if (prevU) {
        let diffNorm = 0.0;
        for (let a = 0; a < m; a++) diffNorm += Math.abs(u[a] - prevU[a]);
        controlTV += diffNorm;
      }
      prevU = Float64Array.from(u);

      const step = integrateControlPeriodStrict(spec, x, u, sub, precision);
      counters.plantSteps++;
      stepsExecuted = k + 1;

      if (step.status === "invalid" || !step.next || !isFiniteVector(step.next, d)) {
        status = "numeric_failure";
        failureReason = step.reason ?? "non_finite_step";
        physicalCost = Number.POSITIVE_INFINITY;
        break;
      }

      if (step.status === "exit" || !isInDomainStrictSpec(spec, step.next)) {
        x = step.next;
        status = "out_of_domain";
        failureReason = step.reason ?? "domain_exit";
        physicalCost = Number.POSITIVE_INFINITY;
        break;
      }

      const inStayPhase = arrivalStep !== null;
      if (!inStayPhase || stayObjectiveMode === "include_stay_cost") {
        physicalCost += step.stageCost;
      }

      if (recordTrace) {
        trace.push({
          step: k,
          state: Array.from(x),
          action: Array.from(u),
          region: sel.region,
          actorIdx: sel.actorIdx,
          actorId: sel.actorId,
          stageCost: step.stageCost,
          vValues: sel.vValues,
          qValues: sel.qValues,
          bestGap: sel.bestGap,
          nextState: Array.from(step.next),
        });
      }

      x = step.next;

      if (!isInDomainStrictSpec(spec, x)) {
        status = "out_of_domain";
        failureReason = "domain_exit";
        physicalCost = Number.POSITIVE_INFINITY;
        break;
      }

      const inTarget = isInTargetStrictSpec(spec, x, 1.0);
      const inTargetTol = isInTargetStrictSpec(spec, x, stayTolFactor);

      if (arrivalStep === null && inTarget) {
        arrivalStep = k + 1;
        if (staySteps <= 0) {
          status = "arrived";
          break;
        }
        consecutiveTargetSteps = 0;
        consecutiveTolSteps = 0;
      } else if (arrivalStep !== null && staySteps > 0) {
        if (inTarget) consecutiveTargetSteps++;
        if (inTargetTol) consecutiveTolSteps++;
        if (k + 1 - arrivalStep >= staySteps) {
          stayStrict = consecutiveTargetSteps >= staySteps;
          stayTolerated = consecutiveTolSteps >= staySteps;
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

  const totalMs = performance.now() - tStart;
  const harmonicCost = Number.isFinite(physicalCost)
    ? physicalCost / (1.0 + physicalCost)
    : 1.0;

  const sortedLat = selectionLatenciesMs.slice().sort((a, b) => a - b);
  const medianLatencyMs =
    sortedLat.length > 0 ? sortedLat[Math.floor(sortedLat.length / 2)] : 0;
  const p95LatencyMs =
    sortedLat.length > 0
      ? sortedLat[Math.min(sortedLat.length - 1, Math.floor(sortedLat.length * 0.95))]
      : 0;
  const maxLatencyMs = sortedLat.length > 0 ? sortedLat[sortedLat.length - 1] : 0;

  const meanBestGap =
    bestGaps.length > 0
      ? bestGaps.reduce((acc, v) => acc + v, 0) / bestGaps.length
      : 0;

  const outcome = classifyOutcome({
    status,
    stayStrict,
    stayTolerated,
    reason: failureReason,
  });

  return {
    mode,
    envelopeScope,
    status,
    outcome,
    arrived: status === "arrived",
    stayStrict,
    stayTolerated,
    arrivalStep,
    steps: stepsExecuted,
    physicalCost,
    harmonicCost,
    switchCount,
    initialSelectionChanged,
    subsequentSwitchCount,
    switchFrequency: stepsExecuted > 1 ? subsequentSwitchCount / (stepsExecuted - 1) : 0,
    controlTV,
    activeSpecialistCount: activeActorsUsed.size,
    meanBestGap,
    totalMs,
    medianLatencyMs,
    p95LatencyMs,
    maxLatencyMs,
    finalState: Array.from(x),
    counters,
    trace,
  };
}

/**
 * Serializa o arquivo MoE Bellman preservando atores e críticos treinados por FPE
 * (incluindo representação hexadecimal IEEE-754 exata em FP64 para reprodutibilidade).
 */
export function serializeBellmanArchive(archive) {
  ensureBellmanCriticSource(archive, false);
  const specObj = isUserAstSpec(archive.spec)
    ? serializeUserProblemSpec(archive.spec)
    : {
        kind: "builtin_chain",
        name: archive.spec.name,
        d: archive.spec.d,
        m: archive.spec.m,
        dt: archive.spec.dt,
        targetRadius: archive.spec.targetRadius,
        horizonSteps: archive.spec.horizonSteps,
        costParams: archive.spec.costParams,
        costMode: archive.spec.costMode ?? null,
        chainMode: archive.spec.chainMode,
      };

  const criticsWF64 =
    archive.criticsWF64 instanceof Float64Array
      ? archive.criticsWF64
      : Float64Array.from(archive.criticsW);

  return {
    schema: BELLMAN_ARCHIVE_SCHEMA,
    evaluationMode: archive.evaluationMode,
    criticSource: archive.criticSource,
    precision: archive.precision,
    specHash: archive.specHash,
    basisHash: archive.basisHash,
    spec: specObj,
    basis: {
      basisType: archive.basis.basisType,
      d: archive.basis.d,
      H: archive.basis.H,
      B: archive.basis.B,
      params: Array.from(archive.basis.params),
    },
    actorCount: archive.actorCount,
    regionCount: archive.regionCount,
    actorIds: [...archive.actorIds],
    actorRoles: [...archive.actorRoles],
    actorThetaHashes: [...archive.actorThetaHashes],
    theta: Array.from(archive.theta),
    criticsW: Array.from(archive.criticsW),
    criticsWF64Hex: float64ArrayToHex(criticsWF64),
    regionCenters: Array.from(archive.regionCenters),
    regionCounts: Array.from(archive.regionCounts),
    leader: Array.from(archive.leader),
    criticDiagnostics: archive.criticDiagnostics,
    populationBellmanResidualSelection: archive.populationBellmanResidualSelection,
  };
}

/**
 * Desserializa o arquivo MoE Bellman e valida proveniência `fitted_bellman`.
 */
export function deserializeBellmanArchive(jsonObj) {
  if (!jsonObj || jsonObj.schema !== BELLMAN_ARCHIVE_SCHEMA) {
    throw new Error(
      `Schema de arquivo Bellman inválido: esperado "${BELLMAN_ARCHIVE_SCHEMA}", recebido "${jsonObj?.schema}".`,
    );
  }
  if (jsonObj.criticSource !== "fitted_bellman") {
    throw new RangeError(
      `Arquivo Bellman corrompido ou adulterado: criticSource="${jsonObj.criticSource}".`,
    );
  }

  let spec;
  if (jsonObj.spec?.kind === "user_ast") {
    spec = deserializeUserProblemSpec(jsonObj.spec);
  } else {
    const builtin = MESHFREE_PROBLEMS[jsonObj.spec?.name];
    spec = builtin ? { ...builtin, ...jsonObj.spec } : jsonObj.spec;
  }

  const basis = {
    basisType: jsonObj.basis.basisType,
    d: jsonObj.basis.d,
    H: jsonObj.basis.H,
    B: jsonObj.basis.B,
    params: Float32Array.from(jsonObj.basis.params),
  };

  const criticsWF64 = Array.isArray(jsonObj.criticsWF64Hex)
    ? hexToFloat64Array(jsonObj.criticsWF64Hex)
    : Float64Array.from(jsonObj.criticsW);

  const archive = {
    schema: BELLMAN_ARCHIVE_SCHEMA,
    evaluationMode: jsonObj.evaluationMode ?? "fitted_bellman",
    criticSource: "fitted_bellman",
    precision: jsonObj.precision ?? "f64",
    spec,
    basis,
    specHash: jsonObj.specHash ?? computeSpecHash(spec),
    basisHash: jsonObj.basisHash ?? computeBasisHash(basis),
    actorCount: jsonObj.actorCount,
    regionCount: jsonObj.regionCount,
    actorIds: [...jsonObj.actorIds],
    actorRoles: [...jsonObj.actorRoles],
    actorThetaHashes: [...jsonObj.actorThetaHashes],
    theta: Float32Array.from(jsonObj.theta),
    criticsW: Float32Array.from(jsonObj.criticsW),
    criticsWF64,
    regionCenters: Float64Array.from(jsonObj.regionCenters),
    regionCounts: Int32Array.from(jsonObj.regionCounts),
    leader: Int32Array.from(jsonObj.leader),
    criticDiagnostics: jsonObj.criticDiagnostics ?? [],
    populationBellmanResidualSelection: jsonObj.populationBellmanResidualSelection ?? null,
  };

  return archive;
}
